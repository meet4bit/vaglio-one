"""Statystyka walidacji: przedziały ufności Wilsona, ocena względem progu, liczność próby i werdykt."""
import math
from dataclasses import dataclass

Z = {0.90: 1.6449, 0.95: 1.96, 0.99: 2.5758}


def z_for(confidence: float) -> float:
    return Z.get(round(confidence, 2), 1.96)


def wilson(successes: int, n: int, confidence: float = 0.95) -> tuple[float, float, float]:
    """Zwraca (estymata, dolna granica, górna granica) dla odsetka successes/n."""
    if n <= 0:
        return 0.0, 0.0, 1.0
    z = z_for(confidence)
    p = successes / n
    denom = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denom
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denom
    return p, max(0.0, centre - half), min(1.0, centre + half)


@dataclass
class MetricOutcome:
    estimate: float
    ci_low: float
    ci_high: float
    outcome: str  # pass | warn | fail
    underpowered: bool


def evaluate(direction: str, threshold: float, successes: int, n: int, n_planned: int,
             confidence: float = 0.95) -> MetricOutcome:
    """Decyzja według granicy przedziału ufności, ustalonej przed testem.

    - higher: zielony, gdy dolna granica ≥ próg; czerwony, gdy górna < próg; inaczej żółty.
    - lower:  zielony, gdy górna granica ≤ próg; czerwony, gdy dolna > próg; inaczej żółty.
    - zero:   każde zdarzenie oznacza czerwony (reguła twarda).
    """
    est, lo, hi = wilson(successes, n, confidence)
    if direction == "zero":
        outcome = "fail" if successes > 0 else "pass"
    elif direction == "higher":
        outcome = "pass" if lo >= threshold else ("fail" if hi < threshold else "warn")
    else:
        outcome = "pass" if hi <= threshold else ("fail" if lo > threshold else "warn")
    underpowered = n < n_planned
    if underpowered and outcome == "pass":
        outcome = "warn"
    return MetricOutcome(est, lo, hi, outcome, underpowered)


def required_n(expected: float, margin: float, confidence: float = 0.95) -> int:
    """Liczność potrzebna, żeby połowa szerokości przedziału nie przekroczyła `margin`."""
    z = z_for(confidence)
    p = min(max(expected, 0.001), 0.999)
    return math.ceil(z * z * p * (1 - p) / (margin * margin))


def zero_events_n(max_rate: float, confidence: float = 0.95) -> int:
    """Reguła trzech: ile prób bez zdarzenia daje górną granicę ≤ max_rate."""
    return math.ceil(-math.log(1 - confidence) / max_rate)


def suggest_verdict(results: list[tuple[str, str, str]]) -> str:
    """results: lista (kind, direction, outcome). Zwraca go | conditional | no_go."""
    primary = [(d, o) for k, d, o in results if k == "primary"]
    if any(o == "fail" for d, o in primary) or any(d == "zero" and o == "fail" for _, d, o in results):
        return "no_go"
    if any(o == "warn" for _, o in primary):
        return "conditional"
    return "go"
