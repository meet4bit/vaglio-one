import { useQuery } from '@tanstack/react-query'
import { Fragment, useState, type ReactNode } from 'react'
import type { TFunction } from 'i18next'
import { useTranslation } from 'react-i18next'
import { Link, useLocation, useNavigate, useParams } from 'react-router'
import { Badge, Card, ClassBadge, Empty, ErrorBox, Field, LifecycleBadge, Loading, PageHead, Tabs, VerdictBadge } from '../components/ui'
import { api } from '../lib/api'
import { fmtDate, fmtDateTime } from '../lib/format'
import { useAction, useCatalog } from '../lib/hooks'
import { useMe } from '../lib/hooks'
import type { BomVersion, Person, SystemDetail as SD, Vendor } from '../lib/types'

type Tab = 'overview' | 'bom' | 'validations' | 'risks' | 'history'

export default function SystemDetail() {
  // Identyfikator z adresu trafia do ścieżek API: kodujemy go, żeby „..%2F” nie zmieniło wywoływanej trasy
  const id = encodeURIComponent(useParams().id ?? '')
  const { t } = useTranslation()
  const [tab, setTab] = useState<Tab>('overview')
  // Po wysłaniu zgłoszenia kreator przekazuje `created`, żeby od razu wskazać krok 2
  const created = !!(useLocation().state as { created?: boolean } | null)?.created
  const q = useQuery({ queryKey: ['system', id], queryFn: () => api.get<SD>(`/v1/systems/${id}`) })

  if (q.isLoading) return <Loading />
  if (q.error) return <ErrorBox error={q.error} />
  const s = q.data!
  return (
    <>
      <PageHead
        crumbs={<><Link to="/systems">{t('nav.systems')}</Link><span>›</span><span>{s.ref}</span></>}
        title={s.name}
        lead={<span className="row"><ClassBadge value={s.ai_act_class} /><LifecycleBadge value={s.lifecycle_status} /><Badge>{t('system.profile', { profile: t(`enum.profile.${s.validation_profile}`) })}</Badge></span>}
      />
      {s.frozen_by && <p className="notice warn small">{t('system.frozen', { ref: s.frozen_by })}</p>}
      {s.lifecycle_status === 'retired' && <p className="notice small" role="status">{t('system.retiredInfo', { name: s.retired_by?.name, date: fmtDate(s.retired_at), reason: s.retired_reason })}</p>}
      <SystemPath s={s} created={created} onTab={setTab} />
      <Tabs<Tab>
        value={tab}
        onChange={setTab}
        items={[
          { key: 'overview', label: t('system.tab.overview') },
          { key: 'risks', label: `${t('system.tab.risks')} (${s.risks.length})` },
          { key: 'bom', label: t('system.tab.bom') },
          { key: 'validations', label: `${t('system.tab.validations')} (${s.validations.length})` },
          { key: 'history', label: t('system.tab.history') },
        ]}
      />
      {tab === 'overview' && <Overview s={s} />}
      {tab === 'overview' && s.can_retire && <RetireCard s={s} />}
      {tab === 'bom' && <BomTab s={s} />}
      {tab === 'validations' && <ValidationsTab s={s} />}
      {tab === 'risks' && <RisksTab s={s} />}
      {tab === 'history' && <History id={s.id} />}
    </>
  )
}

type StepState = 'done' | 'current' | 'todo' | 'optional'
type NextKey = 'riskNew' | 'riskAssess' | 'materials' | 'validationStart' | 'validationOpen' | 'finished'
const AUTHOR_KINDS = ['owner_of', 'developer_of', 'advisor_of']

/**
 * Ścieżka walidacji systemu: (1) zgłoszenie, (2) analiza ryzyka, (3) materiały (opcjonalnie), (4) walidacja.
 * Pokazuje stan każdego kroku i jeden przycisk następnego kroku, tylko dla roli, która może go wykonać
 * (uprawnienia z /v1/me i karty systemu; API i tak sprawdza każdą operację). Innym mówi, kto to robi.
 */
