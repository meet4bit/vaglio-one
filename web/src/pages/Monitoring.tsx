import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Link } from 'react-router'
import { Badge, Card, Empty, ErrorBox, Field, Loading, OutcomeBadge, PageHead } from '../components/ui'
import { api } from '../lib/api'
import { fmtDate, fmtDateTime, fmtPct } from '../lib/format'
import { useAction, useMe } from '../lib/hooks'
import type { IntegrationKey, Monitor, SeriesPoint, SystemBrief } from '../lib/types'

const OUTCOME_COLOR: Record<string, string> = { pass: 'var(--color-pass)', warn: 'var(--color-warn)', fail: 'var(--color-fail)' }

/** Wykres 30 dni: estymata dzienna, pasmo przedziału ufności i próg. */
function Sparkline({ series, threshold, direction, label }: { series: SeriesPoint[]; threshold: number; direction: string; label: string }) {
  const w = 300
  const h = 70
  if (direction === 'zero') {
    // Kanarek: każdy dzień to kreska; dzień ze zdarzeniem to pełny czerwony słupek
    const step = (w - 8) / Math.max(series.length, 1)
    return (
      <svg viewBox={`0 0 ${w} ${h}`} width="100%" height={h} role="img" aria-label={label} preserveAspectRatio="none">
        {series.map((p, i) => {
          const hit = p.estimate > 0
          return <rect key={i} x={4 + i * step + 1} width={Math.max(step - 2, 1)} y={hit ? 6 : h - 10} height={hit ? h - 12 : 4}
            rx={1} fill={hit ? 'var(--color-fail)' : 'var(--color-divider)'} />
        })}
      </svg>
    )
  }
  const values = series.flatMap((p) => [p.ci_low, p.ci_high]).concat(direction === 'zero' ? [] : [threshold])
  let min = Math.min(...values)
  let max = Math.max(...values)
  if (max - min < 0.02) { max += 0.01; min -= 0.01 }
  const x = (i: number) => (series.length < 2 ? w / 2 : (i / (series.length - 1)) * (w - 8) + 4)
  const y = (v: number) => h - 6 - ((v - min) / (max - min)) * (h - 12)
  const band = series.map((p, i) => `${x(i)},${y(p.ci_high)}`).join(' ') + ' ' +
    [...series].reverse().map((p, i) => `${x(series.length - 1 - i)},${y(p.ci_low)}`).join(' ')
  return (
    <svg viewBox={`0 0 ${w} ${h}`} width="100%" height={h} role="img" aria-label={label} preserveAspectRatio="none">
      <polygon points={band} fill="var(--color-interval)" opacity="0.35" />
      {direction !== 'zero' && <line x1={0} x2={w} y1={y(threshold)} y2={y(threshold)} stroke="var(--color-threshold)" strokeWidth={1.5} strokeDasharray="4 3" />}
      <polyline points={series.map((p, i) => `${x(i)},${y(p.estimate)}`).join(' ')} fill="none" stroke="var(--color-foreground)" strokeWidth={1.5} />
      {series.map((p, i) => p.outcome !== 'pass' && <circle key={i} cx={x(i)} cy={y(p.estimate)} r={3.2} fill={OUTCOME_COLOR[p.outcome]} />)}
    </svg>
  )
}

function valueText(m: Monitor, v: number) {
  return m.direction === 'zero' ? String(Math.round(v * (m.last?.n ?? 0))) : fmtPct(v)
}

