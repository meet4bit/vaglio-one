from fastapi import APIRouter, Depends, Request
from sqlalchemy import select

from app import authz, catalog, legal
from app.config import settings
from app.deps import Ctx, get_ctx
from app.models import Principal, Tenant
from app.routers.common import person

router = APIRouter(prefix="/v1", tags=["me"])


@router.get("/me")
def me(request: Request, ctx: Ctx = Depends(get_ctx)):
    tenant = ctx.db.get(Tenant, ctx.tenant_id)
    m = ctx.me
    can = {
        "intake": authz.can_intake(m),
        "create_risk": authz.can_create_risk(m),
        "assess_risk": authz.can_assess_risk(m),
        "write_vendors": authz.can_write_vendors(m),
        "create_validation": authz.is_l2(m) and authz.has(m, "validator"),
        "confirm_classification": authz.can_confirm_classification(m),
        "read_audit": authz.can_read_audit(m),
        "read_users": authz.can_read_users(m),
        # Zakładanie i zmiana kont (zaproszenia): tylko administrator
        "manage_users": authz.is_admin(m),
        "request_exception": authz.can_request_exception(m),
        "report_incident": authz.can_write(m),
        "request_change": authz.can_write(m) and (authz.is_l1(m) or authz.is_owner_role(m)),
    }
    # Licencja zawieszona lub ograniczona: tylko odczyt. Uprawnienia do odczytu zostają, akcje zapisu znikają
    # z interfejsu, a administrator zachowuje zarządzanie osobami.
    license_state = getattr(request.state, "license", None)
    read_only = bool(license_state and license_state.read_only)
    if read_only:
        can = {k: (v if k.startswith("read_") or k == "manage_users" else False) for k, v in can.items()}
    menu = authz.menu_for(m)
    if license_state and license_state.status == "restricted":
        menu = [i for i in menu if i == "administration"]
    return {
        **person(m),
        "email": m.email,
        "tenant": {"id": str(tenant.id), "name": tenant.name, "risk_appetite": tenant.risk_appetite,
                   "sector": tenant.sector, "time_zone": tenant.time_zone,
                   "onboarded": tenant.onboarded_at is not None},
        # Interfejs prowadzi do dodania TOTP, gdy serwer go wymaga, a token jest bez drugiego składnika
        "mfa": {"required": settings.require_mfa, "used": getattr(request.state, "second_factor", None)},
        "menu": menu,
        "can": can,
        "read_only": read_only,
        "license": license_state.as_dict() if license_state else None,
        # Regulamin i Umowa powierzenia: bramka OrgSetup / LegalAccept u administratora, ekran oczekiwania u pozostałych
        "legal": legal.summary(ctx.db, ctx.tenant_id),
    }


@router.get("/people")
def people(ctx: Ctx = Depends(get_ctx)):
    rows = ctx.db.scalars(select(Principal).where(Principal.active.is_(True)).order_by(Principal.display_name))
    return [person(p) for p in rows]


@router.get("/catalog")
def get_catalog(ctx: Ctx = Depends(get_ctx)):
    return {
        "annex_areas": catalog.ANNEX_III_AREAS,
        "prohibited": catalog.PROHIBITED_PRACTICES,
        "art6_exemptions": catalog.ART6_EXEMPTIONS,
        "ai_act_classes": catalog.AI_ACT_CLASSES,
        "lifecycle": catalog.LIFECYCLE,
        "trust_cards": catalog.TRUST_CARDS,
        "metric_templates": catalog.METRIC_TEMPLATES,
        "card_questions": catalog.CARD_QUESTIONS,
        "ai_act_deadline": settings.ai_act_deadline,
    }
