"""Dziennik audytu i rekordy dowodowe: kanoniczny JSON, SHA-256, łańcuch skrótów per dzierżawca."""
import hashlib
import json
import uuid
from datetime import UTC, date, datetime

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.anchor import verify_anchors
from app.models import AuditEvent, EvidenceRecord

GENESIS = "0" * 64


def _default(value):
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, uuid.UUID):
        return str(value)
    raise TypeError(f"Nie da się serializować {type(value)}")


def canonical(payload) -> str:
    """Kanoniczna serializacja (posortowane klucze, bez spacji) — przybliżenie RFC 8785 dla MVP."""
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=_default)


def sha256(data: str) -> str:
    return hashlib.sha256(data.encode("utf-8")).hexdigest()


def _lock(db: Session, tenant_id, scope: str) -> None:
    db.execute(text("SELECT pg_advisory_xact_lock(hashtext(:k))"), {"k": f"{scope}:{tenant_id}"})


def audit(db: Session, tenant_id, actor_id, action: str, object_type: str | None = None,
          object_id=None, decision: str = "allow", details: dict | None = None) -> AuditEvent:
    _lock(db, tenant_id, "audit")
    prev = db.scalar(
        select(AuditEvent.hash).where(AuditEvent.tenant_id == tenant_id).order_by(AuditEvent.id.desc()).limit(1)
    ) or GENESIS
    at = datetime.now(UTC)
    body = {
        "tenant_id": str(tenant_id),
        "at": at.isoformat(),
        "actor_id": str(actor_id) if actor_id else None,
        "action": action,
        "object_type": object_type,
        "object_id": str(object_id) if object_id else None,
        "decision": decision,
        "details": details or {},
    }
    event = AuditEvent(
        tenant_id=tenant_id,
        at=at,
        actor_id=actor_id,
        action=action,
        object_type=object_type,
        object_id=str(object_id) if object_id else None,
        decision=decision,
        details=details or {},
        prev_hash=prev,
        hash=sha256(prev + canonical(body)),
    )
    db.add(event)
    db.flush()
    return event


def verify_audit_chain(db: Session, tenant_id) -> dict:
    prev = GENESIS
    count = 0
    for ev in db.scalars(select(AuditEvent).where(AuditEvent.tenant_id == tenant_id).order_by(AuditEvent.id)
                         .execution_options(yield_per=1000)):
        body = {
            "tenant_id": str(ev.tenant_id),
            "at": ev.at.astimezone(UTC).isoformat(),
            "actor_id": str(ev.actor_id) if ev.actor_id else None,
            "action": ev.action,
            "object_type": ev.object_type,
            "object_id": ev.object_id,
            "decision": ev.decision,
            "details": ev.details or {},
        }
        if ev.prev_hash != prev or ev.hash != sha256(prev + canonical(body)):
            return _with_anchors(db, tenant_id, "audit", {"valid": False, "checked": count, "broken_at": ev.id})
        prev = ev.hash
        count += 1
    return _with_anchors(db, tenant_id, "audit", {"valid": True, "checked": count, "broken_at": None})


def _with_anchors(db: Session, tenant_id, chain: str, result: dict) -> dict:
    """Łańcuch spójny wewnętrznie to za mało: przeliczony od nowa też jest spójny. Rozstrzygają kotwice spoza bazy."""
    anchors = verify_anchors(db, tenant_id, chain)
    return {**result, "valid": result["valid"] and not anchors["problems"], "chain_valid": result["valid"],
            "anchors": anchors}


def add_evidence(db: Session, tenant_id, actor_id, kind: str, object_type: str, object_id,
                 payload: dict) -> EvidenceRecord:
    _lock(db, tenant_id, "evidence")
    last = db.scalars(
        select(EvidenceRecord).where(EvidenceRecord.tenant_id == tenant_id).order_by(EvidenceRecord.seq.desc()).limit(1)
    ).first()
    prev = last.record_sha256 if last else GENESIS
    seq = (last.seq + 1) if last else 1
    payload_hash = sha256(canonical(payload))
    record = EvidenceRecord(
        tenant_id=tenant_id,
        seq=seq,
        kind=kind,
        object_type=object_type,
        object_id=object_id,
        payload=json.loads(canonical(payload)),
        payload_sha256=payload_hash,
        prev_sha256=prev,
        record_sha256=sha256(prev + payload_hash),
        created_by=actor_id,
    )
    db.add(record)
    db.flush()
    return record


def verify_evidence_chain(db: Session, tenant_id) -> dict:
    prev = GENESIS
    count = 0
    for rec in db.scalars(
        select(EvidenceRecord).where(EvidenceRecord.tenant_id == tenant_id).order_by(EvidenceRecord.seq)
    ):
        payload_hash = sha256(canonical(rec.payload))
        if rec.payload_sha256 != payload_hash or rec.prev_sha256 != prev or rec.record_sha256 != sha256(prev + payload_hash):
            return _with_anchors(db, tenant_id, "evidence", {"valid": False, "checked": count, "broken_at": rec.seq})
        prev = rec.record_sha256
        count += 1
    return _with_anchors(db, tenant_id, "evidence", {"valid": True, "checked": count, "broken_at": None})
