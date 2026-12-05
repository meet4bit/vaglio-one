import { useQuery } from '@tanstack/react-query'
import { useTranslation } from 'react-i18next'
import { Link } from 'react-router'
import { TaskList } from '../components/TaskList'
import { Card, ClassBadge, ErrorBox, LifecycleBadge, Loading, OutcomeBadge, PageHead, useMetricName } from '../components/ui'
import { api } from '../lib/api'
import { fmtDate, fmtNum } from '../lib/format'
import { useMe } from '../lib/hooks'
import type { Risk, SystemBrief, Task, ValidationBrief } from '../lib/types'

// Sprawy na ścieżce walidacji (kolejność kroków) i sprawy nadzoru, który jest wątkiem pobocznym
const PATH_ORDER: Record<string, number> = { system: 1, risk: 2, validation: 4, finding: 4 }

type Dash = {
  deadline: string
  days_left: number
  technical_only?: boolean
  aggregate_only?: boolean
  appetite?: number
  kpi?: Record<string, number>
  by_class?: Record<string, number>
  tasks: Task[]
}

export default function Dashboard() {
  const { t } = useTranslation()
  const metricName = useMetricName()
  const { data: me } = useMe()
  const dash = useQuery({ queryKey: ['dashboard'], queryFn: () => api.get<Dash>('/v1/dashboard') })
  const systems = useQuery({
    queryKey: ['systems', 'dashboard'],
    queryFn: () => api.get<SystemBrief[]>('/v1/systems'),
    enabled: !!me && me.role !== 'admin',
  })
  const risks = useQuery({
    queryKey: ['risks'],
    queryFn: () => api.get<{ appetite: number; items: Risk[] }>('/v1/risks'),
    enabled: !!me?.menu.includes('risks'),
  })
  const validations = useQuery({
    queryKey: ['validations'],
    queryFn: () => api.get<ValidationBrief[]>('/v1/validations'),
    enabled: !!me?.menu.includes('validations'),
  })

  if (dash.isLoading) return <Loading />
  if (dash.error) return <ErrorBox error={dash.error} />
  const d = dash.data!

  if (d.technical_only) {
    return (
      <>
        <PageHead title={t('dashboard.title')} lead={t('dashboard.adminLead')} />
        <Card><p>{t('dashboard.adminBody')}</p><p style={{ marginTop: 12 }}><Link to="/administration">{t('nav.administration')} →</Link></p></Card>
      </>
    )
  }
  const k = d.kpi!
  const pathTasks = d.tasks
    .map((x, i) => ({ x, i }))
    .filter(({ x }) => PATH_ORDER[x.object])
    .sort((a, b) => PATH_ORDER[a.x.object] - PATH_ORDER[b.x.object] || a.i - b.i)
    .map(({ x }) => x)
  const oversightTasks = d.tasks.filter((x) => !PATH_ORDER[x.object])

  // Liczby do kroków ścieżki (z list, które rola i tak widzi; brak dostępu = brak liczby)
  const active = systems.data?.filter((s) => s.lifecycle_status !== 'retired')
  const withRisk = new Set(risks.data?.items.map((r) => r.system?.id))
  const withValidation = new Set(validations.data?.map((v) => v.system?.id))
  const n = (v: number | undefined) => (v === undefined ? '—' : fmtNum(v))
  const steps = [
    { n: 1, to: '/systems', value: n(active?.length), label: t('dashboard.path.s1'), sub: k.unconfirmed_classification ? t('dashboard.path.s1sub', { count: k.unconfirmed_classification }) : null },
    {
      n: 2, to: '/risks',
      value: n(active && risks.data ? active.filter((s) => !withRisk.has(s.id)).length : undefined), label: t('dashboard.path.s2'),
      sub: risks.data ? t('dashboard.path.s2sub', { count: risks.data.items.filter((r) => r.status === 'proposed').length }) : null,
    },
    { n: 3, to: me?.menu.includes('vendors') ? '/vendors' : null, value: null, label: t('dashboard.path.s3'), sub: null },
    {
      n: 4, to: '/validations',
      value: n(active && validations.data ? active.filter((s) => !withValidation.has(s.id)).length : undefined), label: t('dashboard.path.s4'),
      sub: t('dashboard.path.s4sub', { count: k.validations_open }),
    },
  ]
  return (
    <>
      <PageHead
        title={t('dashboard.title')}
        lead={t('dashboard.lead', { name: me?.name.split(' ')[0] ?? '' })}
        actions={me?.can.intake && <Link className="btn" to="/intake">+ {t('dashboard.addSystem')}</Link>}
      />
      <div className="card row between" style={{ background: 'var(--color-primary-soft)' }}>
        <div>
          <div className="kpi-value" style={{ color: 'var(--color-primary)' }}>{t('dashboard.daysLeft', { count: d.days_left })}</div>
          <div className="muted">{t('dashboard.deadline', { date: fmtDate(d.deadline) })}</div>
        </div>
        <div className="kpi" style={{ textAlign: 'right' }}>
          <span className="kpi-value">{k.high_risk_validated} / {k.high_risk}</span>
          <span className="kpi-label">{t('dashboard.hraisReady')}</span>
        </div>
      </div>

      <Card title={t('dashboard.path.title')}>
        <p className="muted small" style={{ marginBottom: 12 }}>{t('dashboard.path.lead')}</p>
        <ol className="path-steps">
          {steps.map((x) => (
            <li key={x.n} className={`path-step${x.n === 3 ? ' optional' : ''}`}>
              <span className="path-state">{x.n === 3 ? t('path.state.optional') : t('dashboard.path.step', { n: x.n })}</span>
              <strong>{x.n}. {t(`path.step${x.n}`)}</strong>
              {x.value !== null && <span className="path-num">{x.value}</span>}
              <span className="small">{x.label}</span>
              {x.sub && <span className="muted small">{x.sub}</span>}
              {x.n === 3 ? (
                <span className="small">
                  {(['vendors', 'impact'] as const).filter((m) => me?.menu.includes(m)).map((m, i) => <span key={m}>{i > 0 && ' · '}<Link to={`/${m}`}>{t(`nav.${m}`)}</Link></span>)}
                </span>
              ) : x.to && <Link className="small" to={x.to}>{t('common.all')} →</Link>}
            </li>
          ))}
        </ol>
      </Card>

      <div className="grid grid-2">
        <Card title={t('dashboard.tasksTitle', { count: pathTasks.length })} actions={<Link to="/tasks">{t('common.all')} →</Link>}>
          <TaskList tasks={pathTasks} limit={6} />
        </Card>
        <Card title={t('dashboard.byClass')}>
          <ul className="stack" style={{ listStyle: 'none', padding: 0, margin: 0 }}>
            {['prohibited', 'high_risk', 'limited', 'minimal', 'out_of_scope'].filter((c) => d.by_class?.[c]).map((c) => (
              <li key={c} className="row between">
                <ClassBadge value={c} />
                <strong>{d.by_class?.[c]}</strong>
              </li>
            ))}
          </ul>
          {k.unconfirmed_classification > 0 && (
            <p className="notice warn" style={{ marginTop: 14 }}>{t('dashboard.unconfirmed', { count: k.unconfirmed_classification })}</p>
          )}
        </Card>
      </div>

      <Card title={t('dashboard.oversightTitle', { count: oversightTasks.length })}>
        <p className="muted small" style={{ marginBottom: 10 }}>{t('dashboard.oversightLead')}</p>
        <TaskList tasks={oversightTasks} limit={4} />
        <div className="row small" style={{ marginTop: 10 }}>
          {(['monitoring', 'incidents', 'changes', 'exceptions', 'reports'] as const).filter((m) => me?.menu.includes(m)).map((m) => <Link key={m} to={`/${m}`}>{t(`nav.${m}`)} →</Link>)}
        </div>
      </Card>

      <div className="grid grid-kpi">
        {(['systems', 'high_risk', 'risks_alert', 'validations_open', 'findings_open', 'incidents_open'] as const).map((key) => (
          <div key={key} className="card kpi">
            <span className="kpi-value">{fmtNum(k[key])}</span>
            <span className="kpi-label">{t(`dashboard.kpi.${key}`)}</span>
          </div>
        ))}
      </div>

      {!d.aggregate_only && systems.data && (
        <Card title={t('dashboard.systemsTitle')} actions={<Link to="/systems">{t('common.all')} →</Link>}>
          <div className="table-wrap">
            <table className="table">
              <thead>
                <tr>
                  <th>{t('systems.col.system')}</th>
                  <th>{t('systems.col.class')}</th>
                  <th>{t('systems.col.status')}</th>
                  <th>{t('systems.col.weakest')}</th>
                  <th>{t('systems.col.findings')}</th>
                </tr>
              </thead>
              <tbody>
                {systems.data.map((s) => (
                  <tr key={s.id}>
                    <td><Link to={`/systems/${s.id}`}>{s.name}</Link><div className="muted small">{s.ref}</div></td>
                    <td><ClassBadge value={s.ai_act_class} /></td>
                    <td><LifecycleBadge value={s.lifecycle_status} /></td>
                    <td>
                      {s.weakest_metric ? (
                        <div className="row" style={{ gap: 6 }}>
                          <OutcomeBadge value={s.weakest_metric.outcome} />
                          <span className="small">{metricName(s.weakest_metric)}</span>
                        </div>
                      ) : <span className="muted small">{t('systems.noResults')}</span>}
                    </td>
                    <td>{s.open_findings || '—'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>
      )}
    </>
  )
}
