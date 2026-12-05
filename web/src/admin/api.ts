/**
 * Klient API panelu (/api/platform/*, api/app/platform_api.py).
 * Dwie warstwy uwierzytelnienia: Cloudflare Access (ciasteczko CF_Authorization, nagłówek JWT dodaje Cloudflare)
 * i konto Firebase z rolą vaglio-admin zalogowane z TOTP (token w nagłówku Authorization).
 * Nagłówek X-Vaglio-Admin jest wymagany przy zapisie: chroni przed żądaniami z innych stron (CSRF).
 */
import { idToken } from '../lib/auth'

export class PlatformError extends Error {
  constructor(public status: number, public code: string, public params: Record<string, unknown> = {}) {
    super(code)
  }
}

async function request<T>(method: string, path: string, body?: unknown): Promise<T> {
  const token = await idToken()
  const res = await fetch(`/api/platform${path}`, {
    method,
    credentials: 'same-origin',
    headers: {
      'X-Vaglio-Admin': '1',
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
      ...(body !== undefined ? { 'Content-Type': 'application/json' } : {}),
    },
    body: body !== undefined ? JSON.stringify(body) : undefined,
  })
  // Sesja Access wygasła: Cloudflare odpowiada przekierowaniem albo stroną logowania
  if (res.redirected || res.type === 'opaqueredirect' || !(res.headers.get('content-type') ?? '').includes('json')) {
    if (res.status === 401 || res.status === 403 || res.redirected) window.location.reload()
    throw new PlatformError(res.status, 'access_required')
  }
  const data = await res.json().catch(() => ({}))
  if (!res.ok) throw new PlatformError(res.status, data?.detail?.code ?? 'generic', data?.detail?.params ?? {})
  return data as T
}

export const papi = {
  get: <T>(p: string) => request<T>('GET', p),
  post: <T>(p: string, body: unknown = {}) => request<T>('POST', p, body),
  patch: <T>(p: string, body: unknown) => request<T>('PATCH', p, body),
  put: <T>(p: string, body: unknown) => request<T>('PUT', p, body),
  del: <T>(p: string) => request<T>('DELETE', p),
}

export type LicenseState = {
  status: 'active' | 'grace' | 'suspended' | 'restricted'
  ends_at: string | null
  grace_until: string | null
  restricted_from: string | null
  days_left: number | null
}
export type TenantRow = {
  id: string; name: string; slug: string; sector: string; nip: string | null; created_at: string | null; onboarded: boolean
  people: number; admins: number; license: LicenseState; last_activity: string | null
  legal: LegalRow
}
/** Akceptacja Regulaminu (terms) i Umowy powierzenia (dpa) przez administratora klienta; panel tylko czyta */
export type LegalRow = {
  accepted: Partial<Record<'terms' | 'dpa', { version: string; at: string; by: string }>>
  current: Partial<Record<'terms' | 'dpa', string>>
  pending: ('terms' | 'dpa')[]
}
export type LicenseRow = { id: string; plan: string; starts_at: string; ends_at: string; created_by: string; note: string | null; created_at: string | null }
export type AdminRow = { id: string; name: string; email: string; active: boolean; role: string }
export type TenantDetail = Omit<TenantRow, 'admins' | 'last_activity'> & {
  licenses: LicenseRow[]; admins: AdminRow[]; notices: { kind: string; sent_at: string; recipients: number }[]
}
export type AuditRow = { id: number; at: string; actor: string; action: string; tenant: string | null; details: Record<string, unknown> }

