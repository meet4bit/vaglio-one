"""Model danych VAGLIO (schemat public, MVP).

Każda tabela merytoryczna ma `tenant_id` objęte Row-Level Security.
Wartości słownikowe (statusy, klasy, kody) są zapisywane jako kody, a tłumaczy je interfejs.
"""
import uuid
from datetime import date, datetime, timezone

from sqlalchemy import (
    CheckConstraint,
    BigInteger,
    Boolean,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


def _uuid() -> Mapped[uuid.UUID]:
    return mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)


def _tenant() -> Mapped[uuid.UUID]:
    return mapped_column(UUID(as_uuid=True), ForeignKey("tenant.id"), index=True, nullable=False)


def _created() -> Mapped[datetime]:
    return mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class Tenant(Base):
    __tablename__ = "tenant"
    __table_args__ = (CheckConstraint("sector IN ('bank', 'financial', 'other')", name="ck_tenant_sector"),)
    id: Mapped[uuid.UUID] = _uuid()
    name: Mapped[str] = mapped_column(String(200))
    slug: Mapped[str] = mapped_column(String(80), unique=True)
    # Apetyt na ryzyko: najwyższy akceptowalny wynik (prawdopodobieństwo × wpływ) bez decyzji komitetu
    risk_appetite: Mapped[int] = mapped_column(Integer, default=8)
    # Sektor (app/sector.py): bank | financial | other. Od niego zależą DORA (sektor finansowy) i Rekomendacja W (banki)
    sector: Mapped[str] = mapped_column(String(20), default="bank", server_default="bank")
    created_at: Mapped[datetime] = _created()
    # Administrator potwierdził nazwę i sektor przy pierwszym logowaniu (app/routers/onboarding.py)
    onboarded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # NIP klienta (10 cyfr, suma kontrolna sprawdzana w app/platform_api.py); uzupełnia zespół VAGLIO w panelu
    nip: Mapped[str | None] = mapped_column(String(10))
    # Strefa czasowa IANA (np. Europe/Warsaw), wybierana przy onboardingu: według niej liczy się „dzisiaj” i terminy
    time_zone: Mapped[str] = mapped_column(String(64), default="Europe/Warsaw", server_default="Europe/Warsaw")


class Principal(Base):
    """Osoba w dzierżawcy. Rola bazowa (jedna z 5), linia obrony i uprawnienia funkcjonalne."""

    __tablename__ = "principal"
    id: Mapped[uuid.UUID] = _uuid()
    tenant_id: Mapped[uuid.UUID] = _tenant()
    idp_subject: Mapped[str] = mapped_column(String(128), unique=True)
    email: Mapped[str] = mapped_column(String(200))
    display_name: Mapped[str] = mapped_column(String(200))
    job_title: Mapped[str | None] = mapped_column(String(200))
    # admin | manager | user | auditor | business_owner
    role: Mapped[str] = mapped_column(String(32))
    # "1" | "2" | "3" | "organ" | None (admin)
    line: Mapped[str | None] = mapped_column(String(8))
    # validator | risk | security | compliance | dpo | committee
    capabilities: Mapped[list[str]] = mapped_column(ARRAY(String(32)), default=list)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = _created()


class Vendor(Base):
    __tablename__ = "vendor"
    id: Mapped[uuid.UUID] = _uuid()
    tenant_id: Mapped[uuid.UUID] = _tenant()
    name: Mapped[str] = mapped_column(String(200))
    country: Mapped[str | None] = mapped_column(String(2))
    ict_service: Mapped[str | None] = mapped_column(String(300))
    # critical | important | standard (funkcja krytyczna lub istotna w rozumieniu DORA)
    criticality: Mapped[str] = mapped_column(String(16), default="standard")
    dora_register: Mapped[bool] = mapped_column(Boolean, default=True)
    contact_email: Mapped[str | None] = mapped_column(String(200))
    notes: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = _created()


