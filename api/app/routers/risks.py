"""Rejestr ryzyk AI: macierz 5×5 w trzech stanach, ocena, akceptacja z datą ważności (SOD-05)."""
import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Depends
from sqlalchemy import or_, select

from app import authz
from app.deps import ApiError, Ctx, get_ctx
from app.models import AISystem, Principal, Risk, Tenant
from app.routers.common import check_version, ensure, require_visible, get_locked, get_or_404, iso, next_ref, owner_of, people_map, person, today
from app.schemas import AcceptIn, RiskIn, RiskPatch

router = APIRouter(prefix="/v1/risks", tags=["risks"])

# Pola, od których zależy ocena 2. linii i to, kto może zaakceptować ryzyko (SOD-05)
SCORE_FIELDS = {"inh_l", "inh_i", "cur_l", "cur_i", "res_l", "res_i", "treatment", "controls",
                "system_id", "category"}


def _alerts(r: Risk, appetite: int) -> list[str]:
    alerts = []
    residual = r.res_l * r.res_i
    if r.acceptance_until and r.acceptance_until < today(r) and r.status == "accepted":
        alerts.append("acceptance_expired")
    if residual > appetite and r.status not in ("accepted", "closed"):
        alerts.append("above_appetite")
    lowered = (r.res_l * r.res_i) < (r.cur_l * r.cur_i)
    if lowered and not any(c.get("status") == "existing" and c.get("evidence") for c in (r.controls or [])):
        alerts.append("lowered_without_evidence")
    return alerts


def _risk(r: Risk, people, systems, appetite: int) -> dict:
    s = systems.get(r.system_id)
    return {
        "id": str(r.id), "ref": r.ref, "title": r.title, "description": r.description,
        "category": r.category, "source_ref": r.source_ref,
        "system": {"id": str(s.id), "ref": s.ref, "name": s.name, "ai_act_class": s.ai_act_class} if s else None,
        "owner": person(people.get(r.owner_id)),
        "inherent": [r.inh_l, r.inh_i], "current": [r.cur_l, r.cur_i], "residual": [r.res_l, r.res_i],
        "treatment": r.treatment, "status": r.status, "controls": r.controls or [],
        "accepted_by": person(people.get(r.accepted_by)), "accepted_at": iso(r.accepted_at),
        "acceptance_until": iso(r.acceptance_until),
        "acceptance_requested_by": person(people.get(r.acceptance_requested_by)),
        "assessed_by": person(people.get(r.assessed_by)),
        "alerts": _alerts(r, appetite), "version": r.version, "updated_at": iso(r.updated_at),
    }


def _scope_filter(ctx: Ctx, stmt):
    scope = authz.scoped_system_ids(ctx.db, ctx.me)
    if scope is None:
        return stmt
    return stmt.where(Risk.system_id.in_(scope))


def _check_read(ctx: Ctx, r: Risk) -> None:
    if authz.is_admin(ctx.me):
        raise authz.Forbidden("admin_no_content", "risk", r.id)
    if authz.sees_all_content(ctx.me):
        return
    if r.system_id is None:
        raise authz.Forbidden("out_of_scope", "risk", r.id)
    s = ctx.db.get(AISystem, r.system_id)
    authz.require_system_read(ctx.db, ctx.me, s)


@router.get("")
def list_risks(ctx: Ctx = Depends(get_ctx), system_id: uuid.UUID | None = None):
    ensure(not authz.is_admin(ctx.me), "admin_no_content")
    appetite = ctx.db.get(Tenant, ctx.tenant_id).risk_appetite
    stmt = _scope_filter(ctx, select(Risk).order_by(Risk.ref))
    if system_id:
        stmt = stmt.where(Risk.system_id == system_id)
    people = people_map(ctx.db)
    systems = {s.id: s for s in ctx.db.scalars(select(AISystem))}
    return {"appetite": appetite, "items": [_risk(r, people, systems, appetite) for r in ctx.db.scalars(stmt)]}


