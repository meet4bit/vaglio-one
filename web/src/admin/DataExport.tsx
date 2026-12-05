/**
 * Eksport danych organizacji klienta (JSON albo ZIP z CSV) z panelu zespołu VAGLIO
 * (POST /api/platform/tenants/{id}/export, api/app/platform_export.py, docs/EXPORT.md).
 *
 * Plik pobiera osoba z zespołu i przekazuje klientowi razem z sumą SHA-256 widoczną po pobraniu.
 * Każdy eksport zapisuje się w dzienniku panelu i w dzienniku audytu klienta (widzi go audytor organizacji).
 */
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { idToken } from '../lib/auth'
import { PlatformError, errorText, fmtDateTime, papi } from './api'

type Format = 'json' | 'csv'
type ExportRow = {
  id: string; requested_by: string; format: Format; requested_at: string
  completed: boolean; sha256: string | null; bytes: number | null
}
type Done = { filename: string; sha256: string; id: string; bytes: number; format: Format }

const FORMATS: Record<Format, string> = { json: 'JSON (jeden plik)', csv: 'CSV (ZIP, plik na tabelę)' }

export const fmtBytes = (n: number | null | undefined) =>
  n == null ? '—' : n < 1024 ? `${n} B` : n < 1024 ** 2 ? `${(n / 1024).toFixed(1)} KB` : `${(n / 1024 ** 2).toFixed(1)} MB`

async function download(tenantId: string, format: Format): Promise<Done> {
  const token = await idToken()
  const res = await fetch(`/api/platform/tenants/${tenantId}/export`, {
    method: 'POST',
    credentials: 'same-origin',
    headers: { 'X-Vaglio-Admin': '1', 'Content-Type': 'application/json', ...(token ? { Authorization: `Bearer ${token}` } : {}) },
    body: JSON.stringify({ format }),
  })
  if (res.redirected || res.type === 'opaqueredirect') {
    window.location.reload()
    throw new PlatformError(res.status, 'access_required')
  }
  if (!res.ok) {
    const data = await res.json().catch(() => ({}))
    throw new PlatformError(res.status, data?.detail?.code ?? 'generic')
  }
  const blob = await res.blob()
  const filename = res.headers.get('X-Export-Filename') ?? `vaglio-eksport.${format === 'json' ? 'json' : 'zip'}`
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = filename
  document.body.appendChild(a)
  a.click()
  a.remove()
  setTimeout(() => URL.revokeObjectURL(url), 60_000)
  return { filename, format, sha256: res.headers.get('X-Export-SHA256') ?? '', id: res.headers.get('X-Export-Id') ?? '', bytes: blob.size }
}

export default function DataExport({ tenantId, tenantName }: { tenantId: string; tenantName: string }) {
  const client = useQueryClient()
  const history = useQuery({
    queryKey: ['p-exports', tenantId],
    queryFn: () => papi.get<ExportRow[]>(`/tenants/${tenantId}/exports`),
  })
  const [busy, setBusy] = useState<Format | null>(null)
  const [error, setError] = useState<unknown>(null)
  const [done, setDone] = useState<Done | null>(null)

  const run = async (format: Format) => {
    const ok = window.confirm(
      `Eksport danych (${FORMATS[format]}) organizacji „${tenantName}”.\n\n` +
      'Plik zawiera wszystkie treści klienta. Eksport zapisze się w dzienniku panelu i w dzienniku audytu klienta. ' +
      'Przekaż plik wyłącznie upoważnionej osobie klienta, razem z sumą SHA-256. Kontynuować?')
    if (!ok) return
    setBusy(format)
    setError(null)
    setDone(null)
    try {
      setDone(await download(tenantId, format))
    } catch (e) {
      setError(e)
    } finally {
      setBusy(null)
      client.invalidateQueries({ queryKey: ['p-exports', tenantId] })
      client.invalidateQueries({ queryKey: ['p-audit'] })
    }
  }

  return (
    <section className="card">
      <div className="card-head"><h2>Eksport danych (JSON / CSV)</h2></div>
      <p className="muted small">
        Wszystkie dane organizacji: rejestr systemów AI, ryzyka, walidacje, dowody, odstępstwa, monitoring, incydenty,
        zmiany, procesy, dostawcy, osoby i dziennik audytu z łańcuchem SHA-256. Działa w każdym stanie licencji,
        także po jej wygaśnięciu (Regulamin pkt 7.5a i 15.5, Umowa powierzenia § 10.2).
      </p>
      <div className="row" style={{ gap: 8, flexWrap: 'wrap', marginTop: 8 }}>
        {(Object.keys(FORMATS) as Format[]).map((f) => (
          <button key={f} className="btn small" disabled={busy !== null} onClick={() => run(f)}>
            {busy === f ? 'Przygotowuję…' : `Eksport danych: ${FORMATS[f]}`}
          </button>
        ))}
      </div>
      {error != null && <div className="notice fail" role="alert" style={{ marginTop: 12 }}>{errorText(error)}</div>}
      {done && (
        <div className="notice pass small" role="status" style={{ marginTop: 12 }}>
          Pobrano <strong>{done.filename}</strong> ({fmtBytes(done.bytes)}). Przekaż klientowi sumę kontrolną pliku:
          <div className="mono" style={{ overflowWrap: 'anywhere', marginTop: 4 }}>SHA-256 {done.sha256}</div>
          <div className="muted">Identyfikator eksportu: <span className="mono">{done.id}</span></div>
        </div>
      )}
      <div className="table-wrap" style={{ marginTop: 16 }}>
        <table className="table">
          <thead><tr><th>Kiedy</th><th>Kto</th><th>Format</th><th>Plik</th></tr></thead>
          <tbody>
            {(history.data ?? []).map((x) => (
              <tr key={x.id}>
                <td className="nowrap">{fmtDateTime(x.requested_at)}</td>
                <td className="small">{x.requested_by}</td>
                <td>{x.format.toUpperCase()}</td>
                <td className="small">
                  {x.completed
                    ? <>{fmtBytes(x.bytes)}<div className="muted mono" style={{ overflowWrap: 'anywhere' }} title="SHA-256 pliku">{x.sha256}</div></>
                    : <span className="muted">nieukończony</span>}
                </td>
              </tr>
            ))}
            {history.data?.length === 0 && <tr><td colSpan={4} className="muted">Jeszcze nie eksportowano danych tej organizacji.</td></tr>}
          </tbody>
        </table>
      </div>
      {history.error != null && <div className="notice fail" role="alert">{errorText(history.error)}</div>}
    </section>
  )
}