class Contract(Base):
    __tablename__ = "contract"
    id: Mapped[uuid.UUID] = _uuid()
    tenant_id: Mapped[uuid.UUID] = _tenant()
    vendor_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("vendor.id"), index=True)
    reference: Mapped[str] = mapped_column(String(80))
    service: Mapped[str] = mapped_column(String(300))
    start_date: Mapped[date | None] = mapped_column(Date)
    end_date: Mapped[date | None] = mapped_column(Date)
    notice_days: Mapped[int | None] = mapped_column(Integer)
    has_exit_strategy: Mapped[bool] = mapped_column(Boolean, default=False)
    has_ai_clauses: Mapped[bool] = mapped_column(Boolean, default=False)
    annual_cost: Mapped[float | None] = mapped_column(Numeric(14, 2))
    currency: Mapped[str] = mapped_column(String(3), default="PLN")
    created_at: Mapped[datetime] = _created()


class AISystem(Base):
    __tablename__ = "ai_system"
    __table_args__ = (UniqueConstraint("tenant_id", "ref"),)
    id: Mapped[uuid.UUID] = _uuid()
    tenant_id: Mapped[uuid.UUID] = _tenant()
    ref: Mapped[str] = mapped_column(String(40))
    name: Mapped[str] = mapped_column(String(200))
    purpose: Mapped[str] = mapped_column(Text, default="")
    department: Mapped[str | None] = mapped_column(String(200))
    # registered | in_validation | approved | production | suspended | retired
    lifecycle_status: Mapped[str] = mapped_column(String(24), default="registered")
    # prohibited | high_risk | limited | minimal | out_of_scope
    ai_act_class: Mapped[str] = mapped_column(String(24))
    annex_area: Mapped[str | None] = mapped_column(String(40))
    # high | medium | low
    validation_profile: Mapped[str] = mapped_column(String(12))
    # vendor | internal
    deployment: Mapped[str] = mapped_column(String(12), default="vendor")
    vendor_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("vendor.id"))
    model_name: Mapped[str | None] = mapped_column(String(200))
    model_version: Mapped[str | None] = mapped_column(String(80))
    # advisory | human_in_loop | automated
    autonomy: Mapped[str] = mapped_column(String(16), default="advisory")
    personal_data: Mapped[bool] = mapped_column(Boolean, default=False)
    special_categories: Mapped[bool] = mapped_column(Boolean, default=False)
    affects_customers: Mapped[bool] = mapped_column(Boolean, default=False)
    intake: Mapped[dict] = mapped_column(JSONB, default=dict)
    classification: Mapped[dict] = mapped_column(JSONB, default=dict)
    classification_confirmed_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("principal.id"))
    classification_confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    next_revalidation: Mapped[date | None] = mapped_column(Date)
    # Wycofanie (usunięcie logiczne): system znika z rejestru, ale dane i dowody zostają
    retired_reason: Mapped[str | None] = mapped_column(Text)
    retired_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("principal.id"))
    retired_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    version: Mapped[int] = mapped_column(Integer, default=1)
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("principal.id"))
    created_at: Mapped[datetime] = _created()
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class SystemRelation(Base):
    """Relacja osoba–system: podstawa zakresu widoczności i reguły SOD-01 (autor ≠ walidator)."""

    __tablename__ = "system_relation"
    id: Mapped[uuid.UUID] = _uuid()
    tenant_id: Mapped[uuid.UUID] = _tenant()
    system_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("ai_system.id"), index=True)
    principal_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("principal.id"), index=True)
    # owner_of | developer_of | advisor_of | validator_of
    kind: Mapped[str] = mapped_column(String(16))
    valid_from: Mapped[date] = mapped_column(Date, server_default=func.current_date())
    valid_to: Mapped[date | None] = mapped_column(Date)


