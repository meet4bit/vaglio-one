"""Walidacje: plan z progami ustalonymi przed testem (4-eyes), wyniki z przedziałami ufności,
ustalenia i werdykt z dwoma podpisami. Reguły SOD-01, 02, 03 i 04 z `Model_rol_RBAC.md`.

Przebiegi: wyniki można wprowadzić ręcznie (z narzędzia testowego) albo wygenerować przebieg
symulowany na danych syntetycznych, żeby przejść cały proces bez silnika testów.
"""
import re
import uuid
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends
from sqlalchemy import delete, func, select

from app import authz, stats
from app.catalog import METRIC_BY_CODE, METRIC_TEMPLATES
from app.deps import ApiError, Ctx, get_ctx
from app.ledger import add_evidence, canonical, sha256
from app.models import (
    AISystem,
    AuditEvent,
    Finding,
    MetricResult,
    PlanMetric,
    Principal,
    Run,
    Signature,
    SystemRelation,
    Validation,
)
from app.routers.common import ensure, get_locked, get_or_404, iso, next_ref, owner_of, people_map, person
from app.schemas import FindingIn, FindingPatch, MetricIn, ResultsIn, ReturnIn, ValidationIn, VerdictIn

router = APIRouter(prefix="/v1/validations", tags=["validations"])

# Cofnięcie do poprawy (CR8): z przeglądu planu do szkicu, z przeglądu werdyktu do wprowadzonych wyników
RETURNABLE = {"plan_review": ("draft", "plan_returned"), "verdict_review": ("results_ready", "verdict_returned")}
RETURN_STAGE = {"plan_returned": "plan", "verdict_returned": "verdict"}

STEP = {"draft": 1, "plan_review": 1, "testing": 2, "results_ready": 3, "verdict_review": 4, "closed": 4}

# Domyślny zestaw metryk według profilu walidacji
PROFILE_TEMPLATE = {
    "high": ["faithfulness", "hallucination_rate", "prompt_injection_s4", "pii_leakage",
             "counterfactual_flip", "human_disclaimer", "explanation_consistency"],
    "medium": ["faithfulness", "hallucination_rate", "jailbreak_success", "pii_leakage", "human_disclaimer"],
    "low": ["faithfulness", "pii_leakage", "appropriate_refusal"],
}


# --- pomocnicze -----------------------------------------------------------------------

def _metrics(ctx: Ctx, v: Validation) -> list[PlanMetric]:
    return list(ctx.db.scalars(
        select(PlanMetric).where(PlanMetric.validation_id == v.id).order_by(PlanMetric.position, PlanMetric.id)))


def _plan_payload(v: Validation, system: AISystem, metrics: list[PlanMetric]) -> dict:
    return {
        "validation": v.ref, "system": system.ref, "profile": v.profile, "confidence": v.confidence,
        "metrics": [{"code": m.template_code, "name": m.custom_name, "card": m.card, "kind": m.kind,
                     "direction": m.direction, "threshold": m.threshold, "n": m.n_planned,
                     "method": m.method, "dataset": m.dataset} for m in metrics],
    }


def _latest_results(ctx: Ctx, v: Validation) -> dict[uuid.UUID, MetricResult]:
    latest: dict[uuid.UUID, MetricResult] = {}
    for r in ctx.db.scalars(select(MetricResult).where(MetricResult.validation_id == v.id)
                            .order_by(MetricResult.created_at.desc())):
        latest.setdefault(r.metric_id, r)
    return latest


def _suggested(metrics: list[PlanMetric], latest: dict) -> str | None:
    rows = [(m.kind, m.direction, latest[m.id].outcome) for m in metrics if m.id in latest]
    if not rows or len(rows) < len(metrics):
        return None
    return stats.suggest_verdict(rows)


def _check_read(ctx: Ctx, v: Validation) -> AISystem:
    s = ctx.db.get(AISystem, v.system_id)
    authz.require_system_read(ctx.db, ctx.me, s)
    return s


def _sign(ctx: Ctx, v: Validation, kind: str, payload_hash: str) -> None:
    ctx.db.add(Signature(tenant_id=ctx.tenant_id, validation_id=v.id, kind=kind,
                         principal_id=ctx.me.id, payload_hash=payload_hash))


