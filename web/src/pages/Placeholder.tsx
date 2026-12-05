import { useTranslation } from 'react-i18next'
import { Link } from 'react-router'
import { Card, PageHead } from '../components/ui'

/** Nieznany adres. */
export default function Placeholder() {
  const { t } = useTranslation()
  return (
    <>
      <PageHead title={t('placeholder.notFound')} />
      <Card><p>{t('placeholder.notFoundBody')}</p><p style={{ marginTop: 12 }}><Link to="/">{t('nav.dashboard')} →</Link></p></Card>
    </>
  )
}
