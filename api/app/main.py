from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
import json
import threading
import time

from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response
from starlette.concurrency import run_in_threadpool
from sqlalchemy.exc import DataError, IntegrityError

from app.authz import Forbidden
from app.config import settings
from app.db import tenant_session
from app.ledger import audit
from app.routers import admin, changes, onboarding, public, dashboard, exceptions, impact, incidents, me, monitoring, risks, systems, validations, vendors


def _scrub_event(event, _hint):
    """before_send dla Sentry: usuwa dane osobowe i sekrety ze zdarzenia przed wysłaniem."""
    req = event.get("request") or {}
    req.pop("cookies", None)
    req.pop("data", None)
    req.pop("query_string", None)
    headers = req.get("headers") or {}
    for h in list(headers):
        if h.lower() in ("authorization", "cookie", "x-api-key", "x-integration-key", "x-forwarded-for",
                         "cf-connecting-ip", "x-real-ip"):
            headers[h] = "[Filtered]"
    # Niezależnie od opcji SDK (nazwy zmieniają się między wersjami): bez użytkownika, zmiennych w ramkach
    # i danych okruszków (mogą zawierać zapytania SQL z parametrami)
    event.pop("user", None)
    for exc in (event.get("exception") or {}).get("values") or []:
        for frame in (exc.get("stacktrace") or {}).get("frames") or []:
            frame.pop("vars", None)
    crumbs = event.get("breadcrumbs") or {}
    for crumb in (crumbs.get("values") if isinstance(crumbs, dict) else crumbs) or []:
        crumb.pop("data", None)
    return event


def _init_sentry() -> None:
    """Błędy i próbka śladów do Sentry. Bez danych osobowych, nagłówków autoryzacji i treści żądań."""
    if not settings.sentry_dsn:
        return
    import sentry_sdk

    sentry_sdk.init(
        dsn=settings.sentry_dsn,
        environment=settings.sentry_environment,
        release=settings.release,
        # SDK 3: bez danych użytkownika, treści żądań i zapytań SQL. Zmienne lokalne w ramkach mogą zawierać
        # e-maile, tokeny i treść zgłoszeń, więc też ich nie wysyłamy
        data_collection={"user_info": False, "http_bodies": [], "stack_frame_variables": False,
                         "database_query_data": False},
        max_request_body_size="never",
        traces_sample_rate=settings.sentry_traces_sample_rate,
        before_send=_scrub_event,
    )


_init_sentry()

# Dokumentacja API tylko w środowisku lokalnym i testowym
app = FastAPI(title="VAGLIO API", version="0.1.0",
              docs_url="/docs" if settings.is_dev else None,
              openapi_url="/openapi.json" if settings.is_dev else None,
              redoc_url=None)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip() for o in settings.cors_origins.split(",") if o.strip()],
    allow_methods=["*"],
    allow_headers=["Authorization", "Content-Type", "Accept-Language"],
)


# Odmowy w dzienniku audytu: najwyżej DENY_LIMIT wpisów na osobę w oknie DENY_WINDOW sekund. Każdy wpis to rekord
# łańcucha i nieusuwalna kotwica, więc pętla zabronionych żądań nie może ich mnożyć bez końca. Pominięte odmowy
# nie giną: ich liczbę niesie następny zapisany wpis tej osoby (pole `suppressed`).
DENY_LIMIT, DENY_WINDOW, DENY_TRACKED = 10, 60.0, 10_000
_denials: dict[tuple, list] = {}
_denials_lock = threading.Lock()


def _deny_slot(tenant_id, actor_id, now: float | None = None) -> int | None:
    """Liczba odmów pominiętych od ostatniego wpisu, jeśli tę odmowę zapisujemy; None, jeśli ją pomijamy."""
    now = time.monotonic() if now is None else now
    key = (tenant_id, actor_id)
    with _denials_lock:
        if len(_denials) > DENY_TRACKED:
            for k in [k for k, v in _denials.items() if now - v[0] > DENY_WINDOW and not v[2]]:
                del _denials[k]
        start, count, suppressed = _denials.get(key, (now, 0, 0))
        if now - start > DENY_WINDOW:
            start, count = now, 0
        if count >= DENY_LIMIT:
            _denials[key] = [start, count, suppressed + 1]
            return None
        _denials[key] = [start, count + 1, 0]
        return suppressed


def _record_denial(tenant_id, actor_id, exc: Forbidden, path: str, method: str) -> None:
    suppressed = _deny_slot(tenant_id, actor_id)
    if suppressed is None:
        return
    detail = {"path": path[:200], "method": method}
    if suppressed:
        detail["suppressed"] = suppressed
    db = tenant_session(tenant_id)
    try:
        audit(db, tenant_id, actor_id, f"deny.{exc.code}", exc.object_type, exc.object_id, "deny", detail)
        db.commit()
    finally:
        db.close()


@app.exception_handler(Forbidden)
async def forbidden_handler(request: Request, exc: Forbidden):
    """Każda odmowa trafia do dziennika audytu (w osobnej transakcji, bo główna jest wycofywana).
    Zapis jest synchroniczny (baza, blokada łańcucha), więc idzie do puli wątków: nie wstrzymuje pętli zdarzeń."""
    ids = getattr(request.state, "audit_ids", None)
    if ids is not None:
        tenant_id, actor_id = ids
        # Szablon trasy (/v1/risks/{risk_id}) zamiast surowej ścieżki: wpis nie niesie dowolnego tekstu z adresu
        route = getattr(request, "scope", {}).get("route")
        path = getattr(route, "path", None) or request.url.path
        await run_in_threadpool(_record_denial, tenant_id, actor_id, exc, path, request.method)
    return JSONResponse(status_code=403, content={"detail": {"code": exc.code, "params": {}}})


