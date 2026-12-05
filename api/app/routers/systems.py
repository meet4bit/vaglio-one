"""Systemy AI (rejestr), zgłoszenie z klasyfikacją AI Act i potwierdzenie klasyfikacji."""
import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import or_, select

from app import authz
from app.catalog import LIFECYCLE
from app.classification import IntakeAnswers, classify
from app.deps import ApiError, Ctx, get_ctx
from app.models import AISystem, AuditEvent, MetricResult, PlanMetric, Principal, Risk, SystemRelation, Tenant, Validation, Vendor
from app.routers.common import check_version, ensure, get_or_404, iso, next_ref, people_map, person, require_visible
from app.schemas import IntakeIn, SystemPatch

router = APIRouter(prefix="/v1", tags=["systems"])


def _answers(body: IntakeIn) -> IntakeAnswers:
    return IntakeAnswers(
        is_ai=body.is_ai, prohibited=body.prohibited, annex_area=body.annex_area,
        art6_exemptions=body.art6_exemptions, profiling=body.profiling,
        interacts_with_people=body.interacts_with_people, generates_content=body.generates_content,
        personal_data=body.personal_data, special_categories=body.special_categories,
        affects_customers=body.affects_customers, autonomy=body.autonomy,
    )


def weakest_metrics(ctx: Ctx, system_ids: list[uuid.UUID]) -> dict[uuid.UUID, dict]:
    """Najsłabsza metryka główna z ostatniej walidacji każdego systemu (dla osób, które widzą wyniki).

    Dwa zapytania dla całej listy zamiast dwóch na system.
    """
    if not system_ids:
        return {}
    last = {v.system_id: v for v in ctx.db.scalars(
        select(Validation).where(Validation.system_id.in_(system_ids))
        .order_by(Validation.system_id, Validation.created_at.desc())
        .distinct(Validation.system_id))}
    visible = {v.id: sid for sid, v in last.items() if authz.results_visible(ctx.me, v)}
    if not visible:
        return {}
    rows = ctx.db.execute(
        select(MetricResult, PlanMetric)
        .join(PlanMetric, PlanMetric.id == MetricResult.metric_id)
        .where(MetricResult.validation_id.in_(visible), PlanMetric.kind == "primary")
        .order_by(MetricResult.created_at.desc())
    ).all()
    latest: dict = {}
    for r, m in rows:
        latest.setdefault((r.validation_id, m.id), (r, m))
    rank = {"fail": 0, "warn": 1, "pass": 2}
    out: dict[uuid.UUID, dict] = {}
    for (vid, _), (r, m) in sorted(latest.items(), key=lambda kv: rank[kv[1][0].outcome]):
        out.setdefault(visible[vid], {"code": m.template_code, "name": m.custom_name, "outcome": r.outcome,
                                      "estimate": r.estimate, "threshold": m.threshold, "direction": m.direction})
    return out


def system_brief(s: AISystem, people, owner_id) -> dict:
    return {
        "id": str(s.id), "ref": s.ref, "name": s.name, "department": s.department,
        "ai_act_class": s.ai_act_class, "lifecycle_status": s.lifecycle_status,
        "validation_profile": s.validation_profile, "next_revalidation": iso(s.next_revalidation),
        "classification_confirmed": s.classification_confirmed_at is not None,
        "owner": person(people.get(owner_id)) if owner_id else None,
    }


@router.get("/systems")
def list_systems(ctx: Ctx = Depends(get_ctx), q: str | None = None, cls: str | None = Query(default=None),
                 status: str | None = None):
    if authz.is_admin(ctx.me):
        raise authz.Forbidden("admin_no_content")
    stmt = select(AISystem).order_by(AISystem.ref)
    scope = authz.scoped_system_ids(ctx.db, ctx.me)
    if scope is not None:
        stmt = stmt.where(AISystem.id.in_(scope))
    if q:
        stmt = stmt.where(or_(AISystem.name.ilike(f"%{q}%"), AISystem.ref.ilike(f"%{q}%")))
    if cls:
        stmt = stmt.where(AISystem.ai_act_class == cls)
    if status:
        stmt = stmt.where(AISystem.lifecycle_status == status)
    else:
        stmt = stmt.where(AISystem.lifecycle_status != "retired")  # wycofane tylko po wybraniu filtra
    systems = list(ctx.db.scalars(stmt))
    people = people_map(ctx.db)
    owners = {r.system_id: r.principal_id for r in ctx.db.scalars(
        select(SystemRelation).where(SystemRelation.kind == "owner_of"))}
    open_findings = {}
    from app.models import Finding  # lokalny import, żeby uniknąć cykli

    for f in ctx.db.scalars(select(Finding).where(Finding.status.in_(("open", "in_progress")))):
        open_findings[f.system_id] = open_findings.get(f.system_id, 0) + 1
    weakest = weakest_metrics(ctx, [s.id for s in systems])
    out = []
    for s in systems:
        item = system_brief(s, people, owners.get(s.id))
        item["weakest_metric"] = weakest.get(s.id)
        item["open_findings"] = open_findings.get(s.id, 0)
        out.append(item)
    return out


