import { useQuery } from '@tanstack/react-query'
import { Fragment, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Link, useNavigate, useParams, useSearchParams } from 'react-router'
import { Badge, Card, ClassBadge, ErrorBox, Field, Loading, PageHead, SeverityBadge } from '../components/ui'
import { api } from '../lib/api'
import { fmtDateTime } from '../lib/format'
import { useAction, useMe, usePeople } from '../lib/hooks'
import type { ChecklistItem, Incident, IncidentClass, SystemBrief } from '../lib/types'
import { ClockBadge, STATUS_TONE } from './Incidents'

export default function IncidentDetail() {
  // Identyfikator z adresu trafia do ścieżek API: kodujemy go, żeby „..%2F” nie zmieniło wywoływanej trasy
  const id = encodeURIComponent(useParams().id ?? '')
  const { t } = useTranslation()
  const q = useQuery({ queryKey: ['incident', id], queryFn: () => api.get<Incident>(`/v1/incidents/${id}`), enabled: !!id })
  const { data: me } = useMe()
  if (!id) return <><PageHead crumbs={<Link to="/incidents">{t('nav.incidents')}</Link>} title={t('incidents.new')} lead={t('incident.formLead')} /><IncidentForm /></>
  if (q.isLoading) return <Loading />
  if (q.error) return <ErrorBox error={q.error} />
  const i = q.data!
  return (
    <>
      <PageHead
        crumbs={<><Link to="/incidents">{t('nav.incidents')}</Link><span>›</span><span>{i.ref}</span></>}
        title={i.title}
        lead={<span className="row"><SeverityBadge value={i.severity} /><Badge tone={STATUS_TONE[i.status]}>{t(`enum.incidentStatus.${i.status}`)}</Badge><Link to={`/systems/${i.system.id}`}>{i.system.name}</Link><ClassBadge value={i.system.ai_act_class} /></span>}
      />
      {i.freeze_system && i.status !== 'closed' && (
        <div className="notice warn small row between">
          <span>{t('incident.frozen')}</span>
          {me?.can.request_change && <Link className="btn secondary small" to={`/changes/new?system=${i.system.id}&incident=${i.id}&source=emergency`}>{t('incident.emergencyChange')}</Link>}
        </div>
      )}
      <div className="grid grid-2">
        <div className="stack">
          <Story i={i} />
          <Checklist i={i} />
          <Facts i={i} />
        </div>
        <div className="stack">
          <Card title={t('incident.classificationTitle')}>
            <div className="stack">
              <p className="muted small">{t('incident.classificationLead')}</p>
              {i.classifications.map((c) => <ClassCard key={c.regime} i={i} c={c} />)}
            </div>
          </Card>
          {i.classifications.some((c) => c.regime === 'gdpr' && ['pending', 'reportable'].includes(c.outcome)) && <UodoDraft i={i} />}
          {i.status === 'closed' ? (
            <Card title={t('incident.closedTitle')}><p>{t('incident.closedInfo', { name: i.closed_by?.name, date: fmtDateTime(i.closed_at) })}</p>{i.closing_note && <p className="small" style={{ marginTop: 6 }}>{i.closing_note}</p>}</Card>
          ) : <CloseCard i={i} />}
        </div>
      </div>
    </>
  )
}

type StoryForm = {
  what_happened: string; actions_taken: string; next_steps: string; status: string; lead_id: string
  root_cause: string; affected_people: string; data_categories: string
}

function storyForm(i: Incident): StoryForm {
  return {
    what_happened: i.what_happened ?? '', actions_taken: i.actions_taken ?? '', next_steps: i.next_steps ?? '',
    status: i.status, lead_id: i.lead?.id ?? '', root_cause: i.root_cause ?? '',
    affected_people: i.affected_people == null ? '' : String(i.affected_people), data_categories: i.data_categories ?? '',
  }
}

