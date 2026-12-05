"""Schematy wejściowe API (wyjście budujemy jawnie w routerach, żeby kontrolować widoczność pól)."""
import uuid
from datetime import date

from pydantic import BaseModel as _BaseModel, ConfigDict, Field

# Górne granice dla pól bez własnego limitu: tekst trafia do kolumn Text i JSONB, które same nic nie ograniczają
MAX_TEXT = 20_000
MAX_ITEMS = 500


class BaseModel(_BaseModel):
    """Model żądania: każde pole tekstowe ma najwyżej MAX_TEXT znaków, chyba że pole ustawia mniejszy limit."""
    model_config = ConfigDict(str_max_length=MAX_TEXT)


class IntakeIn(BaseModel):
    name: str = Field(min_length=3, max_length=200)
    purpose: str = Field(default="", max_length=4000)
    department: str | None = None
    owner_id: uuid.UUID | None = None
    deployment: str = Field(default="vendor", pattern="^(vendor|internal)$")
    vendor_id: uuid.UUID | None = None
    model_name: str | None = None
    model_version: str | None = None
    is_ai: bool = True
    prohibited: list[str] = []
    annex_area: str | None = None
    art6_exemptions: list[str] = []
    profiling: bool = False
    interacts_with_people: bool = False
    generates_content: bool = False
    personal_data: bool = False
    special_categories: bool = False
    affects_customers: bool = False
    autonomy: str = Field(default="advisory", pattern="^(advisory|human_in_loop|automated)$")


class SystemPatch(BaseModel):
    version: int
    name: str | None = None
    purpose: str | None = None
    department: str | None = None
    lifecycle_status: str | None = None
    model_name: str | None = None
    model_version: str | None = None
    vendor_id: uuid.UUID | None = None
    next_revalidation: date | None = None


class VendorIn(BaseModel):
    name: str = Field(min_length=2, max_length=200)
    country: str | None = Field(default=None, max_length=2)
    ict_service: str | None = None
    criticality: str = Field(default="standard", pattern="^(critical|important|standard)$")
    dora_register: bool = True
    contact_email: str | None = None
    notes: str | None = None


class ContractIn(BaseModel):
    reference: str = Field(min_length=1, max_length=80)
    service: str = Field(min_length=1, max_length=300)
    start_date: date | None = None
    end_date: date | None = None
    notice_days: int | None = None
    has_exit_strategy: bool = False
    has_ai_clauses: bool = False
    annual_cost: float | None = None
    currency: str = "PLN"


class Control(BaseModel):
    name: str
    status: str = Field(pattern="^(existing|planned)$")
    evidence: str | None = None


class RiskIn(BaseModel):
    system_id: uuid.UUID | None = None
    title: str = Field(min_length=3, max_length=300)
    description: str = ""
    category: str
    source_ref: str | None = None
    owner_id: uuid.UUID | None = None
    inh_l: int = Field(ge=1, le=5)
    inh_i: int = Field(ge=1, le=5)
    cur_l: int = Field(ge=1, le=5)
    cur_i: int = Field(ge=1, le=5)
    res_l: int = Field(ge=1, le=5)
    res_i: int = Field(ge=1, le=5)
    treatment: str = Field(default="mitigate", pattern="^(mitigate|accept|transfer|avoid)$")
    controls: list[Control] = []


class RiskPatch(RiskIn):
    version: int


class AcceptIn(BaseModel):
    until: date


class ValidationIn(BaseModel):
    system_id: uuid.UUID
    kind: str = Field(default="pre_deployment", pattern="^(pre_deployment|revalidation|change)$")
    due_date: date | None = None
    with_template: bool = True


class MetricIn(BaseModel):
    template_code: str | None = None
    custom_name: str | None = None
    card: str
    kind: str = Field(default="primary", pattern="^(primary|secondary)$")
    direction: str = Field(pattern="^(higher|lower|zero)$")
    threshold: float = Field(ge=0, le=1)
    n_planned: int = Field(ge=1, le=100000)
    method: str = Field(pattern="^(judge|deterministic|human|attack)$")
    dataset: str | None = None


class ResultIn(BaseModel):
    metric_id: uuid.UUID
    n: int = Field(ge=1, le=1_000_000)
    successes: int = Field(ge=0)


class ResultsIn(BaseModel):
    note: str | None = Field(default=None, max_length=2000)
    results: list[ResultIn]


class FindingIn(BaseModel):
    title: str = Field(min_length=3, max_length=300)
    description: str = ""
    severity: str = Field(pattern="^(low|medium|high|critical)$")
    metric_id: uuid.UUID | None = None
    owner_id: uuid.UUID | None = None
    due_date: date | None = None


class FindingPatch(BaseModel):
    status: str | None = Field(default=None, pattern="^(open|in_progress|resolved|closed)$")
    remediation: str | None = None
    due_date: date | None = None
    owner_id: uuid.UUID | None = None


class VerdictIn(BaseModel):
    verdict: str = Field(pattern="^(go|conditional|no_go)$")
    note: str | None = None


class ReturnIn(BaseModel):
    """Cofnięcie walidacji z przeglądu planu albo werdyktu do poprawy: uzasadnienie jest obowiązkowe."""
    reason: str = Field(min_length=10, max_length=2000)
