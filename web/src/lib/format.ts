import i18n from './i18n'

const lang = () => i18n.resolvedLanguage ?? 'pl'

export function fmtDate(value?: string | null): string {
  if (!value) return '—'
  return new Intl.DateTimeFormat(lang(), { day: '2-digit', month: '2-digit', year: 'numeric' }).format(new Date(value))
}

export function fmtDateTime(value?: string | null): string {
  if (!value) return '—'
  return new Intl.DateTimeFormat(lang(), { dateStyle: 'short', timeStyle: 'short' }).format(new Date(value))
}

export function fmtPct(value?: number | null, digits = 1): string {
  if (value === null || value === undefined) return '—'
  return new Intl.NumberFormat(lang(), { style: 'percent', minimumFractionDigits: digits, maximumFractionDigits: digits }).format(value)
}

export function fmtNum(value?: number | null): string {
  if (value === null || value === undefined) return '—'
  return new Intl.NumberFormat(lang()).format(value)
}

export function fmtMoney(value?: number | null, currency = 'PLN'): string {
  if (value === null || value === undefined) return '—'
  return new Intl.NumberFormat(lang(), { style: 'currency', currency, maximumFractionDigits: 0 }).format(value)
}

export function shortHash(h?: string | null): string {
  return h ? `${h.slice(0, 8)}…${h.slice(-4)}` : '—'
}
