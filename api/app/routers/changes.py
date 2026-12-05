"""Zmiany i bramki (M8).

Przebieg zmiany:
1. Zgłoszenie (zespół AI lub właściciel) albo wykrycie zmiany u dostawcy. Zmiana awaryjna po incydencie.
2. Właściciel biznesowy odpowiada na pytania (czy zmienia się przeznaczenie, grupa użytkowników...).
3. Walidator klasyfikuje istotność: drobna, znacząca albo istotna w rozumieniu art. 3 pkt 23 AI Act
   (wymaga nowej oceny zgodności, art. 43 ust. 4). Istotność wyznacza wymagane bramki.
4. Bramki: G0 test szybki i G1 regresja (1. linia), G2 walidacja 2. linii z akceptacją biznesową
   (walidator niezależny, nie osoba wdrażająca: SOD-11), G3 kontrola po wdrożeniu (2. linia).
5. Wdrożenie tworzy nową wersję AI-BOM. Przy otwartym incydencie z zamrożeniem wdrożyć można tylko
   zmianę awaryjną z dwiema zgodami: bezpieczeństwa i zgodności, dwie różne osoby (SOD-12).
"""
import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Depends
from pydantic import Field
from sqlalchemy import select

from app import authz
from app.schemas import BaseModel
from app.deps import ApiError, Ctx, get_ctx
from app.ledger import canonical, sha256
from app.models import (
    AIBomVersion,
    AISystem,
    ChangeApproval,
    ChangeGate,
    Incident,
    SystemChange,
    Validation,
)
from app.routers.common import ensure, get_locked, get_or_404, iso, next_ref, owner_of, people_map, person

router = APIRouter(prefix="/v1", tags=["changes"])

COMPONENTS = ["model", "prompt", "data_index", "embedder", "tools", "guardrails", "judge", "config"]
GATES_BY_SIGNIFICANCE = {
    "minor": ["G0", "G1"],
    "significant": ["G0", "G1", "G3"],
    "substantial": ["G0", "G1", "G2", "G3"],
}
EMERGENCY_GATES = ["G0", "G3"]
QUESTIONS = ["intended_purpose_changed", "new_user_group", "affects_decisions", "foreseen_in_assessment"]


class ChangeIn(BaseModel):
    system_id: uuid.UUID
    source: str = Field(default="request", pattern="^(request|vendor|emergency)$")
    title: str = Field(min_length=3, max_length=300)
    description: str = Field(default="", max_length=8000)
    components_changed: list[str] = Field(min_length=1)
    proposed: dict[str, str] = {}
    incident_id: uuid.UUID | None = None


class AnswersIn(BaseModel):
    intended_purpose_changed: bool
    new_user_group: bool
    affects_decisions: bool
    foreseen_in_assessment: bool


class ClassifyIn(BaseModel):
    significance: str = Field(pattern="^(minor|significant|substantial)$")
    rationale: str = Field(min_length=3, max_length=4000)


class GateIn(BaseModel):
    result: str = Field(pattern="^(passed|failed)$")
    note: str | None = None


class ApprovalIn(BaseModel):
    slot: str | None = Field(default=None, pattern="^(security|compliance)$")
    comment: str | None = None


class RejectIn(BaseModel):
    note: str = Field(min_length=3, max_length=4000)


def now():
    return datetime.now(UTC)


def suggest_significance(change: SystemChange, system: AISystem) -> str | None:
    """Podpowiedź reguł; ostatecznie decyduje walidator."""
    a = change.answers
    if a is None:
        return None
    comps = set(change.components_changed or [])
    if a.get("intended_purpose_changed") or a.get("new_user_group"):
        return "substantial"
    if "model" in comps and not a.get("foreseen_in_assessment"):
        return "substantial" if system.ai_act_class == "high_risk" else "significant"
    if comps & {"model", "prompt", "data_index", "embedder", "tools", "judge"} or a.get("affects_decisions"):
        return "significant"
    return "minor"


def required_gates(change: SystemChange) -> list[str]:
    if change.source == "emergency":
        return EMERGENCY_GATES
    return GATES_BY_SIGNIFICANCE.get(change.significance or "", [])


