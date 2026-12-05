"""Kotwice łańcuchów dziennika audytu i rekordów dowodowych poza bazą danych (S3 z raportu).

Łańcuch skrótów w bazie wykrywa zmianę pojedynczego wiersza, ale ktoś z dostępem właściciela tabel
może przepisać dziennik i przeliczyć cały łańcuch od nowa. Dlatego po każdej transakcji, która dopisała
zdarzenia, zapisujemy kotwicę: ostatni numer i skrót łańcucha dzierżawcy, podpisane kluczem spoza bazy.
Weryfikacja porównuje łańcuch z kotwicami, więc przepisanie historii wychodzi przy pierwszym sprawdzeniu.

Magazyn kotwic:
  lokalnie   katalog (wolumen Dockera), pliki tylko do odczytu, bez nadpisywania
  produkcja  bucket S3 z Object Lock w trybie COMPLIANCE: obiektu nie usunie ani nie zmieni nikt,
             także konto główne AWS, do końca retencji; albo Cloudflare R2 z regułą blokady bucketu
             (ANCHOR_LOCK=bucket, ANCHOR_S3_ENDPOINT)
Podpis:
  lokalnie   HMAC-SHA256 kluczem z konfiguracji
  produkcja  AWS KMS GenerateMac / VerifyMac (klucz HMAC nie opuszcza KMS) albo, przy R2, klucz HMAC
             w sekrecie serwera (kompromis opisany w docs/DEVELOPMENT.md)

Uruchomienie z wiersza poleceń (zadanie migracji): `python -m app.anchor` dopisuje kotwice bieżących
końców łańcuchów wszystkich dzierżawców; `python -m app.anchor verify` sprawdza łańcuchy z kotwicami.
"""
import hashlib
import hmac
import json
import logging
import os
import sys
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Protocol

from sqlalchemy import event, func, select
from sqlalchemy.orm import Session

from app.config import settings
from app.models import AuditEvent, EvidenceRecord

log = logging.getLogger("vaglio.anchor")

CHAINS = ("audit", "evidence")
_PENDING = "anchor_pending"


# Magazyny ---------------------------------------------------------------------------------------

class Sink(Protocol):
    def put(self, key: str, body: bytes) -> None: ...
    def list(self, prefix: str) -> list[bytes]: ...


class DirSink:
    """Katalog lokalny: każdy plik zapisany raz (O_EXCL) i ustawiony tylko do odczytu."""

    def __init__(self, root: str):
        self.root = Path(root)

    def put(self, key: str, body: bytes) -> None:
        path = self.root / key
        path.parent.mkdir(parents=True, exist_ok=True)
        try:
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o444)
        except FileExistsError:
            return  # ta sama kotwica zapisana wcześniej (ponowienie po błędzie)
        with os.fdopen(fd, "wb") as f:
            f.write(body)

    def list(self, prefix: str) -> list[bytes]:
        base = self.root / prefix
        if not base.is_dir():
            return []
        return [p.read_bytes() for p in sorted(base.glob("*.json"))]


class S3Sink:
    """Bucket S3 z włączonym Object Lock: zapis w trybie COMPLIANCE, bez nadpisywania istniejących kluczy."""

    def __init__(self, bucket: str, prefix: str, retention_days: int, client=None,
                 endpoint: str | None = None, lock: str = "object_lock"):
        self.bucket = bucket
        self.prefix = prefix.strip("/")
        self.retention_days = retention_days
        self._client = client
        self.endpoint = endpoint
        self.lock = lock

    @property
    def client(self):
        if self._client is None:
            import boto3  # tylko w produkcji; lokalnie magazynem jest katalog

            # R2: region "auto", poświadczenia z AWS_ACCESS_KEY_ID / AWS_SECRET_ACCESS_KEY
            self._client = (boto3.client("s3", endpoint_url=self.endpoint, region_name="auto") if self.endpoint
                            else boto3.client("s3"))
        return self._client

    def _key(self, key: str) -> str:
        return f"{self.prefix}/{key}" if self.prefix else key

    def put(self, key: str, body: bytes) -> None:
        from botocore.exceptions import ClientError

        lock = {} if self.lock == "bucket" else {
            "ObjectLockMode": "COMPLIANCE",
            "ObjectLockRetainUntilDate": datetime.now(UTC) + timedelta(days=self.retention_days),
        }
        try:
            self.client.put_object(
                Bucket=self.bucket, Key=self._key(key), Body=body, ContentType="application/json",
                ChecksumAlgorithm="SHA256", IfNoneMatch="*", **lock,
            )
        except ClientError as exc:
            # 412: obiekt o tym kluczu już istnieje (ponowienie), nie nadpisujemy
            if exc.response.get("Error", {}).get("Code") not in ("PreconditionFailed", "412"):
                raise

    def list(self, prefix: str) -> list[bytes]:
        out = []
        pages = self.client.get_paginator("list_objects_v2").paginate(Bucket=self.bucket, Prefix=self._key(prefix))
        for page in pages:
            for obj in page.get("Contents", []):
                out.append(self.client.get_object(Bucket=self.bucket, Key=obj["Key"])["Body"].read())
        return out


