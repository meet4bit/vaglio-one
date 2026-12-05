"""Eksport danych jednej organizacji klienta (dzierżawcy) w formatach JSON i CSV (docs/EXPORT.md).

Ten moduł nie łączy się z bazą: dostaje wiersze tabel jako tekst JSON (z funkcji platform_export_rows, migracja
0016) i zapisuje plik eksportu do pliku tymczasowego, licząc po drodze SHA-256. Trasy panelu są w
app/platform_export.py.

    JSON  jeden plik: metadata → tables → integrity. Każda tabela to tablica wierszy w postaci kanonicznej
          (klucze posortowane, bez spacji, UTF-8), więc jej SHA-256 da się przeliczyć z pliku.
    CSV   ZIP: tables/<tabela>.csv (UTF-8 z BOM, przecinek, RFC 4180), manifest.json, SHA256SUMS, README.txt.

Sekcja integrity zawiera też wynik sprawdzenia łańcuchów dziennika audytu i rekordów dowodowych na
wyeksportowanych wierszach: klient może je przeliczyć sam według przepisu z README.txt i docs/EXPORT.md.
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import shutil
import tempfile
import zipfile
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import IO

from app.ledger import GENESIS, canonical, sha256

FORMAT_NAME = "vaglio-tenant-export"
FORMAT_VERSION = 1

# Tabele eksportu w kolejności zależności (najpierw organizacja i osoby, na końcu dziennik audytu).
# Zmiana listy wymaga nowej migracji z funkcją platform_export_rows (biała lista jest też w SQL).
EXPORT_TABLES: tuple[str, ...] = (
    "tenant",
    "principal",
    "legal_acceptance",
    "vendor",
    "contract",
    "ai_system",
    "system_relation",
    "business_process",
    "process_link",
    "risk",
    "validation",
    "plan_metric",
    "run",
    "metric_result",
    "signature",
    "finding",
    "evidence_record",
    "policy_exception",
    "exception_decision",
    "monitor",
    "monitor_sample",
    "integration_key",
    "incident",
    "incident_classification",
    "ai_bom_version",
    "system_change",
    "change_gate",
    "change_approval",
    "audit_event",
)

# Kolumny pomijane w eksporcie: dane uwierzytelniania, nie treść klienta
OMITTED_COLUMNS: dict[str, tuple[str, ...]] = {
    "principal": ("idp_subject",),   # identyfikator konta w Firebase Auth (logowanie)
    "integration_key": ("key_hash",),  # skrót klucza integracji: sekret uwierzytelniający narzędzia monitoringu
}

# Tabele z tenant_id, które świadomie NIE trafiają do eksportu (test pilnuje, żeby nowa tabela trafiła tu albo wyżej)
EXCLUDED_TABLES: dict[str, str] = {
    "license": "dane rozliczeniowe VAGLIO (okresy licencji); klient dostaje je w umowie i fakturach",
    "license_notice": "wysłane przypomnienia o licencji (dziennik VAGLIO)",
    "platform_audit": "dziennik panelu zespołu VAGLIO; eksport jest w nim zapisany, a klient widzi go we własnym dzienniku audytu",
}

TABLE_DESCRIPTIONS: dict[str, str] = {
    "tenant": "organizacja: nazwa, identyfikator, sektor, NIP, apetyt na ryzyko",
    "principal": "osoby w organizacji: e-mail, imię i nazwisko, stanowisko, rola, linia obrony, uprawnienia",
    "legal_acceptance": "akceptacje Regulaminu i Umowy powierzenia: kto, kiedy, wersja, skrót tekstu",
    "vendor": "dostawcy",
    "contract": "umowy z dostawcami",
    "ai_system": "rejestr systemów AI z klasyfikacją AI Act",
    "system_relation": "powiązania osób z systemami (właściciel, użytkownik itd.)",
    "business_process": "procesy biznesowe",
    "process_link": "powiązania procesów z systemami AI",
    "risk": "ryzyka: oceny, kontrole, akceptacje",
    "validation": "walidacje",
    "plan_metric": "metryki planu walidacji",
    "run": "przebiegi walidacji",
    "metric_result": "wyniki metryk z przedziałami ufności",
    "signature": "podpisy planów i werdyktów",
    "finding": "ustalenia walidacji",
    "evidence_record": "rekordy dowodowe (łańcuch SHA-256)",
    "policy_exception": "odstępstwa (wyjątki od polityki)",
    "exception_decision": "decyzje w sprawie odstępstw",
    "monitor": "kontrole monitoringu",
    "monitor_sample": "wyniki kontroli monitoringu",
    "integration_key": "klucze integracji narzędzi monitoringu (bez skrótu klucza)",
    "incident": "incydenty",
    "incident_classification": "klasyfikacje incydentów (RODO, DORA, AI Act)",
    "ai_bom_version": "wersje AI-BOM systemów",
    "system_change": "zmiany systemów AI",
    "change_gate": "bramki zmian",
    "change_approval": "zatwierdzenia zmian",
    "audit_event": "dziennik audytu (łańcuch SHA-256)",
}

# Eksport obejmuje wszystkie dane organizacji, bez umownego limitu rozmiaru. Jedyna granica to miejsce na dysku
# na plik tymczasowy: wolne miejsce minus rezerwa dla bazy i reszty serwera (EXPORT_DISK_RESERVE_BYTES).
# EXPORT_MAX_BYTES > 0 dodaje twardy pułap (np. na serwerze z małym dyskiem); 0 = bez pułapu.
# Do tej wielkości plik zostaje w pamięci, większy idzie na dysk tymczasowy
SPOOL_BYTES = 16 * 1024 * 1024
CHUNK = 64 * 1024

RowSource = Callable[[str], Iterable[str]]
"""Funkcja: nazwa tabeli → wiersze jako tekst JSON (obiekt na wiersz)."""


class ExportTooLarge(Exception):
    """Brak miejsca na dysku serwera na plik eksportu (problem operacyjny zespołu, nie limit dla klienta)."""


def export_limit() -> int:
    """Ile bajtów może mieć plik eksportu: wolne miejsce w katalogu tymczasowym minus rezerwa, opcjonalnie pułap."""
    from app.config import settings

    free = shutil.disk_usage(tempfile.gettempdir()).free
    limit = free - settings.export_disk_reserve_bytes
    if settings.export_max_bytes > 0:
        limit = min(limit, settings.export_max_bytes)
    return max(limit, 0)


@dataclass
class ExportMeta:
    export_id: str
    tenant_id: str
    tenant_name: str
    tenant_slug: str
    requested_by: str
    requested_at: datetime
    schema_version: str | None
    columns: dict[str, list[str]] = field(default_factory=dict)

    def as_dict(self, fmt: str) -> dict:
        return {
            "format": FORMAT_NAME, "format_version": FORMAT_VERSION, "export_format": fmt,
            "export_id": self.export_id, "schema_version": self.schema_version,
            "generated_at": datetime.now(UTC).isoformat(), "requested_at": self.requested_at.isoformat(),
            "requested_by": self.requested_by,
            "tenant": {"id": self.tenant_id, "name": self.tenant_name, "slug": self.tenant_slug},
            "tables": list(EXPORT_TABLES), "omitted_columns": {k: list(v) for k, v in OMITTED_COLUMNS.items()},
        }


@dataclass
class ExportResult:
    file: IO[bytes]
    size: int
    sha256: str
    rows: dict[str, int]
    tables_sha256: dict[str, str]
    chains: dict[str, dict]


# --- Zapis z liczeniem SHA-256 i limitem rozmiaru ----------------------------------------------------------

class _HashingWriter(io.RawIOBase):
    """Zapis do pliku docelowego z SHA-256 całości i limitem rozmiaru."""

    def __init__(self, target: IO[bytes], limit: int):
        self.target, self.limit = target, limit
        self.digest = hashlib.sha256()
        self.size = 0

    def writable(self) -> bool:
        return True

    def write(self, b) -> int:
        n = len(b)
        self.size += n
        if self.size > self.limit:
            raise ExportTooLarge()
        self.digest.update(b)
        self.target.write(b)
        return n

    # zipfile sprawdza pozycję i próbuje przewijać; strumień tylko do przodu
    def tell(self) -> int:
        return self.size

    def seekable(self) -> bool:
        return False


def _loads(row_json: str) -> dict:
    return json.loads(row_json)


def _row_iter(source: RowSource, table: str) -> Iterator[dict]:
    for raw in source(table):
        yield _loads(raw)


# --- Weryfikacja łańcuchów na wyeksportowanych wierszach ------------------------------------------------------

def _utc_iso(value: str) -> str:
    return datetime.fromisoformat(value).astimezone(UTC).isoformat()


class ChainCheck:
    """Liczy łańcuch audytu albo dowodów wiersz po wierszu (wiersze w kolejności id / seq)."""

    def __init__(self, kind: str):
        self.kind = kind
        self.prev = GENESIS
        self.checked = 0
        self.broken_at = None
        self.last = None

    def feed(self, row: dict) -> None:
        if self.broken_at is not None:
            return
        if self.kind == "audit":
            body = {"tenant_id": row["tenant_id"], "at": _utc_iso(row["at"]), "actor_id": row.get("actor_id"),
                    "action": row["action"], "object_type": row.get("object_type"), "object_id": row.get("object_id"),
                    "decision": row["decision"], "details": row.get("details") or {}}
            ok = row["prev_hash"] == self.prev and row["hash"] == sha256(self.prev + canonical(body))
            key, head = row["id"], row["hash"]
        else:
            payload_hash = sha256(canonical(row["payload"]))
            ok = (row["payload_sha256"] == payload_hash and row["prev_sha256"] == self.prev
                  and row["record_sha256"] == sha256(self.prev + payload_hash))
            key, head = row["seq"], row["record_sha256"]
        if not ok:
            self.broken_at = key
            return
        self.prev, self.last = head, key
        self.checked += 1

    def result(self) -> dict:
        return {"valid": self.broken_at is None, "checked": self.checked, "broken_at": self.broken_at,
                "last": self.last, "head": self.prev if self.checked else None}


CHAIN_TABLES = {"audit_event": "audit", "evidence_record": "evidence"}


# --- JSON ----------------------------------------------------------------------------------------------------

def write_json(meta: ExportMeta, source: RowSource, limit: int | None = None) -> ExportResult:
    """Jeden plik JSON. Tabele zapisane kanonicznie, więc SHA-256 tabeli = SHA-256 jej tekstu w pliku."""
    out = tempfile.SpooledTemporaryFile(max_size=SPOOL_BYTES)
    w = _HashingWriter(out, export_limit() if limit is None else limit)
    rows: dict[str, int] = {}
    digests: dict[str, str] = {}
    chains: dict[str, ChainCheck] = {}
    try:
        w.write(b'{"metadata":' + canonical(meta.as_dict("json")).encode() + b',"tables":{')
        for i, table in enumerate(EXPORT_TABLES):
            w.write((("," if i else "") + json.dumps(table) + ":[").encode())
            h = hashlib.sha256(b"[")
            check = ChainCheck(CHAIN_TABLES[table]) if table in CHAIN_TABLES else None
            n = 0
            for row in _row_iter(source, table):
                chunk = (("," if n else "") + canonical(row)).encode()
                w.write(chunk)
                h.update(chunk)
                if check:
                    check.feed(row)
                n += 1
            w.write(b"]")
            h.update(b"]")
            rows[table], digests[table] = n, h.hexdigest()
            if check:
                chains[CHAIN_TABLES[table]] = check
        chain_results = {k: c.result() for k, c in chains.items()}
        integrity = {"algorithm": "sha256", "tables_sha256": digests, "rows": rows,
                     "content_sha256": content_digest(digests), "chains": chain_results}
        w.write(b'},"integrity":' + canonical(integrity).encode() + b"}")
    except BaseException:
        out.close()
        raise
    out.seek(0)
    return ExportResult(out, w.size, w.digest.hexdigest(), rows, digests, chain_results)


def content_digest(digests: dict[str, str]) -> str:
    """SHA-256 całej treści: z linii „tabela:sha256\\n” w kolejności EXPORT_TABLES."""
    return sha256("".join(f"{t}:{digests[t]}\n" for t in EXPORT_TABLES))


# --- CSV (ZIP) -------------------------------------------------------------------------------------------------

# Ochrona przed formułami w arkuszu (OWASP „CSV injection”): tekst zaczynający się od jednego z tych znaków
# dostaje na początku apostrof. Apostrof na początku też jest poprzedzany apostrofem, więc zapis jest odwracalny:
# wartość = komórka bez jednego apostrofu z przodu. Dotyczy tylko tekstu; liczby (np. -0.5) i JSON zostają bez zmian.
FORMULA_PREFIX = "'"
FORMULA_TRIGGERS = ("=", "+", "-", "@", "\t", "\r", FORMULA_PREFIX)
CSV_ESCAPING = {
    "prefix": FORMULA_PREFIX,
    "triggers": list(FORMULA_TRIGGERS),
    "applies_to": "wartości tekstowe; liczby, wartości logiczne i pola JSON bez zmian",
    "reverse": "jeśli komórka tekstowa zaczyna się od apostrofu, usuń jeden apostrof z początku",
}


def _cell(value) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (dict, list)):
        return canonical(value)
    if isinstance(value, str):
        return FORMULA_PREFIX + value if value.startswith(FORMULA_TRIGGERS) else value
    return str(value)


def uncell(text: str) -> str:
    """Odwrócenie ochrony przed formułami dla komórki tekstowej (do weryfikacji danych z CSV)."""
    return text[1:] if text.startswith(FORMULA_PREFIX) else text


README = """VAGLIO: eksport danych organizacji {name} ({slug})
Identyfikator eksportu: {export_id}
Wygenerowano: {generated_at}