class Risk(Base):
    __tablename__ = "risk"
    __table_args__ = (UniqueConstraint("tenant_id", "ref"),)
    id: Mapped[uuid.UUID] = _uuid()
    tenant_id: Mapped[uuid.UUID] = _tenant()
    ref: Mapped[str] = mapped_column(String(40))
    system_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("ai_system.id"), index=True)
    title: Mapped[str] = mapped_column(String(300))
    description: Mapped[str] = mapped_column(Text, default="")
    # Karta wiarygodności (NIST AI RMF) i odwołanie do biblioteki zagrożeń
    category: Mapped[str] = mapped_column(String(32))
    source_ref: Mapped[str | None] = mapped_column(String(80))
    owner_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("principal.id"))
    inh_l: Mapped[int] = mapped_column(Integer)
    inh_i: Mapped[int] = mapped_column(Integer)
    cur_l: Mapped[int] = mapped_column(Integer)
    cur_i: Mapped[int] = mapped_column(Integer)
    res_l: Mapped[int] = mapped_column(Integer)
    res_i: Mapped[int] = mapped_column(Integer)
    # mitigate | accept | transfer | avoid
    treatment: Mapped[str] = mapped_column(String(12), default="mitigate")
    # proposed | assessed | accepted | closed
    status: Mapped[str] = mapped_column(String(12), default="proposed")
    controls: Mapped[list] = mapped_column(JSONB, default=list)
    acceptance_requested_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("principal.id"))
    accepted_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("principal.id"))
    accepted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    acceptance_until: Mapped[date | None] = mapped_column(Date)
    assessed_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("principal.id"))
    version: Mapped[int] = mapped_column(Integer, default=1)
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("principal.id"))
    created_at: Mapped[datetime] = _created()
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class Validation(Base):
    __tablename__ = "validation"
    # Jedna otwarta walidacja na system także przy równoczesnych żądaniach (dwuklik)
    __table_args__ = (UniqueConstraint("tenant_id", "ref"),
                      Index("uq_validation_open_per_system", "system_id", unique=True,
                            postgresql_where=text("status <> 'closed'")))
    id: Mapped[uuid.UUID] = _uuid()
    tenant_id: Mapped[uuid.UUID] = _tenant()
    ref: Mapped[str] = mapped_column(String(40))
    system_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("ai_system.id"), index=True)
    # pre_deployment | revalidation | change
    kind: Mapped[str] = mapped_column(String(16), default="pre_deployment")
    profile: Mapped[str] = mapped_column(String(12))
    # draft | plan_review | testing | results_ready | verdict_review | closed
    status: Mapped[str] = mapped_column(String(16), default="draft")
    # go | conditional | no_go
    verdict: Mapped[str | None] = mapped_column(String(12))
    verdict_note: Mapped[str | None] = mapped_column(Text)
    confidence: Mapped[float] = mapped_column(Float, default=0.95)
    plan_hash: Mapped[str | None] = mapped_column(String(64))
    lead_validator_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("principal.id"))
    due_date: Mapped[date | None] = mapped_column(Date)
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("principal.id"))
    created_at: Mapped[datetime] = _created()
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class PlanMetric(Base):
    __tablename__ = "plan_metric"
    id: Mapped[uuid.UUID] = _uuid()
    tenant_id: Mapped[uuid.UUID] = _tenant()
    validation_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("validation.id"), index=True)
    template_code: Mapped[str | None] = mapped_column(String(48))
    custom_name: Mapped[str | None] = mapped_column(String(200))
    card: Mapped[str] = mapped_column(String(32))
    # primary | secondary
    kind: Mapped[str] = mapped_column(String(12), default="primary")
    # higher (odsetek dobrych wyników ≥ próg) | lower (odsetek złych ≤ próg) | zero (żadnego zdarzenia)
    direction: Mapped[str] = mapped_column(String(8))
    threshold: Mapped[float] = mapped_column(Float)
    n_planned: Mapped[int] = mapped_column(Integer)
    # judge | deterministic | human | attack
    method: Mapped[str] = mapped_column(String(16))
    dataset: Mapped[str | None] = mapped_column(String(200))
    position: Mapped[int] = mapped_column(Integer, default=0)


