"""Wyjątki i akceptacje: odstępstwa od blokady lub wymogu z dwiema decyzjami (SOD-06).

Każde odstępstwo zatwierdzają dwie różne osoby: jedna z uprawnieniem `risk` (CRO),
druga z `security` (CISO). Żadna nie może być wnioskodawcą. Odstępstwo od blokady po werdykcie
negatywnym oraz każde odstępstwo dla systemu wysokiego ryzyka wymaga dodatkowo uprawnienia
`committee`. Odstępstwo od blokady trwa najwyżej 90 dni i wymaga rewalidacji przed końcem.
"""
import uuid
from datetime import datetime

from fastapi import APIRouter, Depends
from pydantic import Field
from sqlalchemy import select

from app import authz
from app.schemas import BaseModel
from app.deps import ApiError, Ctx, get_ctx
from app.models import AISystem, ExceptionDecision, PolicyException, Validation
from app.routers.common import ensure, get_locked, get_or_404, iso, next_ref, people_map, person, today

router = APIRouter(prefix="/v1/exceptions", tags=["exceptions"])


class ExceptionIn(BaseModel):
    kind: str = Field(pattern="^(block_deviation|requirement_deviation)$")
    system_id: uuid.UUID
    validation_id: uuid.UUID | None = None
    title: str = Field(min_length=3, max_length=300)
    justification: str = Field(min_length=10, max_length=8000)
    conditions: list[str] = []
    valid_until: str


class DecisionIn(BaseModel):
    decision: str = Field(pattern="^(approve|reject)$")
    slot: str | None = Field(default=None, pattern="^(risk|security)$")
    comment: str | None = None


class RevokeIn(BaseModel):
    note: str = Field(min_length=3, max_length=2000)


def needs_committee(e: PolicyException, system: AISystem | None) -> bool:
    return e.kind == "block_deviation" or bool(system and system.ai_act_class == "high_risk")


def effective_status(e: PolicyException) -> str:
    if e.status == "approved" and e.valid_until < today(e):
        return "expired"
    return e.status


def _decisions(ctx: Ctx, e: PolicyException) -> list[ExceptionDecision]:
    return list(ctx.db.scalars(select(ExceptionDecision).where(ExceptionDecision.exception_id == e.id)
                               .order_by(ExceptionDecision.decided_at)))


def open_slots(ctx: Ctx, e: PolicyException, system, decisions=None) -> list[str]:
    """Miejsca decyzji, które ta osoba może teraz zająć."""
    if e.status not in ("requested", "partially_approved") or e.requested_by == ctx.me.id:
        return []
    decisions = decisions if decisions is not None else _decisions(ctx, e)
    taken = {d.slot for d in decisions}
    if any(d.principal_id == ctx.me.id for d in decisions):
        return []  # ta sama osoba nie decyduje dwa razy
    return [s for s in authz.exception_slots_for(ctx.me, needs_committee(e, system)) if s not in taken]


def _check_read(ctx: Ctx, e: PolicyException) -> AISystem:
    s = ctx.db.get(AISystem, e.system_id)
    authz.require_system_read(ctx.db, ctx.me, s)
    return s


def _out(ctx: Ctx, e: PolicyException, s: AISystem, people, validations, full=False) -> dict:
    decisions = _decisions(ctx, e)
    status = effective_status(e)
    v = validations.get(e.validation_id)
    out = {
        "id": str(e.id), "ref": e.ref, "kind": e.kind, "title": e.title, "status": status,
        "system": {"id": str(s.id), "ref": s.ref, "name": s.name, "ai_act_class": s.ai_act_class},
        "validation": {"id": str(v.id), "ref": v.ref, "verdict": authz.visible_verdict(ctx.me, v)} if v else None,
        "requested_by": person(people.get(e.requested_by)), "created_at": iso(e.created_at),
        "valid_until": iso(e.valid_until), "days_left": (e.valid_until - today(ctx.db)).days,
        "revalidation_required": e.revalidation_required, "needs_committee": needs_committee(e, s),
        "decisions": [{"slot": d.slot, "decision": d.decision, "person": person(people.get(d.principal_id)),
                       "comment": d.comment, "decided_at": iso(d.decided_at)} for d in decisions],
    }
    if full:
        out.update({
            "justification": e.justification, "conditions": e.conditions or [],
            "closed_by": person(people.get(e.closed_by)), "closed_note": e.closed_note,
            "max_days": authz.EXCEPTION_MAX_DAYS[e.kind],
            "can": {
                "decide_slots": open_slots(ctx, e, s, decisions),
                "revoke": status in ("requested", "partially_approved", "approved", "expired") and (
                    e.requested_by == ctx.me.id or (ctx.me.role == "manager" and authz.has(ctx.me, "committee"))),
            },
        })
    return out


@router.get("")
def list_exceptions(ctx: Ctx = Depends(get_ctx)):
    ensure(not authz.is_admin(ctx.me), "admin_no_content")
    stmt = select(PolicyException).order_by(PolicyException.created_at.desc())
    scope = authz.scoped_system_ids(ctx.db, ctx.me)
    if scope is not None:
        stmt = stmt.where(PolicyException.system_id.in_(scope))
    people = people_map(ctx.db)
    systems = {s.id: s for s in ctx.db.scalars(select(AISystem))}
    validations = {v.id: v for v in ctx.db.scalars(select(Validation))}
    return [_out(ctx, e, systems[e.system_id], people, validations) for e in ctx.db.scalars(stmt)]