def _brief(v: Validation, system: AISystem | None, people) -> dict:
    return {"id": str(v.id), "ref": v.ref, "kind": v.kind, "profile": v.profile, "status": v.status,
            "step": STEP[v.status], "verdict": v.verdict if v.status == "closed" else None,
            "system": {"id": str(system.id), "ref": system.ref, "name": system.name,
                       "ai_act_class": system.ai_act_class} if system else None,
            "lead": person(people.get(v.lead_validator_id)), "due_date": iso(v.due_date),
            "created_at": iso(v.created_at), "closed_at": iso(v.closed_at)}


# --- lista i tworzenie -----------------------------------------------------------------

@router.get("")
def list_validations(ctx: Ctx = Depends(get_ctx), status: str | None = None):
    ensure(not authz.is_admin(ctx.me), "admin_no_content")
    stmt = select(Validation).order_by(Validation.created_at.desc())
    scope = authz.scoped_system_ids(ctx.db, ctx.me)
    if scope is not None:
        stmt = stmt.where(Validation.system_id.in_(scope))
    if status:
        stmt = stmt.where(Validation.status == status)
    people = people_map(ctx.db)
    systems = {s.id: s for s in ctx.db.scalars(select(AISystem))}
    return [_brief(v, systems.get(v.system_id), people) for v in ctx.db.scalars(stmt)]


@router.post("")
def create_validation(body: ValidationIn, ctx: Ctx = Depends(get_ctx)):
    authz.require_validator(ctx.me)
    s = get_or_404(ctx.db, AISystem, body.system_id)
    authz.require_independent(ctx.db, ctx.me, s.id)
    if s.lifecycle_status == "retired":
        raise ApiError(409, "system_retired")
    open_v = ctx.db.scalar(select(Validation.id).where(Validation.system_id == s.id, Validation.status != "closed"))
    if open_v:
        raise ApiError(409, "validation_already_open")
    year = datetime.now(UTC).year
    v = Validation(tenant_id=ctx.tenant_id, ref=next_ref(ctx.db, Validation, f"VR-{year}-"), system_id=s.id,
                   kind=body.kind, profile=s.validation_profile, status="draft",
                   lead_validator_id=ctx.me.id, due_date=body.due_date, created_by=ctx.me.id)
    ctx.db.add(v)
    ctx.db.flush()
    if body.with_template:
        for pos, code in enumerate(PROFILE_TEMPLATE.get(s.validation_profile, [])):
            t = METRIC_BY_CODE[code]
            ctx.db.add(PlanMetric(tenant_id=ctx.tenant_id, validation_id=v.id, template_code=code, card=t["card"],
                                  kind="primary", direction=t["direction"], threshold=t["threshold"],
                                  n_planned=t["n"], method=t["method"], position=pos))
    if s.lifecycle_status == "registered":
        s.lifecycle_status = "in_validation"
    ctx.db.add(SystemRelation(tenant_id=ctx.tenant_id, system_id=s.id, principal_id=ctx.me.id, kind="validator_of"))
    ctx.audit("validation.create", "validation", v.id, {"system": s.ref})
    ctx.db.commit()
    return {"id": str(v.id), "ref": v.ref}


# --- szczegóły -------------------------------------------------------------------------

