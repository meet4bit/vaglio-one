import { useQuery } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Link, useNavigate, useParams, useSearchParams } from 'react-router'
import { Badge, Card, ClassBadge, ErrorBox, Field, Loading, PageHead } from '../components/ui'
import { api } from '../lib/api'
import { fmtDateTime } from '../lib/format'
import { useAction } from '../lib/hooks'
import type { BomVersion, Incident, SystemBrief, SystemChange } from '../lib/types'
import { CHANGE_STATUS_TONE, SIGNIFICANCE_TONE } from './Changes'

const COMPONENTS = ['model', 'prompt', 'data_index', 'embedder', 'tools', 'guardrails', 'judge', 'config']
const QUESTIONS = ['intended_purpose_changed', 'new_user_group', 'affects_decisions', 'foreseen_in_assessment']

export default function ChangeDetail() {
  // Identyfikator z adresu trafia do ścieżek API: kodujemy go, żeby „..%2F” nie zmieniło wywoływanej trasy
  const id = encodeURIComponent(useParams().id ?? '')
  const { t } = useTranslation()
  const q = useQuery({ queryKey: ['change', id], queryFn: () => api.get<SystemChange>(`/v1/changes/${id}`), enabled: !!id })
  if (!id) return <><PageHead crumbs={<Link to="/changes">{t('nav.changes')}</Link>} title={t('changes.new')} lead={t('change.formLead')} /><ChangeForm /></>
  if (q.isLoading) return <Loading />
  if (q.error) return <ErrorBox error={q.error} />
  const c = q.data!
  return (
    <>
      <PageHead
        crumbs={<><Link to="/changes">{t('nav.changes')}</Link><span>›</span><span>{c.ref}</span></>}
        title={c.title}
        lead={<span className="row">
          <Badge tone={CHANGE_STATUS_TONE[c.status]}>{t(`enum.changeStatus.${c.status}`)}</Badge>
          <Badge tone={c.source === 'emergency' ? 'fail' : ''}>{t(`enum.changeSource.${c.source}`)}</Badge>
          {c.significance && <Badge tone={SIGNIFICANCE_TONE[c.significance]}>{t(`enum.significance.${c.significance}`)}</Badge>}
          <Link to={`/systems/${c.system.id}`}>{c.system.name}</Link><ClassBadge value={c.system.ai_act_class} />
        </span>}
      />
      {c.frozen_by && c.status !== 'completed' && <p className="notice warn small">{c.source === 'emergency' ? t('change.frozenEmergency', { ref: c.frozen_by }) : t('change.frozen', { ref: c.frozen_by })}</p>}
      <div className="grid grid-2">
        <div className="stack">
          <WhatChanges c={c} />
          {c.source !== 'emergency' && <Questions c={c} />}
          {c.source !== 'emergency' && <Significance c={c} />}
        </div>
        <div className="stack">
          {c.source === 'emergency' && <Emergency c={c} />}
          <Gates c={c} />
          <Deploy c={c} />
        </div>
      </div>
    </>
  )
}

function WhatChanges({ c }: { c: SystemChange }) {
  const { t } = useTranslation()
  const keys = Array.from(new Set([...c.components_changed, ...Object.keys(c.proposed ?? {})]))
  return (
    <Card title={t('change.what')}>
      <div className="stack">
        {c.description && <p>{c.description}</p>}
        <div className="table-wrap"><table className="table">
          <thead><tr><th>{t('change.component')}</th><th>{t('change.before', { version: c.from_bom?.version ?? '—' })}</th><th>{t('change.after')}</th></tr></thead>
          <tbody>
            {keys.map((k) => (
              <tr key={k}>
                <td><strong>{t(`component.${k}`)}</strong></td>
                <td className="small">{c.from_bom?.components[k] ?? '—'}</td>
                <td className="small">{c.proposed?.[k] ?? <span className="muted">{t('change.notSpecified')}</span>}</td>
              </tr>
            ))}
          </tbody>
        </table></div>
        <dl className="facts">
          <dt>{t('change.requestedBy')}</dt><dd>{c.requested_by?.name} · {fmtDateTime(c.created_at)}</dd>
          {c.incident && <><dt>{t('change.incident')}</dt><dd><Link to={`/incidents/${c.incident.id}`}>{c.incident.ref}</Link></dd></>}
          {c.to_bom && <><dt>{t('change.newBom')}</dt><dd>{c.to_bom.version} · <span className="hash">{c.to_bom.hash.slice(0, 16)}…</span></dd></>}
          {c.deployed_by && <><dt>{t('change.deployedBy')}</dt><dd>{c.deployed_by.name} · {fmtDateTime(c.deployed_at)}</dd></>}
        </dl>
        {c.closed_note && <p className="notice fail small">{t('change.rejectedInfo', { note: c.closed_note })}</p>}
      </div>
    </Card>
  )
}

