"""API panelu zespołu VAGLIO: organizacje, administratorzy, licencje Pro, dziennik panelu,
CMS Bazy wiedzy (app/platform_kb.py).

Osobny proces (entrypoint.sh platform) z osobną rolą bazy vaglio_platform. Główne API nie ma tych tras ani
poświadczeń. Rola widzi wyłącznie tabele zarządcze (migracja 0013), nie treści klientów. Jedyny wyjątek to
eksport danych organizacji przez funkcje z wymuszonym śladem w dzienniku klienta (app/platform_export.py,
migracja 0016, docs/EXPORT.md).

Uwierzytelnienie, dwie niezależne warstwy:
1. Cloudflare Access przed hostem panelu (logowanie kodem e-mail). Każde żądanie niesie JWT w nagłówku
   Cf-Access-Jwt-Assertion: sprawdzamy podpis kluczami zespołu Access, `aud` aplikacji, wystawcę, ważność
   i adres e-mail (druga kontrola listy dozwolonych domen i adresów, niezależna od polityki Access).
2. Konto Firebase z rolą vaglio-admin (claim vaglio_admin, bez tid), logowanie hasłem z obowiązkowym TOTP, token
   w nagłówku Authorization. Adres konta musi być tym samym adresem, którym zalogowano się do Access. Konto
   zakłada i wyłącza CLI na serwerze (app/platform_admins.py); API aplikacji takiego konta nie wpuszcza.
Zapis wymaga nagłówka X-Vaglio-Admin i Origin panelu (ciasteczko Access idzie z każdym żądaniem przeglądarki).
"""
from __future__ import annotations

import logging
import re
import time
import uuid
from collections.abc import Generator
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from functools import lru_cache

import jwt
from fastapi import APIRouter, BackgroundTasks, Depends, FastAPI, Header, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import create_engine, func, select, text
from sqlalchemy.orm import Session, sessionmaker

from app import accounts
from app import mail
from app import legal
from app import license as lic
from app.auth import PLATFORM_CLAIM, IdentityError
from app.config import settings
from app.models import LegalAcceptance, License, LicenseNotice, PlatformAudit, Principal, Tenant

log = logging.getLogger("vaglio.platform")
SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})
SLUG = re.compile(r"^[a-z0-9-]{3,80}$")


class PlatformError(HTTPException):
    def __init__(self, status: int, code: str):
        super().__init__(status_code=status, detail={"code": code, "params": {}})


# --- Cloudflare Access --------------------------------------------------------------------------------

@lru_cache(maxsize=1)
def _jwks() -> jwt.PyJWKClient:
    return jwt.PyJWKClient(f"{settings.access_team_domain}/cdn-cgi/access/certs", cache_keys=True, lifespan=3600)


def email_allowed(email: str) -> bool:
    email = (email or "").strip().lower()
    if "@" not in email:
        return False
    domains = {d.strip().lower() for d in settings.platform_allowed_domains.split(",") if d.strip()}
    emails = {e.strip().lower() for e in settings.platform_allowed_emails.split(",") if e.strip()}
    return email in emails or email.rsplit("@", 1)[1] in domains


def verify_access_token(token: str) -> str:
    """Zwraca adres e-mail z JWT Access albo zgłasza 401/403."""
    if not settings.access_aud:
        raise PlatformError(503, "access_not_configured")
    try:
        key = _jwks().get_signing_key_from_jwt(token).key
        claims = jwt.decode(token, key, algorithms=["RS256"], audience=settings.access_aud,
                            issuer=settings.access_team_domain, options={"require": ["exp", "iat", "aud", "iss"]},
                            leeway=30)
    except jwt.PyJWTError:
        raise PlatformError(401, "access_invalid") from None
    email = (claims.get("email") or "").strip().lower()
    if not email_allowed(email):
        raise PlatformError(403, "access_denied")
    return email


def _firebase_claims(token: str) -> dict:
    from app.auth import FirebaseIdentity

    return FirebaseIdentity().verify_claims(token, check_revoked=True)


