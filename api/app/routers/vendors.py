"""Dostawcy i umowy (pola rejestru informacji DORA, terminy)."""
import uuid

from fastapi import APIRouter, Depends
from sqlalchemy import select

from app import authz
from app.deps import Ctx, get_ctx
from app.models import AISystem, Contract, Vendor
from app.routers.common import ensure, get_or_404, iso, today
from app.schemas import ContractIn, VendorIn

router = APIRouter(prefix="/v1/vendors", tags=["vendors"])


def _visible_vendor_ids(ctx: Ctx):
    if authz.can_read_vendors_all(ctx.me):
        return None
    scope = authz.scoped_system_ids(ctx.db, ctx.me)
    return set(ctx.db.scalars(select(AISystem.vendor_id).where(AISystem.id.in_(scope), AISystem.vendor_id.is_not(None))))


def _contract(c: Contract) -> dict:
    days_left = (c.end_date - today(c)).days if c.end_date else None
    return {"id": str(c.id), "reference": c.reference, "service": c.service, "start_date": iso(c.start_date),
            "end_date": iso(c.end_date), "days_left": days_left, "notice_days": c.notice_days,
            "has_exit_strategy": c.has_exit_strategy, "has_ai_clauses": c.has_ai_clauses,
            "annual_cost": float(c.annual_cost) if c.annual_cost is not None else None, "currency": c.currency}


def _vendor(v: Vendor, contracts: list[Contract], systems: list[AISystem]) -> dict:
    ends = [c.end_date for c in contracts if c.end_date]
    nearest = min(ends) if ends else None
    return {"id": str(v.id), "name": v.name, "country": v.country, "ict_service": v.ict_service,
            "criticality": v.criticality, "dora_register": v.dora_register, "contact_email": v.contact_email,
            "notes": v.notes, "contracts": [_contract(c) for c in contracts],
            "nearest_end": iso(nearest), "nearest_days_left": (nearest - today(v)).days if nearest else None,
            "systems": [{"id": str(s.id), "ref": s.ref, "name": s.name, "ai_act_class": s.ai_act_class} for s in systems]}


@router.get("")
def list_vendors(ctx: Ctx = Depends(get_ctx)):
    ensure(not authz.is_admin(ctx.me) and not authz.is_board(ctx.me), "admin_no_content")
    visible = _visible_vendor_ids(ctx)
    vendors = list(ctx.db.scalars(select(Vendor).order_by(Vendor.name)))
    contracts = list(ctx.db.scalars(select(Contract)))
    # Systemy przy dostawcy: tylko te, które osoba może czytać (także przy wglądzie we wszystkich dostawców)
    stmt = select(AISystem)
    scope = authz.scoped_system_ids(ctx.db, ctx.me)
    if scope is not None:
        stmt = stmt.where(AISystem.id.in_(scope))
    systems = list(ctx.db.scalars(stmt))
    out = []
    for v in vendors:
        if visible is not None and v.id not in visible:
            continue
        out.append(_vendor(v, [c for c in contracts if c.vendor_id == v.id], [s for s in systems if s.vendor_id == v.id]))
    return out


@router.post("")
def create_vendor(body: VendorIn, ctx: Ctx = Depends(get_ctx)):
    ensure(authz.can_write_vendors(ctx.me), "cannot_edit_vendors")
    v = Vendor(tenant_id=ctx.tenant_id, **body.model_dump())
    ctx.db.add(v)
    ctx.db.flush()
    ctx.audit("vendor.create", "vendor", v.id)
    ctx.db.commit()
    return {"id": str(v.id)}


@router.patch("/{vendor_id}")
def update_vendor(vendor_id: uuid.UUID, body: VendorIn, ctx: Ctx = Depends(get_ctx)):
    ensure(authz.can_write_vendors(ctx.me), "cannot_edit_vendors")
    v = get_or_404(ctx.db, Vendor, vendor_id)
    for k, val in body.model_dump().items():
        setattr(v, k, val)
    ctx.audit("vendor.update", "vendor", v.id)
    ctx.db.commit()
    return {"id": str(v.id)}


@router.post("/{vendor_id}/contracts")
def add_contract(vendor_id: uuid.UUID, body: ContractIn, ctx: Ctx = Depends(get_ctx)):
    ensure(authz.can_write_vendors(ctx.me), "cannot_edit_vendors")
    v = get_or_404(ctx.db, Vendor, vendor_id)
    c = Contract(tenant_id=ctx.tenant_id, vendor_id=v.id, **body.model_dump())
    ctx.db.add(c)
    ctx.db.flush()
    ctx.audit("contract.create", "contract", c.id, {"vendor": str(v.id)})
    ctx.db.commit()
    return {"id": str(c.id)}
