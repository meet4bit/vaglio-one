import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Link, useNavigate, useParams, useSearchParams } from 'react-router'
import { level, RiskMatrix, ScorePicker } from '../components/Matrix'
import { Badge, Card, ErrorBox, Field, Loading, PageHead } from '../components/ui'
import { api } from '../lib/api'
import { fmtDate } from '../lib/format'
import { useAction, useCatalog, useMe, usePeople } from '../lib/hooks'
import type { Control, Risk, SystemBrief } from '../lib/types'

export default function RiskDetail() {
  // Identyfikator z adresu trafia do ścieżek API: kodujemy go, żeby „..%2F” nie zmieniło wywoływanej trasy
  const id = encodeURIComponent(useParams().id ?? '')
  const { t } = useTranslation()
  const isNew = !id
  const q = useQuery({ queryKey: ['risk', id], queryFn: () => api.get<Risk>(`/v1/risks/${id}`), enabled: !isNew })
  const [editing, setEditing] = useState(false)

  if (isNew) return <><PageHead crumbs={<Link to="/risks">{t('nav.risks')}</Link>} title={t('risks.new')} /><RiskForm /></>
  if (q.isLoading) return <Loading />
  if (q.error) return <ErrorBox error={q.error} />
  const r = q.data!
  return (
    <>
      <PageHead
        crumbs={<><Link to="/risks">{t('nav.risks')}</Link><span>›</span><span>{r.ref}</span></>}
        title={r.title}
        lead={<span className="row"><Badge>{t(`enum.riskStatus.${r.status}`)}</Badge><Badge tone="info">{t(`card.${r.category}`)}</Badge>{r.source_ref && <span className="small">{r.source_ref}</span>}</span>}
        actions={r.can?.edit && !editing && <button className="btn secondary" onClick={() => setEditing(true)}>{t('common.edit')}</button>}
      />
      {editing ? <RiskForm risk={r} onDone={() => setEditing(false)} /> : <RiskView r={r} />}
    </>
  )
}

function RiskView({ r }: { r: Risk }) {
  const { t } = useTranslation()
  const appetite = r.appetite ?? 8
  const [until, setUntil] = useState(() => {
    const d = new Date()
    d.setMonth(d.getMonth() + 6)
    return d.toISOString().slice(0, 10)
  })
  const assess = useAction(() => api.post(`/v1/risks/${r.id}/assess`))
  const request = useAction(() => api.post(`/v1/risks/${r.id}/request-acceptance`))
  const accept = useAction(() => api.post(`/v1/risks/${r.id}/accept`, { until }))
  const states = (['inherent', 'current', 'residual'] as const)
  const residual = r.residual[0] * r.residual[1]

  return (
    <div className="grid grid-2">
      <div className="stack">
        <Card title={t('risk.description')}>
          <p>{r.description || '—'}</p>
          <dl className="facts" style={{ marginTop: 14 }}>
            <dt>{t('risks.col.system')}</dt><dd>{r.system ? <Link to={`/systems/${r.system.id}`}>{r.system.name}</Link> : t('risks.noSystem')}</dd>
            <dt>{t('risk.owner')}</dt><dd>{r.owner?.name ?? '—'}</dd>
            <dt>{t('risk.treatment')}</dt><dd>{t(`enum.treatment.${r.treatment}`)}</dd>
            <dt>{t('risk.assessedBy')}</dt><dd>{r.assessed_by?.name ?? '—'}</dd>
          </dl>
        </Card>
        <Card title={t('risk.controls', { count: r.controls.length })}>
          {r.controls.length === 0 ? <p className="muted">{t('risk.noControls')}</p> : (
            <ul className="stack" style={{ listStyle: 'none', padding: 0, margin: 0 }}>
              {r.controls.map((c, i) => (
                <li key={i} className="row between">
                  <span>{c.name}{c.evidence && <span className="muted small"> · {t('risk.evidence')}: {c.evidence}</span>}</span>
                  <Badge tone={c.status === 'existing' ? 'pass' : 'warn'}>{t(`enum.controlStatus.${c.status}`)}</Badge>
                </li>
              ))}
            </ul>
          )}
        </Card>
        <Card title={t('risk.decision')}>
          <div className="stack">
            {r.alerts.map((a) => <p key={a} className="notice warn small">{t(`risks.alert.${a}`)}</p>)}
            {r.status === 'accepted' && (
              <p className="notice pass small">{t('risk.acceptedInfo', { name: r.accepted_by?.name, date: fmtDate(r.accepted_at), until: fmtDate(r.acceptance_until) })}</p>
            )}
            {r.acceptance_requested_by && r.status === 'assessed' && (
              <p className="small">{t('risk.requestedBy', { name: r.acceptance_requested_by.name })}</p>
            )}
            <p className="muted small">{residual > appetite || r.system?.ai_act_class === 'high_risk' ? t('risk.needsCommittee') : t('risk.ownerCanAccept')}</p>
            <ErrorBox error={assess.error || request.error || accept.error} />
            <div className="row">
              {r.can?.assess && <button className="btn secondary" onClick={() => assess.mutate(undefined)} disabled={assess.isPending}>{t('risk.assess')}</button>}
              {r.can?.request_acceptance && <button className="btn secondary" onClick={() => request.mutate(undefined)} disabled={request.isPending}>{t('risk.requestAcceptance')}</button>}
            </div>
            {r.can?.accept && (
              <div className="row" style={{ alignItems: 'flex-end' }}>
                <Field label={t('risk.acceptUntil')} htmlFor="acc-until"><input id="acc-until" type="date" value={until} onChange={(e) => setUntil(e.target.value)} /></Field>
                <button className="btn" onClick={() => accept.mutate(undefined)} disabled={accept.isPending}>{t('risk.accept')}</button>
              </div>
            )}
          </div>
        </Card>
      </div>
      <Card title={t('risk.trajectory')}>
        <div className="stack">
          {states.map((s) => {
            const [l, i] = r[s]
            return (
              <div key={s} className="row between">
                <span>{t(`risks.state.${s}`)}</span>
                <span className={`badge ${{ low: 'pass', mid: 'warn', high: 'fail' }[level(l * i, appetite)]}`}>{l * i} ({t('risk.lxi', { l, i })})</span>
              </div>
            )
          })}
          <RiskMatrix points={states.map((s) => r[s])} appetite={appetite} />
          <p className="muted small">{t('risk.appetiteNote', { appetite })}</p>
        </div>
      </Card>
    </div>
  )
}

