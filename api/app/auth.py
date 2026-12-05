"""Weryfikacja tokenów Firebase Auth (lokalnie: emulator) za portem IdentityPort.

Logika uprawnień nie zależy od SDK Firebase: dostaje tylko `uid` i `tid`.
Zamiana na Cognito lub Keycloak oznacza zmianę tej jednej klasy.
"""
import logging
import os
import time
from dataclasses import dataclass

import firebase_admin
from firebase_admin import auth as fb_auth

from app.config import settings

log = logging.getLogger("vaglio.auth")
# Stan unieważnienia sesji na osobę: (kiedy pobrano, tokeny ważne od [s], konto wyłączone)
REVOCATION_TTL = 60.0
_revocations: dict[str, tuple[float, float, bool]] = {}


@dataclass
class Identity:
    uid: str
    tenant_id: str | None
    email: str | None
    # Drugi składnik użyty przy logowaniu (Firebase: firebase.sign_in_second_factor, np. "totp")
    second_factor: str | None = None


class IdentityError(Exception):
    pass


# Konto zespołu VAGLIO z dostępem do panelu operatora (rola vaglio-admin): claim bez `tid`, więc API aplikacji
# go odrzuca (app/deps.py: no_tenant), a API panelu wymaga go razem z TOTP (app/platform_api.py).
PLATFORM_CLAIM = "vaglio_admin"


