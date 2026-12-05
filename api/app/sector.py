"""Sektor dzierżawcy i przepisy sektorowe.

AI Act i RODO dotyczą każdej firmy. DORA dotyczy podmiotów sektora finansowego (banki, ubezpieczyciele,
firmy inwestycyjne, instytucje płatnicze), a Rekomendacja W UKNF banków. Firma spoza finansów nie widzi
klasyfikacji DORA w incydentach, działań DORA w analizie wpływu ani obowiązku z Rekomendacji W.
"""
SECTORS = ("bank", "financial", "other")


def dora_applies(sector: str) -> bool:
    return sector in ("bank", "financial")


def rec_w_applies(sector: str) -> bool:
    return sector == "bank"


def incident_regimes(sector: str) -> tuple[str, ...]:
    return ("gdpr", "dora", "ai_act") if dora_applies(sector) else ("gdpr", "ai_act")