def _version_key(b: AIBomVersion):
    # Kilka wersji może powstać w jednej transakcji (ten sam znacznik czasu), więc decyduje numer wersji
    return tuple(int(x) if x.isdigit() else 0 for x in b.version.split("."))


def bom_history(db, system_id) -> list[AIBomVersion]:
    rows = db.scalars(select(AIBomVersion).where(AIBomVersion.system_id == system_id))
    return sorted(rows, key=_version_key, reverse=True)


def current_bom(db, system_id) -> AIBomVersion | None:
    history = bom_history(db, system_id)
    return history[0] if history else None


def new_bom(db, tenant_id, system: AISystem, components: dict, actor_id, change_id=None,
            version: str | None = None) -> AIBomVersion:
    prev = current_bom(db, system.id)
    if version is None:
        if prev:
            major, minor = (prev.version.split(".") + ["0"])[:2]
            version = f"{major}.{int(minor) + 1}"
        else:
            version = "1.0"
    bom = AIBomVersion(tenant_id=tenant_id, system_id=system.id, version=version, components=components,
                       bom_hash=sha256(canonical(components)), change_id=change_id, created_by=actor_id)
    db.add(bom)
    db.flush()
    return bom


def _gates(ctx: Ctx, ch: SystemChange) -> dict[str, ChangeGate]:
    return {g.gate: g for g in ctx.db.scalars(select(ChangeGate).where(ChangeGate.change_id == ch.id))}


def _approvals(ctx: Ctx, ch: SystemChange) -> dict[str, ChangeApproval]:
    return {a.slot: a for a in ctx.db.scalars(select(ChangeApproval).where(ChangeApproval.change_id == ch.id))}


def _is_l1_in_scope(ctx: Ctx, system_id) -> bool:
    me = ctx.me
    if me.role not in ("user", "manager") or me.line != "1":
        return False
    return bool(authz.relations_to(ctx.db, me, system_id) & {"developer_of", "owner_of"}) or me.role == "manager"


def _is_independent_validator(ctx: Ctx, system_id) -> bool:
    me = ctx.me
    return (authz.is_l2(me) and authz.has(me, "validator")
            and not (authz.relations_to(ctx.db, me, system_id) & set(authz.SOD01_KINDS)))


def _sod12_slots(me) -> list[str]:
    slots = []
    if (authz.is_l2(me) or me.role == "manager") and authz.has(me, "security"):
        slots.append("security")
    if (authz.is_l2(me) or me.role == "manager") and authz.has(me, "compliance"):
        slots.append("compliance")
    return slots


def gate_permission(ctx: Ctx, ch: SystemChange, gate: str) -> bool:
    if gate in ("G0", "G1"):
        return _is_l1_in_scope(ctx, ch.system_id)
    if gate == "G2":
        # SOD-11: walidator niezależny, nie zgłaszający ani nie wdrażający zmiany
        return _is_independent_validator(ctx, ch.system_id) and ctx.me.id not in (ch.requested_by, ch.deployed_by)
    if gate == "G3":
        return _is_independent_validator(ctx, ch.system_id) or (
            ctx.me.role == "manager" and ctx.me.line == "2" and authz.has(ctx.me, "security"))
    return False


def _refresh_status(ctx: Ctx, ch: SystemChange) -> None:
    if ch.status in ("rejected", "completed"):
        return
    gates = _gates(ctx, ch)
    req = required_gates(ch)
    if ch.status == "deployed":
        if all(gates.get(g) and gates[g].status == "passed" for g in req):
            ch.status = "completed"
        return
    if ch.source != "emergency" and not ch.significance:
        ch.status = "assessment" if ch.answers else "proposed"
        return
    pre = [g for g in req if g != "G3"]
    passed = all(gates.get(g) and gates[g].status == "passed" for g in pre)
    if ch.source == "emergency":
        passed = passed and {"security", "compliance"} <= set(_approvals(ctx, ch))
    ch.status = "ready" if passed else "gates"