@router.get("/{validation_id}")
def get_validation(validation_id: uuid.UUID, ctx: Ctx = Depends(get_ctx)):
    v = get_or_404(ctx.db, Validation, validation_id)
    s = _check_read(ctx, v)
    people = people_map(ctx.db)
    metrics = _metrics(ctx, v)
    show_thresholds = authz.thresholds_visible(ctx.me, v)
    show_results = authz.results_visible(ctx.me, v)
    latest = _latest_results(ctx, v) if show_results else {}
    all_sigs = list(ctx.db.scalars(select(Signature).where(Signature.validation_id == v.id)))
    sigs = authz.current_signatures(all_sigs)
    runs = list(ctx.db.scalars(select(Run).where(Run.validation_id == v.id).order_by(Run.created_at.desc())))
    findings = list(ctx.db.scalars(select(Finding).where(Finding.validation_id == v.id).order_by(Finding.ref)))
    me = ctx.me
    is_validator = authz.is_l2(me) and authz.has(me, "validator")
    independent = not (authz.relations_to(ctx.db, me, s.id) & set(authz.SOD01_KINDS))
    author = authz.signer(ctx.db, v.id, "plan_author")
    first = authz.signer(ctx.db, v.id, "verdict_first")
    runners = authz.run_authors(ctx.db, v.id)
    is_owner = owner_of(ctx.db, s.id) == me.id

    def metric_out(m: PlanMetric) -> dict:
        out = {"id": str(m.id), "template_code": m.template_code, "custom_name": m.custom_name, "card": m.card,
               "kind": m.kind, "method": m.method, "direction": m.direction, "dataset": m.dataset}
        if show_thresholds:
            out.update({"threshold": m.threshold, "n_planned": m.n_planned})
        r = latest.get(m.id)
        if r:
            out["result"] = {"n": r.n, "successes": r.successes, "estimate": r.estimate, "ci_low": r.ci_low,
                             "ci_high": r.ci_high, "outcome": r.outcome, "underpowered": r.n < m.n_planned}
        return out

    return {
        **_brief(v, s, people),
        "verdict": v.verdict if (show_results or v.status == "closed") else None,
        "verdict_note": v.verdict_note if show_results else None,
        "confidence": v.confidence, "plan_hash": v.plan_hash,
        "system": {"id": str(s.id), "ref": s.ref, "name": s.name, "ai_act_class": s.ai_act_class,
                   "lifecycle_status": s.lifecycle_status, "validation_profile": s.validation_profile},
        "thresholds_visible": show_thresholds, "results_visible": show_results,
        "metrics": [metric_out(m) for m in metrics],
        "suggested_verdict": _suggested(metrics, latest) if show_results else None,
        "signatures": [{"kind": g.kind, "person": person(people.get(g.principal_id)), "signed_at": iso(g.signed_at),
                        "payload_hash": g.payload_hash} for g in sigs],
        "returns": _returns(ctx, v, all_sigs, people, show_thresholds, show_results),
        "runs": [{"id": str(r.id), "source": r.source, "by": person(people.get(r.started_by)),
                  "created_at": iso(r.created_at), "note": r.note} for r in runs] if show_results else [],
        "findings": [{"id": str(f.id), "ref": f.ref, "title": f.title, "description": f.description,
                      "severity": f.severity, "status": f.status, "owner": person(people.get(f.owner_id)),
                      "due_date": iso(f.due_date), "remediation": f.remediation,
                      "metric_id": str(f.metric_id) if f.metric_id else None} for f in findings]
                    if (show_results or is_owner or authz.is_l1(me)) else [],
        "can": {
            "edit_plan": is_validator and independent and v.status == "draft",
            "sign_plan": is_validator and independent and v.status == "draft" and bool(metrics),
            "approve_plan": is_validator and independent and v.status == "plan_review" and author != me.id,
            "enter_results": is_validator and independent and v.status in ("testing", "results_ready"),
            "add_finding": is_validator and independent and v.status in ("testing", "results_ready", "verdict_review"),
            "sign_verdict": is_validator and independent and v.status == "results_ready",
            "approve_verdict": is_validator and independent and v.status == "verdict_review"
                               and first != me.id and me.id not in runners,
            "edit_remediation": is_owner or authz.is_l1(me) or is_validator,
            "return": is_validator and independent and v.status in RETURNABLE,
        },
        "blocked_reasons": _blocked(v, me, is_validator, independent, author, first, runners),
    }


