"""Konta zespołu VAGLIO z rolą vaglio-admin (panel operatora). Tylko z wiersza poleceń na serwerze:

    docker compose -f deploy/docker-compose.prod.yml --env-file deploy/.env exec platform-api python -m app.platform_admins add EMAIL "Imię Nazwisko"
    ... python -m app.platform_admins disable EMAIL
    ... python -m app.platform_admins list

`add` zakłada konto Firebase bez hasła (albo nadaje rolę istniejącemu kontu zespołu) i wysyła link do ustawienia hasła
i TOTP na stronie /onboarding panelu (PLATFORM_ORIGIN). Adres musi należeć do domen zespołu (PLATFORM_ALLOWED_DOMAINS) albo
listy PLATFORM_ALLOWED_EMAILS i być dopuszczony w polityce Cloudflare Access. Konto klienta (z organizacją) nie może
dostać tej roli. `disable` odbiera rolę, wyłącza konto i unieważnia sesje. Każda operacja trafia do dziennika panelu.
"""
from __future__ import annotations

import argparse
import getpass
import os

from firebase_admin import auth as fb_auth

from app import mail
from app.auth import PLATFORM_CLAIM, FirebaseIdentity, IdentityError
from app.models import PlatformAudit


def _actor() -> str:
    return f"cli:{os.environ.get('VAGLIO_OPERATOR') or getpass.getuser()}"


def _audit(action: str, details: dict) -> None:
    from app.platform_api import _sessions

    with _sessions()() as db:
        db.add(PlatformAudit(actor=_actor(), action=action, tenant_id=None, details=details))
        db.commit()


def add(email: str, name: str, lang: str) -> None:
    from app.accounts import normalize_email
    from app.platform_api import email_allowed, platform_link

    email = normalize_email(email)
    if not email_allowed(email):
        raise SystemExit(f"[platform-admins] {email}: adres spoza domen zespołu (PLATFORM_ALLOWED_DOMAINS)")
    ident = FirebaseIdentity()
    try:
        uid, created = ident.ensure_platform_admin(email, name)
    except IdentityError as exc:
        raise SystemExit(f"[platform-admins] {email}: {exc} (konto klienta nie może mieć roli vaglio-admin)")
    code = ident.password_code(email)
    sent = bool(code) and mail.send(mail.platform_invitation(to=email, name=name, link=platform_link(code, lang, "invite"),
                                                             lang=lang))
    _audit("platform_admin.invite", {"email": email, "created": created, "invitation_sent": sent})
    print(f"[platform-admins] {email}: rola vaglio-admin ({'nowe konto' if created else 'istniejące konto'}), "
          f"zaproszenie {'wysłane' if sent else 'NIE wysłane (sprawdź RESEND_API_KEY)'}")


def disable(email: str) -> None:
    email = email.strip().lower()
    if FirebaseIdentity().revoke_platform_admin(email):
        _audit("platform_admin.disable", {"email": email})
        print(f"[platform-admins] {email}: rola odebrana, konto wyłączone, sesje unieważnione")
    else:
        print(f"[platform-admins] {email}: brak konta z rolą vaglio-admin")


def list_admins() -> None:
    FirebaseIdentity()
    for user in fb_auth.list_users().iterate_all():
        if (user.custom_claims or {}).get(PLATFORM_CLAIM):
            # firebase_admin nie wystawia mfaInfo w UserRecord: surowe dane konta z Identity Toolkit
            mfa = any("totpInfo" in f for f in (getattr(user, "_data", {}) or {}).get("mfaInfo", []))
            print(f"{user.email}\t{'wyłączone' if user.disabled else 'aktywne'}\tTOTP: {'tak' if mfa else 'nie'}")


def main() -> None:
    ap = argparse.ArgumentParser(prog="python -m app.platform_admins")
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("add", help="nadaj rolę vaglio-admin i wyślij link do hasła i TOTP")
    a.add_argument("email")
    a.add_argument("name")
    a.add_argument("--lang", choices=("pl", "en"), default="pl")
    d = sub.add_parser("disable", help="odbierz rolę, wyłącz konto i unieważnij sesje")
    d.add_argument("email")
    sub.add_parser("list", help="konta z rolą vaglio-admin")
    args = ap.parse_args()
    if args.cmd == "add":
        add(args.email, args.name, args.lang)
    elif args.cmd == "disable":
        disable(args.email)
    else:
        list_admins()


if __name__ == "__main__":
    main()
