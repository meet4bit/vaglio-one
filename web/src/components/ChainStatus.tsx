import { useTranslation } from 'react-i18next'
import { fmtDateTime } from '../lib/format'
import type { ChainCheck } from '../lib/types'

/** Stan łańcucha skrótów: spójność w bazie i zgodność z kotwicami zapisanymi poza bazą. */
export function ChainStatus({ data, validText, brokenText }: { data: ChainCheck; validText: string; brokenText: string }) {
  const { t } = useTranslation()
  const { anchors } = data
  return (
    <div className={`notice small ${data.valid ? 'pass' : 'fail'}`}>
      <p>{data.chain_valid ? validText : brokenText}</p>
      {anchors.problems.length > 0 ? (
        <ul className="plain" style={{ marginTop: 6 }}>
          {anchors.problems.map((p, i) => <li key={i}>{t(`chain.problem.${p.code}`, { last: p.last ?? '—' })}</li>)}
        </ul>
      ) : anchors.latest ? (
        <p>{t('chain.anchored', { count: anchors.count, at: fmtDateTime(anchors.latest.at) })}</p>
      ) : (
        <p>{t('chain.noAnchors')}</p>
      )}
      {!!anchors.unanchored && <p className="muted">{t('chain.unanchored', { count: anchors.unanchored })}</p>}
    </div>
  )
}
