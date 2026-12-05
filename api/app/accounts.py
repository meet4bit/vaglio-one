"""Konta w aplikacji produkcyjnej: zaproszenia, linki do ustawienia hasła i pierwsza organizacja.

Aplikacja nie ma publicznej rejestracji. Konto zakłada administrator organizacji (app/routers/admin.py)
albo zespół VAGLIO przy uruchomieniu nowej organizacji (`python -m app.accounts create-org`, później panel
operatora). Zaproszona osoba dostaje e-mail z jednorazowym linkiem: ustawia hasło, loguje się i dodaje
drugi składnik (TOTP) na stronie /onboarding. Link to kod Firebase (oobCode) ważny godzinę; po wygaśnięciu
osoba prosi o nowy na stronie logowania („Nie pamiętasz hasła”), bo konto już istnieje.
"""
from __future__ import annotations

import argparse
import re
import uuid
from urllib.parse import urlencode

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import mail
from app.auth import FirebaseIdentity, IdentityError, identity
from app.config import settings
from app.models import Principal, Tenant

ROLES = ("admin", "manager", "user", "auditor", "business_owner")
LINES = ("1", "2", "3", "organ")
CAPABILITIES = ("validator", "risk", "security", "compliance", "dpo", "committee")
SECTORS = ("bank", "financial", "other")
EMAIL = re.compile(r"^[^@\s]+@[^@\s.]+(?:\.[^@\s.]+)+$")

ROLE_LABELS = {
    "pl": {"admin": "Administrator", "manager": "Kierownik", "user": "Użytkownik", "auditor": "Audytor",
           "business_owner": "Właściciel biznesowy"},
    "en": {"admin": "Administrator", "manager": "Manager", "user": "User", "auditor": "Auditor",
           "business_owner": "Business owner"},
}


class AccountError(Exception):
    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def check_assignment(role: str, line: str | None, capabilities: list[str]) -> None:
    """Spójność roli, linii obrony i uprawnień funkcjonalnych (07_Architektura/Model_rol_RBAC.md)."""
    caps = set(capabilities)
    if role not in ROLES or (line is not None and line not in LINES) or not caps <= set(CAPABILITIES):
        raise AccountError("invalid_assignment")
    if role == "admin" and line is not None:
        raise AccountError("invalid_assignment")
    if role == "auditor" and line != "3":
        raise AccountError("invalid_assignment")
    if role == "business_owner" and line != "1":
        raise AccountError("invalid_assignment")
    if role in ("user", "manager") and line not in ("1", "2", "organ"):
        raise AccountError("invalid_assignment")
    if line == "organ" and role != "manager":
        raise AccountError("invalid_assignment")
    # SOD-09/10: administrator i audytor bez uprawnień funkcjonalnych
    if role in ("admin", "auditor", "business_owner") and caps:
        raise AccountError("sod09_10_no_capabilities")
    # Funkcje linii 2 (walidator, ryzyko, bezpieczeństwo, zgodność, IOD) tylko w linii 2
    if caps - {"committee"} and line != "2":
        raise AccountError("invalid_assignment")
    # Komitet: kierownik linii 2 albo członek organu
    if "committee" in caps and not (role == "manager" and line in ("2", "organ")):
        raise AccountError("invalid_assignment")


def normalize_email(email: str) -> str:
    email = (email or "").strip().lower()
    if len(email) > 200 or not EMAIL.match(email):
        raise AccountError("invalid_email")
    return email


def onboarding_link(code: str, lang: str, mode: str = "invite") -> str:
    # Fragment (#), nie parametry zapytania: przeglądarka nie wysyła fragmentu do serwera, więc jednorazowy kod
    # nie trafia do logów dostępu serwera WWW ani pośredników
    return f"{settings.app_url}/onboarding#{urlencode({'mode': mode, 'oobCode': code, 'lang': lang})}"


def _fb() -> FirebaseIdentity:
    ident = identity()
    if not isinstance(ident, FirebaseIdentity):
        raise AccountError("accounts_unavailable")
    return ident


def send_invitation(p: Principal, organisation: str, inviter: str, lang: str) -> bool:
    code = _fb().password_code(p.email)
    if not code:
        raise AccountError("account_missing")
    lang = "en" if lang == "en" else "pl"
    return mail.send(mail.user_invitation(
        to=p.email, inviter=inviter, organisation=organisation, role=ROLE_LABELS[lang][p.role],
        link=onboarding_link(code, lang), lang=lang))


def invite(db: Session, tenant: Tenant, *, email: str, display_name: str, job_title: str | None, role: str,
           line: str | None, capabilities: list[str], inviter: str, lang: str) -> Principal:
    """Zakłada konto Firebase bez hasła i osobę w organizacji, potem wysyła zaproszenie.

    `db` to sesja z ustawionym dzierżawcą (RLS) albo sesja właściciela tabel (create-org). Zapis osoby
    trafia do bazy przed wysłaniem wiadomości; commit robi wywołujący.
    """
    email = normalize_email(email)
    display_name = (display_name or "").strip()
    if not 2 <= len(display_name) <= 200:
        raise AccountError("invalid_name")
    check_assignment(role, line, capabilities)
    if db.scalar(select(func.count()).select_from(Principal).where(func.lower(Principal.email) == email)):
        raise AccountError("email_taken")
    try:
        uid = _fb().create_invited(email, display_name, str(tenant.id))
    except IdentityError as exc:
        raise AccountError(str(exc)) from None
    p = Principal(tenant_id=tenant.id, idp_subject=uid, email=email, display_name=display_name,
                  job_title=(job_title or "").strip() or None, role=role, line=line,
                  capabilities=sorted(set(capabilities)), active=True)
    try:
        db.add(p)
        db.flush()
    except Exception:
        discard_identity(uid)
        raise
    return p