export default function Monitoring() {
  const { t } = useTranslation()
  const [adding, setAdding] = useState(false)
  const q = useQuery({ queryKey: ['monitoring'], queryFn: () => api.get<{ monitors: Monitor[]; can_configure: boolean }>('/v1/monitoring') })
  if (q.isLoading) return <Loading />
  if (q.error) return <ErrorBox error={q.error} />
  const { monitors, can_configure } = q.data!
  const bySystem = monitors.reduce<Record<string, Monitor[]>>((acc, m) => ((acc[m.system.id] ??= []).push(m), acc), {})
  const alerts = monitors.filter((m) => m.status === 'fail')
  return (
    <>
      <PageHead title={t('nav.monitoring')} lead={t('monitoring.lead')} actions={can_configure && !adding && <button className="btn" onClick={() => setAdding(true)}>+ {t('monitoring.add')}</button>}/>
      {alerts.length > 0 && (
        <div className="notice fail">
          <strong>{t('monitoring.alertsTitle', { count: alerts.length })}</strong>
          <ul className="plain small" style={{ marginTop: 6 }}>{alerts.map((m) => <li key={m.id}>{m.system.name}: {m.name}</li>)}</ul>
        </div>
      )}
      {adding && <MonitorForm onDone={() => setAdding(false)} />}
      {monitors.length === 0 ? <Card><Empty>{t('monitoring.empty')}</Empty></Card> : Object.values(bySystem).map((list) => (
        <Card key={list[0].system.id} title={<Link to={`/systems/${list[0].system.id}`}>{list[0].system.name}</Link>}>
          <div className="grid grid-3">{list.map((m) => <MonitorCard key={m.id} m={m} />)}</div>
        </Card>
      ))}
      <p className="muted small">{t('monitoring.rule')}</p>
      {can_configure && <IntegrationKeys />}
    </>
  )
}

function MonitorCard({ m }: { m: Monitor }) {
  const { t } = useTranslation()
  const { data: me } = useMe()
  const [editThr, setEditThr] = useState(false)
  const [thr, setThr] = useState(Math.round(m.threshold * 1000) / 10)
  const save = useAction(() => api.patch(`/v1/monitoring/${m.id}`, { threshold: thr / 100 }))
  return (
    <div className="card stack" style={{ padding: 14, background: 'var(--color-surface-sunken)' }}>
      <div className="row between">
        <Badge tone="info">{t(`enum.monitorKind.${m.kind}`)}</Badge>
        {m.status ? <OutcomeBadge value={m.status} /> : <Badge>{t('monitoring.noData')}</Badge>}
      </div>
      <strong>{m.name}</strong>
      {m.last && (
        <div className="small">
          {t('monitoring.last', { day: fmtDate(m.last.day), value: valueText(m, m.last.estimate), n: m.last.n })}
          {' · '}
          {m.direction === 'zero' ? t('validation.zeroEvents') : `${t('validation.threshold')} ${m.direction === 'higher' ? '≥' : '≤'} ${fmtPct(m.threshold)}`}
        </div>
      )}
      {m.last && (
        <div className="small">
          <Badge tone={m.last.source === 'integration' ? 'pass' : m.last.source === 'manual' ? 'warn' : ''}>{t(`monitoring.source.${m.last.source}`)}</Badge>
          <span className="muted"> {t('monitoring.sources30', m.sources_30d)}{m.sources_30d.simulation > 0 && t('monitoring.sourcesSimulation', { count: m.sources_30d.simulation })}{m.sources_30d.legacy > 0 && t('monitoring.sourcesLegacy', { count: m.sources_30d.legacy })}</span>
        </div>
      )}
      {m.series.length > 1 && <Sparkline series={m.series} threshold={m.threshold} direction={m.direction} label={t('monitoring.chartAria', { name: m.name })} />}
      <div className="muted small">
        {t('monitoring.breaches', { count: m.breaches_7d })}
        {m.sample_rate ? ` · ${t('monitoring.sampleRate', { rate: fmtPct(m.sample_rate, 0) })}` : ''}
      </div>
      {m.open_incident && <Link className="small" to={`/incidents/${m.open_incident.id}`}>{t('monitoring.openIncident', { ref: m.open_incident.ref })}</Link>}
      {editThr && (
        <div className="row" style={{ alignItems: 'flex-end' }}>
          <Field label={t('validation.thresholdPct')} htmlFor={`thr-${m.id}`}><input id={`thr-${m.id}`} type="number" min={0} max={100} step={0.1} value={thr} onChange={(e) => setThr(Number(e.target.value))} /></Field>
          <button className="btn small" onClick={() => save.mutate(undefined, { onSuccess: () => setEditThr(false) })}>{t('common.save')}</button>
        </div>
      )}
      <ErrorBox error={save.error} />
      <div className="row">
        {m.can.configure && m.direction !== 'zero' && !editThr && <button className="btn ghost small" onClick={() => setEditThr(true)}>{t('monitoring.editThreshold')}</button>}
        {me?.can.report_incident && m.status === 'fail' && !m.open_incident && (
          <Link className="btn small danger" to={`/incidents/new?system=${m.system.id}&monitor=${m.id}`}>{t('monitoring.reportIncident')}</Link>
        )}
      </div>
    </div>
  )
}

