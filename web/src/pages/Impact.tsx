import { useQuery } from '@tanstack/react-query'
import { useEffect, useMemo, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Link } from 'react-router'
import { Badge, Card, ClassBadge, Empty, ErrorBox, Field, Loading, PageHead } from '../components/ui'
import { api } from '../lib/api'
import { fmtDate } from '../lib/format'
import { useAction, usePeople } from '../lib/hooks'
import type { Person, SystemBrief } from '../lib/types'

type GNode = { id: string; kind: 'vendor' | 'component' | 'system' | 'process'; label: string; sub: string | null; criticality?: string; ai_act_class?: string; ref_id?: string; component?: string }
type Graph = {
  nodes: GNode[]
  edges: { from: string; to: string }[]
  targets: { vendors: { id: string; label: string }[]; models: string[]; indexes: string[]; nearest_contract_days: number | null }
  can_manage_processes: boolean
}
type Action = { code: string; [k: string]: string | number | undefined }
type Analysis = {
  severity: string
  start: string[]
  affected: string[]
  systems: { id: string; name: string; ref: string; ai_act_class: string; lifecycle: string; owner: Person | null }[]
  processes: { id: string; name: string; criticality: string }[]
  contracts: { reference: string; vendor: string; end_date: string; days_left: number; has_exit_strategy: boolean }[]
  counts: { systems: number; critical: number; all: number }
  actions: Action[]
}
type Process = { id: string; name: string; description: string | null; criticality: string; owner: Person | null; systems: { id: string; ref: string; name: string; can_unlink: boolean }[] }

const COLUMNS: GNode['kind'][] = ['vendor', 'component', 'system', 'process']
const SCENARIOS = ['model_deprecation', 'vendor_outage', 'index_change', 'contract_expiry'] as const
const CRIT_TONE: Record<string, string> = { critical: 'fail', important: 'warn', standard: '' }
const SEV_CLASS: Record<string, string> = { high: 'fail', medium: 'warn', low: 'pass' }

function ImpactGraph({ g, affected, start, label }: { g: Graph; affected: Set<string>; start: Set<string>; label: string }) {
  const { t } = useTranslation()
  const W = 1000, NW = 215, NH = 46, GAP = 14, TOP = 34
  const colX = (i: number) => 8 + i * ((W - NW - 16) / 3)
  const pos = useMemo(() => {
    const p: Record<string, { x: number; y: number }> = {}
    COLUMNS.forEach((kind, ci) => {
      g.nodes.filter((n) => n.kind === kind).forEach((n, i) => { p[n.id] = { x: colX(ci), y: TOP + i * (NH + GAP) } })
    })
    return p
  }, [g])
  const rows = Math.max(...COLUMNS.map((k) => g.nodes.filter((n) => n.kind === k).length), 1)
  const H = TOP + rows * (NH + GAP) + 4
  const active = affected.size > 0
  const short = (s: string, n = 30) => (s.length > n ? `${s.slice(0, n - 1)}…` : s)
  return (
    <div className="table-wrap">
      <svg viewBox={`0 0 ${W} ${H}`} style={{ minWidth: 760, width: '100%' }} role="img" aria-label={label}>
        {COLUMNS.map((k, i) => <text key={k} x={colX(i)} y={18} fontSize={13} fontWeight={600} fill="var(--color-muted-foreground)">{t(`impact.column.${k}`)}</text>)}
        {g.edges.map((e, i) => {
          const a = pos[e.from], b = pos[e.to]
          if (!a || !b) return null
          const hit = active && affected.has(e.from) && affected.has(e.to)
          const x1 = a.x + NW, y1 = a.y + NH / 2, x2 = b.x, y2 = b.y + NH / 2, mx = (x1 + x2) / 2
          return <path key={i} d={`M${x1},${y1} C${mx},${y1} ${mx},${y2} ${x2},${y2}`} fill="none"
            stroke={hit ? 'var(--color-fail)' : 'var(--color-border)'} strokeWidth={hit ? 2.2 : 1.2} opacity={active && !hit ? 0.35 : 1} />
        })}
        {g.nodes.map((n) => {
          const p = pos[n.id]
          const hit = affected.has(n.id)
          const isStart = start.has(n.id)
          const crit = n.kind === 'process' && n.criticality === 'critical'
          const fill = hit ? 'var(--color-fail-bg)' : 'var(--color-surface)'
          const stroke = isStart ? 'var(--color-primary)' : hit ? 'var(--color-fail)' : crit ? 'var(--color-warn)' : 'var(--color-divider)'
          const sub = n.kind === 'component' ? t(`component.${n.component}`) : n.kind === 'process' && n.criticality ? t(`enum.processCriticality.${n.criticality}`) : n.sub
          return (
            <g key={n.id} opacity={active && !hit ? 0.55 : 1}>
              <title>{`${n.label}${sub ? ` · ${sub}` : ''}`}</title>
              <rect x={p.x} y={p.y} width={NW} height={NH} rx={8} fill={fill} stroke={stroke} strokeWidth={isStart || hit || crit ? 2 : 1} />
              <text x={p.x + 10} y={p.y + 19} fontSize={12.5} fontWeight={600} fill="var(--color-foreground)">{short(n.label)}</text>
              <text x={p.x + 10} y={p.y + 36} fontSize={11} fill="var(--color-muted-foreground)">{short(sub ?? '', 34)}</text>
            </g>
          )
        })}
      </svg>
    </div>
  )
}