function SystemPath({ s, created, onTab }: { s: SD; created: boolean; onTab: (t: Tab) => void }) {
  const { t } = useTranslation()
  const nav = useNavigate()
  const { data: me } = useMe()
  const bom = useQuery({ queryKey: ['bom', s.id], queryFn: () => api.get<BomVersion[]>(`/v1/systems/${s.id}/bom`) })
  const create = useAction(() => api.post<{ id: string }>('/v1/validations', { system_id: s.id, kind: s.validations.length ? 'revalidation' : 'pre_deployment' }))
  if (s.lifecycle_status === 'retired' || !me) return null

  const proposed = s.risks.filter((r) => r.status === 'proposed')
  const riskDone = s.risks.length > 0 && proposed.length === 0
  const bomCount = Object.keys(bom.data?.[0]?.components ?? {}).length
  const vendorOk = s.deployment !== 'vendor' || !!s.vendor
  const materialsDone = vendorOk && bomCount > 0
  const byDate = [...s.validations].sort((a, b) => b.created_at.localeCompare(a.created_at))
  const open = byDate.find((v) => v.status !== 'closed')
  const closed = byDate.find((v) => v.status === 'closed')
  const canMaterials = !!(me.can.request_change || me.can.write_vendors)
  const author = s.relations.some((r) => AUTHOR_KINDS.includes(r.kind) && r.person?.id === me.id)
  const canValidate = s.can_create_validation && !author

  let next: { key: NextKey; step: number; can: boolean; who?: string }
  if (!s.risks.length) next = { key: 'riskNew', step: 2, can: !!me.can.create_risk, who: 'riskNew' }
  else if (proposed.length) next = { key: 'riskAssess', step: 2, can: !!me.can.assess_risk, who: 'riskAssess' }
  else if (open) next = { key: 'validationOpen', step: 4, can: true }
  else if (!materialsDone && !s.can_create_validation && !closed) next = { key: 'materials', step: 3, can: canMaterials, who: 'materials' }
  else if (!closed) next = { key: 'validationStart', step: 4, can: canValidate, who: s.can_create_validation && author ? 'sod01' : 'validationStart' }
  else next = { key: 'finished', step: 5, can: true }

  const state = (n: number, done: boolean, optional = false): StepState =>
    done ? 'done' : next.step === n ? 'current' : optional ? 'optional' : 'todo'
  const steps: { n: number; st: StepState; detail: ReactNode }[] = [
    {
      n: 1, st: 'done',
      detail: s.classification_confirmed_at ? t('path.s1.confirmed') : t('path.s1.unconfirmed'),
    },
    {
      n: 2, st: state(2, riskDone),
      detail: !s.risks.length ? t('path.s2.none') : proposed.length ? t('path.s2.proposed', { count: proposed.length }) : t('path.s2.done', { count: s.risks.length }),
    },
    {
      n: 3, st: state(3, materialsDone, true),
      detail: <>
        <span>{s.deployment === 'vendor' ? (s.vendor ? t('path.s3.vendor', { name: s.vendor.name }) : t('path.s3.noVendor')) : t('path.s3.internal')}</span>
        <span>{t('path.s3.bom', { count: bomCount })}</span>
      </>,
    },
    {
      n: 4, st: closed && !open ? 'done' : open ? 'current' : state(4, false),
      detail: open ? <span>{open.ref} · {t(`enum.validationStatus.${open.status}`)}</span>
        : closed ? <span className="row" style={{ gap: 6 }}>{closed.ref} <VerdictBadge value={closed.verdict} /></span>
        : t('path.s4.none'),
    },
  ]

  const action = (() => {
    if (!next.can) return null
    switch (next.key) {
      case 'riskNew': return <Link className="btn" to={`/risks/new?system=${s.id}`}>{t('path.next.riskNew')}</Link>
      case 'riskAssess': return <Link className="btn" to={`/risks/${proposed[0].id}`}>{t('path.next.riskAssess')}</Link>
      case 'materials': return <button className="btn" onClick={() => onTab('bom')}>{t('path.next.materials')}</button>
      case 'validationStart':
        return <button className="btn" disabled={create.isPending} onClick={() => create.mutate(undefined, { onSuccess: (r) => nav(`/validations/${r.id}`) })}>{t('path.next.validationStart')}</button>
      case 'validationOpen': return <Link className="btn" to={`/validations/${open!.id}`}>{t('path.next.validationOpen', { ref: open!.ref })}</Link>
      default: return null
    }
  })()
  const oversight = ['monitoring', 'changes', 'incidents'].filter((k) => me.menu.includes(k))

  return (
    <Card title={t('path.title')}>
      {created && <p className="notice pass small" role="status" style={{ marginBottom: 12 }}>{t('path.created')}</p>}
      <ol className="path-steps" aria-label={t('path.title')}>
        {steps.map((x) => (
          <li key={x.n} className={`path-step ${x.st}${x.n === 3 ? ' optional' : ''}`} aria-current={x.st === 'current' ? 'step' : undefined}>
            <span className="path-state">{t(`path.state.${x.st}`)}</span>
            <strong>{x.n}. {t(`path.step${x.n}`)}</strong>
            <span className="muted small stack" style={{ gap: 2 }}>{x.detail}</span>
          </li>
        ))}
      </ol>
      <div className="path-next">
        {next.key === 'finished' ? (
          <span className="small">
            {t('path.finished')}{' '}
            {oversight.map((k, i) => <Fragment key={k}>{i > 0 && ' · '}<Link to={`/${k}`}>{t(`nav.${k}`)}</Link></Fragment>)}
          </span>
        ) : <>
          <span className="small"><strong>{t('path.nextLabel', { step: next.step, name: t(`path.step${next.step}`) })}</strong>{' '}{t(`path.desc.${next.key}`)}</span>
          {action}
          {!next.can && next.who && <span className="muted small">{t(`path.who.${next.who}`)}</span>}
          {next.key === 'materials' && next.can && <span className="muted small">{t('path.optionalHint')}</span>}
        </>}
      </div>
      <ErrorBox error={create.error} />
    </Card>
  )
}