export const ERRORS: Record<string, string> = {
  generic: 'Coś poszło nie tak. Spróbuj ponownie.',
  access_required: 'Sesja wygasła. Odśwież stronę i zaloguj się ponownie.',
  access_invalid: 'Sesja Cloudflare Access jest nieważna. Odśwież stronę.',
  access_denied: 'Ten adres nie ma dostępu do panelu.',
  access_not_configured: 'Panel nie ma konfiguracji Cloudflare Access (ACCESS_AUD).',
  auth_required: 'Zaloguj się kontem panelu.',
  auth_invalid: 'Sesja panelu wygasła. Zaloguj się ponownie.',
  platform_role_required: 'To konto nie ma roli vaglio-admin. Konta panelu zakłada zespół VAGLIO na serwerze (python -m app.platform_admins add).',
  identity_mismatch: 'Konto panelu musi mieć ten sam adres, którym zalogowano się do Cloudflare Access.',
  mfa_required: 'Panel wymaga logowania z kodem z aplikacji uwierzytelniającej (TOTP).',
  csrf_rejected: 'Żądanie odrzucone (nagłówek panelu lub Origin).',
  invalid_organisation: 'Sprawdź nazwę, identyfikator (małe litery, cyfry, myślniki, 3–80 znaków) i sektor.',
  slug_taken: 'Organizacja o tym identyfikatorze już istnieje.',
  email_taken: 'Ten adres e-mail ma już konto w VAGLIO (w tej albo innej organizacji).',
  invalid_email: 'Adres e-mail jest nieprawidłowy.',
  invalid_name: 'Podaj imię i nazwisko (2–200 znaków).',
  license_period_invalid: 'Koniec licencji musi być w przyszłości i po jej początku.',
  accounts_unavailable: 'Zakładanie kont jest niedostępne (brak Firebase Admin).',
  not_found: 'Nie znaleziono.',
  invalid_nip: 'NIP jest nieprawidłowy: 10 cyfr z poprawną sumą kontrolną (spacje, myślniki i prefiks PL są dozwolone).',
  export_no_space: 'Na serwerze brakuje miejsca na dysku na plik eksportu. Zgłoś to CTO: trzeba zwolnić miejsce albo powiększyć dysk.',
  export_failed: 'Eksport się nie udał. Próba jest zapisana w dzienniku panelu; spróbuj ponownie.',
  export_format_invalid: 'Nieznany format eksportu.',
  kb_invalid: 'Treść ma nieprawidłowy kształt albo przekracza limit długości pola.',
  kb_too_large: 'Artykuł jest za duży (limit ok. 400 KB treści w obu językach).',
  kb_incomplete: 'Przed publikacją uzupełnij wszystkie pola i treść w obu językach.',
  kb_slug_invalid: 'Adres (slug) może mieć tylko małe litery, cyfry i pojedyncze myślniki, co najmniej 3 znaki.',
  kb_section_id_invalid: 'Identyfikator sekcji: małe litery, cyfry i myślniki, bez powtórzeń w artykule.',
  kb_slug_taken: 'Ten adres ma już inny artykuł (opublikowany, ukryty albo w wersji roboczej).',
  kb_conflict: 'Ktoś inny zmienił ten artykuł w międzyczasie.',
  kb_not_published: 'Artykuł nie jest opublikowany.',
  kb_delete_published: 'Opublikowanego artykułu nie można usunąć. Możesz go ukryć.',
  team_address_forbidden: 'Adres zespołu VAGLIO nie może dostać roli w organizacji klienta. Konto testowe zakłada się z wiersza poleceń na serwerze.',
}
export const errorText = (e: unknown) => ERRORS[e instanceof PlatformError ? e.code : 'generic'] ?? ERRORS.generic

export const STATUS: Record<LicenseState['status'], { label: string; tone: string }> = {
  active: { label: 'Aktywna', tone: 'pass' },
  grace: { label: 'Karencja', tone: 'warn' },
  suspended: { label: 'Zawieszona (odczyt)', tone: 'warn' },
  restricted: { label: 'Ograniczona', tone: 'fail' },
}
export const SECTORS: Record<string, string> = { bank: 'Bank', financial: 'Inna instytucja finansowa', other: 'Inna organizacja' }
export const NOTICES: Record<string, string> = {
  before_30: '30 dni przed końcem', before_14: '14 dni przed końcem', before_7: '7 dni przed końcem',
  before_1: 'Dzień przed końcem', ended: 'Koniec licencji', suspend_7: '7 dni przed zawieszeniem',
  suspended: 'Zawieszenie', restrict_14: '14 dni przed ograniczeniem', restricted: 'Ograniczenie',
}
export const ACTIONS: Record<string, string> = {
  'tenant.create': 'Nowa organizacja', 'tenant.update': 'Zmiana danych organizacji', 'tenant.admin_invite': 'Zaproszenie administratora',
  'tenant.admin_promote': 'Nadanie roli administratora', 'tenant.admin_resend': 'Ponowne zaproszenie', 'license.add': 'Licencja',
  'platform_admin.invite': 'Konto panelu (vaglio-admin)', 'platform_admin.disable': 'Wyłączenie konta panelu',
  'tenant.data_export': 'Eksport danych organizacji', 'tenant.data_export_done': 'Eksport danych: plik gotowy',
  'tenant.data_export_failed': 'Eksport danych: błąd',
  'kb.create': 'Baza wiedzy: nowy artykuł', 'kb.save': 'Baza wiedzy: zapis wersji roboczej',
  'kb.publish': 'Baza wiedzy: publikacja', 'kb.unpublish': 'Baza wiedzy: ukrycie artykułu',
  'kb.discard': 'Baza wiedzy: odrzucenie zmian', 'kb.restore': 'Baza wiedzy: przywrócenie wersji z historii',
  'kb.delete': 'Baza wiedzy: usunięcie szkicu',
}