def verify_platform_user(token: str, access_email: str) -> str:
    """Konto vaglio-admin zalogowane z TOTP, z tym samym adresem co sesja Access. Zwraca adres albo 401/403."""
    try:
        claims = _firebase_claims(token)
    except IdentityError:
        raise PlatformError(401, "auth_invalid") from None
    email = (claims.get("email") or "").strip().lower()
    # Konto klienta (z tid) nigdy nie działa w panelu, nawet gdyby miało też claim panelu
    if claims.get(PLATFORM_CLAIM) is not True or claims.get("tid") or not claims.get("email_verified"):
        raise PlatformError(403, "platform_role_required")
    if not email_allowed(email):
        raise PlatformError(403, "access_denied")
    if email != access_email:
        raise PlatformError(403, "identity_mismatch")
    if settings.require_mfa and (claims.get("firebase") or {}).get("sign_in_second_factor") != "totp":
        raise PlatformError(403, "mfa_required")
    return email


def _check_write(request: Request, x_vaglio_admin: str | None) -> None:
    if request.method not in SAFE_METHODS:
        origin = request.headers.get("origin")
        if x_vaglio_admin != "1" or (origin and origin != settings.platform_origin):
            raise PlatformError(403, "csrf_rejected")


# --- Baza: rola vaglio_platform --------------------------------------------------------------------------

@lru_cache(maxsize=1)
def _sessions() -> sessionmaker:
    if not settings.platform_database_url:
        raise RuntimeError("PLATFORM_DATABASE_URL jest wymagany w trybie platform")
    engine = create_engine(settings.platform_database_url, pool_pre_ping=True)
    return sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


@dataclass
class PCtx:
    db: Session
    actor: str

    def audit(self, action: str, tenant_id=None, details: dict | None = None) -> None:
        self.db.add(PlatformAudit(actor=self.actor, action=action, tenant_id=tenant_id, details=details or {}))


def get_pctx(request: Request, cf_access_jwt_assertion: str | None = Header(default=None),
             x_vaglio_admin: str | None = Header(default=None),
             authorization: str | None = Header(default=None)) -> Generator[PCtx, None, None]:
    if not cf_access_jwt_assertion:
        raise PlatformError(401, "access_required")
    access_email = verify_access_token(cf_access_jwt_assertion)
    _check_write(request, x_vaglio_admin)
    if not authorization or not authorization.lower().startswith("bearer "):
        raise PlatformError(401, "auth_required")
    actor = verify_platform_user(authorization.split(" ", 1)[1], access_email)
    db = _sessions()()
    try:
        yield PCtx(db=db, actor=actor)
    finally:
        db.rollback()
        db.close()


# --- Schematy -------------------------------------------------------------------------------------------

class TenantIn(BaseModel):
    name: str = Field(min_length=2, max_length=200)
    slug: str = Field(min_length=3, max_length=80)
    sector: str
    admin_email: str = Field(max_length=200)
    admin_name: str = Field(min_length=2, max_length=200)
    lang: str = "pl"
    license_ends_at: datetime
    note: str | None = Field(default=None, max_length=1000)
    nip: str | None = Field(default=None, max_length=20)


class TenantPatch(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=200)
    sector: str | None = None
    # Pusty tekst usuwa NIP; brak pola zostawia bez zmian
    nip: str | None = Field(default=None, max_length=20)


NIP_WEIGHTS = (6, 5, 7, 2, 3, 4, 5, 6, 7)


def _nip(value: str | None) -> str | None:
    """NIP jako 10 cyfr. Dopuszcza spacje, myślniki i prefiks PL; sprawdza sumę kontrolną. Pusty → None."""
    if value is None:
        return None
    digits = re.sub(r"[\s-]", "", value.strip())
    if digits.upper().startswith("PL"):
        digits = digits[2:]
    if not digits:
        return None
    if not re.fullmatch(r"[0-9]{10}", digits):
        raise PlatformError(422, "invalid_nip")
    check = sum(int(d) * w for d, w in zip(digits, NIP_WEIGHTS, strict=False)) % 11
    if check == 10 or check != int(digits[9]):
        raise PlatformError(422, "invalid_nip")
    return digits


class AdminIn(BaseModel):
    email: str = Field(max_length=200)
    name: str = Field(min_length=2, max_length=200)
    lang: str = "pl"