Zawartość:
  tables/<tabela>.csv  jedna tabela na plik; UTF-8 z BOM, separator przecinek, cudzysłowy wg RFC 4180;
                       pierwszy wiersz to nazwy kolumn; puste pole = brak wartości (NULL);
                       pola złożone (listy, obiekty) zapisane jako JSON
  manifest.json        metadane: wersja schematu, organizacja, liczby wierszy, kolumny, SHA-256 plików,
                       wynik sprawdzenia łańcuchów dziennika audytu i rekordów dowodowych
  SHA256SUMS           sumy SHA-256 plików CSV i manifestu (sprawdzenie: sha256sum -c SHA256SUMS)

Łańcuch dziennika audytu (tables/audit_event.csv, w kolejności id):
  hash = SHA-256(prev_hash + JSON_kanoniczny(tenant_id, at, actor_id, action, object_type, object_id,
         decision, details)); pierwszy prev_hash = 64 zera; JSON kanoniczny = klucze posortowane, bez spacji,
         UTF-8; at w UTC w formacie ISO 8601 (np. 2026-12-03T10:15:30.123456+00:00).
Łańcuch rekordów dowodowych (tables/evidence_record.csv, w kolejności seq):
  payload_sha256 = SHA-256(JSON_kanoniczny(payload)); record_sha256 = SHA-256(prev_sha256 + payload_sha256).

