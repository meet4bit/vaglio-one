import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Link, useNavigate } from 'react-router'
import { level } from '../components/Matrix'
import { Badge, Card, Empty, ErrorBox, Loading, PageHead, Tabs } from '../components/ui'
import { api } from '../lib/api'
import { fmtDate } from '../lib/format'
import { useMe } from '../lib/hooks'
import type { PolicyException, Risk } from '../lib/types'

type Tab = 'deviations' | 'acceptances'

export const EX_STATUS_TONE: Record<string, string> = {
  requested: 'info', partially_approved: 'warn', approved: 'pass', rejected: 'fail', revoked: '', expired: 'fail',
}

export function SlotChips({ e }: { e: PolicyException }) {
  const { t } = useTranslation()
  return (
    <div className="row" style={{ gap: 4 }}>
      {(['risk', 'security'] as const).map((slot) => {
        const d = e.decisions.find((x) => x.slot === slot)
        const tone = !d ? '' : d.decision === 'approve' ? 'pass' : 'fail'
        return (
          <Badge key={slot} tone={tone} title={d?.person?.name}>
            {t(`exception.slot.${slot}`)}: {d ? t(`exception.decision.${d.decision}`) : t('exception.waiting')}
          </Badge>
        )
      })}
    </div>
  )
}

export function ValidityBadge({ e }: { e: PolicyException }) {
  const { t } = useTranslation()
  if (e.status === 'expired') return <Badge tone="fail">{t('exception.expiredOn', { date: fmtDate(e.valid_until) })}</Badge>
  if (e.status === 'approved' && e.days_left <= 14) return <Badge tone="warn">{t('exception.daysLeft', { count: e.days_left })}</Badge>
  return <span className="small">{fmtDate(e.valid_until)}</span>
}

export default function Exceptions() {
  const { t } = useTranslation()
  const { data: me } = useMe()
  const [tab, setTab] = useState<Tab>('deviations')
  return (
    <>
      <PageHead
        title={t('nav.exceptions')}
        lead={t('exceptions.lead')}
        actions={me?.can.request_exception && <Link className="btn" to="/exceptions/new">+ {t('exceptions.new')}</Link>}
      />
      <p className="notice small">{t('exceptions.acceptanceNote')}</p>
      <Tabs<Tab> value={tab} onChange={setTab} items={[
        { key: 'deviations', label: t('exceptions.tab.deviations') },
        { key: 'acceptances', label: t('exceptions.tab.acceptances') },
      ]} />
      {tab === 'deviations' ? <Deviations /> : <Acceptances />}
    </>
  )
}

function Deviations() {
  const { t } = useTranslation()
  const nav = useNavigate()
  const [status, setStatus] = useState('')
  const q = useQuery({ queryKey: ['exceptions'], queryFn: () => api.get<PolicyException[]>('/v1/exceptions') })
  if (q.isLoading) return <Loading />
  if (q.error) return <ErrorBox error={q.error} />
  const items = q.data!.filter((e) => !status || e.status === status)
  return (
    <Card
      title={t('exceptions.deviations', { count: items.length })}
      actions={
        <select aria-label={t('exceptions.col.status')} value={status} onChange={(e) => setStatus(e.target.value)} style={{ maxWidth: 240 }}>
          <option value="">{t('exceptions.allStatuses')}</option>
          {Object.keys(EX_STATUS_TONE).map((s) => <option key={s} value={s}>{t(`enum.exceptionStatus.${s}`)}</option>)}
        </select>
      }
    >
      {items.length === 0 ? <Empty>{t('exceptions.empty')}</Empty> : (
        <div className="table-wrap">
          <table className="table">
            <thead>
              <tr>
                <th>{t('exceptions.col.ref')}</th><th style={{ minWidth: 240 }}>{t('exceptions.col.title')}</th><th>{t('exceptions.col.kind')}</th>
                <th>{t('exceptions.col.status')}</th><th>{t('exceptions.col.decisions')}</th><th>{t('exceptions.col.until')}</th>
              </tr>
            </thead>
            <tbody>
              {items.map((e) => (
                <tr key={e.id} className="clickable" onClick={() => nav(`/exceptions/${e.id}`)}>
                  <td><Link to={`/exceptions/${e.id}`} onClick={(ev) => ev.stopPropagation()}>{e.ref}</Link></td>
                  <td>{e.title}<div className="muted small">{e.system.name} · {e.requested_by?.name}</div></td>
                  <td className="small">{t(`enum.exceptionKind.${e.kind}`)}</td>
                  <td><Badge tone={EX_STATUS_TONE[e.status]}>{t(`enum.exceptionStatus.${e.status}`)}</Badge></td>
                  <td><SlotChips e={e} /></td>
                  <td className="nowrap"><ValidityBadge e={e} /></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </Card>
  )
}

function Acceptances() {
  const { t } = useTranslation()
  const nav = useNavigate()
  const q = useQuery({ queryKey: ['risks'], queryFn: () => api.get<{ appetite: number; items: Risk[] }>('/v1/risks') })
  if (q.isLoading) return <Loading />
  if (q.error) return <ErrorBox error={q.error} />
  const { appetite, items } = q.data!
  const rows = items.filter((r) => r.status === 'accepted' || (r.status === 'assessed' && r.acceptance_requested_by))
  const state = (r: Risk) => r.status !== 'accepted' ? 'requested' : r.alerts.includes('acceptance_expired') ? 'expired' : 'active'
  const tone: Record<string, string> = { requested: 'info', expired: 'fail', active: 'pass' }
  return (
    <Card title={t('exceptions.acceptances', { count: rows.length })}>
      <p className="muted small" style={{ marginBottom: 12 }}>{t('exceptions.acceptancesLead')}</p>
      {rows.length === 0 ? <Empty>{t('exceptions.emptyAcceptances')}</Empty> : (
        <div className="table-wrap">
          <table className="table">
            <thead>
              <tr><th>{t('risks.col.ref')}</th><th>{t('risks.col.title')}</th><th>{t('risks.col.residual')}</th><th>{t('exceptions.col.acceptedBy')}</th><th>{t('exceptions.col.until')}</th><th>{t('exceptions.col.status')}</th></tr>
            </thead>
            <tbody>
              {rows.map((r) => {
                const [l, i] = r.residual
                const s = state(r)
                return (
                  <tr key={r.id} className="clickable" onClick={() => nav(`/risks/${r.id}`)}>
                    <td><Link to={`/risks/${r.id}`} onClick={(ev) => ev.stopPropagation()}>{r.ref}</Link></td>
                    <td>{r.title}<div className="muted small">{r.system?.name ?? t('risks.noSystem')}</div></td>
                    <td><span className={`badge ${{ low: 'pass', mid: 'warn', high: 'fail' }[level(l * i, appetite)]}`}>{l * i}</span></td>
                    <td className="small">{r.accepted_by?.name ?? '—'}</td>
                    <td className="small">{fmtDate(r.acceptance_until)}</td>
                    <td><Badge tone={tone[s]}>{t(`exceptions.acceptanceState.${s}`)}</Badge></td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>
      )}
    </Card>
  )
}