@router.get("/systems/{system_id}")
def get_system(system_id: uuid.UUID, ctx: Ctx = Depends(get_ctx)):
    from app.routers.incidents import system_frozen

    s = get_or_404(ctx.db, AISystem, system_id)
    authz.require_system_read(ctx.db, ctx.me, s)
    people = people_map(ctx.db)
    rels = list(ctx.db.scalars(select(SystemRelation).where(SystemRelation.system_id == s.id)))
    owner_id = next((r.principal_id for r in rels if r.kind == "owner_of"), None)
    vendor = ctx.db.get(Vendor, s.vendor_id) if s.vendor_id else None
    validations = list(ctx.db.scalars(
        select(Validation).where(Validation.system_id == s.id).order_by(Validation.created_at.desc())))
    risks = list(ctx.db.scalars(select(Risk).where(Risk.system_id == s.id).order_by(Risk.ref)))
    return {
        **system_brief(s, people, owner_id),
        "purpose": s.purpose, "deployment": s.deployment, "model_name": s.model_name,
        "model_version": s.model_version, "autonomy": s.autonomy, "personal_data": s.personal_data,
        "special_categories": s.special_categories, "affects_customers": s.affects_customers,
        "annex_area": s.annex_area, "classification": s.classification, "intake": s.intake,
        "classification_confirmed_by": person(people.get(s.classification_confirmed_by)),
        "classification_confirmed_at": iso(s.classification_confirmed_at),
        "vendor": {"id": str(vendor.id), "name": vendor.name} if vendor else None,
        "relations": [{"kind": r.kind, "person": person(people.get(r.principal_id))} for r in rels],
        "validations": [{"id": str(v.id), "ref": v.ref, "status": v.status, "verdict": authz.visible_verdict(ctx.me, v),
                         "kind": v.kind, "created_at": iso(v.created_at)} for v in validations],
        "risks": [{"id": str(r.id), "ref": r.ref, "title": r.title, "res_l": r.res_l, "res_i": r.res_i,
                   "status": r.status} for r in risks],
        "version": s.version,
        "edit_mode": None if s.lifecycle_status == "retired" else authz.system_edit_mode(ctx.db, ctx.me, s),
        "can_retire": s.lifecycle_status != "retired" and authz.system_edit_mode(ctx.db, ctx.me, s) == "full",
        "retired_reason": s.retired_reason, "retired_at": iso(s.retired_at),
        "retired_by": person(people.get(s.retired_by)),
        "can_confirm_classification": authz.can_confirm_classification(ctx.me) and s.classification_confirmed_at is None,
        "can_create_validation": authz.is_l2(ctx.me) and authz.has(ctx.me, "validator") and s.lifecycle_status != "retired",
        "frozen_by": system_frozen(ctx.db, s.id),
        "created_at": iso(s.created_at), "updated_at": iso(s.updated_at),
    }


BUSINESS_FIELDS = {"name", "purpose", "department"}
TECH_FIELDS = {"model_name", "model_version", "vendor_id"}

# Ręczne zmiany statusu (tryb „full”). Pozostałe przejścia robi sam proces: walidacja ustawia
# in_validation i approved, /retire wycofuje system. Status „approved” nadaje wyłącznie werdykt.
MANUAL_TRANSITIONS = {
    "approved": {"production", "suspended"},
    "production": {"suspended"},
    "suspended": {"production"},
}


def latest_closed_verdict(ctx: Ctx, system_id: uuid.UUID) -> str | None:
    """Werdykt najnowszej zamkniętej walidacji: tylko on decyduje o dopuszczeniu do produkcji."""
    return ctx.db.scalar(select(Validation.verdict).where(
        Validation.system_id == system_id, Validation.status == "closed")
        .order_by(Validation.closed_at.desc().nulls_last(), Validation.created_at.desc()).limit(1))