class LicenseIn(BaseModel):
    starts_at: datetime | None = None
    ends_at: datetime
    note: str | None = Field(default=None, max_length=1000)


def _aware(d: datetime) -> datetime:
    return d if d.tzinfo else d.replace(tzinfo=UTC)


def _clean(name: str) -> str:
    return re.sub(r"[\x00-\x1f\x7f]", "", name).strip()


def _account_error(exc: accounts.AccountError) -> PlatformError:
    return PlatformError(409 if exc.code in ("email_taken", "slug_taken") else 422, exc.code)


def _license_row(x: License) -> dict:
    return {"id": str(x.id), "plan": x.plan, "starts_at": x.starts_at.isoformat(), "ends_at": x.ends_at.isoformat(),
            "created_by": x.created_by, "note": x.note, "created_at": x.created_at.isoformat() if x.created_at else None}


def _legal_by_tenant(db: Session, tenant_id: uuid.UUID | None = None) -> dict:
    """Ostatnia akceptacja każdego dokumentu w organizacji (sama wersja, data i adres; bez treści klienta)."""
    out: dict = {}
    q = select(LegalAcceptance.tenant_id, LegalAcceptance.document, LegalAcceptance.version,
               LegalAcceptance.accepted_at, LegalAcceptance.email).order_by(LegalAcceptance.accepted_at)
    if tenant_id is not None:
        q = q.where(LegalAcceptance.tenant_id == tenant_id)
    rows = db.execute(q)
    for tid, doc, ver, at, email in rows:
        out.setdefault(tid, {})[doc] = {"version": ver, "at": at.isoformat(), "by": email}
    return out


def _legal_row(accepted: dict) -> dict:
    current = {d: legal.DOCUMENTS[d].version for d in legal.KINDS if d in legal.DOCUMENTS}
    pending = [d for d, v in current.items() if accepted.get(d, {}).get("version") != v]
    return {"accepted": accepted, "current": current, "pending": pending}


def _admin_row(p: Principal) -> dict:
    return {"id": str(p.id), "name": p.display_name, "email": p.email, "active": p.active, "role": p.role}


# --- Trasy -----------------------------------------------------------------------------------------------

router = APIRouter(prefix="/platform", tags=["platform"])


@router.get("/me")
def whoami(ctx: PCtx = Depends(get_pctx)):
    return {"email": ctx.actor, "role": "vaglio-admin"}


class PasswordResetIn(BaseModel):
    lang: str = "pl"


RESET_PER_HOUR = 3
_resets: dict[str, list[float]] = {}


def platform_link(code: str, lang: str, mode: str) -> str:
    from urllib.parse import urlencode

    return f"{settings.platform_origin}/onboarding?{urlencode({'mode': mode, 'oobCode': code, 'lang': lang})}"


def _send_platform_reset(email: str, lang: str) -> None:
    from app.auth import FirebaseIdentity

    try:
        ident = FirebaseIdentity()
        info = ident.account_claims(email)
        if not info or not info.get(PLATFORM_CLAIM) or info.get("disabled"):
            return
        code = ident.password_code(email)
    except Exception:
        log.warning("panel: nie wygenerowano linku do hasła")
        return
    if code:
        mail.send(mail.password_reset(to=email, link=platform_link(code, lang, "reset"), lang=lang))


@router.post("/auth/password-reset")
def password_reset(body: PasswordResetIn, request: Request, background: BackgroundTasks,
                   cf_access_jwt_assertion: str | None = Header(default=None),
                   x_vaglio_admin: str | None = Header(default=None)):
    """Link do hasła panelu, tylko dla adresu zalogowanego w Cloudflare Access (adres z formularza nie ma znaczenia).
    Bez tokenu Firebase: to jedyna droga dla kogoś, kto nie pamięta hasła. Odpowiedź zawsze ta sama."""
    if not cf_access_jwt_assertion:
        raise PlatformError(401, "access_required")
    email = verify_access_token(cf_access_jwt_assertion)
    _check_write(request, x_vaglio_admin)
    now = time.time()
    recent = [t for t in _resets.get(email, []) if now - t < 3600]
    if len(recent) < RESET_PER_HOUR:
        recent.append(now)
        background.add_task(_send_platform_reset, email, "en" if body.lang == "en" else "pl")
    _resets[email] = recent
    return {"ok": True}