class Run(Base):
    __tablename__ = "run"
    id: Mapped[uuid.UUID] = _uuid()
    tenant_id: Mapped[uuid.UUID] = _tenant()
    validation_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("validation.id"), index=True)
    # manual | simulated
    source: Mapped[str] = mapped_column(String(12))
    started_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("principal.id"))
    note: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = _created()


class MetricResult(Base):
    __tablename__ = "metric_result"
    id: Mapped[uuid.UUID] = _uuid()
    tenant_id: Mapped[uuid.UUID] = _tenant()
    validation_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("validation.id"), index=True)
    metric_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("plan_metric.id"), index=True)
    run_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("run.id"))
    n: Mapped[int] = mapped_column(Integer)
    successes: Mapped[int] = mapped_column(Integer)
    estimate: Mapped[float] = mapped_column(Float)
    ci_low: Mapped[float] = mapped_column(Float)
    ci_high: Mapped[float] = mapped_column(Float)
    # pass | warn | fail
    outcome: Mapped[str] = mapped_column(String(8))
    created_at: Mapped[datetime] = _created()


class Signature(Base):
    __tablename__ = "signature"
    id: Mapped[uuid.UUID] = _uuid()
    tenant_id: Mapped[uuid.UUID] = _tenant()
    validation_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("validation.id"), index=True)
    # plan_author | plan_approver | verdict_first | verdict_second
    kind: Mapped[str] = mapped_column(String(16))
    principal_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("principal.id"))
    payload_hash: Mapped[str] = mapped_column(String(64))
    signed_at: Mapped[datetime] = _created()


class Finding(Base):
    __tablename__ = "finding"
    __table_args__ = (UniqueConstraint("tenant_id", "ref"),)
    id: Mapped[uuid.UUID] = _uuid()
    tenant_id: Mapped[uuid.UUID] = _tenant()
    ref: Mapped[str] = mapped_column(String(40))
    validation_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("validation.id"), index=True)
    system_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("ai_system.id"), index=True)
    metric_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("plan_metric.id"))
    # low | medium | high | critical
    severity: Mapped[str] = mapped_column(String(10))
    title: Mapped[str] = mapped_column(String(300))
    description: Mapped[str] = mapped_column(Text, default="")
    owner_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("principal.id"))
    due_date: Mapped[date | None] = mapped_column(Date)
    # open | in_progress | resolved | closed
    status: Mapped[str] = mapped_column(String(12), default="open")
    remediation: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("principal.id"))
    created_at: Mapped[datetime] = _created()
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class EvidenceRecord(Base):
    """Rekord dowodowy: kanoniczny JSON, skrót SHA-256 i łańcuch skrótów per dzierżawca (tylko dopisywanie)."""

    __tablename__ = "evidence_record"
    id: Mapped[uuid.UUID] = _uuid()
    tenant_id: Mapped[uuid.UUID] = _tenant()
    seq: Mapped[int] = mapped_column(BigInteger)
    # plan_signed | verdict_signed
    kind: Mapped[str] = mapped_column(String(24))
    object_type: Mapped[str] = mapped_column(String(32))
    object_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    payload: Mapped[dict] = mapped_column(JSONB)
    payload_sha256: Mapped[str] = mapped_column(String(64))
    prev_sha256: Mapped[str] = mapped_column(String(64))
    record_sha256: Mapped[str] = mapped_column(String(64))
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("principal.id"))
    created_at: Mapped[datetime] = _created()


class AuditEvent(Base):
    """Dziennik audytu odporny na manipulację: tylko dopisywanie, łańcuch skrótów per dzierżawca."""

    __tablename__ = "audit_event"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    tenant_id: Mapped[uuid.UUID] = _tenant()
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    actor_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    action: Mapped[str] = mapped_column(String(64))
    object_type: Mapped[str | None] = mapped_column(String(32))
    object_id: Mapped[str | None] = mapped_column(String(64))
    # allow | deny
    decision: Mapped[str] = mapped_column(String(8), default="allow")
    details: Mapped[dict] = mapped_column(JSONB, default=dict)
    prev_hash: Mapped[str] = mapped_column(String(64))
    hash: Mapped[str] = mapped_column(String(64))