# Podpis -----------------------------------------------------------------------------------------

class HmacSigner:
    def __init__(self, key: bytes):
        self.key = key

    def sign(self, message: bytes) -> str:
        return hmac.new(self.key, message, hashlib.sha256).hexdigest()

    def verify(self, message: bytes, mac: str) -> bool:
        return hmac.compare_digest(self.sign(message), mac)


class KmsSigner:
    def __init__(self, key_id: str, client=None):
        self.key_id = key_id
        self._client = client

    @property
    def client(self):
        if self._client is None:
            import boto3

            self._client = boto3.client("kms")
        return self._client

    def sign(self, message: bytes) -> str:
        r = self.client.generate_mac(KeyId=self.key_id, Message=message, MacAlgorithm="HMAC_SHA_256")
        return r["Mac"].hex()

    def verify(self, message: bytes, mac: str) -> bool:
        try:
            r = self.client.verify_mac(KeyId=self.key_id, Message=message, MacAlgorithm="HMAC_SHA_256",
                                       Mac=bytes.fromhex(mac))
        except Exception:  # KMSInvalidMacException albo uszkodzony zapis
            return False
        return bool(r.get("MacValid"))


LOCAL_KEY = "vaglio-local-anchor-key"


def sink() -> Sink:
    target = settings.anchor_sink
    if target.startswith("s3://"):
        bucket, _, prefix = target.removeprefix("s3://").partition("/")
        return S3Sink(bucket, prefix, settings.anchor_retention_days,
                      endpoint=settings.anchor_s3_endpoint, lock=settings.anchor_lock)
    return DirSink(target.removeprefix("dir:"))


def signer():
    if settings.anchor_kms_key_id:
        return KmsSigner(settings.anchor_kms_key_id)
    return HmacSigner((settings.anchor_hmac_key or LOCAL_KEY).encode())


# Kotwice ----------------------------------------------------------------------------------------

def _message(body: dict) -> bytes:
    return json.dumps(body, sort_keys=True, separators=(",", ":")).encode()


def write_anchor(tenant_id, chain: str, last: int, head: str, sink_=None, signer_=None) -> None:
    body = {"v": 1, "tenant_id": str(tenant_id), "chain": chain, "last": int(last), "head": head,
            "at": datetime.now(UTC).isoformat()}
    body["mac"] = (signer_ or signer()).sign(_message(body))
    (sink_ or sink()).put(f"{tenant_id}/{chain}/{int(last):012d}.json", json.dumps(body).encode())


def read_anchors(tenant_id, chain: str, sink_=None, signer_=None) -> list[dict]:
    """Kotwice dzierżawcy dla łańcucha; każda z polem `signature_ok`."""
    sg = signer_ or signer()
    out = []
    for raw in (sink_ or sink()).list(f"{tenant_id}/{chain}/"):
        try:
            body = json.loads(raw)
            mac = body.pop("mac")
        except (ValueError, KeyError):
            out.append({"last": None, "signature_ok": False})
            continue
        ok = sg.verify(_message(body), mac) and body.get("tenant_id") == str(tenant_id) and body.get("chain") == chain
        out.append({**body, "signature_ok": ok})
    return sorted(out, key=lambda a: a.get("last") or 0)


