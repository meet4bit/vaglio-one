import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Link, useNavigate } from 'react-router'
import { Badge, Card, ClassBadge, Empty, ErrorBox, LifecycleBadge, Loading, OutcomeBadge, PageHead, useMetricName } from '../components/ui'
import { api } from '../lib/api'
import { fmtDate } from '../lib/format'
import { useCatalog, useMe } from '../lib/hooks'
import type { SystemBrief } from '../lib/types'

export default function Systems() {
  const { t } = useTranslation()
  const nav = useNavigate()
  const metricName = useMetricName()
  const { data: me } = useMe()
  const { data: catalog } = useCatalog()
  const [q, setQ] = useState('')
  const [cls, setCls] = useState('')
  const [status, setStatus] = useState('')
  const params = new URLSearchParams()
  if (q) params.set('q', q)
  if (cls) params.set('cls', cls)
  if (status) params.set('status', status)
  const list = useQuery({ queryKey: ['systems', q, cls, status], queryFn: () => api.get<SystemBrief[]>(`/v1/systems?${params}`) })

  return (
    <>
      <PageHead
        title={t('nav.systems')}
        lead={t('systems.lead')}
        actions={me?.can.intake && <Link className="btn" to="/intake">+ {t('nav.intake')}</Link>}
      />
      <Card>
        <div className="row" style={{ marginBottom: 14 }}>
          <input type="text" placeholder={t('systems.search')} aria-label={t('systems.search')} value={q} onChange={(e) => setQ(e.target.value)} style={{ maxWidth: 280 }} />
          <select aria-label={t('systems.col.class')} value={cls} onChange={(e) => setCls(e.target.value)} style={{ maxWidth: 220 }}>
            <option value="">{t('systems.allClasses')}</option>
            {catalog?.ai_act_classes.map((c) => <option key={c} value={c}>{t(`enum.aiClass.${c}`)}</option>)}
          </select>
          <select aria-label={t('systems.col.status')} value={status} onChange={(e) => setStatus(e.target.value)} style={{ maxWidth: 220 }}>
            <option value="">{t('systems.allStatuses')}</option>
            {catalog?.lifecycle.map((c) => <option key={c} value={c}>{t(`enum.lifecycle.${c}`)}</option>)}
          </select>
        </div>
        {list.isLoading ? <Loading /> : list.error ? <ErrorBox error={list.error} /> : list.data!.length === 0 ? (
          <Empty>{t('systems.empty')}</Empty>
        ) : (
          <div className="table-wrap">
            <table className="table">
              <thead>
                <tr>
                  <th>{t('systems.col.system')}</th>
                  <th>{t('systems.col.class')}</th>
                  <th>{t('systems.col.status')}</th>
                  <th>{t('systems.col.owner')}</th>
                  <th>{t('systems.col.weakest')}</th>
                  <th>{t('systems.col.findings')}</th>
                  <th>{t('systems.col.revalidation')}</th>
                </tr>
              </thead>
              <tbody>
                {list.data!.map((s) => (
                  <tr key={s.id} className="clickable" onClick={() => nav(`/systems/${s.id}`)}>
                    <td>
                      <Link to={`/systems/${s.id}`} onClick={(e) => e.stopPropagation()}>{s.name}</Link>
                      <div className="muted small">{s.ref}{s.department ? ` · ${s.department}` : ''}</div>
                    </td>
                    <td>
                      <div className="stack" style={{ gap: 4 }}>
                        <ClassBadge value={s.ai_act_class} />
                        {!s.classification_confirmed && <Badge tone="warn">{t('systems.unconfirmed')}</Badge>}
                      </div>
                    </td>
                    <td><LifecycleBadge value={s.lifecycle_status} /></td>
                    <td className="small">{s.owner?.name ?? '—'}</td>
                    <td>
                      {s.weakest_metric ? (
                        <div className="row" style={{ gap: 6 }}><OutcomeBadge value={s.weakest_metric.outcome} /><span className="small">{metricName(s.weakest_metric)}</span></div>
                      ) : <span className="muted small">{t('systems.noResults')}</span>}
                    </td>
                    <td>{s.open_findings || '—'}</td>
                    <td className="small">{fmtDate(s.next_revalidation)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>
    </>
  )
}
