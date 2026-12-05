"""Incydenty AI (M9): jedna rejestracja i równoległa klasyfikacja RODO, DORA i AI Act z zegarami.

- RODO art. 33: zgłoszenie do UODO w 72 h od stwierdzenia naruszenia. Klasyfikuje IOD (`dpo`).
- DORA: poważny incydent ICT, zgłoszenie wstępne do 4 h od klasyfikacji, najpóźniej 24 h od wykrycia.
  Klasyfikuje bezpieczeństwo (`security`).
- AI Act art. 73: poważny incydent systemu wysokiego ryzyka, 15 dni (2 dni przy zakłóceniu infrastruktury
  krytycznej lub naruszeniu na dużą skalę, 10 dni przy śmierci). Klasyfikuje zgodność (`compliance`).

Rejestracja incydentu zamraża zmiany techniczne systemu do zamknięcia (SOD-12, art. 73 ust. 6).
Zamyka inna osoba niż obecny i każdy dawny prowadzący naprawę (SOD-13, historia w dzienniku audytu);
incydent wysoki i krytyczny zamyka kierownik
z uprawnieniem `security`. Terminy są uproszczeniem do weryfikacji przez prawnika.
"""
import uuid
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends
from pydantic import Field
from sqlalchemy import select

from app import authz
from app.schemas import BaseModel
from app.deps import ApiError, Ctx, get_ctx
from app.models import AISystem, AuditEvent, Incident, IncidentClassification, Monitor, Principal, Tenant
from app.routers.common import check_version, ensure, get_or_404, iso, next_ref, people_map, person
from app.sector import incident_regimes

router = APIRouter(prefix="/v1/incidents", tags=["incidents"])

REGIMES = ("gdpr", "dora", "ai_act")
REGIME_CAPABILITY = {"gdpr": "dpo", "dora": "security", "ai_act": "compliance"}
AI_ACT_DAYS = {"standard": 15, "critical": 2, "death": 10}


class IncidentIn(BaseModel):
    system_id: uuid.UUID
    monitor_id: uuid.UUID | None = None
    title: str = Field(min_length=3, max_length=300)
    what_happened: str = Field(min_length=3, max_length=8000)
    severity: str = Field(pattern="^(low|medium|high|critical)$")
    source: str = Field(default="staff", pattern="^(monitoring|customer|staff|vendor)$")
    detected_at: datetime | None = None
    aware_at: datetime | None = None
    affected_people: int | None = Field(default=None, ge=0)
    data_categories: str | None = None
    freeze_system: bool | None = None


class IncidentPatch(BaseModel):
    version: int
    title: str | None = Field(default=None, min_length=3, max_length=300)
    what_happened: str | None = None
    actions_taken: str | None = None
    next_steps: str | None = None
    affected_people: int | None = Field(default=None, ge=0)
    data_categories: str | None = None
    severity: str | None = Field(default=None, pattern="^(low|medium|high|critical)$")
    status: str | None = Field(default=None, pattern="^(open|investigating|mitigated)$")
    lead_id: uuid.UUID | None = None
    root_cause: str | None = None
    checklist: list[dict] | None = Field(default=None, max_length=200)
    vendor_notified: bool | None = None


class ClassifyIn(BaseModel):
    outcome: str = Field(pattern="^(reportable|not_reportable)$")
    variant: str | None = Field(default=None, pattern="^(standard|critical|death)$")
    rationale: str = Field(min_length=3, max_length=4000)


class CloseIn(BaseModel):
    note: str = Field(min_length=3, max_length=4000)


def now() -> datetime:
    return datetime.now(UTC)


def deadline(c: IncidentClassification, inc: Incident) -> datetime | None:
    if c.regime == "gdpr":
        return inc.aware_at + timedelta(hours=72)
    if c.regime == "dora":
        d = inc.detected_at + timedelta(hours=24)
        if c.outcome == "reportable" and c.classified_at:
            d = min(d, c.classified_at + timedelta(hours=4))
        return d
    if c.outcome == "not_applicable":
        return None
    return inc.aware_at + timedelta(days=AI_ACT_DAYS[c.variant or "standard"])


