"""Pulpit i Moje zadania. Liczniki muszą się zgadzać z listą „Co wymaga Twojej decyzji”."""
from datetime import date

from fastapi import APIRouter, Depends
from sqlalchemy import select

from app import authz
from app.config import settings
from app.deps import Ctx, get_ctx
from app.models import (AISystem, Finding, Incident, PolicyException, Risk, Run, Signature, SystemChange, SystemRelation,
                        Tenant, Validation)
from app.routers.common import iso, today

router = APIRouter(prefix="/v1", tags=["dashboard"])


def _scope(ctx: Ctx):
    return authz.scoped_system_ids(ctx.db, ctx.me)


def compute_tasks(ctx: Ctx) -> list[dict]:
    me = ctx.me
    db = ctx.db
    tasks: list[dict] = []
    if authz.is_admin(me):
        return tasks
    scope = _scope(ctx)
    systems = {s.id: s for s in db.scalars(select(AISystem))}
    # Wycofany system nie generuje pracy; wyjątkiem są incydenty (terminy zgłoszeń biegną dalej)
    retired = {sid for sid, s in systems.items() if s.lifecycle_status == "retired"}

    def sys_ref(sid):
        s = systems.get(sid)
        return {"id": str(s.id), "ref": s.ref, "name": s.name} if s else None

    # Walidacje
    if authz.is_l2(me) and authz.has(me, "validator"):
        open_v = [v for v in db.scalars(select(Validation).where(Validation.status != "closed"))
                  if v.system_id not in retired]
        ids = [v.id for v in open_v]
        # Podpisy i autorzy przebiegów jednym zapytaniem dla wszystkich otwartych walidacji
        # (obowiązujące podpisy: bez unieważnionych cofnięciem walidacji do poprawy)
        by_validation: dict = {}
        for sig in db.scalars(select(Signature).where(Signature.validation_id.in_(ids))):
            by_validation.setdefault(sig.validation_id, []).append(sig)
        signers = {(vid, sig.kind): sig.principal_id for vid, sigs in by_validation.items()
                   for sig in authz.current_signatures(sigs)}
        run_by: dict = {}
        for vid, pid in db.execute(select(Run.validation_id, Run.started_by).where(Run.validation_id.in_(ids))):
            run_by.setdefault(vid, set()).add(pid)
        for v in open_v:
            if authz.relations_to(db, me, v.system_id) & set(authz.SOD01_KINDS):
                continue
            author = signers.get((v.id, "plan_author"))
            first = signers.get((v.id, "verdict_first"))
            runners = run_by.get(v.id, set())
            kind = None
            if v.status == "draft" and v.lead_validator_id == me.id:
                kind = "plan_prepare"
            elif v.status == "plan_review" and author != me.id:
                kind = "plan_approve"
            elif v.status == "testing" and v.lead_validator_id == me.id:
                kind = "results_enter"
            elif v.status == "results_ready" and v.lead_validator_id == me.id:
                kind = "verdict_sign"
            elif v.status == "verdict_review" and first != me.id and me.id not in runners:
                kind = "verdict_approve"
            if kind:
                tasks.append({"kind": kind, "object": "validation", "id": str(v.id), "ref": v.ref,
                              "system": sys_ref(v.system_id), "due": iso(v.due_date), "priority": 2})

    # Ustalenia przypisane do mnie
    for f in db.scalars(select(Finding).where(Finding.owner_id == me.id, Finding.status.in_(("open", "in_progress")))):
        if f.system_id in retired:
            continue
        tasks.append({"kind": "finding_fix", "object": "finding", "id": str(f.validation_id), "ref": f.ref,
                      "title": f.title, "severity": f.severity, "system": sys_ref(f.system_id),
                      "due": iso(f.due_date), "priority": 1 if f.severity in ("high", "critical") else 3})

    # Ryzyka: decyzje o akceptacji i wygasłe akceptacje
    appetite = db.get(Tenant, ctx.tenant_id).risk_appetite
    risk_stmt = select(Risk)
    if scope is not None:
        risk_stmt = risk_stmt.where(Risk.system_id.in_(scope))
    owners = {r.system_id: r.principal_id for r in db.scalars(select(SystemRelation).where(SystemRelation.kind == "owner_of"))}
    for r in db.scalars(risk_stmt):
        if r.system_id in retired:
            continue
        s = systems.get(r.system_id)
        residual = r.res_l * r.res_i
        if r.status == "assessed" and r.acceptance_requested_by and r.acceptance_requested_by != me.id:
            if authz.acceptance_authority(me, residual, appetite, bool(s and s.ai_act_class == "high_risk"),
                                          owners.get(r.system_id) == me.id):
                tasks.append({"kind": "risk_accept", "object": "risk", "id": str(r.id), "ref": r.ref,
                              "title": r.title, "system": sys_ref(r.system_id), "due": None, "priority": 2})
        if r.status == "accepted" and r.acceptance_until and r.acceptance_until < today(ctx.db):
            if r.owner_id == me.id or (me.role == "manager" and authz.has(me, "risk")):
                tasks.append({"kind": "risk_expired", "object": "risk", "id": str(r.id), "ref": r.ref,
                              "title": r.title, "system": sys_ref(r.system_id), "due": iso(r.acceptance_until),
                              "priority": 1})

    # Odstępstwa: decyzje CRO/CISO, kończące się i wygasłe
    from app.routers.exceptions import effective_status, open_slots

    ex_stmt = select(PolicyException)
    if scope is not None:
        ex_stmt = ex_stmt.where(PolicyException.system_id.in_(scope))
    for e in db.scalars(ex_stmt):
        if e.system_id in retired:
            continue
        s = systems.get(e.system_id)
        status = effective_status(e)
        base = {"object": "exception", "id": str(e.id), "ref": e.ref, "title": e.title, "system": sys_ref(e.system_id),
                "due": iso(e.valid_until)}
        if status in ("requested", "partially_approved") and open_slots(ctx, e, s):
            tasks.append({**base, "kind": "exception_decide", "due": None, "priority": 1})
        responsible = e.requested_by == me.id or owners.get(e.system_id) == me.id
        if responsible and status == "approved" and (e.valid_until - today(ctx.db)).days <= 14:
            tasks.append({**base, "kind": "exception_expiring", "priority": 1})
        if responsible and status == "expired" and (today(ctx.db) - e.valid_until).days <= 30:
            tasks.append({**base, "kind": "exception_expired", "priority": 1})

    # Incydenty: klasyfikacja, zgłoszenie do organu, prowadzenie naprawy, zamknięcie
    from app.routers.incidents import _classifications, can_close, capability_for, clock, deadline, lead_history

    inc_stmt = select(Incident).where(Incident.status != "closed")
    if scope is not None:
        inc_stmt = inc_stmt.where(Incident.system_id.in_(scope))
    for inc in db.scalars(inc_stmt):
        base = {"object": "incident", "id": str(inc.id), "ref": inc.ref, "title": inc.title,
                "system": sys_ref(inc.system_id), "severity": inc.severity}
        for c in _classifications(ctx, inc):
            if not capability_for(me, c.regime):
                continue
            if c.outcome == "pending":
                tasks.append({**base, "kind": f"incident_classify_{c.regime}", "due": iso(deadline(c, inc)), "priority": 0})
            elif c.outcome == "reportable" and not c.notified_at:
                tasks.append({**base, "kind": f"incident_notify_{c.regime}", "due": iso(deadline(c, inc)), "priority": 0,
                              "overdue": clock(c, inc) == "overdue"})
        if inc.lead_id == me.id and inc.status in ("open", "investigating"):
            tasks.append({**base, "kind": "incident_lead", "due": None, "priority": 1})
        if inc.status == "mitigated" and can_close(me, inc, lead_history(ctx, inc)):
            tasks.append({**base, "kind": "incident_close", "due": None, "priority": 2})

    # Zmiany: zadania wyliczane z tych samych flag uprawnień, które widzi ekran zmiany
    from app.routers.changes import _out as change_out

    ch_stmt = select(SystemChange).where(SystemChange.status.notin_(("completed", "rejected")))
    if scope is not None:
        ch_stmt = ch_stmt.where(SystemChange.system_id.in_(scope))
    people = None
    for ch in db.scalars(ch_stmt):
        if ch.system_id in retired:
            continue
        if people is None:
            from app.routers.common import people_map

            people = people_map(db)
        c = change_out(ctx, ch, systems[ch.system_id], people, full=True)["can"]
        base = {"object": "change", "id": str(ch.id), "ref": ch.ref, "title": ch.title, "system": sys_ref(ch.system_id),
                "due": None}
        if c["answer"] and ch.answers is None:
            tasks.append({**base, "kind": "change_answer", "priority": 2})
        if c["classify"] and not ch.significance:
            tasks.append({**base, "kind": "change_classify", "priority": 2})
        if c["accept"]:
            tasks.append({**base, "kind": "change_accept", "priority": 2})
        for g in c["gates"]:
            tasks.append({**base, "kind": f"change_gate_{g}", "priority": 2})
        if c["approve_sod12"]:
            tasks.append({**base, "kind": "change_sod12", "priority": 0})
        if c["deploy"]:
            tasks.append({**base, "kind": "change_deploy", "priority": 2})

    # Klasyfikacja AI Act do potwierdzenia
    if authz.can_confirm_classification(me):
        for s in systems.values():
            if s.classification_confirmed_at is None and s.id not in retired:
                tasks.append({"kind": "classification_confirm", "object": "system", "id": str(s.id), "ref": s.ref,
                              "title": s.name, "system": sys_ref(s.id), "due": None, "priority": 3})

    tasks.sort(key=lambda t: (t["priority"], t["due"] or "9999"))
    return tasks