@router.get("/tenants")
def list_tenants(ctx: PCtx = Depends(get_pctx)):
    now = datetime.now(UTC)
    tenants = ctx.db.scalars(select(Tenant).order_by(Tenant.name)).all()
    counts = dict(ctx.db.execute(select(Principal.tenant_id, func.count()).where(Principal.active.is_(True))
                                 .group_by(Principal.tenant_id)).all())
    admins = dict(ctx.db.execute(select(Principal.tenant_id, func.count())
                                 .where(Principal.active.is_(True), Principal.role == "admin")
                                 .group_by(Principal.tenant_id)).all())
    periods: dict = {}
    for row in ctx.db.execute(select(License.tenant_id, License.id, License.starts_at, License.ends_at)):
        periods.setdefault(row[0], []).append((row[1], row[2], row[3]))
    activity = dict(ctx.db.execute(text("SELECT tenant_id, last_at FROM platform_tenant_activity()")).all())
    accepted = _legal_by_tenant(ctx.db)
    return [{
        "id": str(t.id), "name": t.name, "slug": t.slug, "sector": t.sector, "nip": t.nip,
        "created_at": t.created_at.isoformat() if t.created_at else None,
        "onboarded": t.onboarded_at is not None,
        "people": counts.get(t.id, 0), "admins": admins.get(t.id, 0),
        "license": lic.state_for(periods.get(t.id, []), now).as_dict(),
        "last_activity": activity[t.id].isoformat() if activity.get(t.id) else None,
        "legal": _legal_row(accepted.get(t.id, {})),
    } for t in tenants]


@router.post("/tenants", status_code=201)
def create_tenant(body: TenantIn, ctx: PCtx = Depends(get_pctx)):
    name, slug = _clean(body.name), body.slug.strip().lower()
    if body.sector not in accounts.SECTORS or not SLUG.match(slug) or len(name) < 2:
        raise PlatformError(422, "invalid_organisation")
    nip = _nip(body.nip)
    ends = _aware(body.license_ends_at)
    now = datetime.now(UTC)
    if ends <= now + timedelta(days=1):
        raise PlatformError(422, "license_period_invalid")
    if ctx.db.scalar(select(Tenant).where(Tenant.slug == slug)):
        raise PlatformError(409, "slug_taken")
    tenant = Tenant(id=uuid.uuid4(), name=name, slug=slug, sector=body.sector, nip=nip, risk_appetite=8)
    ctx.db.add(tenant)
    ctx.db.flush()
    lang = "en" if body.lang == "en" else "pl"
    _forbid_team_address(body.admin_email)
    try:
        admin = accounts.invite(ctx.db, tenant, email=body.admin_email, display_name=body.admin_name, job_title=None,
                                role="admin", line=None, capabilities=[], inviter="VAGLIO", lang=lang)
    except accounts.AccountError as exc:
        raise _account_error(exc)
    licence = License(tenant_id=tenant.id, plan="pro", starts_at=now, ends_at=ends, created_by=ctx.actor, note=body.note)
    ctx.db.add(licence)
    ctx.audit("tenant.create", tenant.id, {"slug": slug, "sector": body.sector, "nip": nip, "admin": admin.email,
                                           "license_ends_at": ends.isoformat()})
    try:
        ctx.db.commit()
    except Exception:
        ctx.db.rollback()
        accounts.discard_identity(admin.idp_subject)
        raise
    sent = _send_invite(admin, tenant, lang)
    return {"id": str(tenant.id), "slug": slug, "admin": _admin_row(admin), "invitation_sent": sent}


def _send_invite(p: Principal, tenant: Tenant, lang: str) -> bool:
    try:
        return accounts.send_invitation(p, tenant.name, "VAGLIO", lang)
    except accounts.AccountError:
        return False


def _tenant(ctx: PCtx, tenant_id: uuid.UUID) -> Tenant:
    t = ctx.db.get(Tenant, tenant_id)
    if t is None:
        raise PlatformError(404, "not_found")
    return t