def clock(c: IncidentClassification, inc: Incident) -> str:
    """none | running | overdue | met | late | stopped (incydent zamknięty bez zgłoszenia)."""
    if c.outcome in ("not_reportable", "not_applicable"):
        return "none"
    d = deadline(c, inc)
    if c.notified_at:
        return "met" if c.notified_at <= d else "late"
    if inc.status == "closed":
        return "stopped"
    return "overdue" if now() > d else "running"


def capability_for(me, regime: str) -> bool:
    return (authz.is_l2(me) or me.role == "manager") and authz.has(me, REGIME_CAPABILITY[regime])


SEVERITY_ORDER = {"low": 0, "medium": 1, "high": 2, "critical": 3}
CLOCK_SKEW = timedelta(minutes=5)


def is_security_manager(me) -> bool:
    return me.role == "manager" and me.line == "2" and authz.has(me, "security")


def can_lower_severity(me, old: str, new: str) -> bool:
    """Zaniżenie ważności decyduje o tym, kto zamyka incydent. Z wysokiej/krytycznej na niską/średnią
    schodzi tylko kierownik bezpieczeństwa (ten sam, który i tak by go zamykał); inne obniżenie:
    linia 2 z uprawnieniem `security`. Linia 1 nigdy nie zaniża ważności swojego incydentu."""
    if SEVERITY_ORDER[new] >= SEVERITY_ORDER[old]:
        return True
    if old in ("high", "critical") and new in ("low", "medium"):
        return is_security_manager(me)
    return is_security_manager(me) or (authz.is_l2(me) and authz.has(me, "security"))


def _may_skip_freeze(me) -> bool:
    return is_security_manager(me) or (authz.is_l2(me) and authz.has(me, "security"))


def _aware(dt: datetime | None) -> datetime | None:
    """Data bez strefy czasowej traktowana jako UTC (zamiast błędu porównania naive/aware)."""
    if dt is not None and dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt


def lead_history(ctx: Ctx, inc: Incident) -> set[uuid.UUID]:
    """Obecny i wszyscy dawni prowadzący naprawę (z dziennika audytu): przepisanie prowadzenia na kogoś
    innego nie otwiera drogi do zamknięcia własnego incydentu (SOD-13)."""
    people = {inc.lead_id}
    events = ctx.db.scalars(select(AuditEvent.details).where(
        AuditEvent.object_type == "incident", AuditEvent.object_id == str(inc.id),
        AuditEvent.action == "incident.update", AuditEvent.decision == "allow"))
    for details in events:
        for key in ("lead_from", "lead_to"):
            if (details or {}).get(key):
                try:
                    people.add(uuid.UUID(details[key]))
                except (TypeError, ValueError):
                    pass
    people.discard(None)
    return people


def can_close(me, inc: Incident, leads: set[uuid.UUID]) -> bool:
    if me.id in leads or not authz.can_write(me):
        return False
    if inc.severity in ("high", "critical"):
        return me.role == "manager" and me.line == "2" and authz.has(me, "security")
    return authz.is_l2(me) or me.role == "manager"


def can_edit(ctx: Ctx, inc: Incident) -> bool:
    me = ctx.me
    if not authz.can_write(me) or inc.status == "closed":
        return False
    if me.role == "manager" or (authz.is_l2(me) and authz.has(me, "security")):
        return True
    if me.id in (inc.lead_id, inc.reported_by):
        return True
    return bool(authz.relations_to(ctx.db, me, inc.system_id) & set(authz.SCOPE_KINDS_L1))


def system_frozen(db, system_id) -> str | None:
    """Numer otwartego incydentu, który zamraża system (SOD-12), albo None."""
    return db.scalar(select(Incident.ref).where(Incident.system_id == system_id, Incident.status != "closed",
                                               Incident.freeze_system.is_(True)).limit(1))