function RetireCard({ s }: { s: SD }) {
  const { t } = useTranslation()
  const [reason, setReason] = useState('')
  const [confirm, setConfirm] = useState(false)
  const retire = useAction(() => api.post(`/v1/systems/${s.id}/retire`, { reason }))
  return (
    <Card title={t('system.retireTitle')}>
      <div className="stack">
        <p className="muted small">{t('system.retireLead')}</p>
        <Field label={t('system.retireReason')} htmlFor="retire-reason" hint={t('system.retireHint')}>
          <textarea id="retire-reason" value={reason} onChange={(e) => setReason(e.target.value)} />
        </Field>
        <label className="check small"><input type="checkbox" checked={confirm} onChange={(e) => setConfirm(e.target.checked)} />{t('system.retireConfirm')}</label>
        <ErrorBox error={retire.error} />
        <button className="btn danger" disabled={!confirm || reason.trim().length < 10 || retire.isPending} onClick={() => retire.mutate(undefined)}>{t('system.retire')}</button>
      </div>
    </Card>
  )
}

function Overview({ s }: { s: SD }) {
  const { t } = useTranslation()
  const [editing, setEditing] = useState(false)
  const confirm = useAction(() => api.post(`/v1/systems/${s.id}/confirm-classification`))
  const people = (kind: string) => s.relations.filter((r) => r.kind === kind).map((r) => r.person?.name).join(', ') || '—'
  const c = s.classification

  return (
    <div className="grid grid-2">
      <Card title={t('system.facts')} actions={s.edit_mode && !editing && <button className="btn secondary small" onClick={() => setEditing(true)}>{t('common.edit')}</button>}>
        {editing ? <EditForm s={s} onDone={() => setEditing(false)} /> : (
          <dl className="facts">
            <dt>{t('system.purpose')}</dt><dd>{s.purpose || '—'}</dd>
            <dt>{t('system.department')}</dt><dd>{s.department ?? '—'}</dd>
            <dt>{t('system.owner')}</dt><dd>{people('owner_of')}</dd>
            <dt>{t('system.developers')}</dt><dd>{people('developer_of')}</dd>
            <dt>{t('system.validators')}</dt><dd>{people('validator_of')}</dd>
            <dt>{t('system.deployment')}</dt><dd>{t(`enum.deployment.${s.deployment}`)}{s.vendor ? ` · ${s.vendor.name}` : ''}</dd>
            <dt>{t('system.model')}</dt><dd>{[s.model_name, s.model_version].filter(Boolean).join(' · ') || '—'}</dd>
            <dt>{t('system.autonomy')}</dt><dd>{t(`enum.autonomy.${s.autonomy}`)}</dd>
            <dt>{t('system.data')}</dt>
            <dd>
              {[s.personal_data && t('system.personalData'), s.special_categories && t('system.specialCategories'), s.affects_customers && t('system.affectsCustomers')].filter(Boolean).join(' · ') || t('system.noPersonalData')}
            </dd>
            <dt>{t('system.nextRevalidation')}</dt><dd>{fmtDate(s.next_revalidation)}</dd>
          </dl>
        )}
      </Card>
      <Card title={t('system.classification')}>
        <div className="stack">
          <div className="row">
            <ClassBadge value={c.ai_act_class} />
            {s.classification_confirmed_at ? (
              <Badge tone="pass">{t('system.confirmedBy', { name: s.classification_confirmed_by?.name, date: fmtDate(s.classification_confirmed_at) })}</Badge>
            ) : <Badge tone="warn">{t('system.notConfirmed')}</Badge>}
          </div>
          <div>
            <h3>{t('system.reasons')}</h3>
            <ul className="plain small">{c.reasons.map((r) => <li key={r}>{reasonText(t, r)}</li>)}</ul>
          </div>
          {c.warnings.length > 0 && c.warnings.map((w) => <p key={w} className="notice warn small">{t(`warning.${w}`)}</p>)}
          <div>
            <h3>{t('system.obligations', { count: c.obligations.length })}</h3>
            <ul className="plain small">{c.obligations.map((o) => <li key={o}>{t(`obligation.${o}`)}</li>)}</ul>
          </div>
          {s.can_confirm_classification && s.lifecycle_status !== 'retired' && (
            <div className="stack">
              <ErrorBox error={confirm.error} />
              <button className="btn" onClick={() => confirm.mutate(undefined)} disabled={confirm.isPending}>{t('system.confirm')}</button>
              <span className="muted small">{t('system.confirmHint')}</span>
            </div>
          )}
        </div>
      </Card>
    </div>
  )
}