class PolicyException(Base):
    """Odstępstwo: świadoma, czasowa decyzja o odejściu od blokady lub wymogu (SOD-06)."""

    __tablename__ = "policy_exception"
    __table_args__ = (UniqueConstraint("tenant_id", "ref"),)
    id: Mapped[uuid.UUID] = _uuid()
    tenant_id: Mapped[uuid.UUID] = _tenant()
    ref: Mapped[str] = mapped_column(String(40))
    # block_deviation (odstępstwo od blokady po werdykcie negatywnym) | requirement_deviation (od wymogu)
    kind: Mapped[str] = mapped_column(String(24))
    system_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("ai_system.id"), index=True)
    validation_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("validation.id"))
    title: Mapped[str] = mapped_column(String(300))
    justification: Mapped[str] = mapped_column(Text)
    # Warunki i kontrole kompensujące, które obowiązują w czasie odstępstwa
    conditions: Mapped[list] = mapped_column(JSONB, default=list)
    requested_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("principal.id"))
    valid_until: Mapped[date] = mapped_column(Date)
    # requested | partially_approved | approved | rejected | revoked (expired wyliczane z daty)
    status: Mapped[str] = mapped_column(String(20), default="requested")
    revalidation_required: Mapped[bool] = mapped_column(Boolean, default=False)
    closed_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("principal.id"))
    closed_note: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = _created()
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class ExceptionDecision(Base):
    """Decyzja jednej osoby zatwierdzającej (tylko dopisywanie)."""

    __tablename__ = "exception_decision"
    id: Mapped[uuid.UUID] = _uuid()
    tenant_id: Mapped[uuid.UUID] = _tenant()
    exception_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("policy_exception.id"), index=True)
    # risk (CRO / ryzyko) | security (CISO / bezpieczeństwo)
    slot: Mapped[str] = mapped_column(String(12))
    principal_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("principal.id"))
    # approve | reject
    decision: Mapped[str] = mapped_column(String(8))
    comment: Mapped[str | None] = mapped_column(Text)
    decided_at: Mapped[datetime] = _created()


class Monitor(Base):
    """Ciągła kontrola systemu po wdrożeniu: ocena online, dryf albo kanarki."""

    __tablename__ = "monitor"
    id: Mapped[uuid.UUID] = _uuid()
    tenant_id: Mapped[uuid.UUID] = _tenant()
    system_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("ai_system.id"), index=True)
    # online_eval | drift | canary
    kind: Mapped[str] = mapped_column(String(16))
    template_code: Mapped[str | None] = mapped_column(String(48))
    name: Mapped[str] = mapped_column(String(200))
    direction: Mapped[str] = mapped_column(String(8))
    threshold: Mapped[float] = mapped_column(Float)
    # odsetek ruchu objęty kontrolą, np. 0.02 = 2% rozmów
    sample_rate: Mapped[float | None] = mapped_column(Float)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("principal.id"))
    created_at: Mapped[datetime] = _created()


class MonitorSample(Base):
    """Wynik kontroli za jeden dzień (tylko dopisywanie)."""

    __tablename__ = "monitor_sample"
    __table_args__ = (UniqueConstraint("monitor_id", "day", name="uq_monitor_sample_day"),)
    id: Mapped[uuid.UUID] = _uuid()
    tenant_id: Mapped[uuid.UUID] = _tenant()
    monitor_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("monitor.id"), index=True)
    day: Mapped[date] = mapped_column(Date)
    n: Mapped[int] = mapped_column(Integer)
    successes: Mapped[int] = mapped_column(Integer)
    estimate: Mapped[float] = mapped_column(Float)
    ci_low: Mapped[float] = mapped_column(Float)
    ci_high: Mapped[float] = mapped_column(Float)
    outcome: Mapped[str] = mapped_column(String(8))
    # Skąd pochodzi wynik (S6): integration = narzędzie monitoringu przez klucz integracji,
    # manual = wpis walidatora 2. linii, simulation = przebieg symulowany (tylko lokalnie)
    source: Mapped[str] = mapped_column(String(12), default="manual", server_default="manual")
    recorded_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("principal.id"))
    integration_key_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("integration_key.id"))
    created_at: Mapped[datetime] = _created()