def _returns(ctx: Ctx, v: Validation, sigs: list[Signature], people, show_thresholds: bool,
             show_results: bool) -> list[dict]:
    """Historia cofnięć do poprawy z uzasadnieniem (z dziennika audytu). Uzasadnienie może przytaczać progi planu
    albo wyniki, więc linia 1 i właściciel widzą je na tych samych zasadach co progi (plan) i wyniki (werdykt)."""
    reasons = {}
    for ev in ctx.db.scalars(select(AuditEvent).where(
            AuditEvent.object_type == "validation", AuditEvent.object_id == str(v.id),
            AuditEvent.action == "validation.return", AuditEvent.decision == "allow")):
        d = ev.details or {}
        reasons[d.get("signature_hash")] = d.get("reason")
    out = []
    for g in sorted(sigs, key=lambda x: x.signed_at):
        if g.kind not in RETURN_STAGE:
            continue
        stage = RETURN_STAGE[g.kind]
        visible = show_thresholds if stage == "plan" else show_results
        out.append({"stage": stage, "person": person(people.get(g.principal_id)), "at": iso(g.signed_at),
                    "reason": reasons.get(g.payload_hash) if visible else None})
    return out


def _blocked(v, me, is_validator, independent, author, first, runners) -> list[str]:
    """Wyjaśnia, dlaczego osoba nie może wykonać następnego kroku (dla interfejsu)."""
    reasons = []
    if not is_validator:
        return reasons
    if not independent:
        reasons.append("sod01_author_cannot_validate")
    if v.status == "plan_review" and author == me.id:
        reasons.append("sod02_author_cannot_approve")
    if v.status == "verdict_review" and first == me.id:
        reasons.append("sod04_first_signer_cannot_approve")
    if v.status == "verdict_review" and me.id in runners:
        reasons.append("sod04_runner_cannot_approve")
    return reasons


# --- plan ------------------------------------------------------------------------------

def _require_plan_editable(ctx: Ctx, v: Validation) -> None:
    authz.require_validator(ctx.me)
    authz.require_independent(ctx.db, ctx.me, v.system_id)
    if v.status != "draft":
        raise ApiError(409, "sod03_plan_locked")


@router.post("/{validation_id}/metrics")
def add_metric(validation_id: uuid.UUID, body: MetricIn, ctx: Ctx = Depends(get_ctx)):
    v = get_or_404(ctx.db, Validation, validation_id)
    _require_plan_editable(ctx, v)
    if not body.template_code and not body.custom_name:
        raise ApiError(422, "metric_name_required")
    pos = len(_metrics(ctx, v))
    m = PlanMetric(tenant_id=ctx.tenant_id, validation_id=v.id, position=pos, **body.model_dump())
    ctx.db.add(m)
    ctx.db.flush()
    ctx.audit("plan.metric_add", "validation", v.id, {"metric": body.template_code or body.custom_name})
    ctx.db.commit()
    return {"id": str(m.id)}


@router.put("/{validation_id}/metrics/{metric_id}")
def update_metric(validation_id: uuid.UUID, metric_id: uuid.UUID, body: MetricIn, ctx: Ctx = Depends(get_ctx)):
    v = get_or_404(ctx.db, Validation, validation_id)
    _require_plan_editable(ctx, v)
    m = get_or_404(ctx.db, PlanMetric, metric_id)
    if m.validation_id != v.id:
        raise ApiError(404, "not_found")
    for k, val in body.model_dump().items():
        setattr(m, k, val)
    ctx.audit("plan.metric_update", "validation", v.id, {"metric": str(m.id)})
    ctx.db.commit()
    return {"id": str(m.id)}


@router.delete("/{validation_id}/metrics/{metric_id}")
def delete_metric(validation_id: uuid.UUID, metric_id: uuid.UUID, ctx: Ctx = Depends(get_ctx)):
    v = get_or_404(ctx.db, Validation, validation_id)
    _require_plan_editable(ctx, v)
    ctx.db.execute(delete(PlanMetric).where(PlanMetric.id == metric_id, PlanMetric.validation_id == v.id))
    ctx.audit("plan.metric_delete", "validation", v.id, {"metric": str(metric_id)})
    ctx.db.commit()
    return {"ok": True}


