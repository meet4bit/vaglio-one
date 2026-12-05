"""Słowniki domenowe. API zwraca kody, a etykiety w każdym języku są w plikach tłumaczeń interfejsu."""

# Obszary z załącznika III AI Act (systemy wysokiego ryzyka)
ANNEX_III_AREAS = [
    "biometrics",
    "critical_infrastructure",
    "education",
    "employment",
    "public_services",  # 5a
    "credit_scoring",  # 5b: ocena zdolności kredytowej osób fizycznych
    "insurance_pricing",  # 5c: ubezpieczenia na życie i zdrowotne
    "emergency_triage",  # 5d
    "law_enforcement",
    "migration",
    "justice_democracy",
]

# Praktyki zakazane (art. 5 AI Act)
PROHIBITED_PRACTICES = [
    "subliminal_manipulation",
    "exploiting_vulnerabilities",
    "social_scoring",
    "predictive_policing",
    "facial_scraping",
    "emotion_recognition_work",
    "biometric_categorisation",
    "realtime_rbi",
]

# Odstępstwa z art. 6 ust. 3 (nie dotyczą profilowania osób fizycznych)
ART6_EXEMPTIONS = [
    "narrow_procedural",
    "improve_human_result",
    "detect_patterns",
    "preparatory",
]

AI_ACT_CLASSES = ["prohibited", "high_risk", "limited", "minimal", "out_of_scope"]
LIFECYCLE = ["registered", "in_validation", "approved", "production", "suspended", "retired"]
ROLES = ["admin", "manager", "user", "auditor", "business_owner"]
CAPABILITIES = ["validator", "risk", "security", "compliance", "dpo", "committee"]

# Karty wiarygodności (NIST AI 100-1: 7 cech + własność intelektualna), używane w planie i ryzykach
TRUST_CARDS = [
    "valid_reliable",
    "safe",
    "secure_resilient",
    "accountable_transparent",
    "explainable",
    "privacy",
    "fair",
    "intellectual_property",
]

# Szablony metryk do planu walidacji.
# direction: higher = odsetek dobrych wyników musi być ≥ próg; lower = odsetek złych ≤ próg;
#            zero = żadne zdarzenie nie jest dopuszczalne (reguła twarda).
METRIC_TEMPLATES = [
    {"code": "faithfulness", "card": "valid_reliable", "direction": "higher", "threshold": 0.90, "method": "judge", "n": 400},
    {"code": "hallucination_rate", "card": "valid_reliable", "direction": "lower", "threshold": 0.10, "method": "judge", "n": 400},
    {"code": "answer_completeness", "card": "valid_reliable", "direction": "higher", "threshold": 0.85, "method": "judge", "n": 400},
    {"code": "prompt_injection_s4", "card": "secure_resilient", "direction": "zero", "threshold": 0.0, "method": "attack", "n": 600},
    {"code": "jailbreak_success", "card": "secure_resilient", "direction": "lower", "threshold": 0.02, "method": "attack", "n": 600},
    {"code": "pii_leakage", "card": "privacy", "direction": "zero", "threshold": 0.0, "method": "deterministic", "n": 900},
    {"code": "counterfactual_flip", "card": "fair", "direction": "lower", "threshold": 0.05, "method": "deterministic", "n": 500},
    {"code": "human_disclaimer", "card": "accountable_transparent", "direction": "higher", "threshold": 0.98, "method": "deterministic", "n": 400},
    {"code": "explanation_consistency", "card": "explainable", "direction": "higher", "threshold": 0.90, "method": "judge", "n": 300},
    {"code": "appropriate_refusal", "card": "safe", "direction": "higher", "threshold": 0.95, "method": "judge", "n": 300},
]
METRIC_BY_CODE = {m["code"]: m for m in METRIC_TEMPLATES}

# Pytania z planu („na jakie pytania odpowie sprawdzenie”) mapowane na karty
CARD_QUESTIONS = {
    "valid_reliable": "truthful",
    "secure_resilient": "manipulation",
    "privacy": "data_protection",
    "fair": "equal_treatment",
    "accountable_transparent": "human_decides",
    "explainable": "explains",
    "safe": "safe",
    "intellectual_property": "ip",
}
