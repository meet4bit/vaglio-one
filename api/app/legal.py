"""Regulamin i Umowa powierzenia akceptowane w aplikacji (Regulamin pkt 5.3 lit. c, Umowa powierzenia pkt 1.2).

Organizację zakłada zespół VAGLIO. Przy pierwszym logowaniu jej administrator akceptuje bieżące wersje obu
dokumentów w imieniu klienta (bramka OrgSetup). Nowa wersja dokumentu: bramka LegalAccept u administratora.
Do czasu akceptacji pozostali użytkownicy widzą ekran oczekiwania (wariant A), a API odpowiada
403 legal_acceptance_required na wszystko poza /v1/me i /v1/onboarding/* (app/deps.py, tylko przy LEGAL_ENFORCEMENT=true,
czyli w usłudze VAGLIO; własna instalacja nie przyjmuje warunków operatora usługi).

Teksty publikuje strona operatora razem z manifestem skrótów. PREPARED zawiera te skróty. Skrót obejmuje tekst PL i EN łącznie (dowód, który
tekst zaakceptowano); ręcznie: python -m app.legal terms-pl.md terms-en.md.

PUBLISHED = True (od 5 grudnia 2026 r., wersje 1.0 po weryfikacji prawnej): DOCUMENTS zawiera bieżące wersje i przy
LEGAL_ENFORCEMENT=true administrator organizacji musi je zaakceptować. Przełącznik idzie w parze z publikacją tekstów na stronie operatora
(strony /regulamin, /umowa-powierzenia, polityka prywatności i odnośniki w stopce).
Przy PUBLISHED = False DOCUMENTS jest puste i nic nie jest wymagane.
"""
from __future__ import annotations

import hashlib
import sys
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.models import LegalAcceptance, Principal

KINDS = ("terms", "dpa")


@dataclass(frozen=True)
class Document:
    version: str
    sha256: str
    url_pl: str
    url_en: str

    def as_dict(self) -> dict:
        return {"version": self.version, "url_pl": self.url_pl, "url_en": self.url_en}


# Przełącznik publikacji (razem z publikacją tekstów na stronie operatora). Włącza wymóg akceptacji.
PUBLISHED = True

# Wersje i skróty tekstów opublikowanych na stronie operatora.
PREPARED: dict[str, Document] = {
    "terms": Document(
        "2026-12-05", "a9db5178714a7f76589b5dab03bd7b8ec94bd7a30e1dd9453da00382c56b4660",
        "https://vaglio.one/regulamin", "https://vaglio.one/en/terms"),
    "dpa": Document(
        "2026-12-04", "6932830217a387302d2fefb25e51228866f2b7105e3c60fc38d73d40b71dbbad",
        "https://vaglio.one/umowa-powierzenia", "https://vaglio.one/en/data-processing-agreement"),
}

DOCUMENTS: dict[str, Document] = dict(PREPARED) if PUBLISHED else {}


def in_force() -> dict[str, Document]:
    """Dokumenty wymagane w tej instalacji: tylko w usłudze VAGLIO (LEGAL_ENFORCEMENT=true). Własna instalacja,
    środowisko lokalne i wersja demo nie przyjmują warunków operatora usługi: bez tego warunku /v1/me zgłaszałoby
    oczekujące dokumenty, a interfejs zatrzymywałby każdą osobę na bramce akceptacji."""
    return DOCUMENTS if settings.enforce_legal else {}


class LegalError(Exception):
    def __init__(self, status: int, code: str):
        super().__init__(code)
        self.status, self.code = status, code


def _accepted(db: Session, tenant_id) -> dict[str, LegalAcceptance]:
    """Akceptacje bieżących wersji (RLS: tylko własna organizacja)."""
    out: dict[str, LegalAcceptance] = {}
    for doc, cur in in_force().items():
        row = db.scalar(select(LegalAcceptance).where(
            LegalAcceptance.tenant_id == tenant_id, LegalAcceptance.document == doc,
            LegalAcceptance.version == cur.version))
        if row is not None:
            out[doc] = row
    return out


def pending(db: Session, tenant_id) -> list[str]:
    docs = in_force()
    if not docs:
        return []
    done = _accepted(db, tenant_id)
    return [d for d in KINDS if d in docs and d not in done]


def summary(db: Session, tenant_id) -> dict:
    """Pole `legal` w /v1/me."""
    docs = in_force()
    done = _accepted(db, tenant_id) if docs else {}
    return {
        "pending": [d for d in KINDS if d in docs and d not in done],
        "current": {d: docs[d].as_dict() for d in KINDS if d in docs},
        "accepted": {d: {"version": r.version, "at": r.accepted_at.isoformat(), "by": r.email} for d, r in done.items()},
    }


def accept(db: Session, tenant_id, me: Principal, versions: dict[str, str] | None, locale: str, audit) -> list[str]:
    """Zapisuje akceptację wszystkich oczekujących dokumentów. `versions` musi wskazywać bieżące wersje:
    inaczej administrator widział starszy tekst (409). Akceptacja tej samej wersji drugi raz niczego nie dopisuje.
    `audit(action, object_type, object_id, details)` to Ctx.audit: wpis w łańcuchu dziennika organizacji."""
    docs = in_force()
    if not docs:
        return []
    versions = versions or {}
    todo = pending(db, tenant_id)
    for doc in todo:
        if doc not in versions:
            raise LegalError(422, "acceptance_required")
    for doc, ver in versions.items():
        if doc not in docs:
            raise LegalError(422, "acceptance_required")
        if ver != docs[doc].version:
            raise LegalError(409, "legal_version_outdated")
    now = datetime.now(UTC)
    lang = "en" if locale == "en" else "pl"
    for doc in todo:
        cur = docs[doc]
        db.add(LegalAcceptance(id=uuid.uuid4(), tenant_id=tenant_id, principal_id=me.id, email=me.email, document=doc,
                               version=cur.version, text_sha256=cur.sha256, locale=lang, accepted_at=now))
        audit("legal.accept", "tenant", tenant_id,
              {"document": doc, "version": cur.version, "text_sha256": cur.sha256, "email": me.email})
    return todo


def text_sha256(*paths: str) -> str:
    h = hashlib.sha256()
    for p in paths:
        with open(p, "rb") as f:
            h.update(f.read())
    return h.hexdigest()


if __name__ == "__main__":  # python -m app.legal plik_pl plik_en
    print(text_sha256(*sys.argv[1:]))
