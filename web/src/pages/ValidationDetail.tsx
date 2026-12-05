import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import type { TFunction } from 'i18next'
import { useTranslation } from 'react-i18next'
import { Link, useParams, useSearchParams } from 'react-router'
import {
  Badge, Card, CiBar, ClassBadge, Empty, ErrorBox, Field, Loading, OutcomeBadge, PageHead, SeverityBadge, Stepper, Tabs,
  useMetricName, VerdictBadge,
} from '../components/ui'
import { api } from '../lib/api'
import { fmtDate, fmtDateTime, fmtNum, fmtPct, shortHash } from '../lib/format'
import { useAction, useCatalog, useMe, usePeople } from '../lib/hooks'
import type { Finding, MetricTemplate, PlanMetric, ValidationDetail as VD } from '../lib/types'

type Tab = 'plan' | 'results' | 'findings'

export default function ValidationDetail() {
  // Identyfikator z adresu trafia do ścieżek API: kodujemy go, żeby „..%2F” nie zmieniło wywoływanej trasy
  const id = encodeURIComponent(useParams().id ?? '')
  const { t } = useTranslation()
  const [params] = useSearchParams()
  const [tab, setTab] = useState<Tab>((params.get('tab') as Tab) ?? 'plan')
  const q = useQuery({ queryKey: ['validation', id], queryFn: () => api.get<VD>(`/v1/validations/${id}`) })
  if (q.isLoading) return <Loading />
  if (q.error) return <ErrorBox error={q.error} />
  const v = q.data!
  return (
    <>
      <PageHead
        crumbs={<><Link to="/validations">{t('nav.validations')}</Link><span>›</span><Link to={`/systems/${v.system.id}`}>{v.system.name}</Link><span>›</span><span>{v.ref}</span></>}
        title={t('validation.title', { system: v.system.name })}
        lead={<span className="row"><ClassBadge value={v.system.ai_act_class} /><Badge>{t(`enum.validationKind.${v.kind}`)}</Badge><Badge>{t('system.profile', { profile: t(`enum.profile.${v.profile}`) })}</Badge><Badge tone="info">{t(`enum.validationStatus.${v.status}`)}</Badge></span>}
      />
      <Stepper step={v.step} closed={v.status === 'closed'} />
      {v.blocked_reasons.map((r) => <p key={r} className="notice warn small">{t(`errors.${r}`)}</p>)}
      <Tabs<Tab> value={tab} onChange={setTab} items={[
        { key: 'plan', label: t('validation.tab.plan') },
        { key: 'results', label: t('validation.tab.results') },
        { key: 'findings', label: `${t('validation.tab.findings')} (${v.findings.length})` },
      ]} />
      {tab === 'plan' && <PlanTab v={v} />}
      {tab === 'results' && <ResultsTab v={v} />}
      {tab === 'findings' && <FindingsTab v={v} />}
    </>
  )
}

function Signatures({ v, kinds }: { v: VD; kinds: string[] }) {
  const { t } = useTranslation()
  const sigs = v.signatures.filter((s) => kinds.includes(s.kind))
  return (
    <ul className="stack" style={{ listStyle: 'none', padding: 0, margin: 0 }}>
      {kinds.map((k) => {
        const s = sigs.find((x) => x.kind === k)
        return (
          <li key={k} className="row between">
            <span><strong>{t(`signature.${k}`)}</strong>{s && <span className="muted small"> · {s.person?.name} · {fmtDateTime(s.signed_at)}</span>}</span>
            {s ? <span className="hash" title={s.payload_hash}>{shortHash(s.payload_hash)}</span> : <Badge>{t('signature.missing')}</Badge>}
          </li>
        )
      })}
    </ul>
  )
}

