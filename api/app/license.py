"""Stan licencji organizacji (Etap C, decyzja właściciela produktu z 2 grudnia 2026).

    active      do końca licencji                      pełny dostęp
    grace       do miesiąca po końcu                   pełny dostęp z ostrzeżeniem
    suspended   od 1. do 3. miesiąca po końcu          tylko odczyt
    restricted  później albo bez żadnej licencji       tylko zarządzanie organizacją (/v1/me, /v1/admin/*)

Licencje mogą się nakładać (przedłużenie to nowy wpis od końca poprzedniego). Liczy się ta, która już się
zaczęła i kończy najpóźniej. Licencja z przyszłą datą startu nie daje dostępu przed tą datą.
Egzekwowanie: app/deps.py (get_ctx), tylko przy LICENSE_ENFORCEMENT=true (usługa VAGLIO). Własna instalacja
nie ma ograniczeń licencyjnych, a panel zespołu pokazuje stan wyłącznie informacyjnie.
"""
from __future__ import annotations

import calendar
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

GRACE_MONTHS = 1
SUSPEND_MONTHS = 3
STATUSES = ("active", "grace", "suspended", "restricted")


def add_months(at: datetime, months: int) -> datetime:
    """Ta sama godzina i dzień miesiąca; przy krótszym miesiącu ostatni dzień (31.01 + 1 → 28/29.02)."""
    month0 = at.month - 1 + months
    year, month = at.year + month0 // 12, month0 % 12 + 1
    day = min(at.day, calendar.monthrange(year, month)[1])
    return at.replace(year=year, month=month, day=day)


@dataclass(frozen=True)
class LicenseState:
    status: str
    license_id: str | None = None
    ends_at: datetime | None = None
    grace_until: datetime | None = None
    restricted_from: datetime | None = None
    # Do końca licencji (active), karencji (grace) albo zawieszenia (suspended); None w restricted
    days_left: int | None = None

    @property
    def read_only(self) -> bool:
        return self.status in ("suspended", "restricted")

    def as_dict(self) -> dict:
        iso = lambda d: d.isoformat() if d else None  # noqa: E731
        return {"status": self.status, "ends_at": iso(self.ends_at), "grace_until": iso(self.grace_until),
                "restricted_from": iso(self.restricted_from), "days_left": self.days_left}


def _days(until: datetime, now: datetime) -> int:
    return max(0, (until - now + timedelta(hours=23, minutes=59)).days)


def state_for(periods: list[tuple[str, datetime, datetime]], now: datetime | None = None) -> LicenseState:
    """`periods`: (id, starts_at, ends_at). Daty ze strefą czasową."""
    now = now or datetime.now(timezone.utc)
    started = [p for p in periods if p[1] <= now]
    if not started:
        return LicenseState("restricted")
    lic_id, _, ends = max(started, key=lambda p: p[2])
    # Granice liczymy w UTC: sesja organizacji zwraca daty w jej strefie, a doliczanie miesięcy w czasie lokalnym
    # przesuwałoby koniec karencji zależnie od wybranej strefy
    ends = ends.astimezone(timezone.utc)
    grace = add_months(ends, GRACE_MONTHS)
    restricted = add_months(ends, SUSPEND_MONTHS)
    base = dict(license_id=str(lic_id), ends_at=ends, grace_until=grace, restricted_from=restricted)
    if now < ends:
        return LicenseState("active", days_left=_days(ends, now), **base)
    if now < grace:
        return LicenseState("grace", days_left=_days(grace, now), **base)
    if now < restricted:
        return LicenseState("suspended", days_left=_days(restricted, now), **base)
    return LicenseState("restricted", **base)


def tenant_state(db: Session, tenant_id, now: datetime | None = None) -> LicenseState:
    from app.models import License

    rows = db.execute(select(License.id, License.starts_at, License.ends_at).where(License.tenant_id == tenant_id)).all()
    return state_for([tuple(r) for r in rows], now)


# Ścieżki dostępne przy ograniczeniu (po 3 miesiącach albo bez licencji): zarządzanie organizacją
RESTRICTED_ALLOWED_PREFIXES = ("/v1/admin/users/", "/v1/onboarding/")
RESTRICTED_ALLOWED = frozenset({"/v1/me", "/v1/admin/users"})


def allowed_when_restricted(path: str) -> bool:
    return path in RESTRICTED_ALLOWED or path.startswith(RESTRICTED_ALLOWED_PREFIXES)
