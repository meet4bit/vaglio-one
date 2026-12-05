"""Monitoring po wdrożeniu (M8): codzienne kontrole jakości, dryfu i kanarków względem progów.

Progi i nowe kontrole ustala walidator 2. linii albo bezpieczeństwo. Wyniki dzienne (S6 z raportu):
- narzędzie monitoringu przez klucz integracji (konto serwisowe), który wydaje 2. linia albo bezpieczeństwo,
- ręcznie tylko walidator 2. linii; oceniany zespół AI nie wpisuje już wyników sam,
- konfigurację, klucze i ręczne wyniki systemu obejmuje SOD-01: osoba z 2. linii powiązana z systemem
  (właściciel, twórca, doradca, rejestrujący) nie robi tego dla „swojego” systemu.
Każdy wynik ma zapisane źródło i jest tak oznaczony w interfejsie.
"""
import hashlib
import hmac
import secrets
import uuid
from datetime import UTC, date, datetime, timedelta

from fastapi import APIRouter, Depends, Header
from pydantic import Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import authz, stats
from app import license as lic
from app.schemas import BaseModel
from app.config import settings
from app.db import tenant_session
from app.deps import ApiError, Ctx, get_ctx
from app.ledger import audit
from app.models import AISystem, Incident, IntegrationKey, Monitor, MonitorSample
from app.routers.common import ensure, get_or_404, iso, people_map, person, today

router = APIRouter(prefix="/v1/monitoring", tags=["monitoring"])


class MonitorIn(BaseModel):
    system_id: uuid.UUID
    kind: str = Field(pattern="^(online_eval|drift|canary)$")
    template_code: str | None = None
    name: str = Field(min_length=3, max_length=200)
    direction: str = Field(pattern="^(higher|lower|zero)$")
    threshold: float = Field(ge=0, le=1)
    sample_rate: float | None = Field(default=None, ge=0, le=1)


class MonitorPatch(BaseModel):
    threshold: float | None = Field(default=None, ge=0, le=1)
    active: bool | None = None


class SampleIn(BaseModel):
    n: int = Field(ge=1, le=10_000_000)
    successes: int = Field(ge=0)
    day: date | None = None


class KeyIn(BaseModel):
    system_id: uuid.UUID
    name: str = Field(min_length=3, max_length=120)


def _may_configure(me) -> bool:
    """Rola pozwalająca konfigurować monitoring w ogóle (bez oceny niezależności od systemu)."""
    return authz.is_l2(me) and (authz.has(me, "validator") or (me.role == "manager" and authz.has(me, "security")))


def independent(db: Session, me, system_id) -> bool:
    """SOD-01: osoba powiązana z systemem (twórca, właściciel, doradca, rejestrujący) nie jest niezależna."""
    return not (authz.relations_to(db, me, system_id) & set(authz.SOD01_KINDS))


def can_configure(db: Session, me, system_id) -> bool:
    """Progi, kontrole i klucze integracji systemu ustala tylko niezależna 2. linia."""
    return _may_configure(me) and independent(db, me, system_id)


def _may_feed(me) -> bool:
    return authz.is_l2(me) and authz.has(me, "validator")


def can_feed_manual(db: Session, me, system_id) -> bool:
    """Ręczny wpis wyniku: tylko niezależny walidator 2. linii. Oceniany zespół podłącza integrację."""
    return _may_feed(me) and independent(db, me, system_id)


SOURCES = ("integration", "manual", "simulation", "legacy")


def _source(x: MonitorSample) -> str:
    """Wyniki sprzed migracji 0009 mają source='manual' bez autora: pokazujemy je jako nieoznaczone,
    bo mógł je wpisać także oceniany zespół (rekordów tylko do dopisywania nie poprawiamy)."""
    if x.source == "manual" and x.recorded_by is None:
        return "legacy"
    return x.source