@router.patch("/systems/{system_id}")
def patch_system(system_id: uuid.UUID, body: SystemPatch, ctx: Ctx = Depends(get_ctx)):
    s = get_or_404(ctx.db, AISystem, system_id)
    authz.require_system_read(ctx.db, ctx.me, s)
    if s.lifecycle_status == "retired":
        raise ApiError(409, "system_retired")
    mode = authz.system_edit_mode(ctx.db, ctx.me, s)
    ensure(mode is not None, "cannot_edit_system", "ai_system", s.id)
    check_version(s, body.version)
    # Formularz wysyła wszystkie pola; reguły dotyczą tylko tego, co faktycznie się zmienia
    changes = {k: v for k, v in body.model_dump(exclude_unset=True, exclude={"version"}).items()
               if getattr(s, k) != v}
    allowed = {"full": BUSINESS_FIELDS | TECH_FIELDS | {"lifecycle_status", "next_revalidation"},
               "business": BUSINESS_FIELDS, "technical": TECH_FIELDS}[mode]
    blocked = set(changes) - allowed
    ensure(not blocked, "field_not_editable", "ai_system", s.id)
    if set(changes) & (TECH_FIELDS | {"lifecycle_status"}):
        from app.routers.incidents import system_frozen

        ensure(system_frozen(ctx.db, s.id) is None, "sod12_system_frozen", "ai_system", s.id)
    # Model i dostawca po rozpoczęciu walidacji zmieniają się tylko przez proces zmian (G0–G3, AI-BOM)
    if set(changes) & TECH_FIELDS and s.lifecycle_status != "registered":
        raise ApiError(409, "tech_change_requires_change_process")
    if "next_revalidation" in changes:
        # Termin rewalidacji może tylko przyspieszyć linia 2; odsunięcie wymaga nowej walidacji
        new_date = changes["next_revalidation"]
        ensure(authz.is_l2(ctx.me) and new_date is not None
               and (s.next_revalidation is None or new_date <= s.next_revalidation),
               "revalidation_date_change_forbidden", "ai_system", s.id)
    if "lifecycle_status" in changes:
        new = changes["lifecycle_status"]
        if new not in LIFECYCLE:
            raise ApiError(422, "invalid_status")
        if new not in MANUAL_TRANSITIONS.get(s.lifecycle_status, set()):
            raise ApiError(409, "invalid_transition", {"from": s.lifecycle_status, "to": new})
        # Do produkcji tylko po pozytywnym najnowszym werdykcie (albo z odstępstwem) i decyzją linii 2
        if new == "production":
            ensure(ctx.me.line == "2", "production_requires_l2", "ai_system", s.id)
            if latest_closed_verdict(ctx, s.id) not in ("go", "conditional"):
                from app.routers.exceptions import active_block_deviation

                ensure(active_block_deviation(ctx, s.id), "production_requires_verdict", "ai_system", s.id)
    if not changes:
        return {"id": str(s.id), "version": s.version}
    require_visible(ctx.db, Vendor, changes.get("vendor_id"))
    for k, v in changes.items():
        setattr(s, k, v)
    s.version += 1
    ctx.audit("system.update", "ai_system", s.id, {"fields": sorted(changes)})
    ctx.db.commit()
    return {"id": str(s.id), "version": s.version}


class RetireIn(BaseModel):
    reason: str = Field(min_length=10, max_length=4000)


@router.post("/systems/{system_id}/retire")
def retire_system(system_id: uuid.UUID, body: RetireIn, ctx: Ctx = Depends(get_ctx)):
    """Wycofanie systemu: usunięcie logiczne. Twarde usuwanie nie występuje (Model_rol_RBAC.md, rozdz. 4);
    dane znikają wyłącznie przez politykę retencji."""
    from app.routers.incidents import system_frozen

    s = get_or_404(ctx.db, AISystem, system_id)
    authz.require_system_read(ctx.db, ctx.me, s)
    ensure(authz.system_edit_mode(ctx.db, ctx.me, s) == "full", "retire_requires_manager", "ai_system", s.id)
    if s.lifecycle_status == "retired":
        raise ApiError(409, "already_retired")
    ensure(system_frozen(ctx.db, s.id) is None, "sod12_system_frozen", "ai_system", s.id)
    s.lifecycle_status = "retired"
    s.retired_reason = body.reason
    s.retired_by = ctx.me.id
    s.retired_at = datetime.now(UTC)
    s.version += 1
    ctx.audit("system.retire", "ai_system", s.id, {"reason": body.reason[:200]})
    ctx.db.commit()
    return {"ok": True}