class IntegrationKey(Base):
    """Konto serwisowe narzędzia monitoringu: klucz do dopisywania wyników kontroli jednego systemu.

    Wydaje go walidator 2. linii albo bezpieczeństwo, nie oceniany zespół. Baza przechowuje tylko skrót
    SHA-256 klucza; pełny klucz widać raz, przy wydaniu."""

    __tablename__ = "integration_key"
    id: Mapped[uuid.UUID] = _uuid()
    tenant_id: Mapped[uuid.UUID] = _tenant()
    system_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("ai_system.id"), index=True)
    name: Mapped[str] = mapped_column(String(120))
    prefix: Mapped[str] = mapped_column(String(16))
    key_hash: Mapped[str] = mapped_column(String(64), unique=True)
    created_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("principal.id"))
    created_at: Mapped[datetime] = _created()
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("principal.id"))


class Incident(Base):
    __tablename__ = "incident"
    __table_args__ = (UniqueConstraint("tenant_id", "ref"),)
    id: Mapped[uuid.UUID] = _uuid()
    tenant_id: Mapped[uuid.UUID] = _tenant()
    ref: Mapped[str] = mapped_column(String(40))
    system_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("ai_system.id"), index=True)
    monitor_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("monitor.id"))
    title: Mapped[str] = mapped_column(String(300))
    # Opis prostym językiem: co się stało, co już zrobiliśmy, co jeszcze trzeba zrobić
    what_happened: Mapped[str] = mapped_column(Text, default="")
    actions_taken: Mapped[str] = mapped_column(Text, default="")
    next_steps: Mapped[str] = mapped_column(Text, default="")
    affected_people: Mapped[int | None] = mapped_column(Integer)
    data_categories: Mapped[str | None] = mapped_column(Text)
    # monitoring | customer | staff | vendor
    source: Mapped[str] = mapped_column(String(12), default="staff")
    # low | medium | high | critical
    severity: Mapped[str] = mapped_column(String(10))
    # open | investigating | mitigated | closed
    status: Mapped[str] = mapped_column(String(14), default="open")
    detected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    aware_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    checklist: Mapped[list] = mapped_column(JSONB, default=list)
    freeze_system: Mapped[bool] = mapped_column(Boolean, default=True)
    vendor_notified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    root_cause: Mapped[str | None] = mapped_column(Text)
    reported_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("principal.id"))
    lead_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("principal.id"))
    closed_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("principal.id"))
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    closing_note: Mapped[str | None] = mapped_column(Text)
    version: Mapped[int] = mapped_column(Integer, default=1)
    created_at: Mapped[datetime] = _created()
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class IncidentClassification(Base):
    """Klasyfikacja w jednym reżimie: RODO (art. 33), DORA albo AI Act (art. 73)."""

    __tablename__ = "incident_classification"
    __table_args__ = (UniqueConstraint("incident_id", "regime"),)
    id: Mapped[uuid.UUID] = _uuid()
    tenant_id: Mapped[uuid.UUID] = _tenant()
    incident_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("incident.id"), index=True)
    # gdpr | dora | ai_act
    regime: Mapped[str] = mapped_column(String(8))
    # pending | reportable | not_reportable | not_applicable
    outcome: Mapped[str] = mapped_column(String(16), default="pending")
    # ai_act: standard | critical | death
    variant: Mapped[str | None] = mapped_column(String(12))
    rationale: Mapped[str | None] = mapped_column(Text)
    classified_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("principal.id"))
    classified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    notified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class AIBomVersion(Base):
    """Wersja AI-BOM: skład systemu (model, prompt, indeks, narzędzia...) ze skrótem. Tylko dopisywanie."""

    __tablename__ = "ai_bom_version"
    __table_args__ = (UniqueConstraint("system_id", "version"),)
    id: Mapped[uuid.UUID] = _uuid()
    tenant_id: Mapped[uuid.UUID] = _tenant()
    system_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("ai_system.id"), index=True)
    version: Mapped[str] = mapped_column(String(16))
    components: Mapped[dict] = mapped_column(JSONB)
    bom_hash: Mapped[str] = mapped_column(String(64))
    change_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("principal.id"))
    created_at: Mapped[datetime] = _created()


