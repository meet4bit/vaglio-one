import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Link, useNavigate } from 'react-router'
import { Card, ClassBadge, Empty, ErrorBox, Loading, PageHead, Tabs, VerdictBadge } from '../components/ui'
import { api } from '../lib/api'
import { fmtDate } from '../lib/format'
import type { ValidationBrief } from '../lib/types'

type Filter = 'all' | 'open' | 'closed'

export default function Validations() {
  const { t } = useTranslation()
  const nav = useNavigate()
  const [filter, setFilter] = useState<Filter>('open')
  const q = useQuery({ queryKey: ['validations'], queryFn: () => api.get<ValidationBrief[]>('/v1/validations') })
  const items = (q.data ?? []).filter((v) => filter === 'all' || (filter === 'open' ? v.status !== 'closed' : v.status === 'closed'))
  return (
    <>
      <PageHead title={t('nav.validations')} lead={t('validations.lead')} />
      <Card>
        <Tabs<Filter> value={filter} onChange={setFilter} items={(['open', 'closed', 'all'] as Filter[]).map((k) => ({ key: k, label: t(`validations.filter.${k}`) }))} />
        <div style={{ marginTop: 14 }}>
          {q.isLoading ? <Loading /> : q.error ? <ErrorBox error={q.error} /> : items.length === 0 ? <Empty>{t('validations.empty')}</Empty> : (
            <div className="table-wrap">
              <table className="table">
                <thead>
                  <tr>
                    <th>{t('validations.col.ref')}</th><th>{t('validations.col.system')}</th><th>{t('validations.col.status')}</th>
                    <th>{t('validations.col.step')}</th><th>{t('validations.col.lead')}</th><th>{t('validations.col.due')}</th><th>{t('validations.col.verdict')}</th>
                  </tr>
                </thead>
                <tbody>
                  {items.map((v) => (
                    <tr key={v.id} className="clickable" onClick={() => nav(`/validations/${v.id}`)}>
                      <td><Link to={`/validations/${v.id}`} onClick={(e) => e.stopPropagation()}>{v.ref}</Link><div className="muted small">{t(`enum.validationKind.${v.kind}`)}</div></td>
                      <td>{v.system?.name}<div><ClassBadge value={v.system?.ai_act_class ?? 'minimal'} /></div></td>
                      <td>{t(`enum.validationStatus.${v.status}`)}</td>
                      <td className="nowrap">{t('validations.stepOf', { step: v.step })}</td>
                      <td className="small">{v.lead?.name ?? '—'}</td>
                      <td className="small">{fmtDate(v.due_date)}</td>
                      <td><VerdictBadge value={v.verdict} /></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      </Card>
    </>
  )
}