/** Cofnięcia etapu do poprawy (historia) i formularz cofnięcia z obowiązkowym uzasadnieniem */
function ReturnSection({ v, stage }: { v: VD; stage: 'plan' | 'verdict' }) {
  const { t } = useTranslation()
  const [open, setOpen] = useState(false)
  const [reason, setReason] = useState('')
  const back = useAction(() => api.post(`/v1/validations/${v.id}/return`, { reason }))
  const history = v.returns.filter((r) => r.stage === stage)
  const inReview = v.status === (stage === 'plan' ? 'plan_review' : 'verdict_review')
  const valid = reason.trim().length >= 10
  return (
    <>
      {history.map((r) => (
        <p key={r.at} className="notice warn small">
          <strong>{t(`validation.returned.${stage}`)}</strong> · {r.person?.name} · {fmtDateTime(r.at)}
          {r.reason ? <><br />{r.reason}</> : <><br /><span className="muted">{t('validation.returned.reasonHidden')}</span></>}
        </p>
      ))}
      {v.can.return && inReview && (open ? (
        <div className="stack">
          <Field label={t('validation.returned.reason')} htmlFor={`ret-${stage}`} hint={t(`validation.returned.hint.${stage}`)}>
            <textarea id={`ret-${stage}`} value={reason} minLength={10} maxLength={2000} onChange={(e) => setReason(e.target.value)} />
          </Field>
          <ErrorBox error={back.error} />
          <div className="row">
            <button className="btn secondary" onClick={() => back.mutate(undefined, { onSuccess: () => { setOpen(false); setReason('') } })}
              disabled={!valid || back.isPending}>{t('validation.returned.confirm')}</button>
            <button className="btn ghost" onClick={() => setOpen(false)}>{t('common.cancel')}</button>
          </div>
        </div>
      ) : (
        <div className="row"><button className="btn ghost" onClick={() => setOpen(true)}>{t('validation.returned.action')}</button></div>
      ))}
    </>
  )
}

function thresholdText(t: TFunction, m: PlanMetric) {
  if (m.threshold === undefined) return t('validation.hidden')
  if (m.direction === 'zero') return t('validation.zeroEvents')
  return `${m.direction === 'higher' ? '≥' : '≤'} ${fmtPct(m.threshold)}`
}

// --- Plan -------------------------------------------------------------------------------