function Questions({ c }: { c: SystemChange }) {
  const { t } = useTranslation()
  const [a, setA] = useState<Record<string, boolean | null>>(() => Object.fromEntries(QUESTIONS.map((k) => [k, c.answers?.[k] ?? null])))
  const save = useAction(() => api.post(`/v1/changes/${c.id}/answers`, a))
  const editable = c.can?.answer
  const complete = QUESTIONS.every((k) => a[k] !== null)
  return (
    <Card title={t('change.questions')}>
      <div className="stack">
        <p className="muted small">{c.answers ? t('change.answeredBy', { name: c.answered_by?.name }) : t('change.questionsLead')}</p>
        {QUESTIONS.map((k) => (
          <div key={k} className="row between" style={{ borderBottom: '1px solid var(--color-divider)', paddingBottom: 8 }}>
            <span className="small" style={{ flex: 1, minWidth: 200 }}>{t(`question.${k}`)}</span>
            {editable ? (
              <div className="row" role="radiogroup" aria-label={t(`question.${k}`)}>
                {[true, false].map((v) => (
                  <label key={String(v)} className="check small"><input type="radio" name={`q-${k}`} checked={a[k] === v} onChange={() => setA({ ...a, [k]: v })} />{v ? t('common.yes') : t('common.no')}</label>
                ))}
              </div>
            ) : <strong className="small">{c.answers ? (c.answers[k] ? t('common.yes') : t('common.no')) : '—'}</strong>}
          </div>
        ))}
        <ErrorBox error={save.error} />
        {editable && <button className="btn" disabled={!complete || save.isPending} onClick={() => save.mutate(undefined)}>{t('change.saveAnswers')}</button>}
      </div>
    </Card>
  )
}

function Significance({ c }: { c: SystemChange }) {
  const { t } = useTranslation()
  const [value, setValue] = useState(c.significance ?? c.suggested_significance ?? 'significant')
  const [rationale, setRationale] = useState(c.significance_rationale ?? '')
  useEffect(() => { if (!c.significance && c.suggested_significance) setValue(c.suggested_significance) }, [c.suggested_significance, c.significance])
  const save = useAction(() => api.post(`/v1/changes/${c.id}/classify`, { significance: value, rationale }))
  return (
    <Card title={t('change.significance')}>
      <div className="stack">
        {c.suggested_significance && <p className="small">{t('change.suggested')} <Badge tone={SIGNIFICANCE_TONE[c.suggested_significance]}>{t(`enum.significance.${c.suggested_significance}`)}</Badge></p>}
        {c.significance && <p className="small">{t('change.classifiedBy', { name: c.classified_by?.name })}: <Badge tone={SIGNIFICANCE_TONE[c.significance]}>{t(`enum.significance.${c.significance}`)}</Badge>{c.significance_rationale ? ` · ${c.significance_rationale}` : ''}</p>}
        {!c.answers && <p className="muted small">{t('change.waitAnswers')}</p>}
        {c.can?.classify && (
          <form className="stack" onSubmit={(e) => { e.preventDefault(); save.mutate(undefined) }}>
            <div className="choice-list">
              {['minor', 'significant', 'substantial'].map((s) => (
                <label key={s} className="check choice"><input type="radio" name="sig" checked={value === s} onChange={() => setValue(s)} />
                  <span>{t(`enum.significance.${s}`)}<span className="muted small" style={{ display: 'block' }}>{t(`change.significanceHint.${s}`)}</span></span>
                </label>
              ))}
            </div>
            <Field label={t('incident.rationale')} htmlFor="sig-rat"><textarea id="sig-rat" required minLength={3} value={rationale} onChange={(e) => setRationale(e.target.value)} /></Field>
            <ErrorBox error={save.error} />
            <button className="btn" type="submit" disabled={save.isPending}>{c.significance ? t('change.reclassify') : t('change.classify')}</button>
          </form>
        )}
        <p className="muted small">{t('change.significanceRule')}</p>
      </div>
    </Card>
  )
}

