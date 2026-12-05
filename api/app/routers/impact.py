"""Powiązania i wpływ: graf dostawca → model/komponent → system AI → proces banku i scenariusze zdarzeń.

Graf powstaje z danych, które już są w VAGLIO: dostawca systemu, bieżący AI-BOM (model, indeks danych,
model wektorów) i powiązania systemów z procesami. Scenariusz wskazuje dotknięte obiekty, ocenia skutki
(funkcje krytyczne DORA, systemy wysokiego ryzyka) i proponuje działania.
"""
import uuid

from fastapi import APIRouter, Depends
from pydantic import Field
from sqlalchemy import delete, select

from app import authz
from app.schemas import BaseModel
from app.deps import ApiError, Ctx, get_ctx
from app.models import AISystem, BusinessProcess, Contract, Principal, ProcessLink, SystemRelation, Tenant, Vendor
from app.sector import dora_applies
from app.routers.changes import current_bom
from app.routers.common import ensure, get_or_404, iso, people_map, person, require_visible, today

router = APIRouter(prefix="/v1", tags=["impact"])

GRAPH_COMPONENTS = ("model", "embedder", "data_index")
SCENARIOS = ("vendor_outage", "model_deprecation", "index_change", "contract_expiry")


class ProcessIn(BaseModel):
    name: str = Field(min_length=3, max_length=200)
    description: str | None = None
    criticality: str = Field(default="standard", pattern="^(critical|important|standard)$")
    owner_id: uuid.UUID | None = None


class LinkIn(BaseModel):
    system_id: uuid.UUID


class ScenarioIn(BaseModel):
    scenario: str = Field(pattern="^(vendor_outage|model_deprecation|index_change|contract_expiry)$")
    target: str | None = None
    days: int = Field(default=90, ge=1, le=730)


def can_manage_processes(me) -> bool:
    return me.role == "manager" and me.line in ("1", "2")


def can_link(ctx: Ctx, system_id) -> bool:
    if can_manage_processes(ctx.me):
        return True
    return ctx.me.role == "user" and ctx.me.line == "1" and bool(
        authz.relations_to(ctx.db, ctx.me, system_id) & {"developer_of", "owner_of"})


def _scoped_systems(ctx: Ctx) -> list[AISystem]:
    stmt = select(AISystem).where(AISystem.lifecycle_status != "retired").order_by(AISystem.ref)
    scope = authz.scoped_system_ids(ctx.db, ctx.me)
    if scope is not None:
        stmt = stmt.where(AISystem.id.in_(scope))
    return list(ctx.db.scalars(stmt))


def build_graph(ctx: Ctx) -> dict:
    systems = _scoped_systems(ctx)
    ids = {s.id for s in systems}
    vendors = {v.id: v for v in ctx.db.scalars(select(Vendor))}
    links = [l for l in ctx.db.scalars(select(ProcessLink)) if l.system_id in ids]
    processes = {p.id: p for p in ctx.db.scalars(select(BusinessProcess))}
    nodes: dict[str, dict] = {}
    edges: list[dict] = []

    def node(nid, kind, label, sub=None, **extra):
        nodes.setdefault(nid, {"id": nid, "kind": kind, "label": label, "sub": sub, **extra})

    for s in systems:
        sid = f"system:{s.id}"
        node(sid, "system", s.name, s.ref, ai_act_class=s.ai_act_class, lifecycle=s.lifecycle_status, ref_id=str(s.id))
        v = vendors.get(s.vendor_id)
        vid = None
        if v:
            vid = f"vendor:{v.id}"
            node(vid, "vendor", v.name, v.ict_service, criticality=v.criticality, ref_id=str(v.id))
        bom = current_bom(ctx.db, s.id)
        comps = (bom.components if bom else {}) or {}
        for key in GRAPH_COMPONENTS:
            value = comps.get(key)
            if not value:
                continue
            cid = f"component:{key}:{value}"
            node(cid, "component", value, key, component=key)
            edges.append({"from": cid, "to": sid})
            if vid and key in ("model", "embedder"):
                edges.append({"from": vid, "to": cid})
        if vid and not any(comps.get(k) for k in ("model", "embedder")):
            edges.append({"from": vid, "to": sid})
    for l in links:
        p = processes[l.process_id]
        pid = f"process:{p.id}"
        node(pid, "process", p.name, None, criticality=p.criticality, ref_id=str(p.id))
        edges.append({"from": f"system:{l.system_id}", "to": pid})
    # bez duplikatów krawędzi
    seen, unique = set(), []
    for e in edges:
        key = (e["from"], e["to"])
        if key not in seen:
            seen.add(key)
            unique.append(e)
    return {"nodes": list(nodes.values()), "edges": unique}


def downstream(graph: dict, start: set[str]) -> set[str]:
    """Wszystkie obiekty osiągalne od wskazanych (dostawca → komponent → system → proces)."""
    out = {}
    for e in graph["edges"]:
        out.setdefault(e["from"], []).append(e["to"])
    seen, stack = set(start), list(start)
    while stack:
        for nxt in out.get(stack.pop(), []):
            if nxt not in seen:
                seen.add(nxt)
                stack.append(nxt)
    return seen


