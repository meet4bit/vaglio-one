"""Przypomnienia o licencji: uruchamiane raz dziennie (entrypoint.sh reminders, cron na hoście aplikacji).

Dla każdej organizacji liczy się licencja, która kończy się najpóźniej (przedłużenie z góry wyłącza
przypomnienia). Terminy względem końca licencji E, końca karencji G = E + 1 mies. i ograniczenia R = E + 3 mies.:

    before_30, before_14, before_7, before_1   E − 30/14/7/1 dni
    ended                                       E
    suspend_7, suspended                        G − 7 dni, G
    restrict_14, restricted                     R − 14 dni, R

Wysyłamy tylko najnowszy przypadający rodzaj (po przerwie w działaniu crona nie przychodzi seria starszych
wiadomości). Wpis w license_notice powstaje przed wysyłką i jest unikalny dla (licencja, rodzaj), więc każda
wiadomość idzie najwyżej raz. Adresaci: aktywni administratorzy organizacji i kopia dla zespołu (MAIL_TEAM_TO).
"""
from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import mail
from app.config import settings
from app.license import GRACE_MONTHS, SUSPEND_MONTHS, add_months
from app.models import License, LicenseNotice, Principal, Tenant

log = logging.getLogger("vaglio.reminders")
WARSAW = ZoneInfo("Europe/Warsaw")


def schedule(ends: datetime) -> list[tuple[str, datetime, datetime]]:
    """(rodzaj, kiedy wysłać, data podawana w treści), rosnąco po dacie wysyłki."""
    grace, restricted = add_months(ends, GRACE_MONTHS), add_months(ends, SUSPEND_MONTHS)
    d = timedelta(days=1)
    return [
        ("before_30", ends - 30 * d, ends), ("before_14", ends - 14 * d, ends), ("before_7", ends - 7 * d, ends),
        ("before_1", ends - d, ends), ("ended", ends, grace), ("suspend_7", grace - 7 * d, grace),
        ("suspended", grace, restricted), ("restrict_14", restricted - 14 * d, restricted),
        ("restricted", restricted, restricted),
    ]


# Zapowiedzi („za 30 dni”, „jutro”) liczymy po dniach kalendarzowych: wychodzą przy pierwszym uruchomieniu
# w dniu, na który przypadają. Liczone co do minuty wychodziłyby dzień później, bo licencja kończy się
# o 23:59, a zadanie działa rano. Komunikaty o fakcie (koniec, zawieszenie, ograniczenie) dopiero po fakcie.
ADVANCE = ("before_30", "before_14", "before_7", "before_1", "suspend_7", "restrict_14")


def _due_at(kind: str, at: datetime) -> datetime:
    if kind not in ADVANCE:
        return at
    return at.astimezone(WARSAW).replace(hour=0, minute=0, second=0, microsecond=0)


def due_kind(ends: datetime, now: datetime) -> tuple[str, datetime] | None:
    due = [(kind, shown) for kind, at, shown in schedule(ends) if _due_at(kind, at) <= now]
    return due[-1] if due else None


def run(db: Session, now: datetime | None = None, send=mail.send) -> list[tuple[str, str]]:
    """Zwraca listę (slug organizacji, rodzaj) wysłanych przypomnień."""
    now = now or datetime.now(UTC)
    sent: list[tuple[str, str]] = []
    latest: dict = {}
    # Ta sama licencja co w app/license.py (state_for): tylko rozpoczęte. Licencja z datą startu w przyszłości
    # nie może wyciszyć ostrzeżeń o bieżącej, która właśnie się kończy.
    for x in db.scalars(select(License).where(License.starts_at <= now)):
        if x.tenant_id not in latest or x.ends_at > latest[x.tenant_id].ends_at:
            latest[x.tenant_id] = x
    for tenant_id, licence in latest.items():
        due = due_kind(licence.ends_at, now)
        if due is None:
            continue
        kind, shown = due
        if db.scalar(select(LicenseNotice.id).where(LicenseNotice.license_id == licence.id, LicenseNotice.kind == kind)):
            continue
        tenant = db.get(Tenant, tenant_id)
        admins = db.scalars(select(Principal.email).where(Principal.tenant_id == tenant_id, Principal.role == "admin",
                                                          Principal.active.is_(True))).all()
        # Najpierw wpis (unikalny), potem wysyłka: równoległe uruchomienie nie wyśle drugi raz
        notice = LicenseNotice(license_id=licence.id, kind=kind, recipients=len(admins))
        db.add(notice)
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            continue
        date = shown.astimezone(WARSAW).strftime("%d.%m.%Y")
        delivered = sum(bool(send(mail.license_reminder(to=email, kind=kind, organisation=tenant.name, date=date,
                                                        lang="pl"))) for email in admins)
        if settings.mail_team_to:
            send(mail.license_reminder(to=settings.mail_team_to, kind=kind, organisation=tenant.name, date=date,
                                       lang="pl", copy_for_team=True))
        if admins and delivered == 0:
            # Żaden administrator nie dostał wiadomości: wpis znika, następne uruchomienie spróbuje ponownie.
            # Częściowa wysyłka zostaje odnotowana (liczba doręczonych), żeby nie wysyłać drugi raz tym, którzy dostali.
            db.delete(notice)
            db.commit()
            log.warning("przypomnienie %s dla %s nie zostało wysłane, ponowna próba przy następnym uruchomieniu",
                        kind, tenant.slug)
            continue
        if delivered != notice.recipients:
            notice.recipients = delivered
            db.commit()
        sent.append((tenant.slug, kind))
    return sent


def main() -> None:
    from app.platform_api import _sessions

    logging.basicConfig(level=logging.INFO)
    if not settings.enforce_license:
        print("[reminders] LICENSE_ENFORCEMENT wyłączone: brak przypomnień o licencjach")
        return
    with _sessions()() as db:
        sent = run(db)
    print(f"[reminders] wysłane: {len(sent)} " + ", ".join(f"{s}:{k}" for s, k in sent))


if __name__ == "__main__":
    main()
