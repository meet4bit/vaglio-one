"""Panel zespołu VAGLIO: eksport danych organizacji klienta w formatach JSON i CSV (docs/EXPORT.md).

    POST /platform/tenants/{id}/export   {"format": "json" | "csv"}  → plik do pobrania
    GET  /platform/tenants/{id}/exports                              → historia eksportów organizacji

Przebieg jednego eksportu (rola bazy vaglio_platform, bez uprawnień do tabel z treściami):
  1. transakcja: platform_export_begin() zakłada bilet i dopisuje zdarzenie do dziennika audytu klienta,
     panel dopisuje tenant.data_export do własnego dziennika; zatwierdzenie
  2. transakcja REPEATABLE READ (jedna migawka): platform_export_open() zużywa bilet, platform_export_rows()
     tabela po tabeli (kursor po stronie serwera), zapis pliku tymczasowego z SHA-256; granicą jest tylko miejsce na dysku (app/export.py)
  3. transakcja: tenant.data_export_done w dzienniku panelu (SHA-256, rozmiar, liczby wierszy)
Eksport działa w każdym stanie licencji, także po jej wygaśnięciu: panel nie podlega app/license.py.
"""
from __future__ import annotations

import logging
import re
import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from starlette.background import BackgroundTask

from app import export as ex
from app.platform_api import PCtx, PlatformError, _tenant, get_pctx

log = logging.getLogger("vaglio.platform.export")
router = APIRouter(prefix="/platform", tags=["platform"])


class ExportIn(BaseModel):
    format: str = "json"


def _schema_version(ctx: PCtx) -> str | None:
    try:
        with ctx.db.begin_nested():  # punkt zapisu: błąd nie wycofa otwartego biletu
            return ctx.db.scalar(text("SELECT version_num FROM alembic_version"))
    except DBAPIError:
        return None


def _rows(ctx: PCtx, export_id: uuid.UUID):
    """Źródło wierszy dla app/export.py: tekst JSON prosto z bazy, porcjami przez kursor po stronie serwera."""
    def source(table: str):
        result = ctx.db.execute(
            text("SELECT r::text FROM platform_export_rows(:e, :t) AS r").execution_options(stream_results=True,
                                                                                             yield_per=500),
            {"e": export_id, "t": table})
        for (raw,) in result:
            yield raw
    return source


def _filename(slug: str, at: datetime, fmt: str) -> str:
    safe = re.sub(r"[^a-z0-9-]", "", slug) or "organizacja"
    return f"vaglio-eksport-{safe}-{at.strftime('%Y%m%d-%H%M')}.{'json' if fmt == 'json' else 'zip'}"


@router.post("/tenants/{tenant_id}/export")
def export_tenant(tenant_id: uuid.UUID, body: ExportIn, ctx: PCtx = Depends(get_pctx)):
    fmt = body.format
    if fmt not in ("json", "csv"):
        raise PlatformError(422, "export_format_invalid")
    t = _tenant(ctx, tenant_id)
    name, slug = t.name, t.slug

    # 1. Ślad przed odczytem: bilet + zdarzenie w dzienniku klienta + wpis w dzienniku panelu
    export_id = ctx.db.scalar(text("SELECT platform_export_begin(:t, :a, :f)"), {"t": t.id, "a": ctx.actor, "f": fmt})
    requested_at = ctx.db.scalar(text("SELECT requested_at FROM data_export WHERE id = :e"), {"e": export_id})
    ctx.audit("tenant.data_export", t.id, {"export_id": str(export_id), "format": fmt})
    ctx.db.commit()

    # 2. Odczyt i zapis pliku: jedna migawka wszystkich tabel, bilet otwierany raz (platform_export_open)
    ctx.db.execute(text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ"))
    ctx.db.execute(text("SELECT platform_export_open(:e)"), {"e": export_id})
    meta = ex.ExportMeta(export_id=str(export_id), tenant_id=str(t.id), tenant_name=name, tenant_slug=slug,
                         requested_by=ctx.actor, requested_at=requested_at, schema_version=_schema_version(ctx),
                         columns={tbl: ex.model_columns(tbl) for tbl in ex.EXPORT_TABLES})
    writer = ex.write_json if fmt == "json" else ex.write_csv_zip
    limit = ex.export_limit()
    try:
        result = writer(meta, _rows(ctx, export_id), limit)
    except ex.ExportTooLarge:
        log.error("eksport %s organizacji %s: brak miejsca na dysku (limit %d B)", export_id, t.id, limit)
        ctx.db.rollback()
        ctx.audit("tenant.data_export_failed", t.id, {"export_id": str(export_id), "reason": "no_disk_space",
                                                      "limit_bytes": limit})
        ctx.db.commit()
        raise PlatformError(507, "export_no_space") from None
    except Exception:
        log.exception("eksport %s organizacji %s nie powiódł się", export_id, t.id)
        ctx.db.rollback()
        ctx.audit("tenant.data_export_failed", t.id, {"export_id": str(export_id), "reason": "error"})
        ctx.db.commit()
        raise PlatformError(500, "export_failed") from None
    ctx.db.commit()  # otwarcie biletu (data_export_use) zostaje: bilet nie posłuży drugi raz

    # 3. Wynik w dzienniku panelu: ten SHA-256 zespół przekazuje klientowi razem z plikiem
    ctx.audit("tenant.data_export_done", t.id, {
        "export_id": str(export_id), "format": fmt, "sha256": result.sha256, "bytes": result.size,
        "rows": result.rows, "content_sha256": ex.content_digest(result.tables_sha256),
        "chains_valid": {k: v["valid"] for k, v in result.chains.items()}})
    ctx.db.commit()

    filename = _filename(slug, requested_at or datetime.now(UTC), fmt)
    return StreamingResponse(
        ex.iter_file(result.file), media_type="application/json" if fmt == "json" else "application/zip",
        headers={"Content-Disposition": f'attachment; filename="{filename}"', "Content-Length": str(result.size),
                 "Cache-Control": "no-store", "X-Export-Id": str(export_id), "X-Export-SHA256": result.sha256,
                 "X-Export-Filename": filename},
        background=BackgroundTask(result.file.close))


@router.get("/tenants/{tenant_id}/exports")
def list_exports(tenant_id: uuid.UUID, ctx: PCtx = Depends(get_pctx)):
    t = _tenant(ctx, tenant_id)
    rows = ctx.db.execute(text("""
        SELECT e.id, e.requested_by, e.format, e.requested_at, d.details
        FROM data_export e
        LEFT JOIN platform_audit d ON d.action = 'tenant.data_export_done' AND d.tenant_id = e.tenant_id
                                   AND d.details->>'export_id' = e.id::text
        WHERE e.tenant_id = :t ORDER BY e.requested_at DESC LIMIT 100
    """), {"t": t.id}).all()
    return [{"id": str(i), "requested_by": by, "format": fmt, "requested_at": at.isoformat(),
             "completed": d is not None, "sha256": (d or {}).get("sha256"), "bytes": (d or {}).get("bytes")}
            for i, by, fmt, at, d in rows]
