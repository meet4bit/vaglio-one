"""Kontekst żądania: zweryfikowana tożsamość, dzierżawca z tokenu i sesja z ustawionym RLS."""
import uuid
from collections.abc import Generator
from dataclasses import dataclass

from fastapi import Header, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import legal
from app import license as lic
from app.auth import IdentityError, identity
from app.config import settings
from app.db import tenant_session
from app.ledger import audit
from app.models import Principal


@dataclass
class Ctx:
    db: Session
    me: Principal
    tenant_id: uuid.UUID

    def audit(self, action: str, object_type: str | None = None, object_id=None, details: dict | None = None):
        return audit(self.db, self.tenant_id, self.me.id, action, object_type, object_id, "allow", details)


# POST-y, które niczego nie zapisują (podgląd klasyfikacji, analiza wpływu): działają też przy licencji tylko do odczytu
READ_ONLY_POSTS = frozenset({"/v1/intake/preview", "/v1/impact/analyze"})
SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})
# Bez drugiego składnika działa tylko /v1/me: interfejs dowiaduje się z niego, że trzeba dodać TOTP
MFA_EXEMPT = frozenset({"/v1/me"})


class ApiError(HTTPException):
    """Błąd z kodem tłumaczonym w interfejsie (np. `sod02_author_cannot_approve`)."""

    def __init__(self, status: int, code: str, params: dict | None = None):
        super().__init__(status_code=status, detail={"code": code, "params": params or {}})


def _enforce_license(request: Request, ctx: "Ctx") -> None:
    """Stan licencji (app/license.py): zawieszenie = tylko odczyt, ograniczenie = tylko zarządzanie organizacją.
    Zarządzanie osobami (/v1/admin/*) działa w każdym stanie, żeby organizacja mogła uporządkować dostęp."""
    state = lic.tenant_state(ctx.db, ctx.tenant_id)
    request.state.license = state
    path = request.url.path
    if state.status == "restricted" and not lic.allowed_when_restricted(path):
        raise ApiError(403, "license_restricted")
    if (state.status == "suspended" and request.method not in SAFE_METHODS
            and path not in READ_ONLY_POSTS and not lic.allowed_when_restricted(path)):
        raise ApiError(403, "license_suspended")


# Bez akceptacji Regulaminu i Umowy powierzenia (app/legal.py): tylko profil i ścieżki onboardingu
LEGAL_EXEMPT_PREFIXES = ("/v1/onboarding/",)
LEGAL_EXEMPT = frozenset({"/v1/me"})


def _enforce_legal(request: Request, ctx: "Ctx") -> None:
    """Wariant A: do akceptacji przez administratora nikt w organizacji nie pracuje na danych, bo bez umowy
    powierzenia (art. 28 RODO) nie powinniśmy ich przetwarzać. Interfejs pokazuje bramkę albo ekran oczekiwania."""
    path = request.url.path
    if path in LEGAL_EXEMPT or path.startswith(LEGAL_EXEMPT_PREFIXES):
        return
    if legal.pending(ctx.db, ctx.tenant_id):
        raise ApiError(403, "legal_acceptance_required")


def get_ctx(request: Request, authorization: str | None = Header(default=None)) -> Generator[Ctx, None, None]:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise ApiError(401, "auth_required")
    try:
        ident = identity().verify(authorization.split(" ", 1)[1])
    except IdentityError:
        raise ApiError(401, "auth_invalid")
    if not ident.tenant_id:
        raise ApiError(403, "no_tenant")
    if settings.require_mfa and ident.second_factor != "totp" and request.url.path not in MFA_EXEMPT:
        raise ApiError(403, "mfa_required")

    request.state.second_factor = ident.second_factor
    db = tenant_session(ident.tenant_id)
    try:
        me = db.scalar(select(Principal).where(Principal.idp_subject == ident.uid))
        if me is None or not me.active:
            raise ApiError(403, "no_account")
        ctx = Ctx(db=db, me=me, tenant_id=uuid.UUID(ident.tenant_id))
        if settings.enforce_license:
            _enforce_license(request, ctx)
        if settings.enforce_legal and legal.DOCUMENTS:
            _enforce_legal(request, ctx)
        # Zwykłe wartości (nie obiekt ORM), bo po wycofaniu transakcji obiekt jest odłączony od sesji
        request.state.audit_ids = (ctx.tenant_id, me.id)
        yield ctx
    finally:
        db.rollback()
        db.close()
