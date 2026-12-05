"""Hasło roli bazy panelu zespołu VAGLIO (vaglio_platform), ustawiane przez zadanie migracji.

Rola powstaje w migracji 0013 bez logowania. Na serwerze aplikacji zadanie migracji dostaje
VAGLIO_PLATFORM_PASSWORD i włącza logowanie z tym hasłem. Bez zmiennej (landing, lokalnie) rola zostaje NOLOGIN.
"""
import base64
import hashlib
import hmac
import os

from sqlalchemy import text

from app.db import owner_session


def scram_verifier(password: str, iterations: int = 4096) -> str:
    """Weryfikator SCRAM-SHA-256 liczony po stronie klienta: hasło jawne nie trafia do bazy ani jej logów."""
    salt = os.urandom(16)
    salted = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, iterations)
    client_key = hmac.new(salted, b"Client Key", hashlib.sha256).digest()
    server_key = hmac.new(salted, b"Server Key", hashlib.sha256).digest()
    b64 = lambda b: base64.b64encode(b).decode()
    return f"SCRAM-SHA-256${iterations}:{b64(salt)}${b64(hashlib.sha256(client_key).digest())}:{b64(server_key)}"


def main() -> None:
    password = os.environ.get("VAGLIO_PLATFORM_PASSWORD")
    if not password:
        # Usunięcie zmiennej ma faktycznie odebrać dostęp: rola traci logowanie i dotychczasowe hasło
        with owner_session() as db:
            if db.execute(text("SELECT 1 FROM pg_roles WHERE rolname = 'vaglio_platform'")).scalar():
                db.execute(text("ALTER ROLE vaglio_platform NOLOGIN PASSWORD NULL"))
                db.commit()
        print("[dbroles] bez VAGLIO_PLATFORM_PASSWORD: rola vaglio_platform bez logowania")
        return
    if len(password) < 24:
        raise SystemExit("[dbroles] VAGLIO_PLATFORM_PASSWORD: min. 24 znaki")
    with owner_session() as db:
        # ALTER ROLE nie przyjmuje parametrów. Weryfikator zawiera tylko znaki base64, '$' i ':', ale i tak
        # przechodzi przez quote_literal.
        literal = db.execute(text("SELECT quote_literal(:p)"), {"p": scram_verifier(password)}).scalar_one()
        # Bez text(): dwukropki weryfikatora wyglądałyby jak parametry SQLAlchemy
        db.connection().exec_driver_sql(f"ALTER ROLE vaglio_platform LOGIN PASSWORD {literal}")
        db.commit()
    print("[dbroles] rola vaglio_platform: logowanie włączone")


if __name__ == "__main__":
    main()
