"""Publiczne endpointy (bez logowania): link do ustawienia nowego hasła i opublikowana treść bazy wiedzy."""
import hashlib
import logging
import re
import time
from collections import defaultdict, deque

from fastapi import APIRouter, BackgroundTasks, Request
from pydantic import Field

from app import mail
from app.schemas import BaseModel
from app.db import SessionLocal
from app.deps import ApiError

router = APIRouter(prefix="/public", tags=["public"])

_hits: dict[str, deque] = defaultdict(deque)
LIMIT, WINDOW = 5, 600  # najwyżej 5 żądań z jednego adresu w 10 minut
MAX_TRACKED = 10_000    # górna granica pamięci licznika (pierwsza linia obrony to limit_req w nginx)
EMAIL = re.compile(r"^[^@\s]+@[^@\s.]+(?:\.[^@\s.]+)+$")

# Niezależnie od IP (wiele adresów IPv6, botnet): liczniki godzinowe dla całego serwisu (_under_global_cap)
_global_alerted: dict[str, float] = {}
log = logging.getLogger("vaglio.public")


def _rate_limit(request: Request) -> float:
    """Limit żądań publicznych z jednego adresu IP. Zwraca bieżący czas monotoniczny."""
    # Adres klienta z X-Forwarded-For ustawianego przez nginx (uvicorn --proxy-headers, entrypoint.sh)
    ip = request.client.host if request.client else "unknown"
    now = time.monotonic()
    if len(_hits) > MAX_TRACKED:
        for key in [k for k, v in _hits.items() if not v or now - v[-1] > WINDOW]:
            del _hits[key]
    q = _hits[ip]
    while q and now - q[0] > WINDOW:
        q.popleft()
    if len(q) >= LIMIT:
        raise ApiError(429, "too_many_requests")
    q.append(now)
    return now


def _under_global_cap(times: deque, limit: int, now: float, name: str) -> bool:
    """Licznik godzinowy dla całego serwisu. Po przekroczeniu zgłasza sygnał do logu i Sentry raz na godzinę."""
    while times and now - times[0] > 3600:
        times.popleft()
    if len(times) >= limit:
        if now - _global_alerted.get(name, float("-inf")) > 3600:
            _global_alerted[name] = now
            log.warning("globalny limit formularza wyczerpany: %s (%s/h)", name, limit)
            try:
                import sentry_sdk
                sentry_sdk.capture_message(f"public form global cap reached: {name}", level="warning")
            except ImportError:
                pass
        return False
    times.append(now)
    return True


class PasswordResetIn(BaseModel):
    email: str = Field(max_length=200)
    lang: str = "pl"


# Reset hasła: najwyżej RESET_PER_ADDRESS linków na adres w godzinie (licznik skrótów adresów w pamięci procesu).
# RESET_GLOBAL liczy wiadomości faktycznie wysłane, czyli tylko dla istniejących kont: zgadywane adresy nie
# zużywają limitu prawdziwym użytkownikom. RESET_LOOKUPS to osobny, wyższy pułap sprawdzeń kont w Firebase.
RESET_PER_ADDRESS, RESET_GLOBAL, RESET_LOOKUPS = 3, 60, 600
_resets: dict[str, deque] = defaultdict(deque)
_reset_times: deque = deque()
_reset_lookups: deque = deque()


def _send_reset(email: str, lang: str) -> None:
    from app import accounts
    from app.auth import PLATFORM_CLAIM, FirebaseIdentity, identity

    ident = identity()
    if not isinstance(ident, FirebaseIdentity):
        return
    try:
        # Konto zespołu VAGLIO (panel operatora) ustawia hasło w panelu, nie w aplikacji
        info = ident.account_claims(email)
        if info and info.get(PLATFORM_CLAIM):
            return
        code = ident.password_code(email)
    except Exception:  # konto wyłączone albo błąd Firebase: odpowiedź i tak jest ta sama
        log.warning("reset hasła: nie wygenerowano linku")
        return
    if code and _under_global_cap(_reset_times, RESET_GLOBAL, time.monotonic(), "password_reset"):
        mail.send(mail.password_reset(to=email, link=accounts.onboarding_link(code, lang, mode="reset"), lang=lang))


@router.post("/password-reset")
def password_reset(body: PasswordResetIn, request: Request, background: BackgroundTasks):
    """Zawsze ta sama odpowiedź, żeby nie dało się sprawdzić, czy konto istnieje."""
    now = _rate_limit(request)
    email = body.email.strip().lower()
    lang = "en" if body.lang == "en" else "pl"
    if EMAIL.match(email):
        key = hashlib.sha256(email.encode()).hexdigest()
        # Najpierw porządki (wpisy starsze niż godzina), potem licznik adresu: inaczej nowy adres mógłby
        # trafić do licznika, który porządki właśnie usunęły, i nie byłby liczony wcale
        if len(_resets) > MAX_TRACKED:
            for k in [k for k, v in _resets.items() if not v or now - v[-1] > 3600]:
                del _resets[k]
        q = _resets[key]
        while q and now - q[0] > 3600:
            q.popleft()
        # Limit dla adresu i pułap sprawdzeń dla całego serwisu (wiele adresów IPv6, botnet); odpowiedź zawsze
        # ta sama. Limit wysłanych wiadomości liczy _send_reset, dopiero gdy konto istnieje.
        if len(q) < RESET_PER_ADDRESS and _under_global_cap(_reset_lookups, RESET_LOOKUPS, now, "password_reset_lookup"):
            q.append(now)
            background.add_task(_send_reset, email, lang)
    return {"ok": True}


# --- Baza wiedzy (CMS w panelu operatora, docs/KB-CMS.md) -------------------------------------------
# Opublikowana treść dla budowy strony produktu (docs/KB-CMS.md). Rola vaglio_app czyta tylko widoki
# kb_public_article i kb_public_redirect (migracja 0017): bez wersji roboczych, historii i autorów zmian.
KB_TTL = 30
_kb_cache: dict = {"at": float("-inf"), "payload": None, "etag": None}


@router.get("/kb")
def knowledge_base(request: Request):
    from fastapi.responses import JSONResponse, Response
    from sqlalchemy import text

    from app import kb

    now = time.monotonic()
    if _kb_cache["payload"] is None or now - _kb_cache["at"] > KB_TTL:
        with SessionLocal() as db:
            articles = db.execute(text("SELECT key, published, published_at FROM kb_public_article")).all()
            redirects = db.execute(text("SELECT lang, from_slug, key FROM kb_public_redirect")).all()
        payload = kb.public_payload([tuple(r) for r in articles], [tuple(r) for r in redirects])
        _kb_cache.update(at=now, payload=payload, etag=kb.etag(payload))
    headers = {"ETag": _kb_cache["etag"], "Cache-Control": f"public, max-age={KB_TTL}"}
    if request.headers.get("if-none-match") == _kb_cache["etag"]:
        return Response(status_code=304, headers=headers)
    return JSONResponse(_kb_cache["payload"], headers=headers)
