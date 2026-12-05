import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Link, useNavigate } from 'react-router'
import { Badge, Card, Empty, ErrorBox, Loading, PageHead, SeverityBadge, Tabs } from '../components/ui'
import { api } from '../lib/api'
import { fmtDateTime } from '../lib/format'
import { useMe } from '../lib/hooks'
import type { Incident, IncidentClass } from '../lib/types'

export const STATUS_TONE: Record<string, string> = { open: 'fail', investigating: 'warn', mitigated: 'info', closed: 'pass' }

/** Zegar zgłoszenia: ile zostało do terminu albo jak się skończył. */
export function ClockBadge({ c }: { c: IncidentClass }) {
  const { t } = useTranslation()
  if (c.clock === 'running' && c.hours_left !== null) {
    const text = c.hours_left >= 48 ? t('clock.daysLeft', { count: Math.floor(c.hours_left / 24) }) : t('clock.hoursLeft', { count: Math.max(0, Math.floor(c.hours_left)) })
    return <Badge tone={c.hours_left < 24 ? 'fail' : 'warn'}>{t(`regime.${c.regime}.short`)}: {text}</Badge>
  }
  const tone: Record<string, string> = { overdue: 'fail', met: 'pass', late: 'fail', stopped: 'warn', none: '' }
  return <Badge tone={tone[c.clock]}>{t(`regime.${c.regime}.short`)}: {t(`clock.${c.clock}`)}</Badge>
}

type Filter = 'open' | 'closed' | 'all'

export default function Incidents() {
  const { t } = useTranslation()
  const nav = useNavigate()
  const { data: me } = useMe()
  const [filter, setFilter] = useState<Filter>('open')
  const q = useQuery({ queryKey: ['incidents'], queryFn: () => api.get<Incident[]>('/v1/incidents') })
  const items = (q.data ?? []).filter((i) => filter === 'all' || (filter === 'open' ? i.status !== 'closed' : i.status === 'closed'))
  return (
    <>
      <PageHead title={t('nav.incidents')} lead={t('incidents.lead')} actions={me?.can.report_incident && <Link className="btn" to="/incidents/new">+ {t('incidents.new')}</Link>} />
      <Card>
        <Tabs<Filter> value={filter} onChange={setFilter} items={(['open', 'closed', 'all'] as Filter[]).map((k) => ({ key: k, label: t(`validations.filter.${k}`) }))} />
        <div style={{ marginTop: 14 }}>
          {q.isLoading ? <Loading /> : q.error ? <ErrorBox error={q.error} /> : items.length === 0 ? <Empty>{t('incidents.empty')}</Empty> : (
            <div className="table-wrap">
              <table className="table">
                <thead><tr><th>{t('incidents.col.ref')}</th><th style={{ minWidth: 240 }}>{t('incidents.col.title')}</th><th>{t('incidents.col.severity')}</th><th>{t('incidents.col.status')}</th><th>{t('incidents.col.clocks')}</th><th>{t('incidents.col.detected')}</th></tr></thead>
                <tbody>
                  {items.map((i) => (
                    <tr key={i.id} className="clickable" onClick={() => nav(`/incidents/${i.id}`)}>
                      <td className="nowrap"><Link to={`/incidents/${i.id}`} onClick={(e) => e.stopPropagation()}>{i.ref}</Link></td>
                      <td>{i.title}<div className="muted small">{i.system.name}{i.lead ? ` · ${i.lead.name}` : ''}</div></td>
                      <td><SeverityBadge value={i.severity} /></td>
                      <td><Badge tone={STATUS_TONE[i.status]}>{t(`enum.incidentStatus.${i.status}`)}</Badge></td>
                      <td><div className="stack" style={{ gap: 4 }}>{i.classifications.filter((c) => c.clock !== 'none').map((c) => <ClockBadge key={c.regime} c={c} />)}</div></td>
                      <td className="nowrap small">{fmtDateTime(i.detected_at)}</td>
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