class SystemChange(Base):
    """Zmiana składnika systemu: pytania do właściciela, istotność (art. 3 pkt 23 AI Act), bramki G0–G3."""

    __tablename__ = "system_change"
    __table_args__ = (UniqueConstraint("tenant_id", "ref"),)
    id: Mapped[uuid.UUID] = _uuid()
    tenant_id: Mapped[uuid.UUID] = _tenant()
    ref: Mapped[str] = mapped_column(String(40))
    system_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("ai_system.id"), index=True)
    # request | vendor | emergency
    source: Mapped[str] = mapped_column(String(12))
    title: Mapped[str] = mapped_column(String(300))
    description: Mapped[str] = mapped_column(Text, default="")
    # kody składników: model, prompt, data_index, embedder, tools, guardrails, judge, config
    components_changed: Mapped[list] = mapped_column(JSONB, default=list)
    proposed: Mapped[dict] = mapped_column(JSONB, default=dict)
    from_bom_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("ai_bom_version.id"))
    to_bom_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("ai_bom_version.id"))
    incident_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("incident.id"))
    # Odpowiedzi właściciela biznesowego
    answers: Mapped[dict | None] = mapped_column(JSONB)
    answered_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("principal.id"))
    # minor | significant | substantial
    significance: Mapped[str | None] = mapped_column(String(12))
    significance_rationale: Mapped[str | None] = mapped_column(Text)
    classified_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("principal.id"))
    business_accepted_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("principal.id"))
    business_accepted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # proposed | assessment | gates | ready | deployed | completed | rejected
    status: Mapped[str] = mapped_column(String(12), default="proposed")
    requested_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("principal.id"))
    deployed_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("principal.id"))
    deployed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    closed_note: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = _created()
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class ChangeGate(Base):
    __tablename__ = "change_gate"
    __table_args__ = (UniqueConstraint("change_id", "gate"),)
    id: Mapped[uuid.UUID] = _uuid()
    tenant_id: Mapped[uuid.UUID] = _tenant()
    change_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("system_change.id"), index=True)
    # G0 | G1 | G2 | G3
    gate: Mapped[str] = mapped_column(String(2))
    # pending | passed | failed
    status: Mapped[str] = mapped_column(String(8), default="pending")
    validation_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("validation.id"))
    note: Mapped[str | None] = mapped_column(Text)
    decided_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("principal.id"))
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ChangeApproval(Base):
    """Zgoda na zmianę w trakcie dochodzenia incydentu (SOD-12): bezpieczeństwo i zgodność. Tylko dopisywanie."""

    __tablename__ = "change_approval"
    __table_args__ = (UniqueConstraint("change_id", "slot"),)
    id: Mapped[uuid.UUID] = _uuid()
    tenant_id: Mapped[uuid.UUID] = _tenant()
    change_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("system_change.id"), index=True)
    # security | compliance
    slot: Mapped[str] = mapped_column(String(12))
    principal_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("principal.id"))
    comment: Mapped[str | None] = mapped_column(Text)
    approved_at: Mapped[datetime] = _created()