function Emergency({ c }: { c: SystemChange }) {
  const { t } = useTranslation()
  const slots = c.can?.approve_sod12 ?? []
  const [comment, setComment] = useState('')
  const approve = useAction((slot: string) => api.post(`/v1/changes/${c.id}/emergency-approve`, { slot, comment: comment || null }))
  return (
    <Card title={t('change.sod12Title')}>
      <div className="stack">
        <p className="muted small">{t('change.sod12Lead')}</p>
        {(['security', 'compliance'] as const).map((slot) => {
          const a = c.approvals?.find((x) => x.slot === slot)
          return (
            <div key={slot} className="row between" style={{ borderBottom: '1px solid var(--color-divider)', paddingBottom: 8 }}>
              <div><strong>{t(`change.slot.${slot}`)}</strong>{a && <div className="muted small">{a.person?.name} · {fmtDateTime(a.approved_at)}{a.comment ? ` · ${a.comment}` : ''}</div>}</div>
              {a ? <Badge tone="pass">{t('exception.decision.approve')}</Badge> : <Badge>{t('exception.waiting')}</Badge>}
            </div>
          )
        })}
        {slots.length > 0 && (
          <>
            <Field label={t('exception.comment')} htmlFor="sod12-c"><textarea id="sod12-c" value={comment} onChange={(e) => setComment(e.target.value)} /></Field>
            <ErrorBox error={approve.error} />
            <div className="row">{slots.map((s) => <button key={s} className="btn" disabled={approve.isPending} onClick={() => approve.mutate(s)}>{t('change.approveAs', { slot: t(`change.slot.${s}`) })}</button>)}</div>
          </>
        )}
      </div>
    </Card>
  )
}

function Gates({ c }: { c: SystemChange }) {
  const { t } = useTranslation()
  const [note, setNote] = useState('')
  const decide = useAction(({ gate, result }: { gate: string; result: string }) => api.post(`/v1/changes/${c.id}/gates/${gate}`, { result, note: note || null }))
  const accept = useAction(() => api.post(`/v1/changes/${c.id}/accept`))
  return (
    <Card title={t('change.gates')}>
      <div className="stack">
        {c.gates.length === 0 && <p className="muted small">{t('changes.gatesAfterAssessment')}</p>}
        {c.gates.map((g) => (
          <div key={g.gate} className="stack" style={{ borderBottom: '1px solid var(--color-divider)', paddingBottom: 10, gap: 6 }}>
            <div className="row between">
              <div><strong>{g.gate} · {t(`gate.${g.gate}.name`)}</strong><div className="muted small">{t(`gate.${g.gate}.desc`)}</div></div>
              <Badge tone={g.status === 'passed' ? 'pass' : g.status === 'failed' ? 'fail' : ''}>{t(`enum.gateStatus.${g.status}`)}</Badge>
            </div>
            {g.decided_by && <span className="muted small">{g.decided_by.name} · {fmtDateTime(g.decided_at)}{g.note ? ` · ${g.note}` : ''}</span>}
            {g.gate === 'G2' && c.needs_business_acceptance && (
              <span className="small">{c.business_accepted_by ? t('change.businessAccepted', { name: c.business_accepted_by.name, date: fmtDateTime(c.business_accepted_at) }) : t('change.businessPending')}
                {c.can?.accept && <> <button className="btn secondary small" onClick={() => accept.mutate(undefined)} disabled={accept.isPending}>{t('change.accept')}</button></>}
              </span>
            )}
            {c.can?.gates.includes(g.gate) && (
              <div className="row">
                <button className="btn small" disabled={decide.isPending} onClick={() => decide.mutate({ gate: g.gate, result: 'passed' })}>{t('change.gatePass')}</button>
                <button className="btn danger small" disabled={decide.isPending} onClick={() => decide.mutate({ gate: g.gate, result: 'failed' })}>{t('change.gateFail')}</button>
              </div>
            )}
          </div>
        ))}
        {(c.can?.gates.length ?? 0) > 0 && <Field label={t('change.gateNote')} htmlFor="gate-note"><input id="gate-note" type="text" value={note} onChange={(e) => setNote(e.target.value)} /></Field>}
        <ErrorBox error={decide.error || accept.error} />
      </div>
    </Card>
  )
}

function Deploy({ c }: { c: SystemChange }) {
  const { t } = useTranslation()
  const [note, setNote] = useState('')
  const deploy = useAction(() => api.post(`/v1/changes/${c.id}/deploy`))
  const reject = useAction(() => api.post(`/v1/changes/${c.id}/reject`, { note }))
  if (!c.can?.deploy && !c.can?.reject) return null
  return (
    <Card title={t('change.deployTitle')}>
      <div className="stack">
        {c.can?.deploy && <>
          <p className="muted small">{t('change.deployLead')}</p>
          <button className="btn" disabled={deploy.isPending} onClick={() => deploy.mutate(undefined)}>{t('change.deploy')}</button>
        </>}
        {c.can?.reject && <>
          <Field label={t('change.rejectNote')} htmlFor="rej-note"><textarea id="rej-note" value={note} onChange={(e) => setNote(e.target.value)} /></Field>
          <button className="btn secondary" disabled={reject.isPending || note.trim().length < 3} onClick={() => reject.mutate(undefined)}>{t('change.reject')}</button>
        </>}
        <ErrorBox error={deploy.error || reject.error} />
      </div>
    </Card>
  )
}