@router.get("/tenants/{tenant_id}")
def get_tenant(tenant_id: uuid.UUID, ctx: PCtx = Depends(get_pctx)):
    t = _tenant(ctx, tenant_id)
    licenses = ctx.db.scalars(select(License).where(License.tenant_id == t.id).order_by(License.ends_at.desc())).all()
    admins = ctx.db.scalars(select(Principal).where(Principal.tenant_id == t.id, Principal.role == "admin")
                            .order_by(Principal.display_name)).all()
    notices = ctx.db.execute(select(LicenseNotice.kind, LicenseNotice.sent_at, LicenseNotice.recipients)
                             .join(License, License.id == LicenseNotice.license_id)
                             .where(License.tenant_id == t.id).order_by(LicenseNotice.sent_at.desc())).all()
    people = ctx.db.scalar(select(func.count()).select_from(Principal)
                           .where(Principal.tenant_id == t.id, Principal.active.is_(True))) or 0
    state = lic.state_for([(x.id, x.starts_at, x.ends_at) for x in licenses])
    return {
        "id": str(t.id), "name": t.name, "slug": t.slug, "sector": t.sector, "nip": t.nip,
        "onboarded": t.onboarded_at is not None,
        "created_at": t.created_at.isoformat() if t.created_at else None, "people": people,
        "license": state.as_dict(), "licenses": [_license_row(x) for x in licenses],
        "admins": [_admin_row(p) for p in admins],
        "notices": [{"kind": k, "sent_at": s.isoformat(), "recipients": r} for k, s, r in notices],
        "legal": _legal_row(_legal_by_tenant(ctx.db, t.id).get(t.id, {})),
    }


@router.patch("/tenants/{tenant_id}")
def update_tenant(tenant_id: uuid.UUID, body: TenantPatch, ctx: PCtx = Depends(get_pctx)):
    t = _tenant(ctx, tenant_id)
    before = {"name": t.name, "sector": t.sector, "nip": t.nip}
    if body.name is not None:
        name = _clean(body.name)
        if len(name) < 2:
            raise PlatformError(422, "invalid_organisation")
        t.name = name
    if body.sector is not None:
        if body.sector not in accounts.SECTORS:
            raise PlatformError(422, "invalid_organisation")
        t.sector = body.sector
    if "nip" in body.model_fields_set:
        t.nip = _nip(body.nip)
    after = {"name": t.name, "sector": t.sector, "nip": t.nip}
    ctx.audit("tenant.update", t.id, {"before": before, "after": after})
    ctx.db.commit()
    return {"id": str(t.id), **after}


@router.post("/tenants/{tenant_id}/admins", status_code=201)
def add_admin(tenant_id: uuid.UUID, body: AdminIn, ctx: PCtx = Depends(get_pctx)):
    """Nowa osoba jako administrator albo nadanie roli administratora osobie, która już jest w organizacji."""
    t = _tenant(ctx, tenant_id)
    lang = "en" if body.lang == "en" else "pl"
    try:
        email = accounts.normalize_email(body.email)
    except accounts.AccountError as exc:
        raise _account_error(exc)
    _forbid_team_address(email)
    existing = ctx.db.scalar(select(Principal).where(func.lower(Principal.email) == email))
    if existing is not None:
        if existing.tenant_id != t.id:
            raise PlatformError(409, "email_taken")
        before = {"role": existing.role, "line": existing.line, "capabilities": existing.capabilities}
        # SOD-09/10: administrator bez linii obrony i bez uprawnień funkcjonalnych
        existing.role, existing.line, existing.capabilities = "admin", None, []
        ctx.audit("tenant.admin_promote", t.id, {"principal": str(existing.id), "before": before})
        ctx.db.commit()
        _notify_admins(ctx, t, existing)
        return {"admin": _admin_row(existing), "invitation_sent": False, "promoted": True}
    try:
        p = accounts.invite(ctx.db, t, email=email, display_name=_clean(body.name), job_title=None, role="admin",
                            line=None, capabilities=[], inviter="VAGLIO", lang=lang)
    except accounts.AccountError as exc:
        raise _account_error(exc)
    ctx.audit("tenant.admin_invite", t.id, {"principal": str(p.id), "email": p.email})
    try:
        ctx.db.commit()
    except Exception:
        ctx.db.rollback()
        accounts.discard_identity(p.idp_subject)
        raise
    _notify_admins(ctx, t, p)
    return {"admin": _admin_row(p), "invitation_sent": _send_invite(p, t, lang), "promoted": False}