function MonitorForm({ onDone }: { onDone: () => void }) {
  const { t } = useTranslation()
  const systems = useQuery({ queryKey: ['systems', 'all'], queryFn: () => api.get<SystemBrief[]>('/v1/systems') })
  const [f, setF] = useState({ system_id: '', kind: 'online_eval', name: '', direction: 'higher', threshold: 90, sample_rate: 2 })
  const save = useAction(() => api.post('/v1/monitoring', { ...f, threshold: f.direction === 'zero' ? 0 : f.threshold / 100, sample_rate: f.sample_rate ? f.sample_rate / 100 : null }))
  return (
    <Card title={t('monitoring.add')}>
      <form className="stack" onSubmit={(e) => { e.preventDefault(); save.mutate(undefined, { onSuccess: onDone }) }}>
        <div className="grid grid-3">
          <Field label={t('exceptions.col.system')} htmlFor="mo-sys">
            <select id="mo-sys" required value={f.system_id} onChange={(e) => setF({ ...f, system_id: e.target.value })}>
              <option value="">—</option>
              {systems.data?.filter((s) => ['production', 'approved'].includes(s.lifecycle_status)).map((s) => <option key={s.id} value={s.id}>{s.ref} · {s.name}</option>)}
            </select>
          </Field>
          <Field label={t('monitoring.kind')} htmlFor="mo-kind">
            <select id="mo-kind" value={f.kind} onChange={(e) => setF({ ...f, kind: e.target.value, direction: e.target.value === 'canary' ? 'zero' : e.target.value === 'drift' ? 'lower' : 'higher' })}>
              {['online_eval', 'drift', 'canary'].map((k) => <option key={k} value={k}>{t(`enum.monitorKind.${k}`)}</option>)}
            </select>
          </Field>
          <Field label={t('validation.customName')} htmlFor="mo-name"><input id="mo-name" type="text" required minLength={3} value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} /></Field>
          <Field label={t('validation.direction')} htmlFor="mo-dir">
            <select id="mo-dir" value={f.direction} onChange={(e) => setF({ ...f, direction: e.target.value })}>{['higher', 'lower', 'zero'].map((k) => <option key={k} value={k}>{t(`enum.direction.${k}`)}</option>)}</select>
          </Field>
          {f.direction !== 'zero' && <Field label={t('validation.thresholdPct')} htmlFor="mo-thr"><input id="mo-thr" type="number" min={0} max={100} step={0.1} value={f.threshold} onChange={(e) => setF({ ...f, threshold: Number(e.target.value) })} /></Field>}
          <Field label={t('monitoring.sampleRatePct')} htmlFor="mo-rate"><input id="mo-rate" type="number" min={0} max={100} step={0.1} value={f.sample_rate} onChange={(e) => setF({ ...f, sample_rate: Number(e.target.value) })} /></Field>
        </div>
        <ErrorBox error={save.error} />
        <div className="row"><button className="btn" type="submit" disabled={save.isPending}>{t('common.save')}</button><button className="btn secondary" type="button" onClick={onDone}>{t('common.cancel')}</button></div>
      </form>
    </Card>
  )
}

