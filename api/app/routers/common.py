"""Wspólne funkcje routerów: osoby, numeracja, zakres."""
import re
import threading
import time
import uuid
from collections import deque
from datetime import date

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session, object_session

from app.authz import Forbidden
from app.deps import ApiError
from app.models import Principal, SystemRelation


TODAY_KEY = "today"  # app/db.py czyści go na początku każdej transakcji


def person(p: Principal | None) -> dict | None:
    if p is None:
        return None
    return {"id": str(p.id), "name": p.display_name, "role": p.role, "line": p.line,
            "capabilities": p.capabilities or [], "job_title": p.job_title}


def people_map(db: Session) -> dict[uuid.UUID, Principal]:
    return {p.id: p for p in db.scalars(select(Principal))}


def next_ref(db: Session, model, prefix: str, width: int = 4) -> str:
    """Kolejny numer w dzierżawcy, np. R-0007. Unikalność gwarantuje ograniczenie (tenant_id, ref).

    Blokada doradcza do końca transakcji szereguje równoczesne nadawanie numerów w tym samym dzierżawcy,
    więc dwuklik nie kończy się naruszeniem ograniczenia (błąd 500).
    """
    db.execute(text("SELECT pg_advisory_xact_lock(hashtextextended("
                    "coalesce(current_setting('app.tenant_id', true), '') || :key, 0))"),
               {"key": f":{model.__tablename__}:{prefix}"})
    refs = db.scalars(select(model.ref).where(model.ref.like(f"{prefix}%")))
    best = 0
    for r in refs:
        m = re.search(r"(\d+)$", r)
        if m:
            best = max(best, int(m.group(1)))
    return f"{prefix}{best + 1:0{width}d}"


def relations_of_system(db: Session, system_id: uuid.UUID) -> list[SystemRelation]:
    return list(db.scalars(select(SystemRelation).where(SystemRelation.system_id == system_id)))


def owner_of(db: Session, system_id: uuid.UUID) -> uuid.UUID | None:
    return db.scalar(
        select(SystemRelation.principal_id).where(
            SystemRelation.system_id == system_id, SystemRelation.kind == "owner_of"
        ).limit(1)
    )


def get_or_404(db: Session, model, object_id: uuid.UUID, code: str = "not_found"):
    obj = db.get(model, object_id)
    if obj is None:
        raise ApiError(404, code)
    return obj


def require_visible(db: Session, model, object_id, active: bool = False) -> None:
    """Identyfikator z żądania musi wskazywać rekord tej organizacji. Klucz obcy tego nie sprawdza, bo pomija RLS:
    bez tej kontroli przeszedłby identyfikator rekordu innej organizacji (wiszące powiązanie)."""
    if object_id is None:
        return
    obj = db.get(model, object_id)
    if obj is None or (active and not obj.active):
        raise ApiError(422, "invalid_reference")


_throttle_hits: dict[tuple, deque] = {}
_throttle_lock = threading.Lock()
THROTTLE_TRACKED = 10_000


def throttle(key: tuple, limit: int, window: float) -> None:
    """Najwyżej `limit` operacji na `key` w oknie `window` sekund (licznik w pamięci procesu), potem 429."""
    now = time.monotonic()
    with _throttle_lock:
        if len(_throttle_hits) > THROTTLE_TRACKED:
            for k in [k for k, v in _throttle_hits.items() if not v or now - v[-1] > 3600]:
                del _throttle_hits[k]
        q = _throttle_hits.setdefault(key, deque())
        while q and now - q[0] > window:
            q.popleft()
        if len(q) >= limit:
            raise ApiError(429, "too_many_requests")
        q.append(now)


def get_locked(db, model, obj_id, code: str = "not_found"):
    """Rekord z blokadą wiersza (SELECT ... FOR UPDATE), odczytany na nowo. Dla operacji, które najpierw sprawdzają
    stan (status, dotychczasowe podpisy i zatwierdzenia), a potem go zmieniają: równoległe żądanie czeka na pierwsze
    i sprawdza już jego wynik, więc reguł rozdziału obowiązków nie da się obejść dwoma żądaniami naraz."""
    obj = get_or_404(db, model, obj_id, code)
    db.refresh(obj, with_for_update=True)
    return obj


def check_version(obj, version: int) -> None:
    """Optymistyczna blokada rekordu. Wiersz jest blokowany (SELECT ... FOR UPDATE) i odczytywany na nowo, zanim
    porównamy wersję: drugi równoczesny zapis czeka na pierwszy i dostaje 409 zamiast go nadpisać."""
    db = object_session(obj)
    if db is not None:
        db.refresh(obj, with_for_update=True)
    if obj.version != version:
        raise ApiError(409, "version_conflict")


def ensure(condition: bool, code: str, object_type: str | None = None, object_id=None) -> None:
    if not condition:
        raise Forbidden(code, object_type, object_id)


def today(src) -> date:
    """Dzisiejsza data w strefie czasowej organizacji. `src` to sesja albo obiekt z sesji.

    Sesja dzierżawcy ustawia strefę organizacji w PostgreSQL (app/db.py), więc CURRENT_DATE w bazie i ta funkcja
    dają ten sam dzień. Wynik jest zapamiętany do końca transakcji."""
    db = src if isinstance(src, Session) else object_session(src)
    cached = db.info.get(TODAY_KEY)
    if cached is None:
        cached = db.scalar(select(func.current_date()))
        db.info[TODAY_KEY] = cached
    return cached


def iso(value):
    return value.isoformat() if value else None


def count(db: Session, stmt) -> int:
    return db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