class BusinessProcess(Base):
    """Proces banku wspierany przez systemy AI; krytyczność według DORA (funkcja krytyczna lub istotna)."""

    __tablename__ = "business_process"
    id: Mapped[uuid.UUID] = _uuid()
    tenant_id: Mapped[uuid.UUID] = _tenant()
    name: Mapped[str] = mapped_column(String(200))
    description: Mapped[str | None] = mapped_column(Text)
    # critical | important | standard
    criticality: Mapped[str] = mapped_column(String(12), default="standard")
    owner_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("principal.id"))
    created_at: Mapped[datetime] = _created()


class ProcessLink(Base):
    __tablename__ = "process_link"
    __table_args__ = (UniqueConstraint("process_id", "system_id"),)
    id: Mapped[uuid.UUID] = _uuid()
    tenant_id: Mapped[uuid.UUID] = _tenant()
    process_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("business_process.id"), index=True)
    system_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("ai_system.id"), index=True)
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("principal.id"))
    created_at: Mapped[datetime] = _created()



class License(Base):
    """Licencja organizacji (od migracji 0013). Stan liczy app/license.py. Zapis wyłącznie przez panel
    zespołu VAGLIO (rola bazy vaglio_platform); rola aplikacji tylko czyta licencję własnej organizacji."""

    __tablename__ = "license"
    __table_args__ = (CheckConstraint("plan IN ('pro')", name="ck_license_plan"),
                      CheckConstraint("ends_at > starts_at", name="ck_license_period"))
    id: Mapped[uuid.UUID] = _uuid()
    tenant_id: Mapped[uuid.UUID] = _tenant()
    plan: Mapped[str] = mapped_column(String(20), default="pro", server_default="pro")
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    ends_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    created_by: Mapped[str] = mapped_column(String(200))
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), server_default=func.now(), nullable=False
    )


class LicenseNotice(Base):
    """Wysłane przypomnienie o licencji: każdy rodzaj raz na licencję (app/reminders.py)."""

    __tablename__ = "license_notice"
    __table_args__ = (UniqueConstraint("license_id", "kind", name="uq_license_notice_kind"),)
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    license_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("license.id"), index=True)
    kind: Mapped[str] = mapped_column(String(40))
    recipients: Mapped[int] = mapped_column(Integer, default=0)
    sent_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), server_default=func.now(), nullable=False
    )


class PlatformAudit(Base):
    """Dziennik działań zespołu VAGLIO w panelu operatora (tylko dopisywanie)."""

    __tablename__ = "platform_audit"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), server_default=func.now(), nullable=False
    )
    actor: Mapped[str] = mapped_column(String(200))
    action: Mapped[str] = mapped_column(String(80))
    tenant_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("tenant.id"), nullable=True, index=True)
    details: Mapped[dict] = mapped_column(JSONB, default=dict)


class LegalAcceptance(Base):
    """Akceptacja Regulaminu (`terms`) albo Umowy powierzenia (`dpa`) przez administratora organizacji
    (od migracji 0015, tylko dopisywanie). Dowód zawarcia umowy: kto, kiedy, która wersja i skrót jej tekstu.
    Wersje bieżące: app/legal.py. Panel zespołu tylko czyta (bez akceptacji w imieniu klienta)."""

    __tablename__ = "legal_acceptance"
    __table_args__ = (
        UniqueConstraint("tenant_id", "document", "version", name="uq_legal_acceptance_version"),
        CheckConstraint("document IN ('terms', 'dpa')", name="ck_legal_acceptance_document"),
    )
    id: Mapped[uuid.UUID] = _uuid()
    tenant_id: Mapped[uuid.UUID] = _tenant()
    principal_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("principal.id"), nullable=False)
    # Adres w chwili akceptacji: konto może później zmienić adres albo zostać dezaktywowane
    email: Mapped[str] = mapped_column(String(200))
    document: Mapped[str] = mapped_column(String(16))
    version: Mapped[str] = mapped_column(String(32))
    text_sha256: Mapped[str] = mapped_column(String(64))
    locale: Mapped[str] = mapped_column(String(8), default="pl")
    # Data ustawiana po stronie aplikacji (bez INSERT ... RETURNING)
    accepted_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), server_default=func.now(), nullable=False
    )