export default function Impact() {
  const { t } = useTranslation()
  const gq = useQuery({ queryKey: ['impact-graph'], queryFn: () => api.get<Graph>('/v1/impact/graph') })
  const [scenario, setScenario] = useState<(typeof SCENARIOS)[number]>('model_deprecation')
  const [target, setTarget] = useState('')
  const [days, setDays] = useState(90)
  const g = gq.data

  // Domyślny cel scenariusza tylko wtedy, gdy obecny wybór nie pasuje do scenariusza
  // (odświeżenie grafu nie może cofać wyboru użytkownika na pierwszą pozycję)
  useEffect(() => {
    if (!g) return
    const options = scenario === 'model_deprecation' ? g.targets.models
      : scenario === 'index_change' ? g.targets.indexes
      : scenario === 'vendor_outage' ? g.targets.vendors.map((v) => v.id) : null
    if (!options) return
    setTarget((cur) => (options.includes(cur) ? cur : options[0] ?? ''))
  }, [scenario, g])

  const ready = scenario === 'contract_expiry' || !!target
  const aq = useQuery({
    queryKey: ['impact', scenario, target, days],
    queryFn: () => api.post<Analysis>('/v1/impact/analyze', { scenario, target: scenario === 'contract_expiry' ? null : target, days }),
    enabled: !!g && ready,
  })
  if (gq.isLoading) return <Loading />
  if (gq.error) return <ErrorBox error={gq.error} />
  const a = aq.data
  const affected = new Set(a?.affected ?? [])
  const start = new Set(a?.start ?? [])

  return (
    <>
      <PageHead title={t('nav.impact')} lead={t('impact.lead')} />
      <div className="grid grid-2" style={{ alignItems: 'start' }}>
          <Card title={t('impact.whatHappens')}>
            <div className="stack">
              <div className="stack" style={{ gap: 8 }}>
                {SCENARIOS.map((s) => (
                  <label key={s} className="check choice"><input type="radio" name="scenario" checked={scenario === s} onChange={() => setScenario(s)} />
                    <span>{t(`impact.scenario.${s}.title`)}<span className="muted small" style={{ display: 'block' }}>{t(`impact.scenario.${s}.desc`)}</span></span>
                  </label>
                ))}
              </div>
              {scenario === 'vendor_outage' && (
                <Field label={t('impact.target.vendor')} htmlFor="imp-t"><select id="imp-t" value={target} onChange={(e) => setTarget(e.target.value)}>{g!.targets.vendors.map((v) => <option key={v.id} value={v.id}>{v.label}</option>)}</select></Field>
              )}
              {scenario === 'model_deprecation' && (
                <Field label={t('impact.target.model')} htmlFor="imp-t"><select id="imp-t" value={target} onChange={(e) => setTarget(e.target.value)}>{g!.targets.models.map((m) => <option key={m} value={m}>{m}</option>)}</select></Field>
              )}
              {scenario === 'index_change' && (
                <Field label={t('impact.target.index')} htmlFor="imp-t"><select id="imp-t" value={target} onChange={(e) => setTarget(e.target.value)}>{g!.targets.indexes.map((m) => <option key={m} value={m}>{m}</option>)}</select></Field>
              )}
              {scenario === 'contract_expiry' && (
                <Field label={t('impact.target.days')} htmlFor="imp-d" hint={g!.targets.nearest_contract_days !== null ? t('impact.nearestContract', { days: g!.targets.nearest_contract_days }) : undefined}>
                  <input id="imp-d" type="number" min={1} max={730} value={days} onChange={(e) => setDays(Number(e.target.value) || 90)} />
                </Field>
              )}
            </div>
          </Card>
          {aq.error ? <ErrorBox error={aq.error} /> : a ? <Results a={a} /> : <Card><Loading /></Card>}
      </div>
        <Card title={t('impact.map')}>
          {g!.nodes.length === 0 ? <Empty>{t('impact.empty')}</Empty> : (
            <>
              <ImpactGraph g={g!} affected={affected} start={start} label={t('impact.mapAria', { count: affected.size })} />
              <div className="row small muted" style={{ marginTop: 8 }}>
                <span className="badge fail">{t('impact.legend.affected')}</span>
                <span className="badge">{t('impact.legend.unaffected')}</span>
                <span className="badge warn">{t('impact.legend.critical')}</span>
                <span className="badge info">{t('impact.legend.start')}</span>
              </div>
            </>
          )}
        </Card>
      <Processes canManage={g!.can_manage_processes} />
    </>
  )
}