export function reasonText(t: TFunction, r: string) {
  const [kind, value] = r.split(':')
  if (kind === 'annex_iii') return t('reason.annex_iii', { area: t(`annex.${value}`) })
  if (kind === 'prohibited') return t('reason.prohibited', { practice: t(`prohibited.${value}`) })
  if (kind === 'art6_exemption') return t('reason.art6_exemption', { exemption: t(`exemption.${value}`) })
  return t(`reason.${kind}`)
}

function EditForm({ s, onDone }: { s: SD; onDone: () => void }) {
  const { t } = useTranslation()
  const { data: catalog } = useCatalog()
  const vendors = useQuery({ queryKey: ['vendors'], queryFn: () => api.get<Vendor[]>('/v1/vendors'), enabled: s.edit_mode !== 'business' })
  const [f, setF] = useState({
    name: s.name, purpose: s.purpose, department: s.department ?? '', model_name: s.model_name ?? '',
    model_version: s.model_version ?? '', vendor_id: s.vendor?.id ?? '', lifecycle_status: s.lifecycle_status,
    next_revalidation: s.next_revalidation ?? '',
  })
  const save = useAction(() => {
    const body: Record<string, unknown> = { version: s.version }
    const biz = s.edit_mode === 'full' || s.edit_mode === 'business'
    const tech = s.edit_mode === 'full' || s.edit_mode === 'technical'
    if (biz) Object.assign(body, { name: f.name, purpose: f.purpose, department: f.department || null })
    if (tech) Object.assign(body, { model_name: f.model_name || null, model_version: f.model_version || null, vendor_id: f.vendor_id || null })
    if (s.edit_mode === 'full') Object.assign(body, { lifecycle_status: f.lifecycle_status, next_revalidation: f.next_revalidation || null })
    return api.patch(`/v1/systems/${s.id}`, body)
  })
  const set = (k: keyof typeof f) => (e: { target: { value: string } }) => setF({ ...f, [k]: e.target.value })
  const biz = s.edit_mode === 'full' || s.edit_mode === 'business'
  const tech = s.edit_mode === 'full' || s.edit_mode === 'technical'
  return (
    <form className="stack" onSubmit={(e) => { e.preventDefault(); save.mutate(undefined, { onSuccess: onDone }) }}>
      <p className="muted small">{t(`system.editMode.${s.edit_mode}`)}</p>
      {biz && <>
        <Field label={t('intake.name')} htmlFor="e-name"><input id="e-name" type="text" value={f.name} onChange={set('name')} /></Field>
        <Field label={t('system.purpose')} htmlFor="e-purpose"><textarea id="e-purpose" value={f.purpose} onChange={set('purpose')} /></Field>
        <Field label={t('system.department')} htmlFor="e-dept"><input id="e-dept" type="text" value={f.department} onChange={set('department')} /></Field>
      </>}
      {tech && <>
        <Field label={t('intake.vendor')} htmlFor="e-vendor">
          <select id="e-vendor" value={f.vendor_id} onChange={set('vendor_id')}>
            <option value="">{t('intake.internal')}</option>
            {vendors.data?.map((v) => <option key={v.id} value={v.id}>{v.name}</option>)}
          </select>
        </Field>
        <div className="grid grid-2">
          <Field label={t('intake.modelName')} htmlFor="e-model"><input id="e-model" type="text" value={f.model_name} onChange={set('model_name')} /></Field>
          <Field label={t('intake.modelVersion')} htmlFor="e-ver"><input id="e-ver" type="text" value={f.model_version} onChange={set('model_version')} /></Field>
        </div>
      </>}
      {s.edit_mode === 'full' && <div className="grid grid-2">
        <Field label={t('systems.col.status')} htmlFor="e-status">
          <select id="e-status" value={f.lifecycle_status} onChange={set('lifecycle_status')}>
            {catalog?.lifecycle.map((c) => <option key={c} value={c}>{t(`enum.lifecycle.${c}`)}</option>)}
          </select>
        </Field>
        <Field label={t('system.nextRevalidation')} htmlFor="e-reval"><input id="e-reval" type="date" value={f.next_revalidation} onChange={set('next_revalidation')} /></Field>
      </div>}
      <ErrorBox error={save.error} />
      <div className="row">
        <button className="btn" type="submit" disabled={save.isPending}>{t('common.save')}</button>
        <button className="btn secondary" type="button" onClick={onDone}>{t('common.cancel')}</button>
      </div>
    </form>
  )
}