@router.get("/{exception_id}")
def get_exception(exception_id: uuid.UUID, ctx: Ctx = Depends(get_ctx)):
    e = get_or_404(ctx.db, PolicyException, exception_id)
    s = _check_read(ctx, e)
    validations = {v.id: v for v in ctx.db.scalars(select(Validation).where(Validation.system_id == s.id))}
    return _out(ctx, e, s, people_map(ctx.db), validations, full=True)


@router.post("")
def create_exception(body: ExceptionIn, ctx: Ctx = Depends(get_ctx)):
    ensure(authz.can_request_exception(ctx.me), "cannot_request_exception")
    s = get_or_404(ctx.db, AISystem, body.system_id)
    authz.require_system_read(ctx.db, ctx.me, s)
    try:
        until = datetime.fromisoformat(body.valid_until).date()
    except ValueError:
        raise ApiError(422, "validation_failed")
    if until <= today(ctx.db):
        raise ApiError(422, "exception_date_in_past")
    max_days = authz.EXCEPTION_MAX_DAYS[body.kind]
    if (until - today(ctx.db)).days > max_days:
        raise ApiError(422, "exception_too_long", {"days": max_days})
    validation_id = None
    if body.kind == "block_deviation":
        # Odstępstwo od blokady ma sens tylko po zamkniętej walidacji z werdyktem negatywnym lub warunkowym
        v = ctx.db.get(Validation, body.validation_id) if body.validation_id else ctx.db.scalars(
            select(Validation).where(Validation.system_id == s.id, Validation.status == "closed")
            .order_by(Validation.closed_at.desc()).limit(1)).first()
        if not v or v.system_id != s.id or v.status != "closed" or v.verdict not in ("no_go", "conditional"):
            raise ApiError(422, "block_deviation_needs_negative_verdict")
        validation_id = v.id
    open_same = ctx.db.scalar(select(PolicyException.id).where(
        PolicyException.system_id == s.id, PolicyException.kind == body.kind,
        PolicyException.status.in_(("requested", "partially_approved"))))
    if open_same:
        raise ApiError(409, "exception_already_pending")
    e = PolicyException(tenant_id=ctx.tenant_id, ref=next_ref(ctx.db, PolicyException, "EX-"), kind=body.kind,
                        system_id=s.id, validation_id=validation_id, title=body.title,
                        justification=body.justification, conditions=[c for c in body.conditions if c.strip()],
                        requested_by=ctx.me.id, valid_until=until, status="requested",
                        revalidation_required=body.kind == "block_deviation")
    ctx.db.add(e)
    ctx.db.flush()
    ctx.audit("exception.request", "policy_exception", e.id, {"kind": e.kind, "system": s.ref})
    ctx.db.commit()
    return {"id": str(e.id), "ref": e.ref}


@router.post("/{exception_id}/decide")
def decide(exception_id: uuid.UUID, body: DecisionIn, ctx: Ctx = Depends(get_ctx)):
    e = get_locked(ctx.db, PolicyException, exception_id)
    s = _check_read(ctx, e)
    if e.status not in ("requested", "partially_approved"):
        raise ApiError(409, "exception_not_pending")
    ensure(e.requested_by != ctx.me.id, "sod06_requester_cannot_decide", "policy_exception", e.id)
    decisions = _decisions(ctx, e)
    ensure(not any(d.principal_id == ctx.me.id for d in decisions), "sod06_same_person_twice", "policy_exception", e.id)
    slots = open_slots(ctx, e, s, decisions)
    ensure(bool(slots), "exception_authority_required", "policy_exception", e.id)
    slot = body.slot or slots[0]
    ensure(slot in slots, "exception_authority_required", "policy_exception", e.id)
    if body.decision == "reject" and not (body.comment or "").strip():
        raise ApiError(422, "rejection_needs_comment")
    ctx.db.add(ExceptionDecision(tenant_id=ctx.tenant_id, exception_id=e.id, slot=slot, principal_id=ctx.me.id,
                                 decision=body.decision, comment=body.comment))
    if body.decision == "reject":
        e.status = "rejected"
    else:
        approved = {d.slot for d in decisions if d.decision == "approve"} | {slot}
        e.status = "approved" if approved >= {"risk", "security"} else "partially_approved"
    ctx.audit(f"exception.{body.decision}", "policy_exception", e.id, {"slot": slot, "status": e.status})
    ctx.db.commit()
    return {"status": e.status}


@router.post("/{exception_id}/revoke")
def revoke(exception_id: uuid.UUID, body: RevokeIn, ctx: Ctx = Depends(get_ctx)):
    e = get_or_404(ctx.db, PolicyException, exception_id)
    _check_read(ctx, e)
    if e.status in ("rejected", "revoked"):
        raise ApiError(409, "exception_closed")
    ensure(e.requested_by == ctx.me.id or (ctx.me.role == "manager" and authz.has(ctx.me, "committee")),
           "cannot_revoke_exception", "policy_exception", e.id)
    e.status = "revoked"
    e.closed_by = ctx.me.id
    e.closed_note = body.note
    ctx.audit("exception.revoke", "policy_exception", e.id)
    ctx.db.commit()
    return {"ok": True}


def active_block_deviation(ctx: Ctx, system_id: uuid.UUID) -> bool:
    return ctx.db.scalar(select(PolicyException.id).where(
        PolicyException.system_id == system_id, PolicyException.kind == "block_deviation",
        PolicyException.status == "approved", PolicyException.valid_until >= today(ctx.db))) is not None