def _monitor_out(ctx: Ctx, m: Monitor, s: AISystem, samples: list[MonitorSample], open_incident) -> dict:
    last = samples[-1] if samples else None
    return {
        "id": str(m.id), "kind": m.kind, "template_code": m.template_code, "name": m.name,
        "direction": m.direction, "threshold": m.threshold, "sample_rate": m.sample_rate, "active": m.active,
        "system": {"id": str(s.id), "ref": s.ref, "name": s.name, "ai_act_class": s.ai_act_class},
        "status": last.outcome if last else None,
        "last": {"day": iso(last.day), "n": last.n, "estimate": last.estimate, "ci_low": last.ci_low,
                 "ci_high": last.ci_high, "source": _source(last)} if last else None,
        "breaches_7d": sum(1 for x in samples[-7:] if x.outcome == "fail"),
        "series": [{"day": iso(x.day), "estimate": x.estimate, "ci_low": x.ci_low, "ci_high": x.ci_high,
                    "outcome": x.outcome, "source": _source(x)} for x in samples[-30:]],
        # ile z ostatnich 30 wyników przyszło z integracji, a ile wpisano ręcznie (albo zasymulowano poza aplikacją)
        "sources_30d": {src: sum(1 for x in samples[-30:] if _source(x) == src) for src in SOURCES},
        "open_incident": {"id": str(open_incident.id), "ref": open_incident.ref} if open_incident else None,
        "can": {"configure": can_configure(ctx.db, ctx.me, s.id), "feed_manual": can_feed_manual(ctx.db, ctx.me, s.id)},
    }


@router.get("")
def list_monitors(ctx: Ctx = Depends(get_ctx), system_id: uuid.UUID | None = None):
    ensure(not authz.is_admin(ctx.me), "admin_no_content")
    stmt = select(Monitor).order_by(Monitor.created_at)
    scope = authz.scoped_system_ids(ctx.db, ctx.me)
    if scope is not None:
        stmt = stmt.where(Monitor.system_id.in_(scope))
    if system_id:
        stmt = stmt.where(Monitor.system_id == system_id)
    monitors = list(ctx.db.scalars(stmt))
    systems = {s.id: s for s in ctx.db.scalars(select(AISystem))}
    samples: dict = {}
    for x in ctx.db.scalars(select(MonitorSample).where(MonitorSample.monitor_id.in_([m.id for m in monitors]))
                            .order_by(MonitorSample.day)):
        samples.setdefault(x.monitor_id, []).append(x)
    incidents = {i.monitor_id: i for i in ctx.db.scalars(select(Incident).where(
        Incident.monitor_id.is_not(None), Incident.status != "closed"))}
    return {
        "monitors": [_monitor_out(ctx, m, systems[m.system_id], samples.get(m.id, []), incidents.get(m.id))
                     for m in monitors],
        "can_configure": _may_configure(ctx.me),
    }


@router.post("")
def create_monitor(body: MonitorIn, ctx: Ctx = Depends(get_ctx)):
    ensure(_may_configure(ctx.me), "monitor_config_required")
    s = get_or_404(ctx.db, AISystem, body.system_id)
    authz.require_independent(ctx.db, ctx.me, s.id)
    if s.lifecycle_status == "retired":
        raise ApiError(409, "system_retired")
    m = Monitor(tenant_id=ctx.tenant_id, created_by=ctx.me.id, **body.model_dump())
    ctx.db.add(m)
    ctx.db.flush()
    ctx.audit("monitor.create", "monitor", m.id, {"system": s.ref, "kind": m.kind})
    ctx.db.commit()
    return {"id": str(m.id)}


@router.patch("/{monitor_id}")
def update_monitor(monitor_id: uuid.UUID, body: MonitorPatch, ctx: Ctx = Depends(get_ctx)):
    ensure(_may_configure(ctx.me), "monitor_config_required")
    m = get_or_404(ctx.db, Monitor, monitor_id)
    authz.require_independent(ctx.db, ctx.me, m.system_id)
    data = body.model_dump(exclude_unset=True)
    for k, v in data.items():
        setattr(m, k, v)
    ctx.audit("monitor.update", "monitor", m.id, {k: v for k, v in data.items()})
    ctx.db.commit()
    return {"ok": True}