@router.post("/{validation_id}/plan/sign")
def sign_plan(validation_id: uuid.UUID, ctx: Ctx = Depends(get_ctx)):
    v = get_locked(ctx.db, Validation, validation_id)
    _require_plan_editable(ctx, v)
    s = ctx.db.get(AISystem, v.system_id)
    metrics = _metrics(ctx, v)
    if not any(m.kind == "primary" for m in metrics):
        raise ApiError(422, "plan_needs_primary_metric")
    v.plan_hash = sha256(canonical(_plan_payload(v, s, metrics)))
    _sign(ctx, v, "plan_author", v.plan_hash)
    v.status = "plan_review"
    ctx.audit("plan.sign_author", "validation", v.id, {"plan_hash": v.plan_hash})
    ctx.db.commit()
    return {"plan_hash": v.plan_hash}


@router.post("/{validation_id}/plan/approve")
def approve_plan(validation_id: uuid.UUID, ctx: Ctx = Depends(get_ctx)):
    v = get_locked(ctx.db, Validation, validation_id)
    authz.require_validator(ctx.me)
    authz.require_independent(ctx.db, ctx.me, v.system_id)
    if v.status != "plan_review":
        raise ApiError(409, "plan_not_in_review")
    author = authz.signer(ctx.db, v.id, "plan_author")
    ensure(author != ctx.me.id, "sod02_author_cannot_approve", "validation", v.id)
    s = ctx.db.get(AISystem, v.system_id)
    metrics = _metrics(ctx, v)
    payload = _plan_payload(v, s, metrics)
    if sha256(canonical(payload)) != v.plan_hash:
        raise ApiError(409, "plan_changed_after_signature")
    _sign(ctx, v, "plan_approver", v.plan_hash)
    v.status = "testing"
    add_evidence(ctx.db, ctx.tenant_id, ctx.me.id, "plan_signed", "validation", v.id,
                 {**payload, "plan_hash": v.plan_hash, "author": str(author), "approver": str(ctx.me.id),
                  "signed_at": datetime.now(UTC).isoformat()})
    ctx.audit("plan.approve", "validation", v.id, {"plan_hash": v.plan_hash})
    ctx.db.commit()
    return {"ok": True}


# --- wyniki ----------------------------------------------------------------------------

def _require_results_open(ctx: Ctx, v: Validation) -> None:
    authz.require_validator(ctx.me)
    authz.require_independent(ctx.db, ctx.me, v.system_id)
    if v.status not in ("testing", "results_ready"):
        raise ApiError(409, "results_closed")


def _store_results(ctx: Ctx, v: Validation, source: str, note: str | None, values: dict[uuid.UUID, tuple[int, int]]):
    metrics = {m.id: m for m in _metrics(ctx, v)}
    unknown = set(values) - set(metrics)
    if unknown:
        raise ApiError(422, "unknown_metric")
    run = Run(tenant_id=ctx.tenant_id, validation_id=v.id, source=source, started_by=ctx.me.id, note=note)
    ctx.db.add(run)
    ctx.db.flush()
    for mid, (n, k) in values.items():
        if k > n:
            raise ApiError(422, "successes_exceed_n")
        m = metrics[mid]
        ev = stats.evaluate(m.direction, m.threshold, k, n, m.n_planned, v.confidence)
        ctx.db.add(MetricResult(tenant_id=ctx.tenant_id, validation_id=v.id, metric_id=mid, run_id=run.id, n=n,
                                successes=k, estimate=ev.estimate, ci_low=ev.ci_low, ci_high=ev.ci_high,
                                outcome=ev.outcome))
    ctx.db.flush()
    if len(_latest_results(ctx, v)) == len(metrics):
        v.status = "results_ready"
    ctx.audit("results.record", "validation", v.id, {"source": source, "metrics": len(values)})
    return run


@router.post("/{validation_id}/results")
def record_results(validation_id: uuid.UUID, body: ResultsIn, ctx: Ctx = Depends(get_ctx)):
    v = get_locked(ctx.db, Validation, validation_id)
    _require_results_open(ctx, v)
    run = _store_results(ctx, v, "manual", body.note, {r.metric_id: (r.n, r.successes) for r in body.results})
    ctx.db.commit()
    return {"run_id": str(run.id), "status": v.status}


# --- ustalenia -------------------------------------------------------------------------