def discard_identity(uid: str) -> None:
    """Kompensacja: konto Firebase bez osoby w bazie blokowałoby adres e-mail przy kolejnym zaproszeniu."""
    try:
        _fb().delete_user(uid)
    except Exception:  # noqa: BLE001 - zostaje w logu, odpowiedź i tak zwraca pierwotny błąd
        import logging
        logging.getLogger("vaglio.accounts").warning("nie usunięto konta Firebase po nieudanym zaproszeniu")


def set_active(p: Principal, active: bool) -> None:
    """Zmienia stan osoby i konta Firebase. Wywołujący po nieudanym commicie przywraca konto (restore_active)."""
    p.active = active
    _fb().set_disabled(p.idp_subject, not active)


def restore_active(uid: str, active: bool) -> None:
    """Kompensacja set_active: zapis w bazie się nie udał, więc konto Firebase wraca do poprzedniego stanu."""
    try:
        _fb().set_disabled(uid, not active)
    except Exception:  # noqa: BLE001 - zostaje w logu, odpowiedź i tak zwraca pierwotny błąd
        import logging
        logging.getLogger("vaglio.accounts").warning("nie przywrócono stanu konta Firebase po nieudanym zapisie")


# Organizacja z wiersza poleceń (bez panelu operatora) ---------------------------------------------

def create_org(name: str, slug: str, sector: str, admin_email: str, admin_name: str, lang: str,
               license_until: str | None) -> None:
    from datetime import UTC, datetime

    from app.db import owner_session  # rola właściciela: dzierżawcy nie zakłada rola aplikacji
    from app.models import License

    if sector not in SECTORS or not re.fullmatch(r"[a-z0-9-]{3,80}", slug):
        raise AccountError("invalid_organisation")
    # Licencja jest potrzebna tylko przy LICENSE_ENFORCEMENT=true (bez niej organizacja byłaby od razu ograniczona)
    if license_until is None and settings.enforce_license:
        raise AccountError("license_period_invalid")
    ends = None
    if license_until is not None:
        try:
            ends = datetime.fromisoformat(license_until).replace(tzinfo=UTC)
            if len(license_until.strip()) == 10:  # sama data: licencja obejmuje cały ten dzień, jak w panelu
                ends = ends.replace(hour=23, minute=59, second=59)
        except ValueError:
            raise AccountError("license_period_invalid") from None
        if ends <= datetime.now(UTC):
            raise AccountError("license_period_invalid")
    with owner_session() as db:
        if db.scalar(select(Tenant).where(Tenant.slug == slug)):
            raise AccountError("slug_taken")
        tenant = Tenant(id=uuid.uuid4(), name=name.strip(), slug=slug, sector=sector, risk_appetite=8)
        db.add(tenant)
        db.flush()
        admin = invite(db, tenant, email=admin_email, display_name=admin_name, job_title=None, role="admin",
                       line=None, capabilities=[], inviter="VAGLIO", lang=lang)
        uid = admin.idp_subject
        try:
            if ends is not None:
                db.add(License(tenant_id=tenant.id, plan="pro", starts_at=datetime.now(UTC), ends_at=ends,
                               created_by="cli", note="create-org"))
            db.commit()
        except Exception:
            # Organizacja nie powstała: konto logowania bez osoby w bazie blokowałoby adres przy ponownej próbie
            db.rollback()
            discard_identity(uid)
            raise
        sent = send_invitation(admin, tenant.name, "VAGLIO", lang)
    print(f"[accounts] organizacja {slug} ({tenant.id}), administrator zaproszony: {'tak' if sent else 'NIE (sprawdź log poczty)'}")


def main() -> None:
    ap = argparse.ArgumentParser(prog="python -m app.accounts")
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("create-org", help="nowa organizacja z zaproszeniem dla administratora")
    c.add_argument("--name", required=True)
    c.add_argument("--slug", required=True)
    c.add_argument("--sector", choices=SECTORS, required=True)
    c.add_argument("--admin-email", required=True)
    c.add_argument("--admin-name", required=True)
    c.add_argument("--lang", choices=("pl", "en"), default="pl")
    c.add_argument("--license-until", help="koniec licencji, RRRR-MM-DD (wymagany przy LICENSE_ENFORCEMENT=true)")
    args = ap.parse_args()
    try:
        create_org(args.name, args.slug, args.sector, args.admin_email, args.admin_name, args.lang, args.license_until)
    except AccountError as exc:
        raise SystemExit(f"[accounts] błąd: {exc.code}")


if __name__ == "__main__":
    main()