function Results({ a }: { a: Analysis }) {
  const { t } = useTranslation()
  return (
    <Card title={t('impact.effects')}>
      <div className="stack">
        <p className={`notice ${SEV_CLASS[a.severity]} small`}>{t(`impact.severity.${a.severity}`)}</p>
        <div className="row small">
          <Badge>{t('impact.counts.systems', { count: a.counts.systems })}</Badge>
          <Badge tone={a.counts.critical ? 'fail' : ''}>{t('impact.counts.critical', { count: a.counts.critical })}</Badge>
          <Badge>{t('impact.counts.all', { count: a.counts.all })}</Badge>
        </div>
        {a.systems.length > 0 && (
          <ul className="stack" style={{ listStyle: 'none', padding: 0, margin: 0, gap: 6 }}>
            {a.systems.map((s) => (
              <li key={s.id} className="row between small">
                <span><Link to={`/systems/${s.id}`}>{s.name}</Link>{s.owner ? <span className="muted"> · {s.owner.name}</span> : null}</span>
                <ClassBadge value={s.ai_act_class} />
              </li>
            ))}
          </ul>
        )}
        {a.processes.length > 0 && (
          <div className="row small" style={{ gap: 6 }}>
            {a.processes.map((p) => <Badge key={p.id} tone={CRIT_TONE[p.criticality]}>{p.name}</Badge>)}
          </div>
        )}
        {a.contracts.length > 0 && (
          <ul className="plain small">{a.contracts.map((c) => <li key={c.reference}>{t('impact.contractLine', { ref: c.reference, vendor: c.vendor, date: fmtDate(c.end_date), days: c.days_left })}</li>)}</ul>
        )}
        <h3>{t('impact.todo')}</h3>
        {a.actions.length === 0 ? <p className="muted small">{t('impact.noActions')}</p> : (
          <ol className="stack small" style={{ margin: 0, paddingLeft: 18, gap: 6 }}>
            {a.actions.map((x, i) => (
              <li key={i}>
                {t(`impact.action.${x.code}`, x as Record<string, string>)}
                {(x.code === 'request_change' || x.code === 'index_regression') && x.system_id && (
                  <> · <Link to={`/changes/new?system=${x.system_id}&source=vendor`}>{t('changes.new')}</Link></>
                )}
              </li>
            ))}
          </ol>
        )}
      </div>
    </Card>
  )
}