def _check_read(ctx: Ctx, ch: SystemChange) -> AISystem:
    s = ctx.db.get(AISystem, ch.system_id)
    authz.require_system_read(ctx.db, ctx.me, s)
    return s


def _out(ctx: Ctx, ch: SystemChange, s: AISystem, people, full=False) -> dict:
    gates = _gates(ctx, ch)
    req = required_gates(ch)
    out = {
        "id": str(ch.id), "ref": ch.ref, "title": ch.title, "source": ch.source, "status": ch.status,
        "system": {"id": str(s.id), "ref": s.ref, "name": s.name, "ai_act_class": s.ai_act_class},
        "components_changed": ch.components_changed or [], "significance": ch.significance,
        "requested_by": person(people.get(ch.requested_by)), "created_at": iso(ch.created_at),
        "gates": [{"gate": g, "status": gates[g].status if g in gates else "pending",
                   "decided_by": person(people.get(gates[g].decided_by)) if g in gates else None,
                   "decided_at": iso(gates[g].decided_at) if g in gates else None,
                   "note": gates[g].note if g in gates else None} for g in req],
    }
    if not full:
        return out
    from app.routers.incidents import system_frozen

    approvals = _approvals(ctx, ch)
    from_bom = ctx.db.get(AIBomVersion, ch.from_bom_id) if ch.from_bom_id else None
    to_bom = ctx.db.get(AIBomVersion, ch.to_bom_id) if ch.to_bom_id else None
    incident = ctx.db.get(Incident, ch.incident_id) if ch.incident_id else None
    is_owner = owner_of(ctx.db, ch.system_id) == ctx.me.id
    open_status = ch.status not in ("rejected", "completed")
    pre_deploy = ch.status in ("proposed", "assessment", "gates", "ready")
    frozen = system_frozen(ctx.db, ch.system_id)
    sod12_done = ({"security", "compliance"} <= set(approvals)
                  and approvals["security"].principal_id != approvals["compliance"].principal_id)
    out.update({
        "description": ch.description, "proposed": ch.proposed or {}, "answers": ch.answers,
        "answered_by": person(people.get(ch.answered_by)),
        "suggested_significance": suggest_significance(ch, s),
        "significance_rationale": ch.significance_rationale, "classified_by": person(people.get(ch.classified_by)),
        "business_accepted_by": person(people.get(ch.business_accepted_by)),
        "business_accepted_at": iso(ch.business_accepted_at),
        "deployed_by": person(people.get(ch.deployed_by)), "deployed_at": iso(ch.deployed_at),
        "closed_note": ch.closed_note,
        "from_bom": {"version": from_bom.version, "components": from_bom.components, "hash": from_bom.bom_hash} if from_bom else None,
        "to_bom": {"version": to_bom.version, "hash": to_bom.bom_hash} if to_bom else None,
        "incident": {"id": str(incident.id), "ref": incident.ref, "status": incident.status} if incident else None,
        "frozen_by": frozen,
        "approvals": [{"slot": a.slot, "person": person(people.get(a.principal_id)), "comment": a.comment,
                       "approved_at": iso(a.approved_at)} for a in approvals.values()],
        "needs_business_acceptance": "G2" in req,
        "can": {
            "answer": is_owner and pre_deploy and ch.source != "emergency",
            "classify": _is_independent_validator(ctx, ch.system_id) and ch.answers is not None and pre_deploy
                        and ch.source != "emergency",
            "accept": is_owner and "G2" in req and not ch.business_accepted_by and pre_deploy,
            "gates": [g for g in req if gate_permission(ctx, ch, g) and open_status
                      and (g == "G3") == (ch.status == "deployed")
                      and (g not in gates or gates[g].status != "passed")],
            "approve_sod12": [x for x in _sod12_slots(ctx.me) if x not in approvals
                              and ctx.me.id != ch.requested_by
                              and all(a.principal_id != ctx.me.id for a in approvals.values())]
                             if ch.source == "emergency" and pre_deploy else [],
            "deploy": ch.status == "ready" and _is_l1_in_scope(ctx, ch.system_id)
                      and (not frozen or (ch.source == "emergency" and sod12_done))
                      and (ch.source != "emergency" or sod12_done),
            "reject": pre_deploy and (_is_independent_validator(ctx, ch.system_id) or ctx.me.role == "manager"),
        },
    })
    return out