def verify_anchors(db: Session, tenant_id, chain: str) -> dict:
    """Porównuje zapisane kotwice z łańcuchem w bazie. Zmiana lub usunięcie zakotwiczonego wpisu to błąd."""
    if chain == "audit":
        col_last, col_hash, model = AuditEvent.id, AuditEvent.hash, AuditEvent
    else:
        col_last, col_hash, model = EvidenceRecord.seq, EvidenceRecord.record_sha256, EvidenceRecord
    try:
        anchors = read_anchors(tenant_id, chain)
    except Exception as exc:  # magazyn niedostępny: weryfikacja nie może potwierdzić integralności
        log.exception("odczyt kotwic nie powiódł się")
        return {"count": 0, "latest": None, "unanchored": None, "problems": [{"code": "anchor_store_unavailable",
                                                                           "detail": type(exc).__name__}]}
    # W paczkach: jedno zapytanie z listą wszystkich kotwic przekracza limit parametrów PostgreSQL (65 535)
    lasts = [a["last"] for a in anchors if a.get("last")]
    heads = {}
    for i in range(0, len(lasts), 10_000):
        heads.update(db.execute(select(col_last, col_hash).where(
            model.tenant_id == tenant_id, col_last.in_(lasts[i:i + 10_000]))).all())
    problems = []
    for a in anchors:
        if not a["signature_ok"]:
            problems.append({"code": "anchor_signature_invalid", "last": a.get("last")})
        elif a["last"] not in heads:
            problems.append({"code": "anchored_record_missing", "last": a["last"]})
        elif heads[a["last"]] != a["head"]:
            problems.append({"code": "anchored_record_changed", "last": a["last"]})
    latest = anchors[-1] if anchors else None
    newest = db.scalar(select(func.max(col_last)).where(model.tenant_id == tenant_id))
    # Łańcuch z wpisami, ale bez żadnej kotwicy, nie ma z czym porównać: to nie jest wynik „poprawny”
    if newest and not anchors:
        problems.append({"code": "no_anchors"})
    unanchored = db.scalar(select(func.count()).select_from(model).where(
        model.tenant_id == tenant_id, col_last > (latest["last"] if latest else 0))) if newest else 0
    return {
        "count": len(anchors),
        "latest": {"last": latest["last"], "at": latest.get("at")} if latest else None,
        # wpisy po ostatniej kotwicy (np. awaria między zatwierdzeniem a zapisem kotwicy)
        "unanchored": unanchored,
        "problems": problems[:20],
    }


# Automatyczne kotwiczenie po zatwierdzeniu transakcji ---------------------------------------------

@event.listens_for(Session, "after_flush")
def _collect(session: Session, flush_context) -> None:
    pending = session.info.setdefault(_PENDING, {})
    for obj in session.new:
        if isinstance(obj, AuditEvent):
            key, last, head = (obj.tenant_id, "audit"), obj.id, obj.hash
        elif isinstance(obj, EvidenceRecord):
            key, last, head = (obj.tenant_id, "evidence"), obj.seq, obj.record_sha256
        else:
            continue
        if key not in pending or pending[key][0] < last:
            pending[key] = (last, head)


@event.listens_for(Session, "after_commit")
def _anchor(session: Session) -> None:
    pending = session.info.pop(_PENDING, None)
    if not pending:
        return
    for (tenant_id, chain), (last, head) in pending.items():
        try:
            write_anchor(tenant_id, chain, last, head)
        except Exception:
            # Transakcja jest już zatwierdzona; brak kotwicy pokaże weryfikacja jako wpisy niezakotwiczone,
            # a zadanie `python -m app.anchor` dopisze kotwicę bieżącego końca łańcucha
            log.exception("zapis kotwicy %s/%s/%s nie powiódł się", tenant_id, chain, last)


@event.listens_for(Session, "after_rollback")
def _drop(session: Session) -> None:
    session.info.pop(_PENDING, None)


# Wiersz poleceń ---------------------------------------------------------------------------------

def _heads(db: Session) -> list[tuple[uuid.UUID, str, int, str]]:
    out = []
    for model, chain, col_last, col_hash in ((AuditEvent, "audit", AuditEvent.id, AuditEvent.hash),
                                             (EvidenceRecord, "evidence", EvidenceRecord.seq,
                                              EvidenceRecord.record_sha256)):
        last_per_tenant = select(model.tenant_id, func.max(col_last).label("last")).group_by(model.tenant_id).subquery()
        rows = db.execute(select(model.tenant_id, col_last, col_hash).join(
            last_per_tenant, (model.tenant_id == last_per_tenant.c.tenant_id) & (col_last == last_per_tenant.c.last)))
        out += [(t, chain, last, head) for t, last, head in rows]
    return out


def main(argv: list[str]) -> int:
    from app.db import owner_session
    from app.ledger import verify_audit_chain, verify_evidence_chain

    with owner_session() as db:
        heads = _heads(db)
        if argv[:1] == ["verify"]:
            rc = 0
            for tenant_id in sorted({h[0] for h in heads}, key=str):
                for chain, check in (("audit", verify_audit_chain), ("evidence", verify_evidence_chain)):
                    res = check(db, tenant_id)
                    ok = res["valid"]
                    print(f"[anchor] {tenant_id} {chain}: {'OK' if ok else 'BŁĄD'} "
                          f"({res['checked']} wpisów, kotwic {res['anchors']['count']}, "
                          f"problemy {res['anchors']['problems'] or 'brak'})")
                    rc |= 0 if ok else 2
            return rc
        for tenant_id, chain, last, head in heads:
            write_anchor(tenant_id, chain, last, head)
        print(f"[anchor] zakotwiczone końce łańcuchów: {len(heads)}")
        return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
