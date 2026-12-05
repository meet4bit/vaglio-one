"""Polityka uprawnień po stronie serwera (PDP), zgodnie z `07_Architektura/Model_rol_RBAC.md`.

W architekturze docelowej te reguły przechodzą do OPA (Rego). Tu są w jednym module z testami,
żeby było jasne, co egzekwujemy. Ukrycie pozycji w menu nie jest kontrolą dostępu: każda operacja
jest sprawdzana tutaj.
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass

from sqlalchemy import event, func, or_, select
from sqlalchemy.orm import Session

from app.models import AISystem, Principal, Run, Signature, SystemRelation, Validation


class Forbidden(Exception):
    def __init__(self, code: str, object_type: str | None = None, object_id=None):
        super().__init__(code)
        self.code = code
        self.object_type = object_type
        self.object_id = object_id


# --- atrybuty osoby ---------------------------------------------------------------

def has(me: Principal, cap: str) -> bool:
    return cap in (me.capabilities or [])


def is_admin(me: Principal) -> bool:
    return me.role == "admin"


def is_auditor(me: Principal) -> bool:
    return me.role == "auditor"


def is_owner_role(me: Principal) -> bool:
    return me.role == "business_owner"


def is_board(me: Principal) -> bool:
    return me.role == "manager" and me.line == "organ"


def is_l2(me: Principal) -> bool:
    return me.line == "2" and me.role in ("user", "manager")


def is_l1(me: Principal) -> bool:
    return me.line == "1" and me.role in ("user", "manager")


def sees_all_content(me: Principal) -> bool:
    """Linia 2, audytor i zarząd (odczyt) widzą cały dzierżawcę."""
    return is_l2(me) or is_auditor(me) or is_board(me)


def can_write(me: Principal) -> bool:
    return not (is_admin(me) or is_auditor(me) or is_board(me))


# --- zakres systemów ---------------------------------------------------------------

SCOPE_KINDS_L1 = ("developer_of", "owner_of", "advisor_of")
# SOD-01: z walidacji wyklucza też rejestracja systemu (wybór odpowiedzi do klasyfikacji)
SOD01_KINDS = (*SCOPE_KINDS_L1, "registrant_of")


def scoped_system_ids(db: Session, me: Principal):
    """Podzapytanie z identyfikatorami systemów w zakresie osoby albo None (= wszystkie)."""
    if is_admin(me):
        return select(SystemRelation.system_id).where(SystemRelation.id.is_(None))  # pusty zbiór
    if sees_all_content(me):
        return None
    kinds = ("owner_of",) if is_owner_role(me) else SCOPE_KINDS_L1
    return select(SystemRelation.system_id).where(
        SystemRelation.principal_id == me.id,
        SystemRelation.kind.in_(kinds),
        or_(SystemRelation.valid_to.is_(None), SystemRelation.valid_to >= select_today()),
    )


def select_today():
    from sqlalchemy import func

    return func.current_date()


_REL_CACHE = "relations_of_principal"


def _my_relations(db: Session, me: Principal) -> dict[uuid.UUID, set[str]]:
    """Wszystkie relacje osoby wczytane raz na sesję (żądanie) zamiast jednego zapytania na system.

    Pamięć jest kasowana, gdy w sesji pojawia się nowa, zmieniona albo usunięta relacja.
    """
    pending = any(isinstance(o, SystemRelation) for o in (*db.new, *db.dirty, *db.deleted))
    cache = db.info.get(_REL_CACHE)
    if pending or cache is None or cache[0] != me.id:
        rels: dict[uuid.UUID, set[str]] = {}
        for sid, kind in db.execute(select(SystemRelation.system_id, SystemRelation.kind)
                                    .where(SystemRelation.principal_id == me.id)):
            rels.setdefault(sid, set()).add(kind)
        cache = (me.id, rels)
        db.info[_REL_CACHE] = cache
    return cache[1]


@event.listens_for(Session, "after_flush")
def _drop_relation_cache(session: Session, _ctx) -> None:
    if any(isinstance(o, SystemRelation) for o in (*session.new, *session.dirty, *session.deleted)):
        session.info.pop(_REL_CACHE, None)


@event.listens_for(Session, "after_rollback")
def _drop_relation_cache_on_rollback(session: Session) -> None:
    session.info.pop(_REL_CACHE, None)


def relations_to(db: Session, me: Principal, system_id: uuid.UUID) -> set[str]:
    return set(_my_relations(db, me).get(system_id, ()))


def require_system_read(db: Session, me: Principal, system: AISystem) -> None:
    if is_admin(me):
        raise Forbidden("admin_no_content", "ai_system", system.id)
    if sees_all_content(me):
        return
    kinds = {"owner_of"} if is_owner_role(me) else set(SCOPE_KINDS_L1)
    if not (relations_to(db, me, system.id) & kinds):
        raise Forbidden("out_of_scope", "ai_system", system.id)


def system_edit_mode(db: Session, me: Principal, system: AISystem) -> str | None:
    """Zwraca 'full', 'business', 'technical' albo None."""
    if not can_write(me):
        return None
    if me.role == "manager" and me.line in ("1", "2"):
        if me.line == "2" or relations_to(db, me, system.id) & set(SCOPE_KINDS_L1):
            return "full"
    rel = relations_to(db, me, system.id)
    if is_owner_role(me) and "owner_of" in rel:
        return "business"
    if me.role == "user" and me.line == "1" and "developer_of" in rel:
        return "technical"
    return None


def can_intake(me: Principal) -> bool:
    return me.role in ("manager", "user", "business_owner") and me.line != "organ"


def can_confirm_classification(me: Principal) -> bool:
    return is_l2(me) and has(me, "compliance")


# --- dostawcy -----------------------------------------------------------------------

def can_read_vendors_all(me: Principal) -> bool:
    return is_l2(me) or is_auditor(me) or (me.role == "manager" and me.line != "organ")


def can_write_vendors(me: Principal) -> bool:
    if me.role == "manager" and me.line in ("1", "2"):
        return True
    return is_l2(me) and (has(me, "compliance") or has(me, "security"))


# --- ryzyka -------------------------------------------------------------------------

def can_create_risk(me: Principal) -> bool:
    if not can_write(me):
        return False
    return me.role in ("manager", "user") or is_owner_role(me)


def can_assess_risk(me: Principal) -> bool:
    return is_l2(me) and (has(me, "risk") or has(me, "security"))


def acceptance_authority(me: Principal, residual: int, appetite: int, high_risk_system: bool,
                         is_system_owner: bool) -> bool:
    """SOD-05: w apetycie właściciel biznesowy systemu (nie HRAIS) albo manager z `risk`;
    ponad apetytem lub HRAIS: manager z `committee`."""
    if residual <= appetite and not high_risk_system:
        return (is_owner_role(me) and is_system_owner) or (me.role == "manager" and has(me, "risk"))
    return me.role == "manager" and has(me, "committee")


# --- walidacje ----------------------------------------------------------------------

def require_validator(me: Principal) -> None:
    if not (is_l2(me) and has(me, "validator")):
        raise Forbidden("validator_required")


def require_independent(db: Session, me: Principal, system_id: uuid.UUID) -> None:
    """SOD-01: autor (twórca, właściciel, doradca, rejestrujący) nie waliduje systemu."""
    conflict = relations_to(db, me, system_id) & set(SOD01_KINDS)
    if conflict:
        raise Forbidden("sod01_author_cannot_validate", "ai_system", system_id)


# Cofnięcie do poprawy (POST /v1/validations/{id}/return) unieważnia podpisy swojego etapu. Podpisy są dopisywane
# (tabela tylko do dopisywania), więc obowiązuje ostatni podpis danego rodzaju złożony po ostatnim cofnięciu.
RETURN_KIND = {"plan_author": "plan_returned", "plan_approver": "plan_returned",
               "verdict_first": "verdict_returned", "verdict_second": "verdict_returned"}


def current_signatures(signatures: list[Signature]) -> list[Signature]:
    """Podpisy obowiązujące (bez unieważnionych cofnięciem i bez samych wpisów o cofnięciu), najstarsze pierwsze."""
    current: dict[str, Signature] = {}
    for sig in sorted(signatures, key=lambda x: (x.signed_at, str(x.id))):
        if sig.kind in RETURN_KIND.values():
            for kind, reset in RETURN_KIND.items():
                if reset == sig.kind:
                    current.pop(kind, None)
        else:
            current[sig.kind] = sig
    return sorted(current.values(), key=lambda x: x.signed_at)


def current_signature(db: Session, validation_id: uuid.UUID, kind: str) -> Signature | None:
    stmt = select(Signature).where(Signature.validation_id == validation_id, Signature.kind == kind)
    reset = RETURN_KIND.get(kind)
    if reset:
        last_return = (select(func.max(Signature.signed_at))
                       .where(Signature.validation_id == validation_id, Signature.kind == reset).scalar_subquery())
        stmt = stmt.where(or_(last_return.is_(None), Signature.signed_at > last_return))
    return db.scalars(stmt.order_by(Signature.signed_at.desc()).limit(1)).first()


def signer(db: Session, validation_id: uuid.UUID, kind: str) -> uuid.UUID | None:
    sig = current_signature(db, validation_id, kind)
    return sig.principal_id if sig else None


def run_authors(db: Session, validation_id: uuid.UUID) -> set[uuid.UUID]:
    return set(db.scalars(select(Run.started_by).where(Run.validation_id == validation_id)))


def results_visible(me: Principal, validation: Validation) -> bool:
    """Linia 1 i właściciel biznesowy widzą wyniki 2. LoD dopiero po podpisaniu werdyktu."""
    if sees_all_content(me):
        return True
    return validation.status == "closed"


def visible_verdict(me: Principal, validation: Validation) -> str | None:
    """Werdykt w zestawieniach poza kartą walidacji (karta systemu, odstępstwo): przed zamknięciem walidacji
    widzi go tylko ten, kto widzi wyniki. Projekt werdyktu w toku zatwierdzania nie trafia do linii 1."""
    return validation.verdict if results_visible(me, validation) else None


def thresholds_visible(me: Principal, validation: Validation) -> bool:
    """Progi i liczności są ukryte przed linią 1 do podpisu werdyktu (niezależność walidacji)."""
    return results_visible(me, validation)


def can_read_audit(me: Principal) -> bool:
    return is_auditor(me) or (is_l2(me) and has(me, "security"))


def ensure_admin(me: Principal) -> None:
    """Zakładanie i zmiana kont oraz dane organizacji: tylko administrator."""
    if not is_admin(me):
        raise Forbidden("admin_only")


def can_read_users(me: Principal) -> bool:
    return is_admin(me) or is_auditor(me) or (me.role == "manager" and me.line != "organ")


@dataclass
class MenuItem:
    key: str
    visible: bool


def menu_for(me: Principal) -> list[str]:
    """Pozycje menu widoczne dla roli (tylko wygoda; kontrola dostępu jest w API)."""
    if is_admin(me):
        return ["dashboard", "tasks", "administration"]
    items = ["dashboard", "tasks", "systems", "vendors", "impact", "risks", "validations",
             "exceptions", "changes", "monitoring", "incidents", "reports"]
    if is_board(me):
        items = ["dashboard", "tasks", "systems", "risks", "validations", "reports"]
    if is_l2(me) or is_auditor(me):
        items.append("libraries")
    if can_read_users(me) or can_read_audit(me):
        items.append("administration")
    return items


# --- wyjątki i akceptacje (SOD-06) ----------------------------------------------------

EXCEPTION_MAX_DAYS = {"block_deviation": 90, "requirement_deviation": 365}
SLOT_CAPABILITY = {"risk": "risk", "security": "security"}


def can_request_exception(me: Principal) -> bool:
    """Wniosek składa linia 1 (zespół AI lub właściciel biznesowy) dla systemów w swoim zakresie."""
    return can_write(me) and (is_l1(me) or is_owner_role(me))


def exception_slots_for(me: Principal, needs_committee: bool) -> list[str]:
    """Które miejsca decyzji osoba może zająć: risk (CRO) i/lub security (CISO)."""
    if me.role != "manager" or me.line not in ("2", "organ"):
        return []
    if needs_committee and not has(me, "committee"):
        return []
    return [slot for slot, cap in SLOT_CAPABILITY.items() if has(me, cap)]