class FirebaseIdentity:
    def __init__(self) -> None:
        # SDK przełącza się w tryb emulatora wyłącznie po zmiennej środowiskowej i wtedy nie sprawdza
        # podpisu tokenu. Poza APP_ENV=local/test taka konfiguracja nie może wystartować.
        self.emulator = bool(os.environ.get("FIREBASE_AUTH_EMULATOR_HOST"))
        if self.emulator and not settings.is_dev:
            raise RuntimeError("Emulator Firebase Auth jest dozwolony tylko przy APP_ENV=local/test")
        if not firebase_admin._apps:
            firebase_admin.initialize_app(options={"projectId": settings.firebase_project_id})

    def verify(self, token: str) -> Identity:
        try:
            claims = fb_auth.verify_id_token(token)
        except Exception as exc:  # token wygasły, podrobiony lub z innego projektu
            raise IdentityError(str(exc)) from exc
        # W trybie emulatora SDK nie sprawdza też wygaśnięcia, więc robimy to sami
        if self.emulator and float(claims.get("exp", 0)) < time.time():
            raise IdentityError("token expired")
        self._check_not_revoked(claims)
        fb = claims.get("firebase") or {}
        return Identity(uid=claims["uid"], tenant_id=claims.get("tid"), email=claims.get("email"),
                        second_factor=fb.get("sign_in_second_factor"))

    def _check_not_revoked(self, claims: dict) -> None:
        """Token wydany przed unieważnieniem sesji (reset hasła, zmiana drugiego składnika, wyłączenie konta) nie
        działa do końca swojej godziny. Stan konta pobieramy z Firebase najwyżej raz na REVOCATION_TTL sekund
        na osobę. Gdy Firebase chwilowo nie odpowiada, zostaje ostatni znany stan (albo sam podpis tokenu):
        awaria Google nie wylogowuje wszystkich, a unieważnienie zaczyna działać po powrocie usługi."""
        uid = claims["uid"]
        now = time.time()
        cached = _revocations.get(uid)
        if cached is None or now - cached[0] > REVOCATION_TTL:
            try:
                user = fb_auth.get_user(uid)
                cached = (now, (user.tokens_valid_after_timestamp or 0) / 1000, bool(user.disabled))
            except fb_auth.UserNotFoundError:
                raise IdentityError("user not found") from None
            except Exception:
                log.warning("stan konta w Firebase niedostępny: sprawdzenie unieważnienia pominięte")
                cached = cached or (now, 0.0, False)
            if len(_revocations) > 10_000:
                _revocations.clear()
            _revocations[uid] = cached
        _, valid_after, disabled = cached
        if disabled or float(claims.get("auth_time", 0)) < valid_after:
            raise IdentityError("token revoked")

    # Operacje administracyjne (zakładanie kont przez zaproszenie)
    def ensure_user(self, uid: str, email: str, password: str, display_name: str, tenant_id: str) -> None:
        try:
            fb_auth.get_user(uid)
        except fb_auth.UserNotFoundError:
            fb_auth.create_user(uid=uid, email=email, password=password, display_name=display_name,
                                email_verified=True)
        # W tokenie tylko identyfikator dzierżawcy; role i uprawnienia są w bazie
        fb_auth.set_custom_user_claims(uid, {"tid": tenant_id})

    def create_invited(self, email: str, display_name: str, tenant_id: str) -> str:
        """Konto bez hasła: hasło ustawia osoba zaproszona linkiem z wiadomości. Zwraca uid."""
        try:
            user = fb_auth.create_user(email=email, display_name=display_name, email_verified=True)
        except fb_auth.EmailAlreadyExistsError:
            raise IdentityError("email_taken") from None
        fb_auth.set_custom_user_claims(user.uid, {"tid": tenant_id})
        return user.uid

    def password_code(self, email: str) -> str | None:
        """Jednorazowy kod ustawienia hasła (Firebase oobCode, ważny godzinę). None, gdy konta nie ma."""
        from urllib.parse import parse_qs, urlparse

        try:
            link = fb_auth.generate_password_reset_link(email)
        except fb_auth.UserNotFoundError:
            return None
        except ValueError:  # adres w złym formacie
            return None
        return (parse_qs(urlparse(link).query).get("oobCode") or [None])[0]

    def set_disabled(self, uid: str, disabled: bool) -> None:
        fb_auth.update_user(uid, disabled=disabled)
        if disabled:
            fb_auth.revoke_refresh_tokens(uid)

    def delete_user(self, uid: str) -> None:
        fb_auth.delete_user(uid)

    # Konta zespołu VAGLIO (panel operatora)
    def verify_claims(self, token: str, check_revoked: bool = False) -> dict:
        """Wszystkie claimy tokenu; check_revoked odrzuca też konta wyłączone i tokeny unieważnione."""
        try:
            return fb_auth.verify_id_token(token, check_revoked=check_revoked)
        except Exception as exc:
            raise IdentityError(str(exc)) from exc

    def account_claims(self, email: str) -> dict | None:
        """Claimy konta o tym adresie (z polami uid i disabled) albo None, gdy konta nie ma."""
        try:
            user = fb_auth.get_user_by_email(email)
        except fb_auth.UserNotFoundError:
            return None
        return {**(user.custom_claims or {}), "uid": user.uid, "disabled": user.disabled}

    def ensure_platform_admin(self, email: str, display_name: str) -> tuple[str, bool]:
        """Konto z rolą vaglio-admin (bez hasła przy zakładaniu). Konto klienta (z tid) nie może jej dostać.
        Zwraca (uid, czy założone teraz)."""
        try:
            user = fb_auth.get_user_by_email(email)
            created = False
        except fb_auth.UserNotFoundError:
            user = fb_auth.create_user(email=email, display_name=display_name, email_verified=True)
            created = True
        if (user.custom_claims or {}).get("tid"):
            raise IdentityError("client_account")
        fb_auth.set_custom_user_claims(user.uid, {PLATFORM_CLAIM: True})
        if user.disabled:
            fb_auth.update_user(user.uid, disabled=False)
        return user.uid, created

    def revoke_platform_admin(self, email: str) -> bool:
        """Odbiera rolę, wyłącza konto i unieważnia sesje. False, gdy konta nie ma albo nie ma roli."""
        try:
            user = fb_auth.get_user_by_email(email)
        except fb_auth.UserNotFoundError:
            return False
        if not (user.custom_claims or {}).get(PLATFORM_CLAIM):
            return False
        fb_auth.set_custom_user_claims(user.uid, None)
        fb_auth.update_user(user.uid, disabled=True)
        fb_auth.revoke_refresh_tokens(user.uid)
        return True


_identity: FirebaseIdentity | None = None


def identity() -> FirebaseIdentity:
    global _identity
    if _identity is None:
        _identity = FirebaseIdentity()
    return _identity