function ValidationsTab({ s }: { s: SD }) {
  const { t } = useTranslation()
  const nav = useNavigate()
  const create = useAction(() => api.post<{ id: string }>('/v1/validations', { system_id: s.id, kind: s.validations.length ? 'revalidation' : 'pre_deployment' }))
  const hasOpen = s.validations.some((v) => v.status !== 'closed')
  return (
    <Card
      title={t('system.tab.validations')}
      actions={s.can_create_validation && !hasOpen && (
        <button className="btn" disabled={create.isPending} onClick={() => create.mutate(undefined, { onSuccess: (r) => nav(`/validations/${r.id}`) })}>
          {t('system.startValidation')}
        </button>
      )}
    >
      <ErrorBox error={create.error} />
      {s.validations.length === 0 ? <Empty>{t('system.noValidations')}</Empty> : (
        <table className="table">
          <thead><tr><th>{t('validations.col.ref')}</th><th>{t('validations.col.kind')}</th><th>{t('validations.col.status')}</th><th>{t('validations.col.verdict')}</th><th>{t('validations.col.created')}</th></tr></thead>
          <tbody>
            {s.validations.map((v) => (
              <tr key={v.id}>
                <td><Link to={`/validations/${v.id}`}>{v.ref}</Link></td>
                <td>{t(`enum.validationKind.${v.kind}`)}</td>
                <td>{t(`enum.validationStatus.${v.status}`)}</td>
                <td><VerdictBadge value={v.verdict} /></td>
                <td>{fmtDate(v.created_at)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </Card>
  )
}

function RisksTab({ s }: { s: SD }) {
  const { t } = useTranslation()
  return (
    <Card title={t('system.tab.risks')} actions={<Link className="btn secondary" to={`/risks/new?system=${s.id}`}>+ {t('risks.new')}</Link>}>
      {s.risks.length === 0 ? <Empty>{t('risks.empty')}</Empty> : (
        <table className="table">
          <thead><tr><th>{t('risks.col.ref')}</th><th>{t('risks.col.title')}</th><th>{t('risks.col.residual')}</th><th>{t('risks.col.status')}</th></tr></thead>
          <tbody>
            {s.risks.map((r) => (
              <tr key={r.id}>
                <td><Link to={`/risks/${r.id}`}>{r.ref}</Link></td>
                <td>{r.title}</td>
                <td>{r.res_l * r.res_i} ({r.res_l}×{r.res_i})</td>
                <td>{t(`enum.riskStatus.${r.status}`)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </Card>
  )
}

function History({ id }: { id: string }) {
  const { t } = useTranslation()
  const q = useQuery({ queryKey: ['system-history', id], queryFn: () => api.get<{ at: string; action: string; actor: Person | null }[]>(`/v1/systems/${id}/history`) })
  if (q.isLoading) return <Loading />
  if (q.error) return <ErrorBox error={q.error} />
  return (
    <Card title={t('system.tab.history')}>
      {q.data!.length === 0 ? <Empty>{t('common.none')}</Empty> : (
        <table className="table">
          <thead><tr><th>{t('audit.col.at')}</th><th>{t('audit.col.actor')}</th><th>{t('audit.col.action')}</th></tr></thead>
          <tbody>{q.data!.map((e, i) => <tr key={i}><td className="nowrap">{fmtDateTime(e.at)}</td><td>{e.actor?.name ?? '—'}</td><td>{t(`auditAction.${e.action}`, { defaultValue: e.action })}</td></tr>)}</tbody>
        </table>
      )}
    </Card>
  )
}

function BomTab({ s }: { s: SD }) {
  const { t } = useTranslation()
  const { data: me } = useMe()
  const q = useQuery({ queryKey: ['bom', s.id], queryFn: () => api.get<BomVersion[]>(`/v1/systems/${s.id}/bom`) })
  if (q.isLoading) return <Loading />
  if (q.error) return <ErrorBox error={q.error} />
  const [current, ...older] = q.data!
  return (
    <div className="grid grid-2">
      <Card title={current ? t('system.bomCurrent', { version: current.version }) : t('system.tab.bom')}
        actions={me?.can.request_change && <Link className="btn secondary small" to={`/changes/new?system=${s.id}`}>+ {t('changes.new')}</Link>}>
        {current ? (
          <div className="stack">
            <dl className="facts">{Object.entries(current.components).map(([k, v]) => <Fragment key={k}><dt>{t(`component.${k}`)}</dt><dd>{v}</dd></Fragment>)}</dl>
            <div className="small">{t('system.bomHash')}: <span className="hash">{current.hash}</span></div>
            <p className="muted small">{t('system.bomLead')}</p>
          </div>
        ) : <Empty>{t('system.noBom')}</Empty>}
      </Card>
      <Card title={t('path.materials.title')}>
        <div className="stack small">
          <p className="muted">{t('path.materials.lead')}</p>
          <dl className="facts">
            <dt>{t('system.deployment')}</dt>
            <dd>{t(`enum.deployment.${s.deployment}`)}{s.vendor ? ` · ${s.vendor.name}` : ''}</dd>
          </dl>
          <div className="row">
            {me?.menu.includes('vendors') && <Link to="/vendors">{t('nav.vendors')} →</Link>}
            {me?.menu.includes('impact') && <Link to="/impact">{t('nav.impact')} →</Link>}
          </div>
        </div>
      </Card>
      <Card title={t('system.bomHistory')}>
        {older.length === 0 ? <Empty>{t('system.noBomHistory')}</Empty> : (
          <table className="table">
            <thead><tr><th>{t('system.bomVersion')}</th><th>{t('audit.col.at')}</th><th>{t('system.bomHash')}</th><th /></tr></thead>
            <tbody>
              {[current, ...older].map((b) => (
                <tr key={b.version}>
                  <td><strong>{b.version}</strong></td>
                  <td className="small">{fmtDate(b.created_at)}</td>
                  <td className="hash">{b.hash.slice(0, 12)}…</td>
                  <td>{b.change_id && <Link className="small" to={`/changes/${b.change_id}`}>{t('system.bomChange')}</Link>}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </Card>
    </div>
  )
}