@router.get("/{risk_id}")
def get_risk(risk_id: uuid.UUID, ctx: Ctx = Depends(get_ctx)):
    r = get_or_404(ctx.db, Risk, risk_id)
    _check_read(ctx, r)
    appetite = ctx.db.get(Tenant, ctx.tenant_id).risk_appetite
    systems = {s.id: s for s in ctx.db.scalars(select(AISystem))}
    out = _risk(r, people_map(ctx.db), systems, appetite)
    out["appetite"] = appetite
    out["can"] = _permissions(ctx, r, appetite, systems)
    return out


def _permissions(ctx: Ctx, r: Risk, appetite: int, systems) -> dict:
    s = systems.get(r.system_id)
    is_owner = bool(s) and owner_of(ctx.db, s.id) == ctx.me.id
    can_edit = authz.can_write(ctx.me) and (
        ctx.me.role == "manager" or authz.can_assess_risk(ctx.me)
        or (authz.is_l1(ctx.me) and r.status == "proposed") or is_owner
    )
    authority = authz.acceptance_authority(
        ctx.me, r.res_l * r.res_i, appetite, bool(s and s.ai_act_class == "high_risk"), is_owner)
    return {
        "edit": can_edit and r.status != "closed",
        "assess": authz.can_assess_risk(ctx.me) and r.status in ("proposed", "assessed"),
        "request_acceptance": authz.can_write(ctx.me) and r.status == "assessed" and r.acceptance_requested_by is None,
        "accept": authority and r.status == "assessed" and r.acceptance_requested_by is not None
                  and r.acceptance_requested_by != ctx.me.id,
    }


@router.post("")
def create_risk(body: RiskIn, ctx: Ctx = Depends(get_ctx)):
    ensure(authz.can_create_risk(ctx.me), "cannot_create_risk")
    if body.system_id:
        s = get_or_404(ctx.db, AISystem, body.system_id)
        authz.require_system_read(ctx.db, ctx.me, s)
    elif not authz.is_l2(ctx.me) and ctx.me.role != "manager":
        raise authz.Forbidden("system_required")
    require_visible(ctx.db, Principal, body.owner_id, active=True)
    r = Risk(tenant_id=ctx.tenant_id, ref=next_ref(ctx.db, Risk, "R-"), created_by=ctx.me.id,
             **body.model_dump(exclude={"controls"}), controls=[c.model_dump() for c in body.controls],
             status="proposed")
    if r.owner_id is None:
        r.owner_id = ctx.me.id
    ctx.db.add(r)
    ctx.db.flush()
    ctx.audit("risk.create", "risk", r.id)
    ctx.db.commit()
    return {"id": str(r.id), "ref": r.ref}


@router.patch("/{risk_id}")
def update_risk(risk_id: uuid.UUID, body: RiskPatch, ctx: Ctx = Depends(get_ctx)):
    r = get_or_404(ctx.db, Risk, risk_id)
    _check_read(ctx, r)
    appetite = ctx.db.get(Tenant, ctx.tenant_id).risk_appetite
    systems = {s.id: s for s in ctx.db.scalars(select(AISystem))}
    ensure(_permissions(ctx, r, appetite, systems)["edit"], "cannot_edit_risk", "risk", r.id)
    check_version(r, body.version)
    data = body.model_dump(exclude={"version", "controls"})
    controls = [c.model_dump() for c in body.controls]
    changed = {k for k, v in data.items() if getattr(r, k) != v}
    if controls != (r.controls or []):
        changed.add("controls")
    # Przeniesienie ryzyka do innego systemu: nowy system też musi być w zakresie osoby
    if "system_id" in changed and data.get("system_id"):
        authz.require_system_read(ctx.db, ctx.me, get_or_404(ctx.db, AISystem, data["system_id"]))
    elif "system_id" in changed:
        # Odpięcie od systemu: ta sama reguła co przy tworzeniu, a ryzyka systemu wysokiego ryzyka nie odpina się
        # wcale, bo bez systemu akceptacja nie wymagałaby komitetu
        old = systems.get(r.system_id)
        if (not authz.is_l2(ctx.me) and ctx.me.role != "manager") or (old and old.ai_act_class == "high_risk"):
            raise authz.Forbidden("system_required", "risk", r.id)
    if "owner_id" in changed:
        require_visible(ctx.db, Principal, data.get("owner_id"), active=True)
    for k, v in data.items():
        setattr(r, k, v)
    r.controls = controls
    # SOD-05: zmiana liczb oceny po ocenie 2. linii unieważnia ocenę i akceptację. Osoba z 2. linii
    # z uprawnieniem `risk`/`security` ocenia na nowo; każda inna zmiana cofa ryzyko do „proposed”.
    reassessed = bool(changed & SCORE_FIELDS) and r.status in ("assessed", "accepted")
    if reassessed:
        r.accepted_by = r.accepted_at = r.acceptance_until = r.acceptance_requested_by = None
        if authz.can_assess_risk(ctx.me):
            r.status, r.assessed_by = "assessed", ctx.me.id
        else:
            r.status, r.assessed_by = "proposed", None
    r.version += 1
    ctx.audit("risk.update", "risk", r.id, {"fields": sorted(changed), "status": r.status} if reassessed
              else {"fields": sorted(changed)})
    ctx.db.commit()
    return {"id": str(r.id), "version": r.version}


