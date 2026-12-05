"""Administracja (użytkownicy i role), dziennik audytu, rekordy dowodowe i biblioteki."""
import uuid

from fastapi import APIRouter, Depends, Query, Request
from pydantic import Field
from sqlalchemy import func, select

from app import accounts, authz, catalog
from app.schemas import BaseModel
from app.deps import ApiError, Ctx, get_ctx
from app.ledger import verify_audit_chain, verify_evidence_chain
from app.models import AuditEvent, EvidenceRecord, Principal, SystemRelation, Tenant, Validation
from app.routers.common import ensure, iso, people_map, person, throttle

router = APIRouter(prefix="/v1", tags=["admin"])


@router.get("/admin/users")
def users(ctx: Ctx = Depends(get_ctx)):
    ensure(authz.can_read_users(ctx.me), "cannot_read_users")
    rels = list(ctx.db.scalars(select(SystemRelation)))
    out = []
    for p in ctx.db.scalars(select(Principal).order_by(Principal.display_name)):
        conflicts = []
        mine = [r for r in rels if r.principal_id == p.id]
        validated = {r.system_id for r in mine if r.kind == "validator_of"}
        authored = {r.system_id for r in mine if r.kind in authz.SCOPE_KINDS_L1}
        if validated & authored:
            conflicts.append("sod01")
        if p.role in ("admin", "auditor") and p.capabilities:
            conflicts.append("sod09_10")
        out.append({**person(p), "email": p.email, "active": p.active, "sod_conflicts": conflicts,
                    "relations": len(mine)})
    return out


class InviteIn(BaseModel):
    email: str = Field(max_length=200)
    display_name: str = Field(max_length=200)
    job_title: str | None = Field(default=None, max_length=200)
    role: str
    line: str | None = None
    capabilities: list[str] = Field(default_factory=list, max_length=6)
    lang: str = "pl"


class UserPatch(BaseModel):
    role: str | None = None
    line: str | None = None
    capabilities: list[str] | None = Field(default=None, max_length=6)
    job_title: str | None = Field(default=None, max_length=200)
    active: bool | None = None


def _require_admin(ctx: Ctx) -> None:
    # Konta zakłada i zmienia wyłącznie administrator organizacji (rola admin, bez dostępu do treści)
    authz.ensure_admin(ctx.me)


def _account_error(exc: accounts.AccountError) -> ApiError:
    return ApiError(409 if exc.code in ("email_taken",) else 422, exc.code)


# Zaproszenia wychodzą z adresu operatora i zakładają konto logowania dla podanego adresu, więc mają limit:
# na organizację (nowe zaproszenia i ponowienia razem) i na adresata (ponowienia).
INVITES_PER_HOUR, RESENDS_PER_PERSON = 60, 3


def _active_admins(ctx: Ctx) -> int:
    # FOR UPDATE: dwóch administratorów odbierających sobie nawzajem rolę nie zostawi organizacji bez administratora
    ids = ctx.db.scalars(select(Principal.id).where(Principal.role == "admin", Principal.active.is_(True))
                         .with_for_update()).all()
    return len(ids)


@router.post("/admin/users", status_code=201)
def invite_user(body: InviteIn, ctx: Ctx = Depends(get_ctx)):
    _require_admin(ctx)
    throttle(("invite", ctx.tenant_id), INVITES_PER_HOUR, 3600)
    tenant = ctx.db.get(Tenant, ctx.tenant_id)
    try:
        p = accounts.invite(ctx.db, tenant, email=body.email, display_name=body.display_name,
                            job_title=body.job_title, role=body.role, line=body.line,
                            capabilities=body.capabilities, inviter=ctx.me.display_name, lang=body.lang)
    except accounts.AccountError as exc:
        raise _account_error(exc)
    try:
        ctx.audit("user.invite", "principal", p.id, {"role": p.role, "line": p.line, "capabilities": p.capabilities})
        ctx.db.commit()
    except Exception:
        ctx.db.rollback()
        accounts.discard_identity(p.idp_subject)
        raise
    try:
        sent = accounts.send_invitation(p, tenant.name, ctx.me.display_name, body.lang)
    except accounts.AccountError:
        sent = False
    return {**person(p), "email": p.email, "active": p.active, "invitation_sent": sent}


