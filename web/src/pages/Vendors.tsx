import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Link } from 'react-router'
import { Badge, Card, ClassBadge, Empty, ErrorBox, Field, Loading, PageHead } from '../components/ui'
import { api } from '../lib/api'
import { fmtDate, fmtMoney } from '../lib/format'
import { useAction, useMe } from '../lib/hooks'
import type { Vendor } from '../lib/types'

const CRIT_TONE: Record<string, string> = { critical: 'fail', important: 'warn', standard: '' }

export default function Vendors() {
  const { t } = useTranslation()
  const { data: me } = useMe()
  const [adding, setAdding] = useState(false)
  const q = useQuery({ queryKey: ['vendors'], queryFn: () => api.get<Vendor[]>('/v1/vendors') })
  const canWrite = !!me?.can.write_vendors
  // Rejestr informacji DORA dotyczy tylko sektora finansowego (api/app/sector.py)
  const dora = me?.tenant.sector !== 'other'

  return (
    <>
      <PageHead
        title={t('nav.vendors')}
        lead={t('vendors.lead')}
        actions={canWrite && !adding && <button className="btn" onClick={() => setAdding(true)}>+ {t('vendors.add')}</button>}
      />
      {adding && <VendorForm dora={dora} onDone={() => setAdding(false)} />}
      {q.isLoading ? <Loading /> : q.error ? <ErrorBox error={q.error} /> : q.data!.length === 0 ? <Card><Empty>{t('vendors.empty')}</Empty></Card> : (
        q.data!.map((v) => <VendorCard key={v.id} v={v} canWrite={canWrite} dora={dora} />)
      )}
    </>
  )
}

