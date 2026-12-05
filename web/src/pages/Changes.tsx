import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Link, useNavigate } from 'react-router'
import { Badge, Card, Empty, ErrorBox, Loading, PageHead, Tabs } from '../components/ui'
import { api } from '../lib/api'
import { fmtDate } from '../lib/format'
import { useMe } from '../lib/hooks'
import type { ChangeGate, SystemChange } from '../lib/types'

export const CHANGE_STATUS_TONE: Record<string, string> = {
  proposed: 'info', assessment: 'info', gates: 'warn', ready: 'pass', deployed: 'warn', completed: 'pass', rejected: 'fail',
}
export const SIGNIFICANCE_TONE: Record<string, string> = { minor: 'pass', significant: 'warn', substantial: 'fail' }
const GATE_TONE: Record<string, string> = { passed: 'pass', failed: 'fail', pending: '' }

export function GateChips({ gates }: { gates: ChangeGate[] }) {
  const { t } = useTranslation()
  if (!gates.length) return <span className="muted small">{t('changes.gatesAfterAssessment')}</span>
  return (
    <div className="row" style={{ gap: 4 }}>
      {gates.map((g) => (
        <Badge key={g.gate} tone={GATE_TONE[g.status]} title={t(`gate.${g.gate}.name`)}>
          {g.gate} {g.status === 'passed' ? '✓' : g.status === 'failed' ? '✕' : '…'}
        </Badge>
      ))}
    </div>
  )
}

type Filter = 'open' | 'closed' | 'all'

export default function Changes() {
  const { t } = useTranslation()
  const nav = useNavigate()
  const { data: me } = useMe()
  const [filter, setFilter] = useState<Filter>('open')
  const q = useQuery({ queryKey: ['changes'], queryFn: () => api.get<SystemChange[]>('/v1/changes') })
  const closed = (c: SystemChange) => ['completed', 'rejected'].includes(c.status)
  const items = (q.data ?? []).filter((c) => filter === 'all' || (filter === 'closed' ? closed(c) : !closed(c)))
  return (
    <>
      <PageHead title={t('nav.changes')} lead={t('changes.lead')} actions={me?.can.request_change && <Link className="btn" to="/changes/new">+ {t('changes.new')}</Link>} />
      <p className="notice small">{t('changes.substantialNote')}</p>
      <Card>
        <Tabs<Filter> value={filter} onChange={setFilter} items={(['open', 'closed', 'all'] as Filter[]).map((k) => ({ key: k, label: t(`validations.filter.${k}`) }))} />
        <div style={{ marginTop: 14 }}>
          {q.isLoading ? <Loading /> : q.error ? <ErrorBox error={q.error} /> : items.length === 0 ? <Empty>{t('changes.empty')}</Empty> : (
            <div className="table-wrap">
              <table className="table">
                <thead><tr><th>{t('changes.col.ref')}</th><th style={{ minWidth: 240 }}>{t('changes.col.title')}</th><th>{t('changes.col.components')}</th><th>{t('changes.col.significance')}</th><th>{t('changes.col.gates')}</th><th>{t('changes.col.status')}</th></tr></thead>
                <tbody>
                  {items.map((c) => (
                    <tr key={c.id} className="clickable" onClick={() => nav(`/changes/${c.id}`)}>
                      <td className="nowrap"><Link to={`/changes/${c.id}`} onClick={(e) => e.stopPropagation()}>{c.ref}</Link></td>
                      <td>
                        {c.title}
                        <div className="muted small">{c.system.name} · {t(`enum.changeSource.${c.source}`)} · {fmtDate(c.created_at)}</div>
                      </td>
                      <td className="small">{c.components_changed.map((x) => t(`component.${x}`)).join(', ')}</td>
                      <td>{c.significance ? <Badge tone={SIGNIFICANCE_TONE[c.significance]}>{t(`enum.significance.${c.significance}`)}</Badge> : c.source === 'emergency' ? <Badge tone="fail">{t('enum.changeSource.emergency')}</Badge> : <span className="muted small">{t('changes.notAssessed')}</span>}</td>
                      <td><GateChips gates={c.gates} /></td>
                      <td><Badge tone={CHANGE_STATUS_TONE[c.status]}>{t(`enum.changeStatus.${c.status}`)}</Badge></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      </Card>
    </>
  )
}