def _ranked_components(g: dict, key: str) -> list[str]:
    """Najpierw komponenty systemów wysokiego ryzyka i używane przez najwięcej systemów."""
    nodes = {n["id"]: n for n in g["nodes"]}
    score: dict[str, list[int]] = {}
    for e in g["edges"]:
        src, dst = nodes.get(e["from"]), nodes.get(e["to"])
        if src and dst and src.get("component") == key and dst["kind"] == "system":
            s = score.setdefault(src["label"], [0, 0])
            s[0] += dst.get("ai_act_class") == "high_risk"
            s[1] += 1
    return sorted(score, key=lambda label: (-score[label][0], -score[label][1], label))


@router.get("/impact/graph")
def graph(ctx: Ctx = Depends(get_ctx)):
    ensure(not authz.is_admin(ctx.me), "admin_no_content")
    g = build_graph(ctx)
    contracts = list(ctx.db.scalars(select(Contract).where(Contract.end_date.is_not(None))))
    g["targets"] = {
        "vendors": sorted(
            ({"id": n["ref_id"], "label": n["label"],
              "systems": sum(1 for x in downstream(g, {n["id"]}) if x.startswith("system:"))}
             for n in g["nodes"] if n["kind"] == "vendor"),
            key=lambda v: (-v["systems"], v["label"])),
        "models": _ranked_components(g, "model"),
        "indexes": _ranked_components(g, "data_index"),
        "nearest_contract_days": min(((c.end_date - today(ctx.db)).days for c in contracts if c.end_date >= today(ctx.db)), default=None),
    }
    g["can_manage_processes"] = can_manage_processes(ctx.me)
    return g


@router.post("/impact/analyze")
def analyze(body: ScenarioIn, ctx: Ctx = Depends(get_ctx)):
    ensure(not authz.is_admin(ctx.me), "admin_no_content")
    g = build_graph(ctx)
    nodes = {n["id"]: n for n in g["nodes"]}
    start: set[str] = set()
    contracts_hit: list[dict] = []
    if body.scenario == "vendor_outage":
        start = {f"vendor:{body.target}"}
    elif body.scenario in ("model_deprecation", "index_change"):
        key = "model" if body.scenario == "model_deprecation" else "data_index"
        start = {f"component:{key}:{body.target}"}
    else:
        visible_vendors = {n["ref_id"] for n in g["nodes"] if n["kind"] == "vendor"}
        vendors = {v.id: v for v in ctx.db.scalars(select(Vendor))}
        for c in ctx.db.scalars(select(Contract).where(Contract.end_date.is_not(None))):
            days = (c.end_date - today(ctx.db)).days
            if 0 <= days <= body.days and str(c.vendor_id) in visible_vendors:
                start.add(f"vendor:{c.vendor_id}")
                contracts_hit.append({"reference": c.reference, "vendor": vendors[c.vendor_id].name,
                                      "end_date": iso(c.end_date), "days_left": days,
                                      "has_exit_strategy": c.has_exit_strategy, "has_ai_clauses": c.has_ai_clauses})
    start &= set(nodes)
    if not start and body.scenario != "contract_expiry":
        raise ApiError(404, "impact_target_not_found")
    hit = downstream(g, start)
    systems = [nodes[n] for n in hit if nodes[n]["kind"] == "system"]
    processes = [nodes[n] for n in hit if nodes[n]["kind"] == "process"]
    critical = [p for p in processes if p.get("criticality") == "critical"]
    high_risk_live = [s for s in systems if s["ai_act_class"] == "high_risk"]
    severity = "high" if critical or any(s["lifecycle"] == "production" and s["ai_act_class"] == "high_risk" for s in systems) \
        else ("medium" if systems else "low")

    # Działania: kody z parametrami, tłumaczone w interfejsie
    actions: list[dict] = []
    owners = {r.system_id: r.principal_id for r in ctx.db.scalars(select(SystemRelation).where(SystemRelation.kind == "owner_of"))}
    people = people_map(ctx.db)
    dora = dora_applies(ctx.db.get(Tenant, ctx.tenant_id).sector)
    if body.scenario == "vendor_outage":
        if critical:
            if dora:
                actions.append({"code": "dora_incident_check"})
            actions += [{"code": "activate_fallback", "process": p["label"]} for p in critical]
        if len(systems) >= 2:
            actions.append({"code": "concentration_risk", "count": len(systems)})
        actions.append({"code": "notify_owners"})
    elif body.scenario == "model_deprecation":
        actions += [{"code": "request_change", "system": s["label"], "system_id": s["ref_id"]} for s in systems]
        actions += [{"code": "revalidate_high_risk", "system": s["label"]} for s in high_risk_live]
        actions.append({"code": "update_instructions"})
    elif body.scenario == "index_change":
        actions += [{"code": "index_regression", "system": s["label"], "system_id": s["ref_id"]} for s in systems]
        actions.append({"code": "golden_set_check"})
    else:
        for c in contracts_hit:
            actions.append({"code": "renew_or_exit", "contract": c["reference"], "vendor": c["vendor"], "days": c["days_left"]})
            if not c["has_exit_strategy"]:
                actions.append({"code": "missing_exit_strategy", "contract": c["reference"]})
            if not c["has_ai_clauses"]:
                actions.append({"code": "missing_ai_clauses", "contract": c["reference"]})
        if contracts_hit and dora:
            actions.append({"code": "dora_register_update"})
    return {
        "scenario": body.scenario, "target": body.target, "days": body.days, "severity": severity,
        "start": sorted(start), "affected": sorted(hit),
        "systems": [{"id": s["ref_id"], "name": s["label"], "ref": s["sub"], "ai_act_class": s["ai_act_class"],
                     "lifecycle": s["lifecycle"],
                     "owner": person(people.get(owners.get(uuid.UUID(s["ref_id"]))))} for s in systems],
        "processes": [{"id": p["ref_id"], "name": p["label"], "criticality": p["criticality"]} for p in processes],
        "contracts": contracts_hit, "counts": {"systems": len(systems), "critical": len(critical), "all": len(hit)},
        "actions": actions,
    }