Ochrona przed formułami w arkuszu kalkulacyjnym: wartość tekstowa zaczynająca się od =, +, -, @, tabulatora,
powrotu karetki albo apostrofu ma na początku dodatkowy apostrof ('). Excel go nie wyświetla i traktuje komórkę
jak tekst. Żeby odtworzyć wartość z bazy (np. do sprawdzenia łańcuchów powyżej), usuń jeden apostrof z początku
komórki tekstowej. Liczby (także ujemne), wartości logiczne i pola JSON są zapisane bez zmian. Format JSON tego
samego eksportu zawiera wartości bez tej ochrony i jest formatem odniesienia.
"""


def write_csv_zip(meta: ExportMeta, source: RowSource, limit: int | None = None) -> ExportResult:
    out = tempfile.SpooledTemporaryFile(max_size=SPOOL_BYTES)
    w = _HashingWriter(out, export_limit() if limit is None else limit)
    rows: dict[str, int] = {}
    digests: dict[str, str] = {}
    chains: dict[str, ChainCheck] = {}
    stamp = datetime.now(UTC)
    zinfo_time = stamp.timetuple()[:6]
    try:
        with zipfile.ZipFile(w, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            for table in EXPORT_TABLES:
                cols = list(meta.columns.get(table, []))
                check = ChainCheck(CHAIN_TABLES[table]) if table in CHAIN_TABLES else None
                info = zipfile.ZipInfo(f"tables/{table}.csv", date_time=zinfo_time)
                info.compress_type = zipfile.ZIP_DEFLATED
                h = hashlib.sha256()
                n = 0
                with zf.open(info, "w", force_zip64=True) as f:
                    buf = io.StringIO()
                    writer = csv.writer(buf, lineterminator="\r\n")

                    def flush() -> None:
                        data = buf.getvalue().encode("utf-8")
                        buf.seek(0)
                        buf.truncate()
                        h.update(data)
                        f.write(data)

                    bom = "﻿".encode()
                    h.update(bom)
                    f.write(bom)
                    header_written = False
                    for row in _row_iter(source, table):
                        if check:
                            check.feed(row)
                        if not header_written:
                            # Kolumny z modelu; kolumny spoza modelu (gdyby były) dopisujemy na końcu
                            cols += [k for k in row if k not in cols]
                            writer.writerow(cols)
                            header_written = True
                        writer.writerow([_cell(row.get(c)) for c in cols])
                        n += 1
                        if buf.tell() > CHUNK:
                            flush()
                    if not header_written:
                        writer.writerow(cols)
                    flush()
                rows[table], digests[table] = n, h.hexdigest()
                meta.columns[table] = cols
                if check:
                    chains[CHAIN_TABLES[table]] = check
            chain_results = {k: c.result() for k, c in chains.items()}
            manifest = {**meta.as_dict("csv"), "files": {f"tables/{t}.csv": {
                "table": t, "rows": rows[t], "sha256": digests[t], "columns": meta.columns.get(t, []),
                "description": TABLE_DESCRIPTIONS.get(t, "")} for t in EXPORT_TABLES},
                "content_sha256": content_digest(digests), "chains": chain_results,
                "csv_formula_escaping": CSV_ESCAPING}
            manifest_bytes = json.dumps(manifest, ensure_ascii=False, indent=2).encode()
            zf.writestr(zipfile.ZipInfo("manifest.json", date_time=zinfo_time), manifest_bytes,
                        compress_type=zipfile.ZIP_DEFLATED)
            sums = "".join(f"{digests[t]}  tables/{t}.csv\n" for t in EXPORT_TABLES)
            sums += f"{hashlib.sha256(manifest_bytes).hexdigest()}  manifest.json\n"
            zf.writestr(zipfile.ZipInfo("SHA256SUMS", date_time=zinfo_time), sums, compress_type=zipfile.ZIP_DEFLATED)
            readme = README.format(name=meta.tenant_name, slug=meta.tenant_slug, export_id=meta.export_id,
                                   generated_at=stamp.isoformat())
            zf.writestr(zipfile.ZipInfo("README.txt", date_time=zinfo_time), readme, compress_type=zipfile.ZIP_DEFLATED)
    except BaseException:
        out.close()
        raise
    out.seek(0)
    return ExportResult(out, w.size, w.digest.hexdigest(), rows, digests, chain_results)


def iter_file(f: IO[bytes]) -> Iterator[bytes]:
    try:
        while chunk := f.read(CHUNK):
            yield chunk
    finally:
        f.close()


def model_columns(table: str) -> list[str]:
    """Kolumny tabeli z modeli SQLAlchemy (kolejność jak w modelu), bez kolumn pomijanych w eksporcie."""
    from app.models import Base

    t = Base.metadata.tables.get(table)
    if t is None:
        return []
    omitted = set(OMITTED_COLUMNS.get(table, ()))
    return [c.name for c in t.columns if c.name not in omitted]