# Kody SQLSTATE naruszeń spójności (PostgreSQL). Tylko unikalność oznacza wyścig równoczesnych żądań;
# pozostałe to błędne dane w żądaniu, których walidacja nie wyłapała.
INTEGRITY_CODES = {
    "23505": (409, "concurrent_change"),     # unique_violation
    "23503": (422, "invalid_reference"),     # foreign_key_violation: wskazany rekord nie istnieje
    "23502": (422, "field_required"),        # not_null_violation
    "23514": (422, "validation_failed"),     # check_violation: wartość spoza dozwolonych
}


@app.exception_handler(IntegrityError)
async def integrity_handler(request: Request, exc: IntegrityError):
    """Naruszenie spójności bazy: 409 przy wyścigu (unikalność), 422 przy błędnych danych. Nigdy 500."""
    status, code = INTEGRITY_CODES.get(getattr(exc.orig, "sqlstate", None), (422, "validation_failed"))
    return JSONResponse(status_code=status, content={"detail": {"code": code, "params": {}}})


def _printable(value):
    """Tekst z żądania w treści odpowiedzi: samotny surogat UTF-16 nie ma zapisu w UTF-8, więc go zastępujemy."""
    return value.encode("utf-8", "replace").decode("utf-8") if isinstance(value, str) else value


def _invalid() -> JSONResponse:
    return JSONResponse(status_code=422, content={"detail": {"code": "validation_failed", "params": {}}})


@app.exception_handler(RequestValidationError)
async def validation_handler(request: Request, exc: RequestValidationError):
    """422 z rodzajem, miejscem i opisem błędu, bez pola `input`: odpowiedź nie odsyła treści żądania
    (mogła zawierać dane osobowe), a tekst z samotnym surogatem nie wywraca kodowania odpowiedzi."""
    return JSONResponse(status_code=422, content={"detail": [
        {"type": e.get("type"), "loc": [_printable(part) for part in e.get("loc", ())], "msg": _printable(e.get("msg"))}
        for e in exc.errors()]})


@app.exception_handler(DataError)
async def data_error_handler(request: Request, exc: DataError):
    """Wartość, której baza nie przyjmie (bajt NUL w tekście, tekst dłuższy niż kolumna, liczba spoza zakresu):
    błąd danych wejściowych, a nie błąd serwera. Transakcję wycofuje zależność sesji."""
    return _invalid()


@app.exception_handler(UnicodeEncodeError)
async def unicode_handler(request: Request, exc: UnicodeEncodeError):
    """Tekst z samotnym surogatem UTF-16, który przeszedł walidację pól: nie da się go zapisać ani odesłać."""
    return _invalid()


def _strip_write_flags(node):
    """Tryb tylko do odczytu: każda flaga akcji w słownikach „can” na false (zostają tylko uprawnienia odczytu read_*).
    Strony ukrywają przyciski po tych flagach, więc interfejs nie pokazuje żadnej akcji zapisu."""
    if isinstance(node, dict):
        for key, value in node.items():
            if key == "can" and isinstance(value, dict):
                node[key] = {k: (v if k.startswith("read_") else False) if isinstance(v, bool) else _strip_write_flags(v)
                             for k, v in value.items()}
            else:
                _strip_write_flags(value)
    elif isinstance(node, list):
        for item in node:
            _strip_write_flags(item)
    return node


def _needs_read_only_flags(request: Request) -> bool:
    license_state = getattr(request.state, "license", None)
    return bool(license_state and license_state.read_only)


if settings.enforce_license:
    # Licencja zawieszona lub ograniczona (app/license.py): odpowiedzi bez flag akcji zapisu
    @app.middleware("http")
    async def license_read_only_flags(request: Request, call_next):
        response = await call_next(request)
        if (not request.url.path.startswith("/v1/") or request.url.path == "/v1/me"
                or not _needs_read_only_flags(request)
                or "application/json" not in response.headers.get("content-type", "")):
            return response
        body = b"".join([chunk async for chunk in response.body_iterator])
        try:
            data = _strip_write_flags(json.loads(body))
        except ValueError:
            data = None
        headers = {k: v for k, v in response.headers.items() if k.lower() != "content-length"}
        content = body if data is None else json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode()
        return Response(content=content, status_code=response.status_code, headers=headers, media_type="application/json")


@app.middleware("http")
async def no_store(request: Request, call_next):
    response = await call_next(request)
    if request.url.path.startswith("/v1/"):
        response.headers["Cache-Control"] = "no-store"
    return response


for module in (me, dashboard, systems, vendors, risks, validations, exceptions, monitoring, incidents, changes, impact, public, admin):
    app.include_router(module.router)
# Wejście dla kont serwisowych narzędzi monitoringu (klucz integracji zamiast tokenu użytkownika)
app.include_router(monitoring.integration)
# Pierwsze logowanie administratora (dane organizacji)
app.include_router(onboarding.router)


@app.get("/health")
def health():
    return {"status": "ok"}