function Story({ i }: { i: Incident }) {
  const { t } = useTranslation()
  const { data: people } = usePeople()
  const [edit, setEdit] = useState(false)
  // Formularz startuje z bieżących danych przy wejściu w edycję. Wysyłamy tylko pola zmienione przez
  // użytkownika i wersję z chwili otwarcia, więc cudza zmiana w międzyczasie daje konflikt wersji,
  // a nie ciche nadpisanie.
  const [base, setBase] = useState<{ form: StoryForm; version: number | undefined } | null>(null)
  const [f, setF] = useState<StoryForm>(() => storyForm(i))
  const startEdit = () => { const form = storyForm(i); setBase({ form, version: i.version }); setF(form); setEdit(true) }
  const save = useAction(() => {
    const changed: Record<string, unknown> = { version: base?.version ?? i.version }
    for (const k of Object.keys(f) as (keyof StoryForm)[]) {
      if (base && f[k] === base.form[k]) continue
      const v = f[k]
      changed[k] = k === 'affected_people' ? (v === '' ? null : Number(v))
        : ['lead_id', 'root_cause', 'data_categories'].includes(k) ? (v || null) : v
    }
    return api.patch(`/v1/incidents/${i.id}`, changed)
  })
  const statuses = ['open', 'investigating', 'mitigated', ...(f.status === 'closed' ? ['closed'] : [])]
  const blocks = [['what_happened', i.what_happened], ['actions_taken', i.actions_taken], ['next_steps', i.next_steps]] as const
  return (
    <Card title={t('incident.story')} actions={i.can?.edit && !edit && <button className="btn secondary small" onClick={startEdit}>{t('common.edit')}</button>}>
      {!edit ? (
        <div className="stack">
          {blocks.map(([k, v]) => <div key={k}><h3>{t(`incident.${k}`)}</h3><p style={{ marginTop: 4 }}>{v || '—'}</p></div>)}
          {i.root_cause && <div><h3>{t('incident.root_cause')}</h3><p style={{ marginTop: 4 }}>{i.root_cause}</p></div>}
        </div>
      ) : (
        <form className="stack" onSubmit={(e) => { e.preventDefault(); save.mutate(undefined, { onSuccess: () => setEdit(false) }) }}>
          {(['what_happened', 'actions_taken', 'next_steps', 'root_cause'] as const).map((k) => (
            <Field key={k} label={t(`incident.${k}`)} htmlFor={`st-${k}`}><textarea id={`st-${k}`} value={f[k]} onChange={(e) => setF({ ...f, [k]: e.target.value })} /></Field>
          ))}
          <div className="grid grid-2">
            <Field label={t('incidents.col.status')} htmlFor="st-status" hint={t('incident.statusHint')}>
              <select id="st-status" value={f.status} onChange={(e) => setF({ ...f, status: e.target.value })}>{statuses.map((s) => <option key={s} value={s} disabled={s === 'closed'}>{t(`enum.incidentStatus.${s}`)}</option>)}</select>
            </Field>
            <Field label={t('incident.lead')} htmlFor="st-lead">
              <select id="st-lead" value={f.lead_id} onChange={(e) => setF({ ...f, lead_id: e.target.value })}>
                <option value="">—</option>
                {people?.filter((p) => p.role !== 'admin' && p.role !== 'auditor').map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
              </select>
            </Field>
            <Field label={t('incident.affected_people')} htmlFor="st-aff"><input id="st-aff" type="number" min={0} value={f.affected_people} onChange={(e) => setF({ ...f, affected_people: e.target.value })} /></Field>
            <Field label={t('incident.data_categories')} htmlFor="st-cat"><input id="st-cat" type="text" value={f.data_categories} onChange={(e) => setF({ ...f, data_categories: e.target.value })} /></Field>
          </div>
          <ErrorBox error={save.error} />
          <div className="row"><button className="btn" type="submit" disabled={save.isPending}>{t('common.save')}</button><button className="btn secondary" type="button" onClick={() => setEdit(false)}>{t('common.cancel')}</button></div>
        </form>
      )}
    </Card>
  )
}

function Checklist({ i }: { i: Incident }) {
  const { t } = useTranslation()
  const [text, setText] = useState('')
  const items = i.checklist ?? []
  const save = useAction((checklist: ChecklistItem[]) => api.patch(`/v1/incidents/${i.id}`, { version: i.version, checklist }))
  const label = (c: ChecklistItem) => (c.key ? t(`incident.checklistKey.${c.text}`) : c.text)
  return (
    <Card title={t('incident.checklist')}>
      <ul className="stack" style={{ listStyle: 'none', padding: 0, margin: 0 }}>
        {items.map((c, idx) => (
          <li key={idx}>
            <label className="check">
              <input type="checkbox" checked={c.done} disabled={!i.can?.edit || save.isPending}
                onChange={() => save.mutate(items.map((x, j) => (j === idx ? { ...x, done: !x.done } : x)))} />
              <span className={c.done ? 'muted' : ''}><strong>{c.done ? t('incident.done') : t('incident.todo')}:</strong> {label(c)}</span>
            </label>
          </li>
        ))}
      </ul>
      {i.can?.edit && (
        <form className="row" style={{ marginTop: 12, flexWrap: 'nowrap' }} onSubmit={(e) => { e.preventDefault(); if (text.trim()) save.mutate([...items, { text: text.trim(), done: false }], { onSuccess: () => setText('') }) }}>
          <input type="text" aria-label={t('incident.addStep')} placeholder={t('incident.addStep')} value={text} onChange={(e) => setText(e.target.value)} />
          <button className="btn secondary small" type="submit">{t('common.save')}</button>
        </form>
      )}
      <ErrorBox error={save.error} />
    </Card>
  )
}

function Facts({ i }: { i: Incident }) {
  const { t } = useTranslation()
  const vendor = useAction(() => api.patch(`/v1/incidents/${i.id}`, { version: i.version, vendor_notified: true }))
  return (
    <Card title={t('incident.facts')}>
      <dl className="facts">
        <dt>{t('incidents.col.detected')}</dt><dd>{fmtDateTime(i.detected_at)}</dd>
        <dt>{t('incident.aware_at')}</dt><dd>{fmtDateTime(i.aware_at)}</dd>
        <dt>{t('incident.source')}</dt><dd>{t(`enum.incidentSource.${i.source}`)}{i.monitor ? ` · ${i.monitor.name}` : ''}</dd>
        <dt>{t('incident.reported_by')}</dt><dd>{i.reported_by?.name}</dd>
        <dt>{t('incident.lead')}</dt><dd>{i.lead?.name ?? '—'}</dd>
        <dt>{t('incident.affected_people')}</dt><dd>{i.affected_people ?? '—'}</dd>
        <dt>{t('incident.data_categories')}</dt><dd>{i.data_categories ?? '—'}</dd>
        <dt>{t('incident.vendor')}</dt>
        <dd>{i.vendor_notified_at ? t('incident.vendorNotified', { date: fmtDateTime(i.vendor_notified_at) }) : (
          i.can?.edit ? <button className="btn secondary small" onClick={() => vendor.mutate(undefined)}>{t('incident.markVendor')}</button> : t('incident.vendorNotYet')
        )}</dd>
      </dl>
      <ErrorBox error={vendor.error} />
    </Card>
  )
}

function ClassCard({ i, c }: { i: Incident; c: IncidentClass }) {
  const { t } = useTranslation()
  const allowed = i.can?.classify.includes(c.regime) && c.outcome !== 'not_applicable' && !c.notified_at
  const [open, setOpen] = useState(false)
  const [outcome, setOutcome] = useState(c.outcome === 'not_reportable' ? 'not_reportable' : 'reportable')
  const [variant, setVariant] = useState(c.variant ?? 'standard')
  const [rationale, setRationale] = useState(c.rationale ?? '')
  const classify = useAction(() => api.post(`/v1/incidents/${i.id}/classify/${c.regime}`, { outcome, variant: c.regime === 'ai_act' ? variant : null, rationale }))
  const notify = useAction(() => api.post(`/v1/incidents/${i.id}/notify/${c.regime}`))
  const tone: Record<string, string> = { pending: 'warn', reportable: 'fail', not_reportable: 'pass', not_applicable: '' }
  return (
    <div className="card" style={{ padding: 14 }}>
      <div className="row between">
        <div><strong>{t(`regime.${c.regime}.name`)}</strong><div className="muted small">{t(`regime.${c.regime}.who`)}</div></div>
        <Badge tone={tone[c.outcome]}>{t(`enum.classOutcome.${c.outcome}`)}</Badge>
      </div>
      <p className="muted small" style={{ marginTop: 6 }}>{c.outcome === 'not_applicable' ? t(`regime.${c.regime}.notApplicable`) : t(`regime.${c.regime}.rule`)}</p>
      {c.deadline && c.clock !== 'none' && (
        <div className="row" style={{ marginTop: 6 }}>
          <ClockBadge c={c} />
          <span className="small">{t('clock.deadline', { date: fmtDateTime(c.deadline) })}</span>
        </div>
      )}
      {c.classified_by && <p className="small" style={{ marginTop: 6 }}>{t('incident.classifiedBy', { name: c.classified_by.name, date: fmtDateTime(c.classified_at) })}{c.variant ? ` · ${t(`enum.aiActVariant.${c.variant}`)}` : ''}{c.rationale ? `: ${c.rationale}` : ''}</p>}
      {c.notified_at && <p className="small" style={{ marginTop: 6 }}>{t('incident.notifiedAt', { date: fmtDateTime(c.notified_at) })}</p>}
      <ErrorBox error={classify.error || notify.error} />
      <div className="row" style={{ marginTop: 8 }}>
        {allowed && !open && <button className="btn secondary small" onClick={() => setOpen(true)}>{c.outcome === 'pending' ? t('incident.classify') : t('incident.reclassify')}</button>}
        {allowed && c.outcome === 'reportable' && <button className="btn small" onClick={() => notify.mutate(undefined)} disabled={notify.isPending}>{t(`regime.${c.regime}.notify`)}</button>}
      </div>
      {open && (
        <form className="stack" style={{ marginTop: 10 }} onSubmit={(e) => { e.preventDefault(); classify.mutate(undefined, { onSuccess: () => setOpen(false) }) }}>
          <div className="choice-list">
            {['reportable', 'not_reportable'].map((o) => (
              <label key={o} className="check choice"><input type="radio" name={`o-${c.regime}`} checked={outcome === o} onChange={() => setOutcome(o)} /><span>{t(`enum.classOutcome.${o}`)}</span></label>
            ))}
          </div>
          {c.regime === 'ai_act' && outcome === 'reportable' && (
            <Field label={t('incident.variant')} htmlFor={`var-${c.regime}`}>
              <select id={`var-${c.regime}`} value={variant} onChange={(e) => setVariant(e.target.value)}>{['standard', 'critical', 'death'].map((v) => <option key={v} value={v}>{t(`enum.aiActVariant.${v}`)}</option>)}</select>
            </Field>
          )}
          <Field label={t('incident.rationale')} htmlFor={`rat-${c.regime}`}><textarea id={`rat-${c.regime}`} required minLength={3} value={rationale} onChange={(e) => setRationale(e.target.value)} /></Field>
          <div className="row"><button className="btn small" type="submit" disabled={classify.isPending}>{t('common.save')}</button><button className="btn secondary small" type="button" onClick={() => setOpen(false)}>{t('common.cancel')}</button></div>
        </form>
      )}
    </div>
  )
}

/** Projekt zgłoszenia naruszenia do UODO (art. 33 ust. 3 RODO), wypełniony z incydentu. */
function UodoDraft({ i }: { i: Incident }) {
  const { t } = useTranslation()
  const rows: [string, string][] = [
    ['nature', i.what_happened || '—'],
    ['people', i.affected_people != null ? t('uodo.peopleValue', { count: i.affected_people }) : t('uodo.toFill')],
    ['data', i.data_categories || t('uodo.toFill')],
    ['consequences', t('uodo.toFillDpo')],
    ['measures', i.actions_taken || '—'],
    ['contact', t('uodo.contactValue')],
  ]
  return (
    <Card title={t('uodo.title')}>
      <dl className="facts">{rows.map(([k, v]) => <Fragment key={k}><dt>{t(`uodo.${k}`)}</dt><dd>{v}</dd></Fragment>)}</dl>
      <p className="muted small" style={{ marginTop: 10 }}>{t('uodo.note')}</p>
    </Card>
  )
}

function CloseCard({ i }: { i: Incident }) {
  const { t } = useTranslation()
  const [note, setNote] = useState('')
  const close = useAction(() => api.post(`/v1/incidents/${i.id}/close`, { note }))
  return (
    <Card title={t('incident.closeTitle')}>
      <div className="stack">
        <p className="muted small">{t('incident.closeRule')}</p>
        {i.can?.close ? (
          <>
            <Field label={t('incident.closeNote')} htmlFor="cl-note"><textarea id="cl-note" value={note} onChange={(e) => setNote(e.target.value)} /></Field>
            <ErrorBox error={close.error} />
            <button className="btn" disabled={close.isPending || note.trim().length < 3} onClick={() => close.mutate(undefined)}>{t('incident.close')}</button>
          </>
        ) : <p className="small">{i.status === 'mitigated' ? t('incident.closeNotYou') : t('incident.closeNotYet')}</p>}
      </div>
    </Card>
  )
}

function localNow() {
  const d = new Date()
  d.setMinutes(d.getMinutes() - d.getTimezoneOffset())
  return d.toISOString().slice(0, 16)
}

function IncidentForm() {
  const { t } = useTranslation()
  const nav = useNavigate()
  const [params] = useSearchParams()
  const systems = useQuery({ queryKey: ['systems', 'all'], queryFn: () => api.get<SystemBrief[]>('/v1/systems') })
  const [f, setF] = useState({
    system_id: params.get('system') ?? '', title: '', what_happened: '', severity: 'high',
    source: params.get('monitor') ? 'monitoring' : 'staff', detected_at: localNow(), aware_at: localNow(),
    affected_people: '', data_categories: '', freeze_system: true,
  })
  const save = useAction(() => api.post<{ id: string }>('/v1/incidents', {
    ...f, monitor_id: params.get('monitor') || null,
    detected_at: new Date(f.detected_at).toISOString(), aware_at: new Date(f.aware_at).toISOString(),
    affected_people: f.affected_people === '' ? null : Number(f.affected_people), data_categories: f.data_categories || null,
  }))
  return (
    <Card>
      <form className="stack" onSubmit={(e) => { e.preventDefault(); save.mutate(undefined, { onSuccess: (r) => nav(`/incidents/${r.id}`) }) }}>
        <div className="grid grid-2">
          <Field label={t('exceptions.col.system')} htmlFor="in-sys">
            <select id="in-sys" required value={f.system_id} onChange={(e) => setF({ ...f, system_id: e.target.value })}>
              <option value="">—</option>
              {systems.data?.map((s) => <option key={s.id} value={s.id}>{s.ref} · {s.name}</option>)}
            </select>
          </Field>
          <Field label={t('incidents.col.severity')} htmlFor="in-sev">
            <select id="in-sev" value={f.severity} onChange={(e) => setF({ ...f, severity: e.target.value, freeze_system: ['high', 'critical'].includes(e.target.value) })}>
              {['critical', 'high', 'medium', 'low'].map((s) => <option key={s} value={s}>{t(`enum.severity.${s}`)}</option>)}
            </select>
          </Field>
        </div>
        <Field label={t('incidents.col.title')} htmlFor="in-title"><input id="in-title" type="text" required minLength={3} value={f.title} onChange={(e) => setF({ ...f, title: e.target.value })} /></Field>
        <Field label={t('incident.what_happened')} htmlFor="in-what" hint={t('incident.whatHint')}><textarea id="in-what" required minLength={3} value={f.what_happened} onChange={(e) => setF({ ...f, what_happened: e.target.value })} /></Field>
        <div className="grid grid-3">
          <Field label={t('incidents.col.detected')} htmlFor="in-det"><input id="in-det" type="datetime-local" value={f.detected_at} onChange={(e) => setF({ ...f, detected_at: e.target.value })} /></Field>
          <Field label={t('incident.aware_at')} htmlFor="in-aware" hint={t('incident.awareHint')}><input id="in-aware" type="datetime-local" value={f.aware_at} onChange={(e) => setF({ ...f, aware_at: e.target.value })} /></Field>
          <Field label={t('incident.source')} htmlFor="in-src">
            <select id="in-src" value={f.source} onChange={(e) => setF({ ...f, source: e.target.value })}>{['monitoring', 'customer', 'staff', 'vendor'].map((s) => <option key={s} value={s}>{t(`enum.incidentSource.${s}`)}</option>)}</select>
          </Field>
          <Field label={t('incident.affected_people')} htmlFor="in-aff"><input id="in-aff" type="number" min={0} value={f.affected_people} onChange={(e) => setF({ ...f, affected_people: e.target.value })} /></Field>
          <Field label={t('incident.data_categories')} htmlFor="in-cat"><input id="in-cat" type="text" value={f.data_categories} onChange={(e) => setF({ ...f, data_categories: e.target.value })} /></Field>
        </div>
        <label className="check"><input type="checkbox" checked={f.freeze_system} onChange={(e) => setF({ ...f, freeze_system: e.target.checked })} />
          <span>{t('incident.freeze')}<span className="muted small" style={{ display: 'block' }}>{t('incident.freezeHint')}</span></span>
        </label>
        <ErrorBox error={save.error} />
        <div className="row"><button className="btn" type="submit" disabled={save.isPending}>{t('incident.submit')}</button><Link className="btn secondary" to="/incidents">{t('common.cancel')}</Link></div>
      </form>
    </Card>
  )
}