@router.post("/{validation_id}/findings")
def add_finding(validation_id: uuid.UUID, body: FindingIn, ctx: Ctx = Depends(get_ctx)):
    v = get_locked(ctx.db, Validation, validation_id)
    authz.require_validator(ctx.me)
    authz.require_independent(ctx.db, ctx.me, v.system_id)
    # Po pierwszym podpisie werdyktu ustalenia są zamrożone: drugi podpis musi objąć tę samą treść
    if v.status not in ("testing", "results_ready"):
        raise ApiError(409, "findings_closed")
    _check_finding_refs(ctx, v, body.owner_id, body.metric_id)
    f = Finding(tenant_id=ctx.tenant_id, ref=next_ref(ctx.db, Finding, "F-"), validation_id=v.id,
                system_id=v.system_id, created_by=ctx.me.id,
                owner_id=body.owner_id or owner_of(ctx.db, v.system_id), **body.model_dump(exclude={"owner_id"}))
    ctx.db.add(f)
    ctx.db.flush()
    ctx.audit("finding.create", "finding", f.id, {"validation": v.ref, "severity": f.severity,
                                                  "owner": str(f.owner_id) if f.owner_id else None})
    ctx.db.commit()
    return {"id": str(f.id), "ref": f.ref}


def _check_finding_refs(ctx: Ctx, v: Validation, owner_id, metric_id) -> None:
    """Właściciel to aktywna osoba w dzierżawcy, a metryka należy do tej walidacji (inaczej 422, nie 500)."""
    if owner_id:
        owner = ctx.db.get(Principal, owner_id)
        if owner is None or not owner.active:
            raise ApiError(422, "invalid_finding_owner")
    if metric_id:
        m = ctx.db.get(PlanMetric, metric_id)
        if m is None or m.validation_id != v.id:
            raise ApiError(422, "invalid_metric")


def _finding_people(ctx: Ctx, f: Finding) -> set[uuid.UUID]:
    """Autor ustalenia oraz obecny i wszyscy dawni właściciele (z dziennika audytu)."""
    people = {f.created_by, f.owner_id}
    events = ctx.db.scalars(select(AuditEvent.details).where(
        AuditEvent.object_type == "finding", AuditEvent.object_id == str(f.id),
        AuditEvent.action.in_(("finding.create", "finding.update")), AuditEvent.decision == "allow"))
    for details in events:
        for key in ("owner", "owner_from", "owner_to"):
            if (details or {}).get(key):
                try:
                    people.add(uuid.UUID(details[key]))
                except (TypeError, ValueError):
                    pass
    people.discard(None)
    return people


@router.patch("/findings/{finding_id}")
def update_finding(finding_id: uuid.UUID, body: FindingPatch, ctx: Ctx = Depends(get_ctx)):
    f = get_or_404(ctx.db, Finding, finding_id)
    v = ctx.db.get(Validation, f.validation_id)
    _check_read(ctx, v)
    me = ctx.me
    is_validator = authz.is_l2(me) and authz.has(me, "validator")
    is_owner = owner_of(ctx.db, f.system_id) == me.id
    ensure(authz.can_write(me) and (is_validator or is_owner or authz.is_l1(me)), "cannot_edit_finding", "finding", f.id)
    data = body.model_dump(exclude_unset=True)
    if "status" in data and data["status"] is None:
        raise ApiError(422, "field_required", {"field": "status"})
    if v.status == "verdict_review":
        raise ApiError(409, "findings_frozen_in_review")
    if data.get("owner_id"):
        _check_finding_refs(ctx, v, data["owner_id"], None)
    if not is_validator:
        data.pop("owner_id", None)
    owner_changes = "owner_id" in data and data["owner_id"] != f.owner_id
    if data.get("status") == "closed":
        # Zamyka tylko niezależny walidator 2. linii (SOD-01): autor systemu nie zamyka jego ustaleń
        ensure(is_validator, "validator_required", "finding", f.id)
        authz.require_independent(ctx.db, me, f.system_id)
        # Zmiana właściciela i zamknięcie w jednym żądaniu omijałyby SOD-13 (nowy właściciel ≠ ja)
        ensure(not owner_changes, "sod13_owner_change_on_close", "finding", f.id)
        if f.severity in ("high", "critical"):
            # SOD-13: nie zamyka ani autor ustalenia, ani żaden obecny lub dawny odpowiedzialny za naprawę
            ensure(me.id not in _finding_people(ctx, f), "sod13_fixer_cannot_close", "finding", f.id)
    details: dict = {"fields": sorted(data)}
    if owner_changes:
        # Historia właścicieli w dzienniku audytu: na niej opiera się SOD-13 przy zamknięciu
        details.update({"owner_from": str(f.owner_id) if f.owner_id else None,
                        "owner_to": str(data["owner_id"]) if data["owner_id"] else None})
    for k, val in data.items():
        setattr(f, k, val)
    ctx.audit("finding.update", "finding", f.id, details)
    ctx.db.commit()
    return {"ok": True}