/** NIP w zapisie 123-456-78-90 */
export const fmtNip = (nip: string | null | undefined) =>
  nip ? `${nip.slice(0, 3)}-${nip.slice(3, 6)}-${nip.slice(6, 8)}-${nip.slice(8)}` : '—'
export const fmtDate = (iso: string | null | undefined) => (iso ? new Date(iso).toLocaleDateString('pl-PL') : '—')
export const fmtDateTime = (iso: string | null | undefined) =>
  iso ? new Date(iso).toLocaleString('pl-PL', { dateStyle: 'short', timeStyle: 'short' }) : '—'
/** Data z pola <input type="date"> jako koniec dnia w Polsce (23:59 czasu lokalnego przeglądarki) */
export const endOfDay = (d: string) => new Date(`${d}T23:59:00`).toISOString()
export const plusYears = (from: Date, years: number) => {
  const d = new Date(from)
  d.setFullYear(d.getFullYear() + years)
  return d.toISOString().slice(0, 10)
}

// --- Baza wiedzy (CMS) ---------------------------------------------------------------------------------

type KbGroup = import('./kb/types').KbGroup
export type KbStatus = 'draft' | 'published' | 'hidden'
type KbSummary = Record<'pl' | 'en', { h1: string; slug: string; format: 'blocks' | 'markdown' }>
export type KbListRow = {
  id: string; key: string; status: KbStatus; version: number; group: KbGroup; position: number
  draft: KbSummary; published: KbSummary | null; changed: boolean
  published_at: string | null; updated_at: string; updated_by: string
}
export type KbContentDoc = { group: KbGroup; position: number; pl: import('./kb/types').Guide; en: import('./kb/types').Guide }
export type KbFull = Omit<KbListRow, 'draft' | 'published'> & {
  draft: KbContentDoc; published: KbContentDoc | null; created_at: string; created_by: string
  revisions: { id: number; published_at: string; published_by: string }[]
}
export const KB_STATUS: Record<KbStatus, { label: string; tone: string }> = {
  draft: { label: 'Szkic', tone: 'info' },
  published: { label: 'Opublikowany', tone: 'pass' },
  hidden: { label: 'Ukryty', tone: 'warn' },
}
export const KB_GROUP_LABEL: Record<KbGroup, string> = {
  start: 'Pierwsze kroki', validation: 'Ocena i walidacja', oversight: 'Nadzór i zgodność', cases: 'Incydenty i wnioski',
}
export const KB_FIELD_LABEL: Record<string, string> = {
  slug: 'adres (slug)', short: 'etykieta w okruszkach', h1: 'tytuł (H1)', metaTitle: 'tytuł strony (SEO)',
  description: 'opis (SEO)', lead: 'wstęp', audience: 'dla kogo', markdown: 'treść', sections: 'treść',
}
/** Komunikat błędu CMS z parametrami (język, pole, sekcja). */
export function kbErrorText(e: unknown): string {
  if (!(e instanceof PlatformError)) return errorText(e)
  const p = e.params as { lang?: string; field?: string; section?: number; by?: string; at?: string }
  const where = [p.lang && `wersja ${p.lang.toUpperCase()}`, p.field && (KB_FIELD_LABEL[p.field] ?? p.field), p.section && `sekcja ${p.section}`]
    .filter(Boolean).join(', ')
  if (e.code === 'kb_conflict' && p.by) return `${ERRORS.kb_conflict} Ostatni zapis: ${p.by}, ${fmtDateTime(p.at)}.`
  return `${errorText(e)}${where ? ` (${where})` : ''}`
}