@router.get("/changes")
def list_changes(ctx: Ctx = Depends(get_ctx)):
    ensure(not authz.is_admin(ctx.me), "admin_no_content")
    stmt = select(SystemChange).order_by(SystemChange.created_at.desc())
    scope = authz.scoped_system_ids(ctx.db, ctx.me)
    if scope is not None:
        stmt = stmt.where(SystemChange.system_id.in_(scope))
    people = people_map(ctx.db)
    systems = {s.id: s for s in ctx.db.scalars(select(AISystem))}
    return [_out(ctx, ch, systems[ch.system_id], people) for ch in ctx.db.scalars(stmt)]


@router.get("/changes/{change_id}")
def get_change(change_id: uuid.UUID, ctx: Ctx = Depends(get_ctx)):
    ch = get_or_404(ctx.db, SystemChange, change_id)
    s = _check_read(ctx, ch)
    return _out(ctx, ch, s, people_map(ctx.db), full=True)


@router.get("/systems/{system_id}/bom")
def system_bom(system_id: uuid.UUID, ctx: Ctx = Depends(get_ctx)):
    s = get_or_404(ctx.db, AISystem, system_id)
    authz.require_system_read(ctx.db, ctx.me, s)
    people = people_map(ctx.db)
    rows = bom_history(ctx.db, s.id)
    return [{"version": b.version, "components": b.components, "hash": b.bom_hash, "created_at": iso(b.created_at),
             "created_by": person(people.get(b.created_by)), "change_id": str(b.change_id) if b.change_id else None}
            for b in rows]


@router.post("/changes")
def create_change(body: ChangeIn, ctx: Ctx = Depends(get_ctx)):
    s = get_or_404(ctx.db, AISystem, body.system_id)
    authz.require_system_read(ctx.db, ctx.me, s)
    ensure(_is_l1_in_scope(ctx, s.id) or owner_of(ctx.db, s.id) == ctx.me.id, "cannot_request_change")
    unknown = set(body.components_changed) - set(COMPONENTS)
    if unknown:
        raise ApiError(422, "validation_failed")
    incident_id = None
    if body.source == "emergency":
        inc = ctx.db.get(Incident, body.incident_id) if body.incident_id else None
        if not inc or inc.system_id != s.id or inc.status == "closed":
            raise ApiError(422, "emergency_needs_open_incident")
        incident_id = inc.id
    bom = current_bom(ctx.db, s.id)
    ch = SystemChange(tenant_id=ctx.tenant_id, ref=next_ref(ctx.db, SystemChange, "CHG-"), system_id=s.id,
                      source=body.source, title=body.title, description=body.description,
                      components_changed=body.components_changed,
                      proposed={k: v for k, v in body.proposed.items() if k in COMPONENTS and v.strip()},
                      from_bom_id=bom.id if bom else None, incident_id=incident_id, requested_by=ctx.me.id,
                      status="gates" if body.source == "emergency" else "proposed")
    ctx.db.add(ch)
    ctx.db.flush()
    if body.source == "emergency":
        for g in EMERGENCY_GATES:
            ctx.db.add(ChangeGate(tenant_id=ctx.tenant_id, change_id=ch.id, gate=g))
    ctx.audit("change.create", "system_change", ch.id, {"system": s.ref, "source": ch.source})
    ctx.db.commit()
    return {"id": str(ch.id), "ref": ch.ref}


def _require_pre_deploy(ch: SystemChange) -> None:
    if ch.status not in ("proposed", "assessment", "gates", "ready"):
        raise ApiError(409, "change_closed")


@router.post("/changes/{change_id}/answers")
def answer(change_id: uuid.UUID, body: AnswersIn, ctx: Ctx = Depends(get_ctx)):
    ch = get_or_404(ctx.db, SystemChange, change_id)
    _check_read(ctx, ch)
    _require_pre_deploy(ch)
    ensure(owner_of(ctx.db, ch.system_id) == ctx.me.id, "owner_required", "system_change", ch.id)
    ch.answers = body.model_dump()
    ch.answered_by = ctx.me.id
    _refresh_status(ctx, ch)
    ctx.audit("change.answers", "system_change", ch.id)
    ctx.db.commit()
    return {"status": ch.status}