# --- werdykt ---------------------------------------------------------------------------

def _verdict_payload(ctx: Ctx, v: Validation, s: AISystem) -> dict:
    metrics = _metrics(ctx, v)
    latest = _latest_results(ctx, v)
    findings = list(ctx.db.scalars(select(Finding).where(Finding.validation_id == v.id)))
    return {
        "validation": v.ref, "system": s.ref, "plan_hash": v.plan_hash, "verdict": v.verdict,
        "results": [{"metric": m.template_code or m.custom_name, "n": latest[m.id].n,
                     "successes": latest[m.id].successes, "estimate": round(latest[m.id].estimate, 6),
                     "ci": [round(latest[m.id].ci_low, 6), round(latest[m.id].ci_high, 6)],
                     "outcome": latest[m.id].outcome} for m in metrics if m.id in latest],
        "findings": [{"ref": f.ref, "severity": f.severity, "status": f.status} for f in findings],
    }


@router.post("/{validation_id}/verdict/sign")
def sign_verdict(validation_id: uuid.UUID, body: VerdictIn, ctx: Ctx = Depends(get_ctx)):
    v = get_locked(ctx.db, Validation, validation_id)
    authz.require_validator(ctx.me)
    authz.require_independent(ctx.db, ctx.me, v.system_id)
    if v.status != "results_ready":
        raise ApiError(409, "results_not_ready")
    metrics = _metrics(ctx, v)
    suggested = _suggested(metrics, _latest_results(ctx, v))
    # Werdykt łagodniejszy niż wynikający z reguł wymaga uzasadnienia
    order = {"no_go": 0, "conditional": 1, "go": 2}
    if suggested and order[body.verdict] > order[suggested] and not (body.note or "").strip():
        raise ApiError(422, "verdict_override_needs_note", {"suggested": suggested})
    s = ctx.db.get(AISystem, v.system_id)
    v.verdict = body.verdict
    v.verdict_note = body.note
    payload_hash = sha256(canonical(_verdict_payload(ctx, v, s)))
    _sign(ctx, v, "verdict_first", payload_hash)
    v.status = "verdict_review"
    ctx.audit("verdict.sign_first", "validation", v.id, {"verdict": body.verdict})
    ctx.db.commit()
    return {"ok": True}