@router.post("/{risk_id}/assess")
def assess_risk(risk_id: uuid.UUID, ctx: Ctx = Depends(get_ctx)):
    r = get_locked(ctx.db, Risk, risk_id)
    _check_read(ctx, r)
    ensure(authz.can_assess_risk(ctx.me), "risk_capability_required", "risk", r.id)
    if r.status not in ("proposed", "assessed"):
        raise ApiError(409, "risk_not_assessable")
    r.status = "assessed"
    r.assessed_by = ctx.me.id
    # Nowa ocena wymaga nowego wniosku o akceptację
    r.acceptance_requested_by = None
    r.version += 1
    ctx.audit("risk.assess", "risk", r.id, {"residual": r.res_l * r.res_i})
    ctx.db.commit()
    return {"ok": True}


@router.post("/{risk_id}/request-acceptance")
def request_acceptance(risk_id: uuid.UUID, ctx: Ctx = Depends(get_ctx)):
    r = get_locked(ctx.db, Risk, risk_id)
    _check_read(ctx, r)
    ensure(authz.can_write(ctx.me), "read_only_role", "risk", r.id)
    if r.status != "assessed":
        raise ApiError(409, "risk_not_assessed")
    r.acceptance_requested_by = ctx.me.id
    r.version += 1
    ctx.audit("risk.acceptance_requested", "risk", r.id)
    ctx.db.commit()
    return {"ok": True}


@router.post("/{risk_id}/accept")
def accept_risk(risk_id: uuid.UUID, body: AcceptIn, ctx: Ctx = Depends(get_ctx)):
    r = get_locked(ctx.db, Risk, risk_id)
    _check_read(ctx, r)
    appetite = ctx.db.get(Tenant, ctx.tenant_id).risk_appetite
    s = ctx.db.get(AISystem, r.system_id) if r.system_id else None
    if r.status != "assessed" or r.acceptance_requested_by is None:
        raise ApiError(409, "acceptance_not_requested")
    ensure(r.acceptance_requested_by != ctx.me.id, "sod05_requester_cannot_accept", "risk", r.id)
    is_owner = bool(s) and owner_of(ctx.db, s.id) == ctx.me.id
    ensure(authz.acceptance_authority(ctx.me, r.res_l * r.res_i, appetite,
                                      bool(s and s.ai_act_class == "high_risk"), is_owner),
           "acceptance_authority_required", "risk", r.id)
    if body.until <= today(ctx.db):
        raise ApiError(422, "acceptance_date_in_past")
    if (body.until - today(ctx.db)).days > 366:
        raise ApiError(422, "acceptance_too_long")
    r.status = "accepted"
    r.accepted_by = ctx.me.id
    r.accepted_at = datetime.now(UTC)
    r.acceptance_until = body.until
    r.version += 1
    ctx.audit("risk.accept", "risk", r.id, {"until": body.until.isoformat(), "residual": r.res_l * r.res_i})
    ctx.db.commit()
    return {"ok": True}