function VendorCard({ v, canWrite, dora }: { v: Vendor; canWrite: boolean; dora: boolean }) {
  const { t } = useTranslation()
  const [addContract, setAddContract] = useState(false)
  const soon = v.nearest_days_left !== null && v.nearest_days_left <= 90
  return (
    <Card
      title={<span className="row">{v.name}<Badge tone={CRIT_TONE[v.criticality]}>{t(`enum.criticality.${v.criticality}`)}</Badge>{dora && v.dora_register && <Badge tone="info">{t('vendors.doraRegister')}</Badge>}</span>}
      actions={canWrite && !addContract && <button className="btn secondary small" onClick={() => setAddContract(true)}>+ {t('vendors.addContract')}</button>}
    >
      <div className="stack">
        <dl className="facts">
          <dt>{t('vendors.service')}</dt><dd>{v.ict_service ?? '—'}</dd>
          <dt>{t('vendors.country')}</dt><dd>{v.country ?? '—'}</dd>
          <dt>{t('vendors.systems')}</dt>
          <dd className="row" style={{ gap: 6 }}>
            {v.systems.length ? v.systems.map((s) => <Link key={s.id} to={`/systems/${s.id}`}>{s.name}</Link>) : '—'}
            {v.systems.some((s) => s.ai_act_class === 'high_risk') && <ClassBadge value="high_risk" />}
          </dd>
        </dl>
        {soon && <p className="notice warn small">{t('vendors.expiring', { days: v.nearest_days_left, date: fmtDate(v.nearest_end) })}</p>}
        {v.contracts.length > 0 && (
          <div className="table-wrap">
            <table className="table">
              <thead><tr><th>{t('vendors.col.reference')}</th><th>{t('vendors.col.service')}</th><th>{t('vendors.col.end')}</th><th>{t('vendors.col.exit')}</th><th>{t('vendors.col.aiClauses')}</th><th>{t('vendors.col.cost')}</th></tr></thead>
              <tbody>
                {v.contracts.map((c) => (
                  <tr key={c.id}>
                    <td className="mono">{c.reference}</td>
                    <td>{c.service}</td>
                    <td className="nowrap">{fmtDate(c.end_date)}{c.days_left !== null && c.days_left <= 90 && <> <Badge tone="warn">{t('vendors.daysLeft', { count: c.days_left })}</Badge></>}</td>
                    <td>{c.has_exit_strategy ? <Badge tone="pass">{t('common.yes')}</Badge> : <Badge tone="fail">{t('common.no')}</Badge>}</td>
                    <td>{c.has_ai_clauses ? <Badge tone="pass">{t('common.yes')}</Badge> : <Badge tone="warn">{t('common.no')}</Badge>}</td>
                    <td className="nowrap">{fmtMoney(c.annual_cost, c.currency)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        {addContract && <ContractForm vendorId={v.id} onDone={() => setAddContract(false)} />}
      </div>
    </Card>
  )
}

function VendorForm({ onDone, dora }: { onDone: () => void; dora: boolean }) {
  const { t } = useTranslation()
  const [f, setF] = useState({ name: '', country: '', ict_service: '', criticality: 'standard', dora_register: dora, contact_email: '' })
  const save = useAction(() => api.post('/v1/vendors', { ...f, country: f.country || null, contact_email: f.contact_email || null }))
  return (
    <Card title={t('vendors.add')}>
      <form className="stack" onSubmit={(e) => { e.preventDefault(); save.mutate(undefined, { onSuccess: onDone }) }}>
        <div className="grid grid-2">
          <Field label={t('vendors.name')} htmlFor="v-name"><input id="v-name" type="text" required value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} /></Field>
          <Field label={t('vendors.country')} htmlFor="v-country" hint={t('vendors.countryHint')}><input id="v-country" type="text" maxLength={2} value={f.country} onChange={(e) => setF({ ...f, country: e.target.value.toUpperCase() })} /></Field>
          <Field label={t('vendors.service')} htmlFor="v-svc"><input id="v-svc" type="text" value={f.ict_service} onChange={(e) => setF({ ...f, ict_service: e.target.value })} /></Field>
          <Field label={t('vendors.criticality')} htmlFor="v-crit">
            <select id="v-crit" value={f.criticality} onChange={(e) => setF({ ...f, criticality: e.target.value })}>
              {['critical', 'important', 'standard'].map((c) => <option key={c} value={c}>{t(`enum.criticality.${c}`)}</option>)}
            </select>
          </Field>
          <Field label={t('vendors.contact')} htmlFor="v-mail"><input id="v-mail" type="email" value={f.contact_email} onChange={(e) => setF({ ...f, contact_email: e.target.value })} /></Field>
        </div>
        {dora && <label className="check"><input type="checkbox" checked={f.dora_register} onChange={(e) => setF({ ...f, dora_register: e.target.checked })} />{t('vendors.doraRegister')}</label>}
        <ErrorBox error={save.error} />
        <div className="row"><button className="btn" type="submit" disabled={save.isPending}>{t('common.save')}</button><button className="btn secondary" type="button" onClick={onDone}>{t('common.cancel')}</button></div>
      </form>
    </Card>
  )
}

function ContractForm({ vendorId, onDone }: { vendorId: string; onDone: () => void }) {
  const { t } = useTranslation()
  const [f, setF] = useState({ reference: '', service: '', start_date: '', end_date: '', notice_days: '', has_exit_strategy: false, has_ai_clauses: false, annual_cost: '', currency: 'PLN' })
  const save = useAction(() => api.post(`/v1/vendors/${vendorId}/contracts`, {
    ...f, start_date: f.start_date || null, end_date: f.end_date || null,
    notice_days: f.notice_days ? Number(f.notice_days) : null, annual_cost: f.annual_cost ? Number(f.annual_cost) : null,
  }))
  return (
    <form className="stack card" style={{ background: 'var(--color-surface-sunken)' }} onSubmit={(e) => { e.preventDefault(); save.mutate(undefined, { onSuccess: onDone }) }}>
      <h3>{t('vendors.addContract')}</h3>
      <div className="grid grid-3">
        <Field label={t('vendors.col.reference')} htmlFor={`c-ref-${vendorId}`}><input id={`c-ref-${vendorId}`} type="text" required value={f.reference} onChange={(e) => setF({ ...f, reference: e.target.value })} /></Field>
        <Field label={t('vendors.col.service')} htmlFor={`c-svc-${vendorId}`}><input id={`c-svc-${vendorId}`} type="text" required value={f.service} onChange={(e) => setF({ ...f, service: e.target.value })} /></Field>
        <Field label={t('vendors.col.cost')} htmlFor={`c-cost-${vendorId}`}><input id={`c-cost-${vendorId}`} type="number" min={0} value={f.annual_cost} onChange={(e) => setF({ ...f, annual_cost: e.target.value })} /></Field>
        <Field label={t('vendors.start')} htmlFor={`c-start-${vendorId}`}><input id={`c-start-${vendorId}`} type="date" value={f.start_date} onChange={(e) => setF({ ...f, start_date: e.target.value })} /></Field>
        <Field label={t('vendors.col.end')} htmlFor={`c-end-${vendorId}`}><input id={`c-end-${vendorId}`} type="date" value={f.end_date} onChange={(e) => setF({ ...f, end_date: e.target.value })} /></Field>
        <Field label={t('vendors.notice')} htmlFor={`c-notice-${vendorId}`}><input id={`c-notice-${vendorId}`} type="number" min={0} value={f.notice_days} onChange={(e) => setF({ ...f, notice_days: e.target.value })} /></Field>
      </div>
      <div className="row">
        <label className="check"><input type="checkbox" checked={f.has_exit_strategy} onChange={(e) => setF({ ...f, has_exit_strategy: e.target.checked })} />{t('vendors.col.exit')}</label>
        <label className="check"><input type="checkbox" checked={f.has_ai_clauses} onChange={(e) => setF({ ...f, has_ai_clauses: e.target.checked })} />{t('vendors.col.aiClauses')}</label>
      </div>
      <ErrorBox error={save.error} />
      <div className="row"><button className="btn small" type="submit" disabled={save.isPending}>{t('common.save')}</button><button className="btn secondary small" type="button" onClick={onDone}>{t('common.cancel')}</button></div>
    </form>
  )
}