def _add_sample(db: Session, tenant_id, m: Monitor, day: date, n: int, k: int, *, source: str,
                actor_id=None, key: IntegrationKey | None = None) -> MonitorSample:
    if k > n:
        raise ApiError(422, "successes_exceed_n")
    if db.scalar(select(MonitorSample.id).where(MonitorSample.monitor_id == m.id, MonitorSample.day == day)):
        raise ApiError(409, "sample_exists")
    ev = stats.evaluate(m.direction, m.threshold, k, n, n)
    x = MonitorSample(tenant_id=tenant_id, monitor_id=m.id, day=day, n=n, successes=k, estimate=ev.estimate,
                      ci_low=ev.ci_low, ci_high=ev.ci_high, outcome=ev.outcome, source=source,
                      recorded_by=actor_id, integration_key_id=key.id if key else None)
    db.add(x)
    db.flush()
    details = {"day": day.isoformat(), "outcome": x.outcome, "source": source}
    if key:
        details["key"] = key.prefix
    audit(db, tenant_id, actor_id, "monitor.sample", "monitor", m.id, "allow", details)
    return x


def _check_day(db: Session, m: Monitor, day: date) -> None:
    # Próbek nie da się poprawić (dziennik dopisywany), więc nie wolno ich wpisywać z wyprzedzeniem
    # ani wstecz przed ostatnią: inaczej ktoś mógłby zająć przyszłe dni wynikiem „pass”
    last = db.scalar(select(MonitorSample.day).where(MonitorSample.monitor_id == m.id)
                     .order_by(MonitorSample.day.desc()).limit(1))
    if day > today(db) or (last is not None and day <= last):
        raise ApiError(422, "invalid_sample_day")


@router.post("/{monitor_id}/samples")
def add_sample(monitor_id: uuid.UUID, body: SampleIn, ctx: Ctx = Depends(get_ctx)):
    m = get_or_404(ctx.db, Monitor, monitor_id)
    ensure(_may_feed(ctx.me), "monitor_feed_required", "monitor", m.id)
    authz.require_independent(ctx.db, ctx.me, m.system_id)
    # Jak przy integracji: system wycofany nie dostaje nowych wyników
    if ctx.db.get(AISystem, m.system_id).lifecycle_status == "retired":
        raise ApiError(409, "system_retired")
    day = body.day or today(ctx.db)
    _check_day(ctx.db, m, day)
    x = _add_sample(ctx.db, ctx.tenant_id, m, day, body.n, body.successes, source="manual", actor_id=ctx.me.id)
    ctx.db.commit()
    return {"outcome": x.outcome, "source": x.source}


# Klucze integracji (konta serwisowe narzędzi monitoringu) -----------------------------------------

KEY_PREFIX = "vgi_"


def _key_hash(key: str) -> str:
    return hashlib.sha256(key.encode()).hexdigest()


def _key_out(k: IntegrationKey, people: dict, systems: dict) -> dict:
    s = systems.get(k.system_id)
    return {"id": str(k.id), "name": k.name, "prefix": k.prefix,
            "system": {"id": str(s.id), "ref": s.ref, "name": s.name} if s else None,
            "created_at": iso(k.created_at), "created_by": person(people.get(k.created_by)),
            "last_used_at": iso(k.last_used_at), "revoked_at": iso(k.revoked_at)}


@router.get("/keys")
def list_keys(ctx: Ctx = Depends(get_ctx)):
    ensure(_may_configure(ctx.me), "monitor_config_required")
    keys = list(ctx.db.scalars(select(IntegrationKey).order_by(IntegrationKey.created_at.desc())))
    people = people_map(ctx.db)
    systems = {s.id: s for s in ctx.db.scalars(select(AISystem).where(AISystem.id.in_({k.system_id for k in keys})))}
    return [_key_out(k, people, systems) for k in keys]