@router.get("/processes")
def list_processes(ctx: Ctx = Depends(get_ctx)):
    ensure(not authz.is_admin(ctx.me), "admin_no_content")
    people = people_map(ctx.db)
    visible = {s.id: s for s in _scoped_systems(ctx)}
    links: dict = {}
    for l in ctx.db.scalars(select(ProcessLink)):
        if l.system_id in visible:
            links.setdefault(l.process_id, []).append(visible[l.system_id])
    out = []
    for p in ctx.db.scalars(select(BusinessProcess).order_by(BusinessProcess.name)):
        systems = links.get(p.id, [])
        if not systems and not authz.sees_all_content(ctx.me) and not can_manage_processes(ctx.me):
            continue
        out.append({"id": str(p.id), "name": p.name, "description": p.description, "criticality": p.criticality,
                    "owner": person(people.get(p.owner_id)),
                    "systems": [{"id": str(s.id), "ref": s.ref, "name": s.name,
                                 "can_unlink": can_link(ctx, s.id)} for s in systems]})
    return out


@router.post("/processes")
def create_process(body: ProcessIn, ctx: Ctx = Depends(get_ctx)):
    ensure(can_manage_processes(ctx.me), "process_manager_required")
    require_visible(ctx.db, Principal, body.owner_id, active=True)
    p = BusinessProcess(tenant_id=ctx.tenant_id, **body.model_dump())
    ctx.db.add(p)
    ctx.db.flush()
    ctx.audit("process.create", "business_process", p.id)
    ctx.db.commit()
    return {"id": str(p.id)}


@router.patch("/processes/{process_id}")
def update_process(process_id: uuid.UUID, body: ProcessIn, ctx: Ctx = Depends(get_ctx)):
    ensure(can_manage_processes(ctx.me), "process_manager_required")
    p = get_or_404(ctx.db, BusinessProcess, process_id)
    if body.owner_id != p.owner_id:
        require_visible(ctx.db, Principal, body.owner_id, active=True)
    for k, v in body.model_dump().items():
        setattr(p, k, v)
    ctx.audit("process.update", "business_process", p.id)
    ctx.db.commit()
    return {"ok": True}


@router.post("/processes/{process_id}/links")
def link_system(process_id: uuid.UUID, body: LinkIn, ctx: Ctx = Depends(get_ctx)):
    p = get_or_404(ctx.db, BusinessProcess, process_id)
    s = get_or_404(ctx.db, AISystem, body.system_id)
    authz.require_system_read(ctx.db, ctx.me, s)
    ensure(can_link(ctx, s.id), "cannot_link_process", "business_process", p.id)
    if ctx.db.scalar(select(ProcessLink.id).where(ProcessLink.process_id == p.id, ProcessLink.system_id == s.id)):
        raise ApiError(409, "link_exists")
    ctx.db.add(ProcessLink(tenant_id=ctx.tenant_id, process_id=p.id, system_id=s.id, created_by=ctx.me.id))
    ctx.audit("process.link", "business_process", p.id, {"system": s.ref})
    ctx.db.commit()
    return {"ok": True}


@router.delete("/processes/{process_id}/links/{system_id}")
def unlink_system(process_id: uuid.UUID, system_id: uuid.UUID, ctx: Ctx = Depends(get_ctx)):
    p = get_or_404(ctx.db, BusinessProcess, process_id)
    s = get_or_404(ctx.db, AISystem, system_id)
    authz.require_system_read(ctx.db, ctx.me, s)
    ensure(can_link(ctx, s.id), "cannot_link_process", "business_process", p.id)
    ctx.db.execute(delete(ProcessLink).where(ProcessLink.process_id == p.id, ProcessLink.system_id == s.id))
    ctx.audit("process.unlink", "business_process", p.id, {"system": s.ref})
    ctx.db.commit()
    return {"ok": True}
