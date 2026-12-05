import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Link, useNavigate, useParams, useSearchParams } from 'react-router'
import { Badge, Card, ClassBadge, ErrorBox, Field, Loading, PageHead, VerdictBadge } from '../components/ui'
import { api } from '../lib/api'
import { fmtDate, fmtDateTime } from '../lib/format'
import { useAction } from '../lib/hooks'
import type { PolicyException, SystemBrief } from '../lib/types'
import { EX_STATUS_TONE, ValidityBadge } from './Exceptions'

const MAX_DAYS = { block_deviation: 90, requirement_deviation: 365 } as const

export default function ExceptionDetail() {
  // Identyfikator z adresu trafia do ścieżek API: kodujemy go, żeby „..%2F” nie zmieniło wywoływanej trasy
  const id = encodeURIComponent(useParams().id ?? '')
  const { t } = useTranslation()
  const q = useQuery({ queryKey: ['exception', id], queryFn: () => api.get<PolicyException>(`/v1/exceptions/${id}`), enabled: !!id })
  if (!id) return <><PageHead crumbs={<Link to="/exceptions">{t('nav.exceptions')}</Link>} title={t('exceptions.new')} lead={t('exception.formLead')} /><ExceptionForm /></>
  if (q.isLoading) return <Loading />
  if (q.error) return <ErrorBox error={q.error} />
  const e = q.data!
  return (
    <>
      <PageHead
        crumbs={<><Link to="/exceptions">{t('nav.exceptions')}</Link><span>›</span><span>{e.ref}</span></>}
        title={e.title}
        lead={<span className="row"><Badge tone={EX_STATUS_TONE[e.status]}>{t(`enum.exceptionStatus.${e.status}`)}</Badge><Badge>{t(`enum.exceptionKind.${e.kind}`)}</Badge><ValidityBadge e={e} /></span>}
      />
      <div className="grid grid-2">
        <div className="stack">
          <Card title={t('exception.request')}>
            <dl className="facts">
              <dt>{t('exceptions.col.system')}</dt>
              <dd className="row" style={{ gap: 6 }}><Link to={`/systems/${e.system.id}`}>{e.system.name}</Link><ClassBadge value={e.system.ai_act_class} /></dd>
              {e.validation && <><dt>{t('exception.validation')}</dt><dd className="row" style={{ gap: 6 }}><Link to={`/validations/${e.validation.id}`}>{e.validation.ref}</Link><VerdictBadge value={e.validation.verdict} /></dd></>}
              <dt>{t('exception.requestedBy')}</dt><dd>{e.requested_by?.name} · {fmtDate(e.created_at)}</dd>
              <dt>{t('exceptions.col.until')}</dt><dd>{fmtDate(e.valid_until)} ({t('exception.maxDays', { days: e.max_days })})</dd>
            </dl>
            <h3 style={{ marginTop: 16 }}>{t('exception.justification')}</h3>
            <p style={{ marginTop: 4 }}>{e.justification}</p>
          </Card>
          <Card title={t('exception.conditions', { count: e.conditions?.length ?? 0 })}>
            {e.conditions?.length ? <ul className="plain">{e.conditions.map((c, i) => <li key={i}>{c}</li>)}</ul> : <p className="muted">{t('exception.noConditions')}</p>}
            {e.revalidation_required && <p className="notice warn small" style={{ marginTop: 12 }}>{t('exception.revalidationRequired', { date: fmtDate(e.valid_until) })}</p>}
          </Card>
        </div>
        <div className="stack">
          <Card title={t('exception.decisions')}>
            <div className="stack">
              <p className="muted small">{e.needs_committee ? t('exception.ruleCommittee') : t('exception.ruleStandard')}</p>
              {(['risk', 'security'] as const).map((slot) => {
                const d = e.decisions.find((x) => x.slot === slot)
                return (
                  <div key={slot} className="row between" style={{ borderBottom: '1px solid var(--color-divider)', paddingBottom: 10 }}>
                    <div>
                      <strong>{t(`exception.slotLong.${slot}`)}</strong>
                      {d && <div className="muted small">{d.person?.name} · {fmtDateTime(d.decided_at)}{d.comment ? ` · ${d.comment}` : ''}</div>}
                    </div>
                    {d ? <Badge tone={d.decision === 'approve' ? 'pass' : 'fail'}>{t(`exception.decision.${d.decision}`)}</Badge> : <Badge>{t('exception.waiting')}</Badge>}
                  </div>
                )
              })}
              {e.can?.decide_slots.length ? <DecideForm e={e} /> : null}
              {e.status === 'revoked' && <p className="notice small">{t('exception.revokedInfo', { name: e.closed_by?.name, note: e.closed_note })}</p>}
            </div>
          </Card>
          {e.can?.revoke && <RevokeForm e={e} />}
        </div>
      </div>
    </>
  )
}

function DecideForm({ e }: { e: PolicyException }) {
  const { t } = useTranslation()
  const slots = e.can!.decide_slots
  const [slot, setSlot] = useState(slots[0])
  const [comment, setComment] = useState('')
  const decide = useAction((decision: 'approve' | 'reject') => api.post(`/v1/exceptions/${e.id}/decide`, { decision, slot, comment: comment || null }))
  return (
    <div className="stack card" style={{ background: 'var(--color-surface-sunken)' }}>
      <h3>{t('exception.yourDecision')}</h3>
      {slots.length > 1 && (
        <Field label={t('exception.asSlot')} htmlFor="ex-slot">
          <select id="ex-slot" value={slot} onChange={(ev) => setSlot(ev.target.value as typeof slot)}>
            {slots.map((s) => <option key={s} value={s}>{t(`exception.slotLong.${s}`)}</option>)}
          </select>
        </Field>
      )}
      <Field label={t('exception.comment')} htmlFor="ex-comment" hint={t('exception.commentHint')}>
        <textarea id="ex-comment" value={comment} onChange={(ev) => setComment(ev.target.value)} />
      </Field>
      <ErrorBox error={decide.error} />
      <div className="row">
        <button className="btn" disabled={decide.isPending} onClick={() => decide.mutate('approve')}>{t('exception.approve')}</button>
        <button className="btn danger" disabled={decide.isPending} onClick={() => decide.mutate('reject')}>{t('exception.reject')}</button>
      </div>
    </div>
  )
}

