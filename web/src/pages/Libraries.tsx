import { useTranslation } from 'react-i18next'
import { Card, Loading, PageHead } from '../components/ui'
import { fmtPct } from '../lib/format'
import { useCatalog } from '../lib/hooks'

export default function Libraries() {
  const { t } = useTranslation()
  const { data: c } = useCatalog()
  if (!c) return <Loading />
  return (
    <>
      <PageHead title={t('nav.libraries')} lead={t('libraries.lead')} />
      <Card title={t('libraries.metrics', { count: c.metric_templates.length })}>
        <div className="table-wrap">
          <table className="table">
            <thead><tr><th>{t('validation.col.metric')}</th><th>{t('validation.col.card')}</th><th>{t('validation.direction')}</th><th>{t('libraries.defaultThreshold')}</th><th>{t('validation.col.n')}</th><th>{t('validation.col.method')}</th></tr></thead>
            <tbody>
              {c.metric_templates.map((m) => (
                <tr key={m.code}>
                  <td><strong>{t(`metric.${m.code}.name`)}</strong><div className="muted small">{t(`metric.${m.code}.plain`)}</div></td>
                  <td className="small">{t(`card.${m.card}`)}</td>
                  <td className="small">{t(`enum.direction.${m.direction}`)}</td>
                  <td>{m.direction === 'zero' ? t('validation.zeroEvents') : fmtPct(m.threshold)}</td>
                  <td>{m.n}</td>
                  <td className="small">{t(`enum.method.${m.method}`)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>
      <div className="grid grid-2">
        <Card title={t('libraries.cards')}>
          <ul className="plain">{c.trust_cards.map((k) => <li key={k}>{t(`card.${k}`)}</li>)}</ul>
        </Card>
        <Card title={t('libraries.annex')}>
          <ul className="plain">{c.annex_areas.map((k) => <li key={k}>{t(`annex.${k}`)}</li>)}</ul>
        </Card>
      </div>
      <Card title={t('libraries.restricted')}><p className="muted">{t('libraries.restrictedSoon')}</p></Card>
    </>
  )
}