def _classifications(ctx: Ctx, inc: Incident) -> list[IncidentClassification]:
    order = {r: i for i, r in enumerate(REGIMES)}
    rows = list(ctx.db.scalars(select(IncidentClassification).where(IncidentClassification.incident_id == inc.id)))
    return sorted(rows, key=lambda c: order[c.regime])


def _class_out(c: IncidentClassification, inc: Incident, people) -> dict:
    d = deadline(c, inc)
    st = clock(c, inc)
    return {"regime": c.regime, "outcome": c.outcome, "variant": c.variant, "rationale": c.rationale,
            "classified_by": person(people.get(c.classified_by)), "classified_at": iso(c.classified_at),
            "notified_at": iso(c.notified_at), "deadline": iso(d), "clock": st,
            "hours_left": round((d - now()).total_seconds() / 3600, 1) if d and st == "running" else None}


def _brief(ctx: Ctx, inc: Incident, s: AISystem, people) -> dict:
    cls = [_class_out(c, inc, people) for c in _classifications(ctx, inc)]
    running = [c for c in cls if c["clock"] in ("running", "overdue")]
    nearest = min(running, key=lambda c: c["deadline"]) if running else None
    return {
        "id": str(inc.id), "ref": inc.ref, "title": inc.title, "severity": inc.severity, "status": inc.status,
        "system": {"id": str(s.id), "ref": s.ref, "name": s.name, "ai_act_class": s.ai_act_class},
        "detected_at": iso(inc.detected_at), "lead": person(people.get(inc.lead_id)),
        "classifications": cls, "nearest": nearest, "freeze_system": inc.freeze_system,
    }


def _check_read(ctx: Ctx, inc: Incident) -> AISystem:
    s = ctx.db.get(AISystem, inc.system_id)
    authz.require_system_read(ctx.db, ctx.me, s)
    return s


@router.get("")
def list_incidents(ctx: Ctx = Depends(get_ctx)):
    ensure(not authz.is_admin(ctx.me), "admin_no_content")
    stmt = select(Incident).order_by(Incident.detected_at.desc())
    scope = authz.scoped_system_ids(ctx.db, ctx.me)
    if scope is not None:
        stmt = stmt.where(Incident.system_id.in_(scope))
    people = people_map(ctx.db)
    systems = {s.id: s for s in ctx.db.scalars(select(AISystem))}
    return [_brief(ctx, i, systems[i.system_id], people) for i in ctx.db.scalars(stmt)]


@router.get("/{incident_id}")
def get_incident(incident_id: uuid.UUID, ctx: Ctx = Depends(get_ctx)):
    inc = get_or_404(ctx.db, Incident, incident_id)
    s = _check_read(ctx, inc)
    people = people_map(ctx.db)
    m = ctx.db.get(Monitor, inc.monitor_id) if inc.monitor_id else None
    out = _brief(ctx, inc, s, people)
    out.update({
        "what_happened": inc.what_happened, "actions_taken": inc.actions_taken, "next_steps": inc.next_steps,
        "affected_people": inc.affected_people, "data_categories": inc.data_categories, "source": inc.source,
        "aware_at": iso(inc.aware_at), "checklist": inc.checklist or [], "root_cause": inc.root_cause,
        "vendor_notified_at": iso(inc.vendor_notified_at), "reported_by": person(people.get(inc.reported_by)),
        "closed_by": person(people.get(inc.closed_by)), "closed_at": iso(inc.closed_at),
        "closing_note": inc.closing_note, "version": inc.version,
        "monitor": {"id": str(m.id), "name": m.name} if m else None,
        "can": {
            "edit": can_edit(ctx, inc),
            "classify": [c.regime for c in _classifications(ctx, inc) if capability_for(ctx.me, c.regime) and inc.status != "closed"],
            "close": inc.status == "mitigated" and can_close(ctx.me, inc, lead_history(ctx, inc)),
        },
    })
    return out