@router.patch("/admin/users/{user_id}")
def update_user(user_id: uuid.UUID, body: UserPatch, ctx: Ctx = Depends(get_ctx)):
    _require_admin(ctx)
    p = ctx.db.get(Principal, user_id)
    if p is None:
        raise ApiError(404, "not_found")
    changes = body.model_dump(exclude_unset=True)
    role = changes.get("role", p.role)
    line = changes["line"] if "line" in changes else p.line
    caps = changes["capabilities"] if changes.get("capabilities") is not None else (p.capabilities or [])
    try:
        accounts.check_assignment(role, line, caps)
    except accounts.AccountError as exc:
        raise _account_error(exc)
    losing_admin = p.role == "admin" and (role != "admin" or changes.get("active") is False)
    if p.id == ctx.me.id and losing_admin:
        raise ApiError(422, "cannot_demote_self")
    if losing_admin and p.active and _active_admins(ctx) <= 1:
        raise ApiError(422, "last_admin")
    before = {"role": p.role, "line": p.line, "capabilities": p.capabilities, "active": p.active}
    p.role, p.line, p.capabilities = role, line, sorted(set(caps))
    if "job_title" in changes:
        p.job_title = (changes["job_title"] or "").strip() or None
    firebase_changed = "active" in changes and changes["active"] is not None and changes["active"] != p.active
    if firebase_changed:
        accounts.set_active(p, changes["active"])
    after = {"role": p.role, "line": p.line, "capabilities": p.capabilities, "active": p.active}
    uid = p.idp_subject
    try:
        ctx.audit("user.update", "principal", p.id, {"before": before, "after": after})
        ctx.db.commit()
    except Exception:
        # Baza nie przyjęła zmiany: konto logowania nie może zostać zablokowane (albo odblokowane) bez niej
        ctx.db.rollback()
        if firebase_changed:
            accounts.restore_active(uid, before["active"])
        raise
    return {**person(p), "email": p.email, "active": p.active}


@router.post("/admin/users/{user_id}/resend-invite")
def resend_invite(user_id: uuid.UUID, request: Request, ctx: Ctx = Depends(get_ctx)):
    _require_admin(ctx)
    p = ctx.db.get(Principal, user_id)
    if p is None or not p.active:
        raise ApiError(404, "not_found")
    throttle(("resend", p.id), RESENDS_PER_PERSON, 3600)
    throttle(("invite", ctx.tenant_id), INVITES_PER_HOUR, 3600)
    tenant = ctx.db.get(Tenant, ctx.tenant_id)
    lang = "en" if (request.headers.get("accept-language") or "").lower().startswith("en") else "pl"
    try:
        sent = accounts.send_invitation(p, tenant.name, ctx.me.display_name, lang)
    except accounts.AccountError as exc:
        raise _account_error(exc)
    ctx.audit("user.resend_invite", "principal", p.id)
    ctx.db.commit()
    return {"invitation_sent": sent}


@router.get("/admin/audit")
def audit_log(ctx: Ctx = Depends(get_ctx), limit: int = Query(default=100, ge=1, le=500), action: str | None = None):
    me = ctx.me
    stmt = select(AuditEvent).order_by(AuditEvent.id.desc()).limit(limit)
    if authz.is_admin(me):
        stmt = stmt.where(AuditEvent.actor_id == me.id)  # administrator widzi tylko własne działania
    else:
        ensure(authz.can_read_audit(me), "cannot_read_audit")
    if action:
        stmt = stmt.where(AuditEvent.action.like(f"{action}%"))
    people = people_map(ctx.db)
    return [{"id": e.id, "at": iso(e.at), "actor": person(people.get(e.actor_id)), "action": e.action,
             "object_type": e.object_type, "object_id": e.object_id, "decision": e.decision,
             "details": e.details, "hash": e.hash} for e in ctx.db.scalars(stmt)]


@router.get("/admin/audit/verify")
def audit_verify(ctx: Ctx = Depends(get_ctx)):
    ensure(authz.can_read_audit(ctx.me), "cannot_read_audit")
    return verify_audit_chain(ctx.db, ctx.tenant_id)


@router.get("/evidence")
def evidence(ctx: Ctx = Depends(get_ctx)):
    me = ctx.me
    ensure(authz.is_auditor(me) or authz.is_l2(me) or authz.is_board(me), "cannot_read_evidence")
    refs = {v.id: v.ref for v in ctx.db.scalars(select(Validation))}
    people = people_map(ctx.db)
    return [{"seq": r.seq, "kind": r.kind, "object_type": r.object_type, "object_ref": refs.get(r.object_id),
             "object_id": str(r.object_id), "payload_sha256": r.payload_sha256, "prev_sha256": r.prev_sha256,
             "record_sha256": r.record_sha256, "created_at": iso(r.created_at),
             "created_by": person(people.get(r.created_by))}
            for r in ctx.db.scalars(select(EvidenceRecord).order_by(EvidenceRecord.seq.desc()))]


@router.get("/evidence/verify")
def evidence_verify(ctx: Ctx = Depends(get_ctx)):
    me = ctx.me
    ensure(authz.is_auditor(me) or authz.is_l2(me) or authz.is_board(me), "cannot_read_evidence")
    return verify_evidence_chain(ctx.db, ctx.tenant_id)


@router.get("/libraries")
def libraries(ctx: Ctx = Depends(get_ctx)):
    ensure(not authz.is_admin(ctx.me), "admin_no_content")
    return {"metric_templates": catalog.METRIC_TEMPLATES, "trust_cards": catalog.TRUST_CARDS,
            "annex_areas": catalog.ANNEX_III_AREAS, "prohibited": catalog.PROHIBITED_PRACTICES}