function RiskForm({ risk, onDone }: { risk?: Risk; onDone?: () => void }) {
  const { t } = useTranslation()
  const nav = useNavigate()
  const [params] = useSearchParams()
  const { data: me } = useMe()
  const { data: catalog } = useCatalog()
  const { data: people } = usePeople()
  const systems = useQuery({ queryKey: ['systems', 'all'], queryFn: () => api.get<SystemBrief[]>('/v1/systems') })
  const [f, setF] = useState({
    system_id: risk?.system?.id ?? params.get('system') ?? '',
    title: risk?.title ?? '', description: risk?.description ?? '', category: risk?.category ?? 'valid_reliable',
    source_ref: risk?.source_ref ?? '', owner_id: risk?.owner?.id ?? '',
    inh: risk?.inherent ?? [3, 3], cur: risk?.current ?? [3, 3], res: risk?.residual ?? [2, 3],
    treatment: risk?.treatment ?? 'mitigate', controls: (risk?.controls ?? []) as Control[],
  })
  const body = () => ({
    system_id: f.system_id || null, title: f.title, description: f.description, category: f.category,
    source_ref: f.source_ref || null, owner_id: f.owner_id || null,
    inh_l: f.inh[0], inh_i: f.inh[1], cur_l: f.cur[0], cur_i: f.cur[1], res_l: f.res[0], res_i: f.res[1],
    treatment: f.treatment, controls: f.controls.filter((c) => c.name.trim()),
  })
  const save = useAction(() => risk ? api.patch(`/v1/risks/${risk.id}`, { ...body(), version: risk.version }) : api.post<{ id: string }>('/v1/risks', body()))
  const setScore = (k: 'inh' | 'cur' | 'res', idx: 0 | 1) => (v: number) => {
    const next = [...f[k]] as [number, number]
    next[idx] = v
    setF({ ...f, [k]: next })
  }
  const setControl = (i: number, patch: Partial<Control>) => setF({ ...f, controls: f.controls.map((c, j) => (j === i ? { ...c, ...patch } : c)) })

  return (
    <Card>
      <form className="stack" onSubmit={(e) => {
        e.preventDefault()
        save.mutate(undefined, { onSuccess: (res) => (risk ? onDone?.() : nav(`/risks/${(res as { id: string }).id}`)) })
      }}>
        <div className="grid grid-2">
          <Field label={t('risks.col.title')} htmlFor="r-title"><input id="r-title" type="text" required minLength={3} value={f.title} onChange={(e) => setF({ ...f, title: e.target.value })} /></Field>
          <Field label={t('risks.col.system')} htmlFor="r-system">
            <select id="r-system" value={f.system_id} onChange={(e) => setF({ ...f, system_id: e.target.value })}>
              <option value="">{t('risks.noSystem')}</option>
              {systems.data?.map((s) => <option key={s.id} value={s.id}>{s.ref} · {s.name}</option>)}
            </select>
          </Field>
          <Field label={t('risk.category')} htmlFor="r-cat">
            <select id="r-cat" value={f.category} onChange={(e) => setF({ ...f, category: e.target.value })}>
              {catalog?.trust_cards.map((c) => <option key={c} value={c}>{t(`card.${c}`)}</option>)}
            </select>
          </Field>
          <Field label={t('risk.source')} htmlFor="r-src" hint={t('risk.sourceHint')}><input id="r-src" type="text" value={f.source_ref} onChange={(e) => setF({ ...f, source_ref: e.target.value })} /></Field>
          <Field label={t('risk.owner')} htmlFor="r-owner">
            <select id="r-owner" value={f.owner_id} onChange={(e) => setF({ ...f, owner_id: e.target.value })}>
              <option value="">{me?.name}</option>
              {people?.filter((p) => p.id !== me?.id && p.role !== 'admin' && p.role !== 'auditor').map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
            </select>
          </Field>
          <Field label={t('risk.treatment')} htmlFor="r-treat">
            <select id="r-treat" value={f.treatment} onChange={(e) => setF({ ...f, treatment: e.target.value })}>
              {['mitigate', 'accept', 'transfer', 'avoid'].map((x) => <option key={x} value={x}>{t(`enum.treatment.${x}`)}</option>)}
            </select>
          </Field>
        </div>
        <Field label={t('risk.description')} htmlFor="r-desc"><textarea id="r-desc" value={f.description} onChange={(e) => setF({ ...f, description: e.target.value })} /></Field>
        <div className="grid grid-3">
          {(['inh', 'cur', 'res'] as const).map((k) => (
            <div key={k} className="stack card" style={{ background: 'var(--color-surface-sunken)' }}>
              <h3>{t(`risks.state.${{ inh: 'inherent', cur: 'current', res: 'residual' }[k]}`)} · {f[k][0] * f[k][1]}</h3>
              <ScorePicker id={`${k}-l`} label={t('risks.likelihood')} value={f[k][0]} onChange={setScore(k, 0)} />
              <ScorePicker id={`${k}-i`} label={t('risks.impact')} value={f[k][1]} onChange={setScore(k, 1)} />
            </div>
          ))}
        </div>
        {f.res[0] * f.res[1] < f.cur[0] * f.cur[1] && !f.controls.some((c) => c.status === 'existing' && c.evidence) && (
          <p className="notice warn small">{t('risks.alert.lowered_without_evidence')}</p>
        )}
        <div className="stack">
          <div className="row between"><h3>{t('risk.controls', { count: f.controls.length })}</h3>
            <button type="button" className="btn secondary small" onClick={() => setF({ ...f, controls: [...f.controls, { name: '', status: 'planned', evidence: '' }] })}>+ {t('risk.addControl')}</button>
          </div>
          {f.controls.map((c, i) => (
            <div key={i} className="grid grid-controls">
              <Field label={t('risk.controlName')} htmlFor={`c-${i}`}><input id={`c-${i}`} type="text" value={c.name} onChange={(e) => setControl(i, { name: e.target.value })} /></Field>
              <Field label={t('risks.col.status')} htmlFor={`cs-${i}`}>
                <select id={`cs-${i}`} value={c.status} onChange={(e) => setControl(i, { status: e.target.value as Control['status'] })}>
                  <option value="existing">{t('enum.controlStatus.existing')}</option>
                  <option value="planned">{t('enum.controlStatus.planned')}</option>
                </select>
              </Field>
              <Field label={t('risk.evidence')} htmlFor={`ce-${i}`}><input id={`ce-${i}`} type="text" value={c.evidence ?? ''} onChange={(e) => setControl(i, { evidence: e.target.value })} /></Field>
              <button type="button" className="btn ghost small" onClick={() => setF({ ...f, controls: f.controls.filter((_, j) => j !== i) })}>{t('common.remove')}</button>
            </div>
          ))}
        </div>
        {risk?.status === 'accepted' && <p className="notice warn small">{t('risk.editResetsAcceptance')}</p>}
        <ErrorBox error={save.error} />
        <div className="row">
          <button className="btn" type="submit" disabled={save.isPending}>{t('common.save')}</button>
          {onDone && <button className="btn secondary" type="button" onClick={onDone}>{t('common.cancel')}</button>}
        </div>
      </form>
    </Card>
  )
}