function ChangeForm() {
  const { t } = useTranslation()
  const nav = useNavigate()
  const [params] = useSearchParams()
  const systems = useQuery({ queryKey: ['systems', 'all'], queryFn: () => api.get<SystemBrief[]>('/v1/systems') })
  const [f, setF] = useState({
    system_id: params.get('system') ?? '', source: params.get('source') ?? 'request', incident_id: params.get('incident') ?? '',
    title: '', description: '', components: [] as string[], proposed: {} as Record<string, string>,
  })
  const bom = useQuery({ queryKey: ['bom', f.system_id], queryFn: () => api.get<BomVersion[]>(`/v1/systems/${f.system_id}/bom`), enabled: !!f.system_id })
  const incidents = useQuery({ queryKey: ['incidents'], queryFn: () => api.get<Incident[]>('/v1/incidents'), enabled: f.source === 'emergency' })
  const save = useAction(() => api.post<{ id: string }>('/v1/changes', {
    system_id: f.system_id, source: f.source, title: f.title, description: f.description, components_changed: f.components,
    proposed: Object.fromEntries(f.components.map((k) => [k, f.proposed[k] ?? ''])), incident_id: f.source === 'emergency' ? f.incident_id || null : null,
  }))
  const current = bom.data?.[0]?.components ?? {}
  const openIncidents = incidents.data?.filter((i) => i.system.id === f.system_id && i.status !== 'closed') ?? []
  const toggle = (k: string) => setF({ ...f, components: f.components.includes(k) ? f.components.filter((x) => x !== k) : [...f.components, k] })
  return (
    <Card>
      <form className="stack" onSubmit={(e) => { e.preventDefault(); save.mutate(undefined, { onSuccess: (r) => nav(`/changes/${r.id}`) }) }}>
        <div className="grid grid-2">
          <Field label={t('exceptions.col.system')} htmlFor="ch-sys">
            <select id="ch-sys" required value={f.system_id} onChange={(e) => setF({ ...f, system_id: e.target.value, incident_id: '' })}>
              <option value="">—</option>
              {systems.data?.map((s) => <option key={s.id} value={s.id}>{s.ref} · {s.name}</option>)}
            </select>
          </Field>
          <Field label={t('change.source')} htmlFor="ch-src">
            <select id="ch-src" value={f.source} onChange={(e) => setF({ ...f, source: e.target.value })}>{['request', 'vendor', 'emergency'].map((s) => <option key={s} value={s}>{t(`enum.changeSource.${s}`)}</option>)}</select>
          </Field>
        </div>
        {f.source === 'emergency' && (
          <Field label={t('change.incident')} htmlFor="ch-inc" hint={t('change.emergencyHint')}>
            <select id="ch-inc" required value={f.incident_id} onChange={(e) => setF({ ...f, incident_id: e.target.value })}>
              <option value="">—</option>
              {openIncidents.map((i) => <option key={i.id} value={i.id}>{i.ref} · {i.title}</option>)}
            </select>
          </Field>
        )}
        <Field label={t('changes.col.title')} htmlFor="ch-title"><input id="ch-title" type="text" required minLength={3} value={f.title} onChange={(e) => setF({ ...f, title: e.target.value })} /></Field>
        <Field label={t('risk.description')} htmlFor="ch-desc"><textarea id="ch-desc" value={f.description} onChange={(e) => setF({ ...f, description: e.target.value })} /></Field>
        <div className="stack">
          <span className="label" style={{ fontSize: '0.82rem', fontWeight: 600 }}>{t('change.whichComponents')}</span>
          <div className="choice-list">
            {COMPONENTS.map((k) => (
              <label key={k} className="check choice"><input type="checkbox" checked={f.components.includes(k)} onChange={() => toggle(k)} />
                <span>{t(`component.${k}`)}{current[k] && <span className="muted small" style={{ display: 'block' }}>{t('change.now', { value: current[k] })}</span>}</span>
              </label>
            ))}
          </div>
          {f.components.map((k) => (
            <Field key={k} label={t('change.newValue', { component: t(`component.${k}`) })} htmlFor={`ch-p-${k}`}>
              <input id={`ch-p-${k}`} type="text" placeholder={current[k] ?? ''} value={f.proposed[k] ?? ''} onChange={(e) => setF({ ...f, proposed: { ...f.proposed, [k]: e.target.value } })} />
            </Field>
          ))}
        </div>
        <ErrorBox error={save.error} />
        <div className="row">
          <button className="btn" type="submit" disabled={save.isPending || f.components.length === 0}>{t('change.submit')}</button>
          <Link className="btn secondary" to="/changes">{t('common.cancel')}</Link>
        </div>
      </form>
    </Card>
  )
}