@router.post("/changes/{change_id}/classify")
def classify(change_id: uuid.UUID, body: ClassifyIn, ctx: Ctx = Depends(get_ctx)):
    ch = get_or_404(ctx.db, SystemChange, change_id)
    _check_read(ctx, ch)
    _require_pre_deploy(ch)
    ensure(_is_independent_validator(ctx, ch.system_id), "validator_required", "system_change", ch.id)
    if ch.source == "emergency":
        raise ApiError(409, "emergency_no_classification")
    if ch.answers is None:
        raise ApiError(409, "answers_required")
    ch.significance = body.significance
    ch.significance_rationale = body.rationale
    ch.classified_by = ctx.me.id
    existing = _gates(ctx, ch)
    for g in required_gates(ch):
        if g not in existing:
            ctx.db.add(ChangeGate(tenant_id=ctx.tenant_id, change_id=ch.id, gate=g))
    ctx.db.flush()
    _refresh_status(ctx, ch)
    ctx.audit("change.classify", "system_change", ch.id, {"significance": body.significance})
    ctx.db.commit()
    return {"status": ch.status}


@router.post("/changes/{change_id}/accept")
def business_accept(change_id: uuid.UUID, ctx: Ctx = Depends(get_ctx)):
    ch = get_or_404(ctx.db, SystemChange, change_id)
    _check_read(ctx, ch)
    _require_pre_deploy(ch)
    ensure(owner_of(ctx.db, ch.system_id) == ctx.me.id, "owner_required", "system_change", ch.id)
    ch.business_accepted_by = ctx.me.id
    ch.business_accepted_at = now()
    ctx.audit("change.business_accept", "system_change", ch.id)
    ctx.db.commit()
    return {"ok": True}


@router.post("/changes/{change_id}/gates/{gate}")
def decide_gate(change_id: uuid.UUID, gate: str, body: GateIn, ctx: Ctx = Depends(get_ctx)):
    ch = get_or_404(ctx.db, SystemChange, change_id)
    _check_read(ctx, ch)
    if gate not in required_gates(ch):
        raise ApiError(409, "gate_not_required")
    if gate == "G3":
        if ch.status != "deployed":
            raise ApiError(409, "g3_after_deploy")
    else:
        _require_pre_deploy(ch)
    if gate == "G2" and ctx.me.id in (ch.requested_by, ch.deployed_by):
        raise authz.Forbidden("sod11_deployer_cannot_approve_g2", "system_change", ch.id)
    ensure(gate_permission(ctx, ch, gate), f"gate_{gate.lower()}_authority", "system_change", ch.id)
    g = _gates(ctx, ch).get(gate)
    if g is None:
        g = ChangeGate(tenant_id=ctx.tenant_id, change_id=ch.id, gate=gate)
        ctx.db.add(g)
    validation_id = None
    if gate == "G2" and body.result == "passed":
        if not ch.business_accepted_by:
            raise ApiError(409, "g2_needs_business_acceptance")
        # Istotna zmiana wymaga zamkniętej walidacji z pozytywnym werdyktem po zgłoszeniu zmiany
        v = ctx.db.scalars(select(Validation).where(
            Validation.system_id == ch.system_id, Validation.status == "closed",
            Validation.verdict.in_(("go", "conditional")), Validation.closed_at >= ch.created_at)
            .order_by(Validation.closed_at.desc()).limit(1)).first()
        if v is None:
            raise ApiError(409, "g2_needs_validation")
        validation_id = v.id
    g.status = body.result
    g.note = body.note
    g.decided_by = ctx.me.id
    g.decided_at = now()
    g.validation_id = validation_id
    ctx.db.flush()
    _refresh_status(ctx, ch)
    ctx.audit(f"change.gate_{body.result}", "system_change", ch.id, {"gate": gate})
    ctx.db.commit()
    return {"status": ch.status}


