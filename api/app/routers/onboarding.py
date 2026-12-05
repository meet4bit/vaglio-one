"""Pierwsze logowanie administratora: potwierdzenie nazwy i sektora organizacji oraz akceptacja dokumentów.

Hasło i drugi składnik (TOTP) ustawia sama osoba w Firebase (strona /onboarding); tu dane organizacji
i akceptacja Regulaminu oraz Umowy powierzenia w imieniu klienta (app/legal.py).
"""
import re
from datetime import UTC, datetime

from fastapi import APIRouter, Depends
from pydantic import Field
from sqlalchemy import text

from app import accounts, authz, legal
from app.schemas import BaseModel
from app.deps import ApiError, Ctx, get_ctx
from app.models import Tenant

router = APIRouter(prefix="/v1/onboarding", tags=["onboarding"])


class OrganizationIn(BaseModel):
    name: str = Field(min_length=2, max_length=200)
    sector: str
    # Strefa czasowa IANA: według niej liczy się „dzisiaj” i terminy (app/db.py). Bez wartości: Europe/Warsaw
    time_zone: str = Field(default="Europe/Warsaw", max_length=64)
    # Wersje zaakceptowanych dokumentów: {"terms": "2026-12-15", "dpa": "2026-12-15"}
    accept: dict[str, str] | None = None
    locale: str = "pl"


class LegalIn(BaseModel):
    terms: str | None = None
    dpa: str | None = None
    locale: str = "pl"


def _accept(ctx: Ctx, versions: dict[str, str] | None, locale: str) -> list[str]:
    try:
        return legal.accept(ctx.db, ctx.tenant_id, ctx.me, versions, locale, ctx.audit)
    except legal.LegalError as exc:
        raise ApiError(exc.status, exc.code)


TIME_ZONE = re.compile(r"^(UTC|[A-Z][A-Za-z_]+(/[A-Za-z0-9_+-]+){1,2})$")


def _valid_time_zone(ctx: Ctx, tz: str) -> bool:
    """Nazwa strefy, którą zna PostgreSQL (ta sama baza stref ustawia TimeZone sesji). Bez skrótów (CET) i stref
    z katalogów posix/ i right/: tylko nazwy regionów IANA i UTC."""
    if not TIME_ZONE.match(tz) or tz.startswith(("posix/", "right/")):
        return False
    return ctx.db.scalar(text("SELECT EXISTS (SELECT 1 FROM pg_timezone_names WHERE name = :tz)"), {"tz": tz})


@router.patch("/organization")
def confirm_organization(body: OrganizationIn, ctx: Ctx = Depends(get_ctx)):
    authz.ensure_admin(ctx.me)
    name = re.sub(r"[\x00-\x1f\x7f]", "", body.name).strip()
    if body.sector not in accounts.SECTORS or len(name) < 2:
        raise ApiError(422, "invalid_organisation")
    if not _valid_time_zone(ctx, body.time_zone):
        raise ApiError(422, "invalid_time_zone")
    tenant = ctx.db.get(Tenant, ctx.tenant_id, with_for_update=True)
    # Tylko przy pierwszym logowaniu. Późniejsza zmiana sektora zmienia wymogi (DORA, Rekomendacja W)
    # dla całej treści, a nazwa trafia do zaproszeń, więc to zadanie zespołu VAGLIO (panel operatora).
    if tenant.onboarded_at is not None:
        raise ApiError(409, "already_onboarded")
    before = {"name": tenant.name, "sector": tenant.sector, "time_zone": tenant.time_zone}
    tenant.name, tenant.sector, tenant.time_zone = name, body.sector, body.time_zone
    tenant.onboarded_at = datetime.now(UTC)
    ctx.audit("tenant.onboarding", "tenant", tenant.id,
              {"before": before, "after": {"name": tenant.name, "sector": tenant.sector, "time_zone": tenant.time_zone}})
    # W tej samej transakcji: bez akceptacji dokumentów organizacja nie zostaje uruchomiona
    accepted = _accept(ctx, body.accept, body.locale)
    ctx.db.commit()
    return {"id": str(tenant.id), "name": tenant.name, "sector": tenant.sector, "time_zone": tenant.time_zone,
            "onboarded": True, "accepted": accepted}


@router.post("/legal")
def accept_documents(body: LegalIn, ctx: Ctx = Depends(get_ctx)):
    """Organizacje uruchomione wcześniej i nowe wersje dokumentów. Tylko administrator: zespół VAGLIO
    nie akceptuje za klienta, a zwykły użytkownik nie jest umocowany."""
    authz.ensure_admin(ctx.me)
    versions = {k: v for k, v in (("terms", body.terms), ("dpa", body.dpa)) if v is not None}
    # Blokada wiersza organizacji: dwie równoległe akceptacje nie złamią unikalności wersji
    ctx.db.get(Tenant, ctx.tenant_id, with_for_update=True)
    accepted = _accept(ctx, versions, body.locale)
    ctx.db.commit()
    return {"accepted": accepted, "legal": legal.summary(ctx.db, ctx.tenant_id)}
