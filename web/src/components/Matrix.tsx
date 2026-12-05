import { useTranslation } from 'react-i18next'

/** Ponad apetytem: czerwony; powyżej połowy apetytu: żółty; reszta: zielony. */
export function level(score: number, appetite: number) {
  if (score > appetite) return 'high'
  if (score > appetite / 2) return 'mid'
  return 'low'
}

/** Macierz 5×5: wiersze = wpływ (5 u góry), kolumny = prawdopodobieństwo. Liczby = ryzyka w komórce. */
export function RiskMatrix({ points, appetite, selected, onSelect }: {
  points: [number, number][]
  appetite: number
  selected?: [number, number] | null
  onSelect?: (cell: [number, number] | null) => void
}) {
  const { t } = useTranslation()
  const count = (l: number, i: number) => points.filter(([pl, pi]) => pl === l && pi === i).length
  return (
    <div>
      <div className="matrix" role="grid" aria-label={t('risks.matrixAria')}>
        {[5, 4, 3, 2, 1].map((impact) => (
          <div key={impact} style={{ display: 'contents' }} role="row">
            <div className="axis" aria-hidden>{impact}</div>
            {[1, 2, 3, 4, 5].map((lik) => {
              const n = count(lik, impact)
              const isSel = selected && selected[0] === lik && selected[1] === impact
              return (
                <button
                  key={lik}
                  role="gridcell"
                  className={`cell ${level(lik * impact, appetite)}${isSel ? ' selected' : ''}${n ? '' : ' empty-cell'}`}
                  aria-label={t('risks.cellAria', { l: lik, i: impact, count: n })}
                  aria-pressed={!!isSel}
                  onClick={() => onSelect?.(isSel ? null : [lik, impact])}
                >
                  {n ? <span className="n">{n}</span> : <span aria-hidden>·</span>}
                </button>
              )
            })}
          </div>
        ))}
        <div />
        {[1, 2, 3, 4, 5].map((l) => <div key={l} className="axis" aria-hidden>{l}</div>)}
      </div>
      <div className="row between muted small" style={{ marginTop: 6 }}>
        <span>↑ {t('risks.impact')}</span>
        <span>{t('risks.likelihood')} →</span>
      </div>
    </div>
  )
}

/** Wybór wartości 1–5 dla prawdopodobieństwa i wpływu. */
export function ScorePicker({ label, value, onChange, id }: { label: string; value: number; onChange: (v: number) => void; id: string }) {
  return (
    <div className="field">
      <span className="label" id={id}>{label}</span>
      <div className="score-picker" role="radiogroup" aria-labelledby={id}>
        {[1, 2, 3, 4, 5].map((v) => (
          <button key={v} type="button" role="radio" aria-checked={value === v} className={`btn small ${value === v ? '' : 'secondary'}`} onClick={() => onChange(v)}>{v}</button>
        ))}
      </div>
    </div>
  )
}