@router.post("")
def create_incident(body: IncidentIn, ctx: Ctx = Depends(get_ctx)):
    ensure(authz.can_write(ctx.me), "read_only_role")
    s = get_or_404(ctx.db, AISystem, body.system_id)
    authz.require_system_read(ctx.db, ctx.me, s)
    t = now()
    detected = _aware(body.detected_at) or t
    aware = _aware(body.aware_at) or t
    if aware < detected:
        raise ApiError(422, "aware_before_detected")
    # Od tych dat liczą się terminy RODO, DORA i AI Act: nie mogą być w przyszłości
    if detected > t + CLOCK_SKEW or aware > t + CLOCK_SKEW:
        raise ApiError(422, "incident_date_in_future")
    if body.monitor_id:
        m = ctx.db.get(Monitor, body.monitor_id)
        if m is None or m.system_id != s.id:
            raise ApiError(422, "invalid_monitor")
    freeze = body.freeze_system if body.freeze_system is not None else body.severity in ("high", "critical")
    # SOD-12: przy ważności wysokiej i krytycznej z zamrożenia może zrezygnować tylko bezpieczeństwo (2. linia
    # z uprawnieniem `security`), nie zgłaszający, który bywa zespołem tego samego systemu
    if body.severity in ("high", "critical") and not _may_skip_freeze(ctx.me):
        freeze = True
    inc = Incident(tenant_id=ctx.tenant_id, ref=next_ref(ctx.db, Incident, f"INC-{t.year}-", 3), system_id=s.id,
                   monitor_id=body.monitor_id, title=body.title, what_happened=body.what_happened,
                   severity=body.severity, source=body.source, detected_at=detected, aware_at=aware,
                   affected_people=body.affected_people, data_categories=body.data_categories,
                   freeze_system=freeze, reported_by=ctx.me.id, status="open",
                   checklist=[{"text": "evidence_frozen", "done": True, "key": True}])
    ctx.db.add(inc)
    ctx.db.flush()
    for regime in incident_regimes(ctx.db.get(Tenant, ctx.tenant_id).sector):
        outcome = "not_applicable" if regime == "ai_act" and s.ai_act_class != "high_risk" else "pending"
        ctx.db.add(IncidentClassification(tenant_id=ctx.tenant_id, incident_id=inc.id, regime=regime, outcome=outcome))
    ctx.audit("incident.create", "incident", inc.id, {"system": s.ref, "severity": inc.severity, "freeze": freeze})
    ctx.db.commit()
    return {"id": str(inc.id), "ref": inc.ref}


@router.patch("/{incident_id}")
def update_incident(incident_id: uuid.UUID, body: IncidentPatch, ctx: Ctx = Depends(get_ctx)):
    inc = get_or_404(ctx.db, Incident, incident_id)
    _check_read(ctx, inc)
    ensure(can_edit(ctx, inc), "cannot_edit_incident", "incident", inc.id)
    check_version(inc, body.version)
    data = body.model_dump(exclude_unset=True, exclude={"version", "vendor_notified"})
    # Formularz wysyła wszystkie pola; reguły dotyczą tylko faktycznych zmian
    data = {k: v for k, v in data.items() if getattr(inc, k) != v}
    for k in ("title", "status", "severity"):
        if k in data and data[k] is None:
            raise ApiError(422, "field_required", {"field": k})
    if "severity" in data:
        ensure(can_lower_severity(ctx.me, inc.severity, data["severity"]),
               "severity_downgrade_requires_security", "incident", inc.id)
    if data.get("lead_id"):
        lead = ctx.db.get(Principal, data["lead_id"])
        if lead is None or not lead.active:
            raise ApiError(422, "invalid_lead")
    details: dict = {"fields": sorted(data)}
    if "lead_id" in data:
        # Historia prowadzących w dzienniku audytu: na niej opiera się SOD-13 przy zamknięciu
        details.update({"lead_from": str(inc.lead_id) if inc.lead_id else None,
                        "lead_to": str(data["lead_id"]) if data["lead_id"] else None})
    # Podniesienie ważności do wysokiej albo krytycznej zamraża system tak samo jak zgłoszenie o tej ważności
    if (data.get("severity") in ("high", "critical") and inc.severity not in ("high", "critical")
            and not inc.freeze_system and not _may_skip_freeze(ctx.me)):
        inc.freeze_system = True
        details["freeze_system"] = True
    for k, v in data.items():
        setattr(inc, k, v)
    if body.vendor_notified and not inc.vendor_notified_at:
        inc.vendor_notified_at = now()
    inc.version += 1
    ctx.audit("incident.update", "incident", inc.id, details)
    ctx.db.commit()
    return {"version": inc.version}


