import { useQuery } from '@tanstack/react-query'
import { useTranslation } from 'react-i18next'
import { Link } from 'react-router'
import { Card, Empty, ErrorBox, Loading, PageHead } from '../components/ui'
import { api } from '../lib/api'
import { useMe } from '../lib/hooks'
import { fmtDateTime } from '../lib/format'
import { ChainStatus } from '../components/ChainStatus'
import type { ChainCheck, Person } from '../lib/types'

type Record_ = {
  seq: number; kind: string; object_type: string; object_ref: string | null; object_id: string
  payload_sha256: string; prev_sha256: string; record_sha256: string; created_at: string; created_by: Person | null
}

export default function Reports() {
  const { t } = useTranslation()
  const { data: me } = useMe()
  // KNF i rejestr informacji DORA dotyczą tylko sektora finansowego (api/app/sector.py)
  const finance = me?.tenant.sector !== 'other'
  const q = useQuery({ queryKey: ['evidence'], queryFn: () => api.get<Record_[]>('/v1/evidence') })
  const verify = useQuery({ queryKey: ['evidence-verify'], queryFn: () => api.get<ChainCheck>('/v1/evidence/verify') })
  return (
    <>
      <PageHead title={t('nav.reports')} lead={t('reports.lead')} />
      <Card title={t('reports.evidence')}>
        <div className="stack">
          {verify.data && (
            <ChainStatus data={verify.data} validText={t('reports.chainValid', { count: verify.data.checked })}
              brokenText={t('reports.chainBroken', { seq: verify.data.broken_at })} />
          )}
          <p className="muted small">{t('reports.howItWorks')}</p>
          {q.isLoading ? <Loading /> : q.error ? <ErrorBox error={q.error} /> : q.data!.length === 0 ? <Empty>{t('reports.empty')}</Empty> : (
            <div className="table-wrap">
              <table className="table">
                <thead><tr><th>#</th><th>{t('reports.col.kind')}</th><th>{t('reports.col.object')}</th><th>{t('audit.col.at')}</th><th>{t('reports.col.record')}</th><th>{t('reports.col.prev')}</th></tr></thead>
                <tbody>
                  {q.data!.map((r) => (
                    <tr key={r.seq}>
                      <td className="mono">{r.seq}</td>
                      <td>{t(`reports.kind.${r.kind}`)}</td>
                      <td>{r.object_type === 'validation' ? <Link to={`/validations/${r.object_id}`}>{r.object_ref}</Link> : r.object_ref}</td>
                      <td className="nowrap small">{fmtDateTime(r.created_at)}<div className="muted">{r.created_by?.name}</div></td>
                      <td className="hash">{r.record_sha256}</td>
                      <td className="hash">{r.prev_sha256.slice(0, 16)}…</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      </Card>
      <Card title={t('reports.packages')}>
        <p className="muted">{t(finance ? 'reports.packagesSoon' : 'reports.packagesSoonOther')}</p>
      </Card>
    </>
  )
}