def _forbid_team_address(email: str) -> None:
    """Zespół VAGLIO nie nadaje sobie roli w organizacji klienta: administrator z panelu mógłby zaprosić audytora
    i czytać treści klienta. Konto zespołu w organizacji (np. testowej) zakłada tylko root CLI (accounts create-org)."""
    if email_allowed(email):
        raise PlatformError(422, "team_address_forbidden")


def _notify_admins(ctx: PCtx, t: Tenant, new_admin: Principal) -> None:
    """Każde nadanie roli administratora z panelu widzą obecni administratorzy organizacji (e-mail)."""
    others = ctx.db.scalars(select(Principal.email).where(Principal.tenant_id == t.id, Principal.role == "admin",
                                                          Principal.active.is_(True), Principal.id != new_admin.id)).all()
    for to in others:
        mail.send(mail.admin_added_notice(to=to, organisation=t.name, new_admin=new_admin.email, actor=ctx.actor, lang="pl"))


@router.post("/tenants/{tenant_id}/admins/{principal_id}/resend")
def resend_admin_invite(tenant_id: uuid.UUID, principal_id: uuid.UUID, lang: str = "pl", ctx: PCtx = Depends(get_pctx)):
    t = _tenant(ctx, tenant_id)
    p = ctx.db.get(Principal, principal_id)
    if p is None or p.tenant_id != t.id or p.role != "admin" or not p.active:
        raise PlatformError(404, "not_found")
    sent = _send_invite(p, t, "en" if lang == "en" else "pl")
    ctx.audit("tenant.admin_resend", t.id, {"principal": str(p.id), "sent": sent})
    ctx.db.commit()
    return {"invitation_sent": sent}


@router.post("/tenants/{tenant_id}/licenses", status_code=201)
def add_license(tenant_id: uuid.UUID, body: LicenseIn, ctx: PCtx = Depends(get_pctx)):
    """Nowa licencja albo przedłużenie: domyślnie od końca ostatniej (bez przerwy), a gdy wygasła, od teraz."""
    t = _tenant(ctx, tenant_id)
    now = datetime.now(UTC)
    last_end = ctx.db.scalar(select(func.max(License.ends_at)).where(License.tenant_id == t.id))
    starts = _aware(body.starts_at) if body.starts_at else (last_end if last_end and last_end > now else now)
    ends = _aware(body.ends_at)
    if ends <= starts or ends <= now:
        raise PlatformError(422, "license_period_invalid")
    x = License(tenant_id=t.id, plan="pro", starts_at=starts, ends_at=ends, created_by=ctx.actor, note=body.note)
    ctx.db.add(x)
    ctx.audit("license.add", t.id, {"starts_at": starts.isoformat(), "ends_at": ends.isoformat(), "note": body.note})
    ctx.db.commit()
    return _license_row(x)


@router.get("/audit")
def platform_audit(limit: int = 200, ctx: PCtx = Depends(get_pctx)):
    rows = ctx.db.execute(select(PlatformAudit, Tenant.name).outerjoin(Tenant, Tenant.id == PlatformAudit.tenant_id)
                          .order_by(PlatformAudit.id.desc()).limit(max(1, min(limit, 500)))).all()
    return [{"id": a.id, "at": a.at.isoformat(), "actor": a.actor, "action": a.action,
             "tenant": name, "details": a.details} for a, name in rows]


def create_app() -> FastAPI:
    application = FastAPI(title="VAGLIO platform API", docs_url=None, redoc_url=None, openapi_url=None)

    @application.get("/health")
    def health():
        return {"ok": True}

    application.include_router(router)
    # Eksport danych organizacji (docs/EXPORT.md); import tutaj, bo moduł korzysta z get_pctx z tego pliku
    from app.platform_export import router as export_router
    application.include_router(export_router)
    # CMS Bazy wiedzy (docs/KB-CMS.md)
    from app.platform_kb import router as kb_router
    application.include_router(kb_router)
    return application


app = create_app()