def _classification(ctx: Ctx, inc: Incident, regime: str) -> IncidentClassification:
    c = ctx.db.scalar(select(IncidentClassification).where(
        IncidentClassification.incident_id == inc.id, IncidentClassification.regime == regime)) if regime in REGIMES else None
    if c is None:  # np. DORA w firmie spoza sektora finansowego
        raise ApiError(404, "not_found")
    return c


@router.post("/{incident_id}/classify/{regime}")
def classify(incident_id: uuid.UUID, regime: str, body: ClassifyIn, ctx: Ctx = Depends(get_ctx)):
    inc = get_or_404(ctx.db, Incident, incident_id)
    _check_read(ctx, inc)
    c = _classification(ctx, inc, regime)
    ensure(capability_for(ctx.me, regime), f"classify_{regime}_capability", "incident", inc.id)
    if inc.status == "closed":
        raise ApiError(409, "incident_closed")
    if c.outcome == "not_applicable":
        raise ApiError(409, "regime_not_applicable")
    if c.notified_at:
        raise ApiError(409, "already_notified")
    c.outcome = body.outcome
    c.variant = body.variant if regime == "ai_act" else None
    c.rationale = body.rationale
    c.classified_by = ctx.me.id
    c.classified_at = now()
    ctx.audit("incident.classify", "incident", inc.id, {"regime": regime, "outcome": body.outcome})
    ctx.db.commit()
    return {"ok": True}


@router.post("/{incident_id}/notify/{regime}")
def notify(incident_id: uuid.UUID, regime: str, ctx: Ctx = Depends(get_ctx)):
    inc = get_or_404(ctx.db, Incident, incident_id)
    _check_read(ctx, inc)
    c = _classification(ctx, inc, regime)
    ensure(capability_for(ctx.me, regime), f"classify_{regime}_capability", "incident", inc.id)
    if c.outcome != "reportable":
        raise ApiError(409, "not_reportable")
    if c.notified_at:
        raise ApiError(409, "already_notified")
    c.notified_at = now()
    ctx.audit("incident.notified", "incident", inc.id, {"regime": regime})
    ctx.db.commit()
    return {"clock": clock(c, inc)}


@router.post("/{incident_id}/close")
def close(incident_id: uuid.UUID, body: CloseIn, ctx: Ctx = Depends(get_ctx)):
    inc = get_or_404(ctx.db, Incident, incident_id)
    _check_read(ctx, inc)
    if inc.status != "mitigated":
        raise ApiError(409, "incident_not_mitigated")
    leads = lead_history(ctx, inc)
    ensure(ctx.me.id not in leads, "sod13_lead_cannot_close", "incident", inc.id)
    ensure(can_close(ctx.me, inc, leads), "incident_close_authority", "incident", inc.id)
    cls = _classifications(ctx, inc)
    if any(c.outcome == "pending" for c in cls):
        raise ApiError(409, "classification_pending")
    if any(c.outcome == "reportable" and not c.notified_at for c in cls):
        raise ApiError(409, "notification_missing")
    if not (inc.root_cause or "").strip():
        raise ApiError(422, "root_cause_required")
    inc.status = "closed"
    inc.closed_by = ctx.me.id
    inc.closed_at = now()
    inc.closing_note = body.note
    inc.version += 1
    ctx.audit("incident.close", "incident", inc.id)
    ctx.db.commit()
    return {"ok": True}
