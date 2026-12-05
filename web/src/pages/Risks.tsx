import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Link, useNavigate } from 'react-router'
import { level, RiskMatrix } from '../components/Matrix'
import { Badge, Card, Empty, ErrorBox, Loading, PageHead, Tabs } from '../components/ui'
import { api } from '../lib/api'
import { useMe } from '../lib/hooks'
import type { Risk } from '../lib/types'

type State = 'inherent' | 'current' | 'residual'

export default function Risks() {
  const { t } = useTranslation()
  const nav = useNavigate()
  const { data: me } = useMe()
  const [state, setState] = useState<State>('residual')
  const [cell, setCell] = useState<[number, number] | null>(null)
  const [onlyAlerts, setOnlyAlerts] = useState(false)
  const q = useQuery({ queryKey: ['risks'], queryFn: () => api.get<{ appetite: number; items: Risk[] }>('/v1/risks') })

  if (q.isLoading) return <Loading />
  if (q.error) return <ErrorBox error={q.error} />
  const { appetite, items } = q.data!
  const filtered = items.filter((r) => (!cell || (r[state][0] === cell[0] && r[state][1] === cell[1])) && (!onlyAlerts || r.alerts.length))
  const alerts = items.filter((r) => r.alerts.length)

  return (
    <>
      <PageHead
        title={t('nav.risks')}
        lead={t('risks.lead', { appetite })}
        actions={me?.can.create_risk && <Link className="btn" to="/risks/new">+ {t('risks.new')}</Link>}
      />
      <div className="grid grid-side-left">
        <Card title={t('risks.matrix')}>
          <div className="stack">
            <Tabs<State> value={state} onChange={(s) => { setState(s); setCell(null) }} items={(['inherent', 'current', 'residual'] as State[]).map((s) => ({ key: s, label: t(`risks.state.${s}`) }))} />
            <p className="muted small">{t(`risks.stateHint.${state}`)}</p>
            <RiskMatrix points={items.map((r) => r[state])} appetite={appetite} selected={cell} onSelect={setCell} />
            {cell && <button className="btn ghost small" onClick={() => setCell(null)}>{t('risks.clearFilter')}</button>}
          </div>
        </Card>
        <div className="stack">
          {alerts.length > 0 && (
            <div className="notice warn">
              <strong>{t('risks.alertsTitle', { count: alerts.length })}</strong>
              <ul className="plain small" style={{ marginTop: 6 }}>
                {alerts.map((r) => <li key={r.id}><Link to={`/risks/${r.id}`}>{r.ref}</Link>: {r.alerts.map((a) => t(`risks.alert.${a}`)).join(', ')}</li>)}
              </ul>
            </div>
          )}
          <Card title={t('risks.register', { count: filtered.length })} actions={<label className="check small"><input type="checkbox" checked={onlyAlerts} onChange={(e) => setOnlyAlerts(e.target.checked)} />{t('risks.onlyAlerts')}</label>}>
            {filtered.length === 0 ? <Empty>{t('risks.empty')}</Empty> : (
              <div className="table-wrap">
                <table className="table">
                  <thead><tr><th>{t('risks.col.ref')}</th><th>{t('risks.col.title')}</th><th>{t('risks.col.system')}</th><th>{t(`risks.state.${state}`)}</th><th>{t('risks.col.status')}</th></tr></thead>
                  <tbody>
                    {filtered.map((r) => {
                      const [l, i] = r[state]
                      return (
                        <tr key={r.id} className="clickable" onClick={() => nav(`/risks/${r.id}`)}>
                          <td><Link to={`/risks/${r.id}`} onClick={(e) => e.stopPropagation()}>{r.ref}</Link></td>
                          <td>{r.title}<div className="muted small">{t(`card.${r.category}`)}{r.source_ref ? ` · ${r.source_ref}` : ''}</div></td>
                          <td className="small">{r.system?.name ?? t('risks.noSystem')}</td>
                          <td><span className={`badge ${{ low: 'pass', mid: 'warn', high: 'fail' }[level(l * i, appetite)]}`}>{l * i} ({l}×{i})</span></td>
                          <td>
                            <div className="stack" style={{ gap: 4 }}>
                              <span className="small">{t(`enum.riskStatus.${r.status}`)}</span>
                              {r.alerts.map((a) => <Badge key={a} tone="warn">{t(`risks.alert.${a}`)}</Badge>)}
                            </div>
                          </td>
                        </tr>
                      )
                    })}
                  </tbody>
                </table>
              </div>
            )}
          </Card>
        </div>
      </div>
    </>
  )
}