function RevokeForm({ e }: { e: PolicyException }) {
  const { t } = useTranslation()
  const [note, setNote] = useState('')
  const revoke = useAction(() => api.post(`/v1/exceptions/${e.id}/revoke`, { note }))
  return (
    <Card title={t('exception.revokeTitle')}>
      <div className="stack">
        <p className="muted small">{t('exception.revokeLead')}</p>
        <Field label={t('exception.revokeNote')} htmlFor="ex-revoke"><textarea id="ex-revoke" value={note} onChange={(ev) => setNote(ev.target.value)} /></Field>
        <ErrorBox error={revoke.error} />
        <button className="btn secondary" disabled={revoke.isPending || note.trim().length < 3} onClick={() => revoke.mutate(undefined)}>{t('exception.revoke')}</button>
      </div>
    </Card>
  )
}

function plusDays(days: number) {
  const d = new Date()
  d.setDate(d.getDate() + days)
  return d.toISOString().slice(0, 10)
}

function ExceptionForm() {
  const { t } = useTranslation()
  const nav = useNavigate()
  const [params] = useSearchParams()
  const systems = useQuery({ queryKey: ['systems', 'all'], queryFn: () => api.get<SystemBrief[]>('/v1/systems') })
  const initialKind = params.get('kind') === 'block_deviation' ? 'block_deviation' : 'requirement_deviation'
  const [f, setF] = useState({
    kind: initialKind as keyof typeof MAX_DAYS,
    system_id: params.get('system') ?? '',
    title: '', justification: '', conditions: [''],
    valid_until: plusDays(initialKind === 'block_deviation' ? 60 : 90),
  })
  const save = useAction(() => api.post<{ id: string }>('/v1/exceptions', {
    ...f, validation_id: params.get('validation') || null, conditions: f.conditions.filter((c) => c.trim()),
  }))
  const max = plusDays(MAX_DAYS[f.kind])
  return (
    <Card>
      <form className="stack" onSubmit={(ev) => { ev.preventDefault(); save.mutate(undefined, { onSuccess: (r) => nav(`/exceptions/${r.id}`) }) }}>
        <div className="choice-list">
          {(['requirement_deviation', 'block_deviation'] as const).map((k) => (
            <label key={k} className="check choice">
              <input type="radio" name="kind" checked={f.kind === k} onChange={() => setF({ ...f, kind: k, valid_until: f.valid_until > plusDays(MAX_DAYS[k]) ? plusDays(MAX_DAYS[k]) : f.valid_until })} />
              <span>{t(`enum.exceptionKind.${k}`)}<span className="muted small" style={{ display: 'block' }}>{t(`exception.kindHint.${k}`)}</span></span>
            </label>
          ))}
        </div>
        <div className="grid grid-2">
          <Field label={t('exceptions.col.system')} htmlFor="ex-system">
            <select id="ex-system" required value={f.system_id} onChange={(ev) => setF({ ...f, system_id: ev.target.value })}>
              <option value="">—</option>
              {systems.data?.map((s) => <option key={s.id} value={s.id}>{s.ref} · {s.name}</option>)}
            </select>
          </Field>
          <Field label={t('exceptions.col.until')} htmlFor="ex-until" hint={t('exception.maxDays', { days: MAX_DAYS[f.kind] })}>
            <input id="ex-until" type="date" required value={f.valid_until} max={max} onChange={(ev) => setF({ ...f, valid_until: ev.target.value })} />
          </Field>
        </div>
        <Field label={t('exceptions.col.title')} htmlFor="ex-title"><input id="ex-title" type="text" required minLength={3} value={f.title} onChange={(ev) => setF({ ...f, title: ev.target.value })} /></Field>
        <Field label={t('exception.justification')} htmlFor="ex-just" hint={t('exception.justificationHint')}>
          <textarea id="ex-just" required minLength={10} value={f.justification} onChange={(ev) => setF({ ...f, justification: ev.target.value })} />
        </Field>
        <div className="stack">
          <div className="row between">
            <span className="label" style={{ fontSize: '0.82rem', fontWeight: 600 }}>{t('exception.conditionsLabel')}</span>
            <button type="button" className="btn secondary small" onClick={() => setF({ ...f, conditions: [...f.conditions, ''] })}>+ {t('exception.addCondition')}</button>
          </div>
          {f.conditions.map((c, i) => (
            <div key={i} className="row" style={{ flexWrap: 'nowrap' }}>
              <input type="text" aria-label={t('exception.conditionsLabel')} value={c} onChange={(ev) => setF({ ...f, conditions: f.conditions.map((x, j) => (j === i ? ev.target.value : x)) })} />
              <button type="button" className="btn ghost small" onClick={() => setF({ ...f, conditions: f.conditions.filter((_, j) => j !== i) })}>{t('common.remove')}</button>
            </div>
          ))}
        </div>
        <p className="muted small">{t('exception.whoDecides')}</p>
        <ErrorBox error={save.error} />
        <div className="row">
          <button className="btn" type="submit" disabled={save.isPending}>{t('exception.submit')}</button>
          <Link className="btn secondary" to="/exceptions">{t('common.cancel')}</Link>
        </div>
      </form>
    </Card>
  )
}
