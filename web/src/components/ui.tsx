import type { ReactNode } from 'react'
import { useTranslation } from 'react-i18next'
import { ApiError } from '../lib/api'
import type { MetricResult, PlanMetric } from '../lib/types'

const CLASS_TONE: Record<string, string> = { prohibited: 'fail', high_risk: 'peach', limited: 'info', minimal: 'pass', out_of_scope: '' }
const LIFECYCLE_TONE: Record<string, string> = { production: 'pass', approved: 'pass', in_validation: 'info', suspended: 'fail', registered: '', retired: '' }
const OUTCOME_TONE: Record<string, string> = { pass: 'pass', warn: 'warn', fail: 'fail' }
const SEVERITY_TONE: Record<string, string> = { critical: 'fail', high: 'fail', medium: 'warn', low: '' }
const VERDICT_TONE: Record<string, string> = { go: 'pass', conditional: 'warn', no_go: 'fail' }

export function Badge({ tone = '', children, title }: { tone?: string; children: ReactNode; title?: string }) {
  return <span className={`badge ${tone}`} title={title}>{children}</span>
}

export function ClassBadge({ value }: { value: string }) {
  const { t } = useTranslation()
  return <Badge tone={CLASS_TONE[value]}>{t(`enum.aiClass.${value}`)}</Badge>
}
export function LifecycleBadge({ value }: { value: string }) {
  const { t } = useTranslation()
  return <Badge tone={LIFECYCLE_TONE[value]}>{t(`enum.lifecycle.${value}`)}</Badge>
}
export function OutcomeBadge({ value }: { value: string }) {
  const { t } = useTranslation()
  return <Badge tone={OUTCOME_TONE[value]}><span className="dot" aria-hidden />{t(`enum.outcome.${value}`)}</Badge>
}
export function SeverityBadge({ value }: { value: string }) {
  const { t } = useTranslation()
  return <Badge tone={SEVERITY_TONE[value]}>{t(`enum.severity.${value}`)}</Badge>
}
export function VerdictBadge({ value }: { value: string | null }) {
  const { t } = useTranslation()
  if (!value) return <span className="muted">—</span>
  return <Badge tone={VERDICT_TONE[value]}>{t(`enum.verdict.${value}`)}</Badge>
}

export function Loading() {
  const { t } = useTranslation()
  return <div className="row muted" role="status"><div className="spinner" aria-hidden />{t('common.loading')}</div>
}

export function ErrorBox({ error }: { error: unknown }) {
  const { t } = useTranslation()
  if (!error) return null
  const code = error instanceof ApiError ? error.code : 'generic'
  const params = error instanceof ApiError ? (error.params as Record<string, string>) : {}
  const extra = params.suggested ? { suggested: t(`enum.verdict.${params.suggested}`) } : {}
  return <div className="notice fail" role="alert">{t(`errors.${code}`, { defaultValue: t('errors.generic'), ...params, ...extra })}</div>
}

export function PageHead({ title, lead, crumbs, actions }: { title: ReactNode; lead?: ReactNode; crumbs?: ReactNode; actions?: ReactNode }) {
  return (
    <div className="page-head">
      <div>
        {crumbs && <nav className="crumbs" aria-label="breadcrumb">{crumbs}</nav>}
        <h1>{title}</h1>
        {lead && <p className="lead">{lead}</p>}
      </div>
      {actions && <div className="row">{actions}</div>}
    </div>
  )
}

export function Card({ title, actions, children, className = '' }: { title?: ReactNode; actions?: ReactNode; children: ReactNode; className?: string }) {
  return (
    <section className={`card ${className}`}>
      {(title || actions) && (
        <div className="card-head">
          {title && <h2>{title}</h2>}
          {actions && <div className="row">{actions}</div>}
        </div>
      )}
      {children}
    </section>
  )
}

export function Tabs<T extends string>({ value, onChange, items }: { value: T; onChange: (v: T) => void; items: { key: T; label: ReactNode }[] }) {
  return (
    <div className="tabs" role="tablist">
      {items.map((it) => (
        <button key={it.key} role="tab" className="tab" aria-selected={value === it.key} onClick={() => onChange(it.key)}>
          {it.label}
        </button>
      ))}
    </div>
  )
}

/** Ścieżka walidacji: plan → testy → wyniki → decyzja */
export function Stepper({ step, closed }: { step: number; closed?: boolean }) {
  const { t } = useTranslation()
  const steps = ['plan', 'testing', 'results', 'decision']
  return (
    <ol className="stepper" aria-label={t('validation.path')} style={{ listStyle: 'none', padding: 0, margin: 0 }}>
      {steps.map((s, i) => {
        const n = i + 1
        const state = closed || n < step ? 'done' : n === step ? 'current' : ''
        return (
          <li key={s} className={`step ${state}`}>
            <strong>{n}. {t(`validation.steps.${s}`)}</strong>
            <span className="muted small">{t(`validation.stepState.${state || 'todo'}`)}</span>
          </li>
        )
      })}
    </ol>
  )
}

export function Field({ label, hint, children, htmlFor }: { label: ReactNode; hint?: ReactNode; children: ReactNode; htmlFor?: string }) {
  return (
    <div className="field">
      <label htmlFor={htmlFor}>{label}</label>
      {children}
      {hint && <span className="hint">{hint}</span>}
    </div>
  )
}

/** Nazwa metryki: szablon z biblioteki (tłumaczony) albo nazwa własna. */
export function useMetricName() {
  const { t } = useTranslation()
  return (m: Pick<PlanMetric, 'template_code' | 'custom_name'> | { code?: string | null; name?: string | null }) => {
    const code = 'template_code' in m ? m.template_code : m.code
    const name = 'custom_name' in m ? m.custom_name : m.name
    return code ? t(`metric.${code}.name`) : (name ?? '—')
  }
}

/** Przedział ufności na osi 0–100% z zaznaczonym progiem. */
export function CiBar({ result, threshold, direction }: { result: MetricResult; threshold?: number; direction: string }) {
  const { t } = useTranslation()
  // Dla małych odsetków (np. odsetek błędów) powiększamy oś, żeby przedział był czytelny
  const max = direction === 'higher' ? 1 : Math.min(1, Math.max(0.1, (threshold ?? 0) * 2.5, result.ci_high * 1.3))
  const min = direction === 'higher' ? Math.max(0, Math.min(result.ci_low, threshold ?? 1) - 0.1) : 0
  const pos = (v: number) => `${((Math.min(Math.max(v, min), max) - min) / (max - min)) * 100}%`
  return (
    <div className="ci" role="img" aria-label={t('validation.ciAria', { low: result.ci_low.toFixed(3), high: result.ci_high.toFixed(3), thr: threshold ?? '—' })}>
      <div className="ci-band" style={{ left: pos(result.ci_low), width: `calc(${pos(result.ci_high)} - ${pos(result.ci_low)})`, minWidth: 3 }} />
      <div className="ci-est" style={{ left: pos(result.estimate) }} />
      {threshold !== undefined && direction !== 'zero' && <div className="ci-thr" style={{ left: pos(threshold) }} title={t('validation.threshold')} />}
    </div>
  )
}

export function Empty({ children }: { children: ReactNode }) {
  return <div className="empty">{children}</div>
}