@router.post("/changes/{change_id}/emergency-approve")
def emergency_approve(change_id: uuid.UUID, body: ApprovalIn, ctx: Ctx = Depends(get_ctx)):
    ch = get_locked(ctx.db, SystemChange, change_id)
    _check_read(ctx, ch)
    _require_pre_deploy(ch)
    if ch.source != "emergency":
        raise ApiError(409, "not_emergency")
    ensure(ctx.me.id != ch.requested_by, "sod12_requester_cannot_approve", "system_change", ch.id)
    approvals = _approvals(ctx, ch)
    ensure(all(a.principal_id != ctx.me.id for a in approvals.values()), "sod12_same_person_twice", "system_change", ch.id)
    slots = [x for x in _sod12_slots(ctx.me) if x not in approvals]
    ensure(bool(slots), "sod12_authority_required", "system_change", ch.id)
    slot = body.slot or slots[0]
    ensure(slot in slots, "sod12_authority_required", "system_change", ch.id)
    ctx.db.add(ChangeApproval(tenant_id=ctx.tenant_id, change_id=ch.id, slot=slot, principal_id=ctx.me.id,
                              comment=body.comment))
    ctx.db.flush()
    _refresh_status(ctx, ch)
    ctx.audit("change.sod12_approve", "system_change", ch.id, {"slot": slot})
    ctx.db.commit()
    return {"ok": True}


@router.post("/changes/{change_id}/deploy")
def deploy(change_id: uuid.UUID, ctx: Ctx = Depends(get_ctx)):
    from app.routers.incidents import system_frozen

    ch = get_or_404(ctx.db, SystemChange, change_id)
    s = _check_read(ctx, ch)
    ensure(_is_l1_in_scope(ctx, ch.system_id), "deploy_requires_l1", "system_change", ch.id)
    _refresh_status(ctx, ch)
    if ch.status != "ready":
        raise ApiError(409, "gates_not_passed")
    approvals = _approvals(ctx, ch)
    sod12_done = ({"security", "compliance"} <= set(approvals)
                  and approvals["security"].principal_id != approvals["compliance"].principal_id)
    if ch.source == "emergency" and not sod12_done:
        raise ApiError(409, "sod12_approvals_missing")
    if system_frozen(ctx.db, s.id) and ch.source != "emergency":
        raise authz.Forbidden("sod12_system_frozen", "system_change", ch.id)
    base = current_bom(ctx.db, s.id)
    components = dict(base.components) if base else {}
    components.update(ch.proposed or {})
    bom = new_bom(ctx.db, ctx.tenant_id, s, components, ctx.me.id, ch.id)
    if "model" in (ch.proposed or {}):
        s.model_version = ch.proposed["model"]
    s.version += 1
    ch.to_bom_id = bom.id
    ch.deployed_by = ctx.me.id
    ch.deployed_at = now()
    ch.status = "deployed"
    # Zmiana bez bramki G3 (drobna) kończy się wdrożeniem; z G3 czeka na kontrolę po wdrożeniu
    _refresh_status(ctx, ch)
    ctx.audit("change.deploy", "system_change", ch.id, {"bom": bom.version, "emergency": ch.source == "emergency"})
    ctx.db.commit()
    return {"bom_version": bom.version}


@router.post("/changes/{change_id}/reject")
def reject(change_id: uuid.UUID, body: RejectIn, ctx: Ctx = Depends(get_ctx)):
    ch = get_or_404(ctx.db, SystemChange, change_id)
    _check_read(ctx, ch)
    _require_pre_deploy(ch)
    # Odrzuca niezależny walidator albo manager 2. linii; zarząd (tylko odczyt) i linia 1 nie
    ensure(authz.can_write(ctx.me) and (_is_independent_validator(ctx, ch.system_id)
                                        or (ctx.me.role == "manager" and ctx.me.line == "2")),
           "cannot_reject_change", "system_change", ch.id)
    ch.status = "rejected"
    ch.closed_note = body.note
    ctx.audit("change.reject", "system_change", ch.id)
    ctx.db.commit()
    return {"ok": True}