@router.post("/systems/{system_id}/confirm-classification")
def confirm_classification(system_id: uuid.UUID, ctx: Ctx = Depends(get_ctx)):
    s = get_or_404(ctx.db, AISystem, system_id)
    ensure(authz.can_confirm_classification(ctx.me), "compliance_required", "ai_system", s.id)
    # Rozdział obowiązków: osoba, która zarejestrowała system i wybrała odpowiedzi, nie potwierdza klasyfikacji
    ensure(s.created_by != ctx.me.id, "sod_registrant_cannot_confirm", "ai_system", s.id)
    if s.classification_confirmed_at:
        raise ApiError(409, "already_confirmed")
    s.classification_confirmed_by = ctx.me.id
    s.classification_confirmed_at = datetime.now(UTC)
    s.version += 1
    ctx.audit("system.classification_confirmed", "ai_system", s.id, {"class": s.ai_act_class})
    ctx.db.commit()
    return {"ok": True}


@router.get("/systems/{system_id}/history")
def system_history(system_id: uuid.UUID, ctx: Ctx = Depends(get_ctx)):
    s = get_or_404(ctx.db, AISystem, system_id)
    authz.require_system_read(ctx.db, ctx.me, s)
    people = people_map(ctx.db)
    events = ctx.db.scalars(select(AuditEvent).where(
        AuditEvent.object_type == "ai_system", AuditEvent.object_id == str(s.id),
        AuditEvent.decision == "allow").order_by(AuditEvent.id.desc()).limit(50))
    return [{"at": iso(e.at), "action": e.action, "actor": person(people.get(e.actor_id))} for e in events]


@router.post("/intake/preview")
def intake_preview(body: IntakeIn, ctx: Ctx = Depends(get_ctx)):
    return classify(_answers(body), ctx.db.get(Tenant, ctx.tenant_id).sector).as_dict()


@router.post("/intake")
def intake_submit(body: IntakeIn, ctx: Ctx = Depends(get_ctx)):
    ensure(authz.can_intake(ctx.me), "cannot_intake")
    result = classify(_answers(body), ctx.db.get(Tenant, ctx.tenant_id).sector)
    owner_id = body.owner_id or ctx.me.id
    if owner_id != ctx.me.id:
        # Właścicielem może być tylko aktywny właściciel biznesowy z tej organizacji (RLS), nie dowolna osoba,
        # bo relacja owner_of wyklucza ją z walidacji (SOD-01)
        owner = ctx.db.get(Principal, owner_id)
        if owner is None or not owner.active or owner.role != "business_owner":
            raise ApiError(422, "invalid_owner")
    if body.deployment == "vendor":
        require_visible(ctx.db, Vendor, body.vendor_id)
    s = AISystem(
        tenant_id=ctx.tenant_id, ref=next_ref(ctx.db, AISystem, "AI-"), name=body.name,
        purpose=body.purpose, department=body.department, lifecycle_status="registered",
        ai_act_class=result.ai_act_class, annex_area=body.annex_area,
        validation_profile=result.validation_profile, deployment=body.deployment,
        vendor_id=body.vendor_id if body.deployment == "vendor" else None, model_name=body.model_name,
        model_version=body.model_version, autonomy=body.autonomy, personal_data=body.personal_data,
        special_categories=body.special_categories, affects_customers=body.affects_customers,
        intake=body.model_dump(mode="json", exclude={"name", "purpose", "department", "owner_id"}),
        classification=result.as_dict(), created_by=ctx.me.id,
    )
    ctx.db.add(s)
    ctx.db.flush()
    ctx.db.add(SystemRelation(tenant_id=ctx.tenant_id, system_id=s.id, principal_id=owner_id, kind="owner_of"))
    if ctx.me.role == "user" and ctx.me.line == "1" and owner_id != ctx.me.id:
        ctx.db.add(SystemRelation(tenant_id=ctx.tenant_id, system_id=s.id, principal_id=ctx.me.id, kind="developer_of"))
    elif owner_id != ctx.me.id:
        # Osoba rejestrująca (np. z linii 2) wybrała odpowiedzi klasyfikacji: SOD-01 wyklucza ją z walidacji
        ctx.db.add(SystemRelation(tenant_id=ctx.tenant_id, system_id=s.id, principal_id=ctx.me.id, kind="registrant_of"))
    from app.routers.changes import new_bom

    new_bom(ctx.db, ctx.tenant_id, s, {k: v for k, v in {"model": " ".join(filter(None, [body.model_name, body.model_version]))}.items() if v},
            ctx.me.id, version="1.0")
    ctx.audit("system.intake", "ai_system", s.id, {"class": result.ai_act_class})
    ctx.db.commit()
    return {"id": str(s.id), "ref": s.ref, "classification": result.as_dict()}