@router.post("/keys")
def create_key(body: KeyIn, ctx: Ctx = Depends(get_ctx)):
    ensure(_may_configure(ctx.me), "monitor_config_required")
    s = get_or_404(ctx.db, AISystem, body.system_id)
    authz.require_independent(ctx.db, ctx.me, s.id)
    if s.lifecycle_status == "retired":
        raise ApiError(409, "system_retired")
    # Identyfikator dzierżawcy w kluczu pozwala ustawić RLS przed wyszukaniem skrótu
    secret = secrets.token_urlsafe(32)
    key = f"{KEY_PREFIX}{ctx.tenant_id.hex}_{secret}"
    k = IntegrationKey(tenant_id=ctx.tenant_id, system_id=s.id, name=body.name, prefix=f"{KEY_PREFIX}…{secret[-6:]}",
                       key_hash=_key_hash(key), created_by=ctx.me.id)
    ctx.db.add(k)
    ctx.db.flush()
    ctx.audit("integration_key.create", "integration_key", k.id, {"system": s.ref, "name": k.name, "prefix": k.prefix})
    ctx.db.commit()
    # Pełny klucz pokazujemy tylko teraz; w bazie zostaje skrót
    return {"id": str(k.id), "prefix": k.prefix, "key": key}


@router.post("/keys/{key_id}/revoke")
def revoke_key(key_id: uuid.UUID, ctx: Ctx = Depends(get_ctx)):
    ensure(_may_configure(ctx.me), "monitor_config_required")
    k = get_or_404(ctx.db, IntegrationKey, key_id)
    # Cofnięcie klucza odcina niezależne źródło wyników: osoba powiązana z systemem tego nie robi (SOD-01)
    authz.require_independent(ctx.db, ctx.me, k.system_id)
    if k.revoked_at is None:
        k.revoked_at = datetime.now(UTC)
        k.revoked_by = ctx.me.id
        ctx.audit("integration_key.revoke", "integration_key", k.id, {"prefix": k.prefix})
        ctx.db.commit()
    return {"ok": True}


def _integration_key(authorization: str | None):
    """Sesja dzierżawcy z klucza integracji. Klucz nie jest tokenem użytkownika i nie daje innych uprawnień."""
    if not authorization or not authorization.lower().startswith("bearer "):
        raise ApiError(401, "auth_required")
    key = authorization.split(" ", 1)[1].strip()
    try:
        if not key.startswith(KEY_PREFIX):
            raise ValueError
        tenant_hex, _secret = key.removeprefix(KEY_PREFIX).split("_", 1)
        tenant_id = uuid.UUID(hex=tenant_hex)
    except ValueError:
        raise ApiError(401, "auth_invalid")
    db = tenant_session(tenant_id)
    digest = _key_hash(key)
    k = db.scalar(select(IntegrationKey).where(IntegrationKey.key_hash == digest))
    if k is None or k.revoked_at is not None or not hmac.compare_digest(k.key_hash, digest):
        db.close()
        raise ApiError(401, "auth_invalid")
    # Klucz integracji zapisuje dane, więc podlega licencji jak zmiany w aplikacji (zawieszenie: tylko odczyt)
    if settings.enforce_license and lic.tenant_state(db, tenant_id).status not in ("active", "grace"):
        db.close()
        raise ApiError(403, "license_suspended")
    return db, tenant_id, k


integration = APIRouter(prefix="/v1/integrations", tags=["integrations"])


@integration.post("/monitoring/{monitor_id}/samples")
def integration_sample(monitor_id: uuid.UUID, body: SampleIn, authorization: str | None = Header(default=None)):
    """Wynik dzienny z narzędzia monitoringu. Ten sam porządek dni co przy wpisie ręcznym."""
    db, tenant_id, k = _integration_key(authorization)
    try:
        m = db.get(Monitor, monitor_id)
        if m is None or m.system_id != k.system_id:
            raise ApiError(403, "integration_scope")
        s = db.get(AISystem, m.system_id)
        if s.lifecycle_status == "retired":
            raise ApiError(409, "system_retired")
        day = body.day or today(db)
        _check_day(db, m, day)
        x = _add_sample(db, tenant_id, m, day, body.n, body.successes, source="integration", key=k)
        k.last_used_at = datetime.now(UTC)
        db.commit()
        return {"outcome": x.outcome, "source": x.source, "day": day.isoformat()}
    finally:
        db.rollback()
        db.close()