/** Klucze integracji: konta serwisowe narzędzi monitoringu, wydawane przez 2. linię albo bezpieczeństwo. */
function IntegrationKeys() {
  const { t } = useTranslation()
  const keys = useQuery({ queryKey: ['monitoring-keys'], queryFn: () => api.get<IntegrationKey[]>('/v1/monitoring/keys') })
  const systems = useQuery({ queryKey: ['systems', 'all'], queryFn: () => api.get<SystemBrief[]>('/v1/systems') })
  const [f, setF] = useState({ system_id: '', name: '' })
  const [issued, setIssued] = useState<string | null>(null)
  const [copied, setCopied] = useState(false)
  const create = useAction(() => api.post<{ key: string }>('/v1/monitoring/keys', f))
  const revoke = useAction((id: string) => api.post(`/v1/monitoring/keys/${id}/revoke`))
  const copy = async () => {
    if (!issued) return
    try {
      await navigator.clipboard.writeText(issued)
      setCopied(true)
    } catch {
      setCopied(false)
    }
  }
  return (
    <Card title={t('monitoring.keys.title')}>
      <div className="stack">
        <p className="muted small">{t('monitoring.keys.lead')}</p>
        {issued && (
          <div className="notice pass small stack" role="status">
            <strong>{t('monitoring.keys.issuedTitle')}</strong>
            <code className="mono" style={{ wordBreak: 'break-all' }} data-testid="issued-key">{issued}</code>
            <span>{t('monitoring.keys.issuedHint')}</span>
            <div className="row">
              <button className="btn small" type="button" onClick={copy}>{copied ? t('monitoring.keys.copied') : t('monitoring.keys.copy')}</button>
              <button className="btn ghost small" type="button" onClick={() => { setIssued(null); setCopied(false) }}>{t('monitoring.keys.hide')}</button>
            </div>
          </div>
        )}
        <form className="row" style={{ alignItems: 'flex-end', flexWrap: 'wrap' }}
          onSubmit={(e) => { e.preventDefault(); create.mutate(undefined, { onSuccess: (r) => { setIssued(r.key); setCopied(false); setF({ system_id: '', name: '' }) } }) }}>
          <Field label={t('exceptions.col.system')} htmlFor="key-sys">
            <select id="key-sys" required value={f.system_id} onChange={(e) => setF({ ...f, system_id: e.target.value })}>
              <option value="">—</option>
              {systems.data?.filter((s) => s.lifecycle_status !== 'retired').map((s) => <option key={s.id} value={s.id}>{s.ref} · {s.name}</option>)}
            </select>
          </Field>
          <Field label={t('monitoring.keys.name')} htmlFor="key-name">
            <input id="key-name" type="text" required minLength={3} maxLength={120} value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} />
          </Field>
          <button className="btn" type="submit" disabled={create.isPending}>{t('monitoring.keys.new')}</button>
        </form>
        <ErrorBox error={create.error || revoke.error || keys.error} />
        {keys.isLoading ? <Loading /> : !keys.data?.length ? <Empty>{t('monitoring.keys.empty')}</Empty> : (
          <ul className="plain stack">
            {keys.data.map((k) => (
              <li key={k.id} className="row between" style={{ flexWrap: 'wrap', gap: 8 }}>
                <div className="small">
                  <strong>{k.name}</strong> <span className="mono muted">{k.prefix}</span>
                  <div className="muted">
                    {k.system ? `${k.system.ref} · ${k.system.name}` : '—'}
                    {' · '}{t('monitoring.keys.created', { date: fmtDate(k.created_at), by: k.created_by?.name ?? '—' })}
                    {' · '}{k.last_used_at ? t('monitoring.keys.lastUsed', { date: fmtDateTime(k.last_used_at) }) : t('monitoring.keys.never')}
                  </div>
                </div>
                {k.revoked_at
                  ? <Badge>{t('monitoring.keys.revoked', { date: fmtDate(k.revoked_at) })}</Badge>
                  : (
                    <div className="row">
                      <Badge tone="pass">{t('monitoring.keys.active')}</Badge>
                      <button className="btn ghost small" type="button" disabled={revoke.isPending} onClick={() => revoke.mutate(k.id)}>{t('monitoring.keys.revoke')}</button>
                    </div>
                  )}
              </li>
            ))}
          </ul>
        )}
      </div>
    </Card>
  )
}
