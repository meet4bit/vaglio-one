"""Reguły wstępnej klasyfikacji AI Act na podstawie odpowiedzi ze zgłoszenia.

Wynik jest wstępny: ostateczną klasyfikację potwierdza osoba z uprawnieniem `compliance`.
Funkcja zwraca wyłącznie kody (klasa, powody, obowiązki), które tłumaczy interfejs.
"""
from dataclasses import dataclass, field

from app.catalog import ANNEX_III_AREAS, ART6_EXEMPTIONS, PROHIBITED_PRACTICES
from app.sector import rec_w_applies


@dataclass
class IntakeAnswers:
    is_ai: bool = True
    prohibited: list[str] = field(default_factory=list)
    annex_area: str | None = None
    art6_exemptions: list[str] = field(default_factory=list)
    profiling: bool = False
    interacts_with_people: bool = False
    generates_content: bool = False
    personal_data: bool = False
    special_categories: bool = False
    affects_customers: bool = False
    autonomy: str = "advisory"  # advisory | human_in_loop | automated


@dataclass
class ClassificationResult:
    ai_act_class: str
    validation_profile: str
    reasons: list[str]
    obligations: list[str]
    warnings: list[str]

    def as_dict(self) -> dict:
        return {
            "ai_act_class": self.ai_act_class,
            "validation_profile": self.validation_profile,
            "reasons": self.reasons,
            "obligations": self.obligations,
            "warnings": self.warnings,
        }


HIGH_RISK_OBLIGATIONS = [
    "risk_management",  # art. 9
    "data_governance",  # art. 10
    "technical_documentation",  # art. 11, zał. IV
    "record_keeping",  # art. 12
    "transparency_deployers",  # art. 13
    "human_oversight",  # art. 14
    "accuracy_robustness",  # art. 15
    "deployer_obligations",  # art. 26
    "eu_database_registration",  # art. 49
    "post_market_monitoring",  # art. 72
    "serious_incident_reporting",  # art. 73
]


def classify(a: IntakeAnswers, sector: str = "bank") -> ClassificationResult:
    reasons: list[str] = []
    obligations: list[str] = []
    warnings: list[str] = []

    prohibited = [p for p in a.prohibited if p in PROHIBITED_PRACTICES]
    area = a.annex_area if a.annex_area in ANNEX_III_AREAS else None
    exemptions = [e for e in a.art6_exemptions if e in ART6_EXEMPTIONS]

    if not a.is_ai:
        return ClassificationResult("out_of_scope", "low", ["not_ai_system"], [], [])

    if prohibited:
        reasons += [f"prohibited:{p}" for p in prohibited]
        return ClassificationResult(
            "prohibited", "high", reasons, ["stop_use"], ["prohibited_practice_detected"]
        )

    if area:
        if exemptions and not a.profiling:
            reasons.append(f"annex_iii:{area}")
            reasons += [f"art6_exemption:{e}" for e in exemptions]
            warnings.append("art6_assessment_required")  # art. 6 ust. 4: udokumentowana ocena
            ai_class = "limited" if (a.interacts_with_people or a.generates_content) else "minimal"
        else:
            reasons.append(f"annex_iii:{area}")
            if exemptions and a.profiling:
                warnings.append("profiling_overrides_exemption")
            ai_class = "high_risk"
    elif a.interacts_with_people or a.generates_content:
        ai_class = "limited"
        if a.interacts_with_people:
            reasons.append("interacts_with_people")
        if a.generates_content:
            reasons.append("generates_content")
    else:
        ai_class = "minimal"
        reasons.append("no_high_risk_trigger")

    # Obowiązki
    obligations.append("ai_literacy")  # art. 4 dotyczy wszystkich
    if ai_class == "high_risk":
        obligations += HIGH_RISK_OBLIGATIONS
        if area in ("credit_scoring", "insurance_pricing", "public_services"):
            obligations.append("fria")  # art. 27
    if ai_class in ("high_risk", "limited") and (a.interacts_with_people or a.generates_content):
        obligations.append("transparency_art50")
    if a.personal_data and (ai_class == "high_risk" or a.special_categories or a.profiling):
        obligations.append("dpia")  # art. 35 RODO
    if rec_w_applies(sector) and (a.affects_customers or ai_class == "high_risk"):
        obligations.append("model_risk_rec_w")  # Rekomendacja W KNF, tylko banki
    if a.autonomy == "automated" and a.personal_data and a.affects_customers:
        obligations.append("gdpr_art22")
        warnings.append("automated_decision")

    # Profil walidacji
    if ai_class == "high_risk":
        profile = "high"
    elif ai_class == "limited" and (a.affects_customers or a.personal_data):
        profile = "medium"
    elif a.affects_customers and a.autonomy != "advisory":
        profile = "medium"
    else:
        profile = "low"

    return ClassificationResult(ai_class, profile, reasons, obligations, warnings)