function Processes({ canManage }: { canManage: boolean }) {
  const { t } = useTranslation()
  const { data: people } = usePeople()
  const q = useQuery({ queryKey: ['processes'], queryFn: () => api.get<Process[]>('/v1/processes') })
  const systems = useQuery({ queryKey: ['systems', 'all'], queryFn: () => api.get<SystemBrief[]>('/v1/systems') })
  const [adding, setAdding] = useState(false)
  const [f, setF] = useState({ name: '', criticality: 'standard', owner_id: '', description: '' })
  const [linkSel, setLinkSel] = useState<Record<string, string>>({})
  const create = useAction(() => api.post('/v1/processes', { ...f, owner_id: f.owner_id || null, description: f.description || null }))
  const link = useAction(({ pid, sid }: { pid: string; sid: string }) => api.post(`/v1/processes/${pid}/links`, { system_id: sid }))
  const unlink = useAction(({ pid, sid }: { pid: string; sid: string }) => api.del(`/v1/processes/${pid}/links/${sid}`))
  return (
    <Card title={t('impact.processes')} actions={canManage && !adding && <button className="btn secondary small" onClick={() => setAdding(true)}>+ {t('impact.addProcess')}</button>}>
      <div className="stack">
        <p className="muted small">{t('impact.processesLead')}</p>
        {adding && (
          <form className="stack card" style={{ background: 'var(--color-surface-sunken)' }} onSubmit={(e) => { e.preventDefault(); create.mutate(undefined, { onSuccess: () => { setAdding(false); setF({ name: '', criticality: 'standard', owner_id: '', description: '' }) } }) }}>
            <div className="grid grid-3">
              <Field label={t('impact.processName')} htmlFor="pr-name"><input id="pr-name" type="text" required minLength={3} value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} /></Field>
              <Field label={t('impact.criticality')} htmlFor="pr-crit">
                <select id="pr-crit" value={f.criticality} onChange={(e) => setF({ ...f, criticality: e.target.value })}>{['critical', 'important', 'standard'].map((c) => <option key={c} value={c}>{t(`enum.processCriticality.${c}`)}</option>)}</select>
              </Field>
              <Field label={t('impact.processOwner')} htmlFor="pr-owner">
                <select id="pr-owner" value={f.owner_id} onChange={(e) => setF({ ...f, owner_id: e.target.value })}><option value="">—</option>{people?.filter((p) => p.role !== 'admin' && p.role !== 'auditor').map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}</select>
              </Field>
            </div>
            <ErrorBox error={create.error} />
            <div className="row"><button className="btn small" type="submit" disabled={create.isPending}>{t('common.save')}</button><button className="btn secondary small" type="button" onClick={() => setAdding(false)}>{t('common.cancel')}</button></div>
          </form>
        )}
        {q.isLoading ? <Loading /> : q.error ? <ErrorBox error={q.error} /> : q.data!.length === 0 ? <Empty>{t('impact.noProcesses')}</Empty> : (
          <div className="table-wrap">
            <table className="table">
              <thead><tr><th>{t('impact.processName')}</th><th>{t('impact.criticality')}</th><th>{t('impact.processOwner')}</th><th style={{ minWidth: 280 }}>{t('impact.linkedSystems')}</th></tr></thead>
              <tbody>
                {q.data!.map((p) => {
                  const linked = new Set(p.systems.map((s) => s.id))
                  const options = systems.data?.filter((s) => !linked.has(s.id)) ?? []
                  return (
                    <tr key={p.id}>
                      <td><strong>{p.name}</strong>{p.description && <div className="muted small">{p.description}</div>}</td>
                      <td><Badge tone={CRIT_TONE[p.criticality]}>{t(`enum.processCriticality.${p.criticality}`)}</Badge></td>
                      <td className="small">{p.owner?.name ?? '—'}</td>
                      <td>
                        <div className="row" style={{ gap: 6 }}>
                          {p.systems.map((s) => (
                            <span key={s.id} className="badge info">
                              <Link to={`/systems/${s.id}`}>{s.name}</Link>
                              {s.can_unlink && <button className="btn ghost small" style={{ minHeight: 0, padding: '0 2px' }} aria-label={t('impact.unlink', { name: s.name })} onClick={() => unlink.mutate({ pid: p.id, sid: s.id })}>×</button>}
                            </span>
                          ))}
                        </div>
                        {canManage && options.length > 0 && (
                          <div className="row" style={{ marginTop: 6, flexWrap: 'nowrap' }}>
                            <select aria-label={t('impact.linkSystem')} value={linkSel[p.id] ?? ''} onChange={(e) => setLinkSel({ ...linkSel, [p.id]: e.target.value })} style={{ maxWidth: 240 }}>
                              <option value="">{t('impact.linkSystem')}</option>
                              {options.map((s) => <option key={s.id} value={s.id}>{s.ref} · {s.name}</option>)}
                            </select>
                            <button className="btn secondary small" disabled={!linkSel[p.id] || link.isPending} onClick={() => link.mutate({ pid: p.id, sid: linkSel[p.id] }, { onSuccess: () => setLinkSel({ ...linkSel, [p.id]: '' }) })}>{t('impact.link')}</button>
                          </div>
                        )}
                      </td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
        )}
        <ErrorBox error={link.error || unlink.error} />
      </div>
    </Card>
  )
}