function PlanTab({ v }: { v: VD }) {
  const { t } = useTranslation()
  const name = useMetricName()
  const [editing, setEditing] = useState<PlanMetric | 'new' | null>(null)
  const sign = useAction(() => api.post(`/v1/validations/${v.id}/plan/sign`))
  const approve = useAction(() => api.post(`/v1/validations/${v.id}/plan/approve`))
  const remove = useAction((mid: string) => api.del(`/v1/validations/${v.id}/metrics/${mid}`))
  const locked = v.status !== 'draft'

  return (
    <div className="stack">
      <Card title={t('validation.planTitle')} actions={v.can.edit_plan && !editing && <button className="btn secondary small" onClick={() => setEditing('new')}>+ {t('validation.addMetric')}</button>}>
        <div className="stack">
          <p className="muted small">{t('validation.planLead', { confidence: fmtPct(v.confidence, 0) })}</p>
          {!v.thresholds_visible && <p className="notice small">{t('validation.thresholdsHidden')}</p>}
          {locked && <p className="notice pass small">{t('validation.planLocked')}</p>}
          {editing && <MetricForm v={v} metric={editing === 'new' ? undefined : editing} onDone={() => setEditing(null)} />}
          {v.metrics.length === 0 ? <Empty>{t('validation.noMetrics')}</Empty> : (
            <div className="table-wrap">
              <table className="table">
                <thead><tr><th>{t('validation.col.card')}</th><th>{t('validation.col.metric')}</th><th>{t('validation.col.kind')}</th><th>{t('validation.threshold')}</th><th>{t('validation.col.n')}</th><th>{t('validation.col.method')}</th>{v.can.edit_plan && <th />}</tr></thead>
                <tbody>
                  {v.metrics.map((m) => (
                    <tr key={m.id}>
                      <td className="small">{t(`card.${m.card}`)}</td>
                      <td><strong>{name(m)}</strong>{m.template_code && <div className="muted small">{t(`metric.${m.template_code}.plain`)}</div>}</td>
                      <td>{t(`enum.metricKind.${m.kind}`)}</td>
                      <td className="nowrap">{thresholdText(t, m)}</td>
                      <td>{m.n_planned !== undefined ? fmtNum(m.n_planned) : t('validation.hidden')}</td>
                      <td className="small">{t(`enum.method.${m.method}`)}</td>
                      {v.can.edit_plan && (
                        <td className="nowrap">
                          <button className="btn ghost small" onClick={() => setEditing(m)}>{t('common.edit')}</button>
                          <button className="btn ghost small" onClick={() => remove.mutate(m.id)}>{t('common.remove')}</button>
                        </td>
                      )}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      </Card>
      <Card title={t('validation.preregistration')}>
        <div className="stack">
          <p className="muted small">{t('validation.preregistrationLead')}</p>
          <Signatures v={v} kinds={['plan_author', 'plan_approver']} />
          {v.plan_hash && <div className="small">{t('validation.planHash')}: <span className="hash">{v.plan_hash}</span></div>}
          <ErrorBox error={sign.error || approve.error || remove.error} />
          <div className="row">
            {v.can.sign_plan && <button className="btn" onClick={() => sign.mutate(undefined)} disabled={sign.isPending}>{t('validation.signPlan')}</button>}
            {v.can.approve_plan && <button className="btn" onClick={() => approve.mutate(undefined)} disabled={approve.isPending}>{t('validation.approvePlan')}</button>}
          </div>
          <ReturnSection v={v} stage="plan" />
        </div>
      </Card>
    </div>
  )
}

function suggestN(direction: string, threshold: number) {
  if (direction === 'zero') return 600 // reguła trzech: górna granica ≤ 0,5% przy 95%
  const p = Math.min(Math.max(threshold, 0.01), 0.99)
  return Math.ceil((1.96 * 1.96 * p * (1 - p)) / (0.025 * 0.025))
}

function MetricForm({ v, metric, onDone }: { v: VD; metric?: PlanMetric; onDone: () => void }) {
  const { t } = useTranslation()
  const { data: catalog } = useCatalog()
  const [f, setF] = useState({
    template_code: metric?.template_code ?? '', custom_name: metric?.custom_name ?? '', card: metric?.card ?? 'valid_reliable',
    kind: metric?.kind ?? 'primary', direction: metric?.direction ?? 'higher', threshold: metric?.threshold ?? 0.9,
    n_planned: metric?.n_planned ?? 400, method: metric?.method ?? 'judge', dataset: metric?.dataset ?? '',
  })
  const save = useAction(() => {
    const body = { ...f, template_code: f.template_code || null, custom_name: f.template_code ? null : f.custom_name, dataset: f.dataset || null }
    return metric ? api.put(`/v1/validations/${v.id}/metrics/${metric.id}`, body) : api.post(`/v1/validations/${v.id}/metrics`, body)
  })
  const pick = (code: string) => {
    const tpl = catalog?.metric_templates.find((m: MetricTemplate) => m.code === code)
    if (!tpl) return setF({ ...f, template_code: '' })
    setF({ ...f, template_code: code, card: tpl.card, direction: tpl.direction, threshold: tpl.threshold, n_planned: tpl.n, method: tpl.method })
  }
  return (
    <form className="stack card" style={{ background: 'var(--color-surface-sunken)' }} onSubmit={(e) => { e.preventDefault(); save.mutate(undefined, { onSuccess: onDone }) }}>
      <div className="grid grid-3">
        <Field label={t('validation.template')} htmlFor="m-tpl">
          <select id="m-tpl" value={f.template_code} onChange={(e) => pick(e.target.value)}>
            <option value="">{t('validation.customMetric')}</option>
            {catalog?.metric_templates.map((m) => <option key={m.code} value={m.code}>{t(`metric.${m.code}.name`)}</option>)}
          </select>
        </Field>
        {!f.template_code && <Field label={t('validation.customName')} htmlFor="m-name"><input id="m-name" type="text" required value={f.custom_name} onChange={(e) => setF({ ...f, custom_name: e.target.value })} /></Field>}
        <Field label={t('validation.col.card')} htmlFor="m-card">
          <select id="m-card" value={f.card} onChange={(e) => setF({ ...f, card: e.target.value })}>{catalog?.trust_cards.map((c) => <option key={c} value={c}>{t(`card.${c}`)}</option>)}</select>
        </Field>
        <Field label={t('validation.col.kind')} htmlFor="m-kind">
          <select id="m-kind" value={f.kind} onChange={(e) => setF({ ...f, kind: e.target.value })}>{['primary', 'secondary'].map((k) => <option key={k} value={k}>{t(`enum.metricKind.${k}`)}</option>)}</select>
        </Field>
        <Field label={t('validation.direction')} htmlFor="m-dir">
          <select id="m-dir" value={f.direction} onChange={(e) => setF({ ...f, direction: e.target.value as PlanMetric['direction'] })}>{['higher', 'lower', 'zero'].map((k) => <option key={k} value={k}>{t(`enum.direction.${k}`)}</option>)}</select>
        </Field>
        {f.direction !== 'zero' && (
          <Field label={t('validation.thresholdPct')} htmlFor="m-thr">
            <input id="m-thr" type="number" min={0} max={100} step={0.1} value={Math.round(f.threshold * 1000) / 10} onChange={(e) => setF({ ...f, threshold: Number(e.target.value) / 100 })} />
          </Field>
        )}
        <Field label={t('validation.col.n')} htmlFor="m-n" hint={t('validation.nHint', { n: suggestN(f.direction, f.threshold) })}>
          <input id="m-n" type="number" min={1} value={f.n_planned} onChange={(e) => setF({ ...f, n_planned: Number(e.target.value) })} />
        </Field>
        <Field label={t('validation.col.method')} htmlFor="m-method">
          <select id="m-method" value={f.method} onChange={(e) => setF({ ...f, method: e.target.value })}>{['judge', 'deterministic', 'human', 'attack'].map((k) => <option key={k} value={k}>{t(`enum.method.${k}`)}</option>)}</select>
        </Field>
        <Field label={t('validation.dataset')} htmlFor="m-ds"><input id="m-ds" type="text" value={f.dataset} onChange={(e) => setF({ ...f, dataset: e.target.value })} /></Field>
      </div>
      <ErrorBox error={save.error} />
      <div className="row"><button className="btn small" type="submit" disabled={save.isPending}>{t('common.save')}</button><button className="btn secondary small" type="button" onClick={onDone}>{t('common.cancel')}</button></div>
    </form>
  )
}

// --- Wyniki -----------------------------------------------------------------------------

function ResultsTab({ v }: { v: VD }) {
  const { t } = useTranslation()
  const name = useMetricName()
  const [entering, setEntering] = useState(false)
  if (!v.results_visible) return <Card><p className="notice">{t('validation.resultsHidden')}</p></Card>
  if (['draft', 'plan_review'].includes(v.status)) return <Card><Empty>{t('validation.resultsAfterPlan')}</Empty></Card>
  const counts = { pass: 0, warn: 0, fail: 0 } as Record<string, number>
  v.metrics.forEach((m) => { if (m.result && m.kind === 'primary') counts[m.result.outcome]++ })

  return (
    <div className="stack">
      {v.suggested_verdict && (
        <div className={`decision ${v.status === 'closed' && v.verdict ? v.verdict : v.suggested_verdict}`}>
          <h2 style={{ color: 'inherit' }}>{t(`validation.decision.${v.status === 'closed' && v.verdict ? v.verdict : v.suggested_verdict}`)}</h2>
          <p style={{ marginTop: 4 }}>{t('validation.counts', { pass: counts.pass, warn: counts.warn, fail: counts.fail })}</p>
        </div>
      )}
      <Card
        title={t('validation.resultsTitle')}
        actions={v.can.enter_results && (
          <button className="btn secondary small" onClick={() => setEntering(!entering)}>{t('validation.enterResults')}</button>
        )}
      >
        <div className="stack">
          {entering && <ResultsForm v={v} onDone={() => setEntering(false)} />}
          <div className="table-wrap">
            <table className="table">
              <thead><tr><th>{t('validation.col.metric')}</th><th>{t('validation.result')}</th><th>{t('validation.ci')}</th><th style={{ minWidth: 180 }}>{t('validation.chart')}</th><th>{t('validation.threshold')}</th><th>{t('validation.outcome')}</th></tr></thead>
              <tbody>
                {v.metrics.map((m) => (
                  <tr key={m.id}>
                    <td><strong>{name(m)}</strong><div className="muted small">{t(`card.${m.card}`)} · {t(`enum.metricKind.${m.kind}`)}</div></td>
                    {m.result ? <>
                      <td className="nowrap">{fmtPct(m.result.estimate)}<div className="muted small">{fmtNum(m.result.successes)} / {fmtNum(m.result.n)}</div></td>
                      <td className="nowrap small">[{fmtPct(m.result.ci_low)}; {fmtPct(m.result.ci_high)}]</td>
                      <td><CiBar result={m.result} threshold={m.threshold} direction={m.direction} /></td>
                      <td className="nowrap">{thresholdText(t, m)}</td>
                      <td>
                        <OutcomeBadge value={m.result.outcome} />
                        {m.result.underpowered && <div className="muted small">{t('validation.underpowered')}</div>}
                      </td>
                    </> : <td colSpan={5} className="muted small">{t('validation.noResult')}</td>}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <p className="muted small">{t('validation.rule')}</p>
        </div>
      </Card>
      <Card title={t('validation.runs', { count: v.runs.length })}>
        {v.runs.length === 0 ? <Empty>{t('validation.noRuns')}</Empty> : (
          <table className="table">
            <thead><tr><th>{t('audit.col.at')}</th><th>{t('validation.source')}</th><th>{t('audit.col.actor')}</th><th>{t('validation.runNote')}</th></tr></thead>
            <tbody>{v.runs.map((r) => <tr key={r.id}><td>{fmtDateTime(r.created_at)}</td><td>{t(`enum.runSource.${r.source}`)}</td><td>{r.by?.name}</td><td className="small" style={{ whiteSpace: 'pre-wrap' }}>{r.note ?? '—'}</td></tr>)}</tbody>
          </table>
        )}
      </Card>
    </div>
  )
}

function ResultsForm({ v, onDone }: { v: VD; onDone: () => void }) {
  const { t } = useTranslation()
  const name = useMetricName()
  const [vals, setVals] = useState<Record<string, { n: string; k: string }>>(() =>
    Object.fromEntries(v.metrics.map((m) => [m.id, { n: String(m.result?.n ?? m.n_planned ?? ''), k: String(m.result?.successes ?? '') }])))
  const [note, setNote] = useState('')
  const save = useAction(() => api.post(`/v1/validations/${v.id}/results`, {
    note: note.trim() || null,
    results: Object.entries(vals).filter(([, x]) => x.n && x.k !== '').map(([metric_id, x]) => ({ metric_id, n: Number(x.n), successes: Number(x.k) })),
  }))
  return (
    <form className="stack card" style={{ background: 'var(--color-surface-sunken)' }} onSubmit={(e) => { e.preventDefault(); save.mutate(undefined, { onSuccess: onDone }) }}>
      <p className="muted small">{t('validation.enterHint')}</p>
      <table className="table">
        <thead><tr><th>{t('validation.col.metric')}</th><th>{t('validation.col.n')}</th><th>{t('validation.successes')}</th></tr></thead>
        <tbody>
          {v.metrics.map((m) => (
            <tr key={m.id}>
              <td>{name(m)}<div className="muted small">{t(`validation.countWhat.${m.direction}`)}</div></td>
              <td><input type="number" min={1} aria-label={t('validation.col.n')} value={vals[m.id]?.n} onChange={(e) => setVals({ ...vals, [m.id]: { ...vals[m.id], n: e.target.value } })} /></td>
              <td><input type="number" min={0} aria-label={t('validation.successes')} value={vals[m.id]?.k} onChange={(e) => setVals({ ...vals, [m.id]: { ...vals[m.id], k: e.target.value } })} /></td>
            </tr>
          ))}
        </tbody>
      </table>
      <Field label={t('validation.runNote')} htmlFor="run-note" hint={t('validation.runNoteHint')}>
        <textarea id="run-note" maxLength={2000} value={note} onChange={(e) => setNote(e.target.value)} />
      </Field>
      <ErrorBox error={save.error} />
      <div className="row"><button className="btn small" type="submit" disabled={save.isPending}>{t('validation.saveResults')}</button><button className="btn secondary small" type="button" onClick={onDone}>{t('common.cancel')}</button></div>
    </form>
  )
}

// --- Ustalenia i decyzja ------------------------------------------------------------------

function FindingsTab({ v }: { v: VD }) {
  const { t } = useTranslation()
  const { data: me } = useMe()
  const [adding, setAdding] = useState(false)
  const [verdict, setVerdict] = useState(v.suggested_verdict ?? 'no_go')
  const [note, setNote] = useState('')
  const signV = useAction(() => api.post(`/v1/validations/${v.id}/verdict/sign`, { verdict, note: note || null }))
  const approveV = useAction(() => api.post(`/v1/validations/${v.id}/verdict/approve`))

  return (
    <div className="grid grid-2">
      <Card title={t('validation.findingsTitle')} actions={v.can.add_finding && !adding && <button className="btn secondary small" onClick={() => setAdding(true)}>+ {t('validation.addFinding')}</button>}>
        <div className="stack">
          {adding && <FindingForm v={v} onDone={() => setAdding(false)} />}
          {v.findings.length === 0 ? <Empty>{t('validation.noFindings')}</Empty> : v.findings.map((f) => <FindingItem key={f.id} f={f} v={v} />)}
        </div>
      </Card>
      <Card title={t('validation.verdictTitle')}>
        <div className="stack">
          {v.status === 'closed' ? (
            <>
              <div className={`decision ${v.verdict}`}><h2 style={{ color: 'inherit' }}>{t(`validation.decision.${v.verdict}`)}</h2>{v.verdict_note && <p style={{ marginTop: 6 }}>{v.verdict_note}</p>}</div>
              <p className="small">{t('validation.closedOn', { date: fmtDate(v.closed_at) })} · <Link to="/reports">{t('validation.evidenceLink')}</Link></p>
              {me?.can.request_exception && (v.verdict === 'no_go' || v.verdict === 'conditional') && (
                <div className="stack">
                  <p className="muted small">{t('validation.exceptionHint')}</p>
                  <Link className="btn secondary" to={`/exceptions/new?kind=block_deviation&system=${v.system.id}&validation=${v.id}`}>{t('validation.requestException')}</Link>
                </div>
              )}
            </>
          ) : v.results_visible ? (
            <>
              {v.suggested_verdict ? <p>{t('validation.suggested')} <VerdictBadge value={v.suggested_verdict} /></p> : <p className="muted">{t('validation.needResults')}</p>}
              {v.can.sign_verdict && (
                <div className="stack">
                  <div className="choice-list">
                    {['go', 'conditional', 'no_go'].map((x) => (
                      <label key={x} className="check choice"><input type="radio" name="verdict" checked={verdict === x} onChange={() => setVerdict(x)} /><span>{t(`enum.verdict.${x}`)}</span></label>
                    ))}
                  </div>
                  <Field label={t('validation.verdictNote')} htmlFor="v-note" hint={t('validation.verdictNoteHint')}><textarea id="v-note" value={note} onChange={(e) => setNote(e.target.value)} /></Field>
                  <button className="btn" onClick={() => signV.mutate(undefined)} disabled={signV.isPending}>{t('validation.signVerdict')}</button>
                </div>
              )}
              {v.status === 'verdict_review' && <p>{t('validation.proposed')} <VerdictBadge value={v.verdict} />{v.verdict_note && <span className="muted small"> · {v.verdict_note}</span>}</p>}
              {v.can.approve_verdict && <button className="btn" onClick={() => approveV.mutate(undefined)} disabled={approveV.isPending}>{t('validation.approveVerdict')}</button>}
            </>
          ) : <p className="notice">{t('validation.resultsHidden')}</p>}
          <ErrorBox error={signV.error || approveV.error} />
          <ReturnSection v={v} stage="verdict" />
          <h3>{t('validation.signatures')}</h3>
          <Signatures v={v} kinds={['verdict_first', 'verdict_second']} />
          <p className="muted small">{t('validation.fourEyes')}</p>
        </div>
      </Card>
    </div>
  )
}

function FindingItem({ f, v }: { f: Finding; v: VD }) {
  const { t } = useTranslation()
  const [edit, setEdit] = useState(false)
  const [remediation, setRemediation] = useState(f.remediation ?? '')
  const [status, setStatus] = useState(f.status)
  const [due, setDue] = useState(f.due_date ?? '')
  const save = useAction(() => api.patch(`/v1/validations/findings/${f.id}`, { remediation: remediation || null, status, due_date: due || null }))
  return (
    <div className="card" style={{ padding: 14 }}>
      <div className="row between">
        <div className="row"><SeverityBadge value={f.severity} /><strong>{f.ref}</strong><span>{f.title}</span></div>
        {v.can.edit_remediation && !edit && <button className="btn ghost small" onClick={() => setEdit(true)}>{t('common.edit')}</button>}
      </div>
      <p className="small" style={{ marginTop: 6 }}>{f.description}</p>
      <p className="muted small" style={{ marginTop: 6 }}>{t(`enum.findingStatus.${f.status}`)} · {f.owner?.name ?? '—'} · {t('tasks.due', { date: fmtDate(f.due_date) })}</p>
      {f.remediation && !edit && <p className="small" style={{ marginTop: 6 }}><strong>{t('validation.remediation')}:</strong> {f.remediation}</p>}
      {edit && (
        <form className="stack" style={{ marginTop: 10 }} onSubmit={(e) => { e.preventDefault(); save.mutate(undefined, { onSuccess: () => setEdit(false) }) }}>
          <Field label={t('validation.remediation')} htmlFor={`rem-${f.id}`}><textarea id={`rem-${f.id}`} value={remediation} onChange={(e) => setRemediation(e.target.value)} /></Field>
          <div className="grid grid-2">
            <Field label={t('risks.col.status')} htmlFor={`st-${f.id}`}>
              <select id={`st-${f.id}`} value={status} onChange={(e) => setStatus(e.target.value)}>{['open', 'in_progress', 'resolved', 'closed'].map((s) => <option key={s} value={s}>{t(`enum.findingStatus.${s}`)}</option>)}</select>
            </Field>
            <Field label={t('validation.due')} htmlFor={`due-${f.id}`}><input id={`due-${f.id}`} type="date" value={due} onChange={(e) => setDue(e.target.value)} /></Field>
          </div>
          <ErrorBox error={save.error} />
          <div className="row"><button className="btn small" type="submit" disabled={save.isPending}>{t('common.save')}</button><button className="btn secondary small" type="button" onClick={() => setEdit(false)}>{t('common.cancel')}</button></div>
        </form>
      )}
    </div>
  )
}

function FindingForm({ v, onDone }: { v: VD; onDone: () => void }) {
  const { t } = useTranslation()
  const name = useMetricName()
  const { data: people } = usePeople()
  const [f, setF] = useState({ title: '', description: '', severity: 'medium', metric_id: '', owner_id: '', due_date: '' })
  const save = useAction(() => api.post(`/v1/validations/${v.id}/findings`, { ...f, metric_id: f.metric_id || null, owner_id: f.owner_id || null, due_date: f.due_date || null }))
  return (
    <form className="stack card" style={{ background: 'var(--color-surface-sunken)' }} onSubmit={(e) => { e.preventDefault(); save.mutate(undefined, { onSuccess: onDone }) }}>
      <Field label={t('risks.col.title')} htmlFor="f-title"><input id="f-title" type="text" required minLength={3} value={f.title} onChange={(e) => setF({ ...f, title: e.target.value })} /></Field>
      <Field label={t('risk.description')} htmlFor="f-desc"><textarea id="f-desc" value={f.description} onChange={(e) => setF({ ...f, description: e.target.value })} /></Field>
      <div className="grid grid-2">
        <Field label={t('validation.severity')} htmlFor="f-sev"><select id="f-sev" value={f.severity} onChange={(e) => setF({ ...f, severity: e.target.value })}>{['critical', 'high', 'medium', 'low'].map((s) => <option key={s} value={s}>{t(`enum.severity.${s}`)}</option>)}</select></Field>
        <Field label={t('validation.col.metric')} htmlFor="f-metric"><select id="f-metric" value={f.metric_id} onChange={(e) => setF({ ...f, metric_id: e.target.value })}><option value="">—</option>{v.metrics.map((m) => <option key={m.id} value={m.id}>{name(m)}</option>)}</select></Field>
        <Field label={t('validation.owner')} htmlFor="f-owner" hint={t('validation.ownerHint')}><select id="f-owner" value={f.owner_id} onChange={(e) => setF({ ...f, owner_id: e.target.value })}><option value="">{t('validation.systemOwner')}</option>{people?.filter((p) => p.line === '1').map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}</select></Field>
        <Field label={t('validation.due')} htmlFor="f-due"><input id="f-due" type="date" value={f.due_date} onChange={(e) => setF({ ...f, due_date: e.target.value })} /></Field>
      </div>
      <ErrorBox error={save.error} />
      <div className="row"><button className="btn small" type="submit" disabled={save.isPending}>{t('common.save')}</button><button className="btn secondary small" type="button" onClick={onDone}>{t('common.cancel')}</button></div>
    </form>
  )
}