@router.get("/tasks")
def my_tasks(ctx: Ctx = Depends(get_ctx)):
    return compute_tasks(ctx)


@router.get("/dashboard")
def dashboard(ctx: Ctx = Depends(get_ctx)):
    me = ctx.me
    deadline = date.fromisoformat(settings.ai_act_deadline)
    out = {"deadline": settings.ai_act_deadline, "days_left": (deadline - today(ctx.db)).days}
    if authz.is_admin(me):
        out["technical_only"] = True
        out["tasks"] = []
        return out
    scope = _scope(ctx)
    stmt = select(AISystem).where(AISystem.lifecycle_status != "retired")
    if scope is not None:
        stmt = stmt.where(AISystem.id.in_(scope))
    systems = list(ctx.db.scalars(stmt))
    ids = {s.id for s in systems}
    appetite = ctx.db.get(Tenant, ctx.tenant_id).risk_appetite
    risks = [r for r in ctx.db.scalars(select(Risk)) if scope is None or r.system_id in ids]
    validations = [v for v in ctx.db.scalars(select(Validation)) if v.system_id in ids]
    findings = [f for f in ctx.db.scalars(select(Finding)) if f.system_id in ids]
    high = [s for s in systems if s.ai_act_class == "high_risk"]
    high_validated = [s for s in high if any(v.system_id == s.id and v.status == "closed"
                                             and v.verdict in ("go", "conditional") for v in validations)]
    by_class: dict[str, int] = {}
    for s in systems:
        by_class[s.ai_act_class] = by_class.get(s.ai_act_class, 0) + 1
    out.update({
        "kpi": {
            "systems": len(systems),
            "high_risk": len(high),
            "high_risk_validated": len(high_validated),
            "validations_open": sum(1 for v in validations if v.status != "closed"),
            "findings_open": sum(1 for f in findings if f.status in ("open", "in_progress")),
            "risks_alert": sum(1 for r in risks if (r.res_l * r.res_i > appetite and r.status not in ("accepted", "closed"))
                               or (r.status == "accepted" and r.acceptance_until and r.acceptance_until < today(ctx.db))),
            "unconfirmed_classification": sum(1 for s in systems if s.classification_confirmed_at is None),
            "incidents_open": sum(1 for i in ctx.db.scalars(select(Incident).where(Incident.status != "closed"))
                                  if i.system_id in ids),
        },
        "by_class": by_class,
        "appetite": appetite,
        "tasks": compute_tasks(ctx),
        "aggregate_only": authz.is_board(me),
    })
    return out