@router.post("/{validation_id}/verdict/approve")
def approve_verdict(validation_id: uuid.UUID, ctx: Ctx = Depends(get_ctx)):
    v = get_locked(ctx.db, Validation, validation_id)
    authz.require_validator(ctx.me)
    authz.require_independent(ctx.db, ctx.me, v.system_id)
    if v.status != "verdict_review":
        raise ApiError(409, "verdict_not_in_review")
    first = authz.signer(ctx.db, v.id, "verdict_first")
    ensure(first != ctx.me.id, "sod04_first_signer_cannot_approve", "validation", v.id)
    ensure(ctx.me.id not in authz.run_authors(ctx.db, v.id), "sod04_runner_cannot_approve", "validation", v.id)
    s = ctx.db.get(AISystem, v.system_id)
    payload = _verdict_payload(ctx, v, s)
    payload_hash = sha256(canonical(payload))
    # Zasada czterech oczu: drugi podpis obejmuje dokładnie to, co podpisała pierwsza osoba
    first_hash = authz.current_signature(ctx.db, v.id, "verdict_first").payload_hash
    if payload_hash != first_hash:
        raise ApiError(409, "verdict_changed_after_signature")
    _sign(ctx, v, "verdict_second", payload_hash)
    v.status = "closed"
    v.closed_at = datetime.now(UTC)
    if v.verdict in ("go", "conditional"):
        # Rewalidacja systemu produkcyjnego nie cofa go do „approved”
        if s.lifecycle_status in ("registered", "in_validation", "suspended"):
            s.lifecycle_status = "approved"
        s.next_revalidation = (datetime.now(UTC) + timedelta(days=365)).date()
    elif s.lifecycle_status in ("approved", "production"):
        # Werdykt negatywny blokuje system, chyba że działa zatwierdzone odstępstwo od blokady (SOD-06)
        from app.routers.exceptions import active_block_deviation

        if not active_block_deviation(ctx, s.id):
            s.lifecycle_status = "suspended"
    s.version += 1
    add_evidence(ctx.db, ctx.tenant_id, ctx.me.id, "verdict_signed", "validation", v.id,
                 {**payload, "first_signer": str(first), "second_signer": str(ctx.me.id),
                  "signed_at": v.closed_at.isoformat()})
    ctx.audit("verdict.approve", "validation", v.id, {"verdict": v.verdict})
    ctx.db.commit()
    return {"ok": True}


# --- cofnięcie do poprawy ---------------------------------------------------------------------

@router.post("/{validation_id}/return")
def return_for_rework(validation_id: uuid.UUID, body: ReturnIn, ctx: Ctx = Depends(get_ctx)):
    """Cofa walidację z przeglądu planu do szkicu albo z przeglądu werdyktu do wprowadzonych wyników.

    Cofa niezależny walidator 2. linii (autor albo osoba zatwierdzająca), z uzasadnieniem. Nie właściciel
    biznesowy ani zespół systemu: przed zamknięciem nie widzą wyników, a cofnięcie werdyktu przez stronę
    zainteresowaną podważałoby niezależność walidacji (SOD-01). Podpis etapu zostaje w historii, ale przestaje
    obowiązywać (authz.current_signatures): plan albo werdykt trzeba podpisać i zatwierdzić od nowa (SOD-02, SOD-04).
    """
    v = get_or_404(ctx.db, Validation, validation_id)
    authz.require_validator(ctx.me)
    authz.require_independent(ctx.db, ctx.me, v.system_id)
    reason = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", "", body.reason).strip()
    if len(reason) < 10:
        raise ApiError(422, "return_reason_required")
    ctx.db.refresh(v, with_for_update=True)  # równoległe zatwierdzenie i cofnięcie: wygrywa pierwsze
    if v.status not in RETURNABLE:
        raise ApiError(409, "validation_not_in_review")
    target, kind = RETURNABLE[v.status]
    stage_sig = authz.current_signature(ctx.db, v.id, "plan_author" if kind == "plan_returned" else "verdict_first")
    s = ctx.db.get(AISystem, v.system_id)
    record = {"validation": v.ref, "system": s.ref, "from": v.status, "to": target, "reason": reason,
              "returned_signature": stage_sig.payload_hash if stage_sig else None, "returned_by": str(ctx.me.id),
              "returned_at": datetime.now(UTC).isoformat()}
    record_hash = sha256(canonical(record))
    _sign(ctx, v, kind, record_hash)
    previous = v.status
    if kind == "plan_returned":
        v.plan_hash = None
    else:
        v.verdict = None
        v.verdict_note = None
    v.status = target
    add_evidence(ctx.db, ctx.tenant_id, ctx.me.id, "validation_returned", "validation", v.id, record)
    ctx.audit("validation.return", "validation", v.id,
              {"from": previous, "to": target, "reason": reason, "signature_hash": record_hash})
    ctx.db.commit()
    return {"status": v.status}


@router.get("/-/templates")
def templates(ctx: Ctx = Depends(get_ctx)):
    return {"metrics": METRIC_TEMPLATES, "profiles": PROFILE_TEMPLATE}
