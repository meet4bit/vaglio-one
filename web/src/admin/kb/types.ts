/**
 * Struktura poradników bazy wiedzy (/baza-wiedzy). Treść redaguje zespół w panelu (CMS,
 * api/app/kb.py sprawdza ten sam kształt). Na stronę trafia przy budowie landingu jako content.json.
 *
 * Teksty opisują aplikację w obecnej wersji. Funkcje zaplanowane oznaczamy wprost („w przygotowaniu”),
 * a przykłady opisują fikcyjną organizację.
 */

/** Zrzut ekranu modułu z web/public/media (nagrywa go repozytorium vaglio-demo: ./start.sh screens). */
export type ShotKey =
  | 'dashboard' | 'registry' | 'intake' | 'risks' | 'validation' | 'exceptions'
  | 'vendors' | 'impact' | 'changes' | 'monitoring' | 'incidents' | 'evidence'

/**
 * Wycinek ekranu do kroku w web/public/media/kb-<klucz>-<pl|en>.jpg (nagrywa go vaglio-demo:
 * e2e/shots/steps.spec.ts, ./start.sh screens). Nowy klucz wymaga nowego zrzutu w tym skrypcie.
 */
export type StepShotKey =
  | 'add-1' | 'add-2' | 'add-3' | 'add-4'
  | 'risk-1' | 'risk-2' | 'risk-3' | 'risk-4' | 'risk-5' | 'risk-6' | 'risk-7' | 'risk-8' | 'risk-9'
  | 'saas-1' | 'saas-2' | 'saas-3'

export type Block =
  | { p: string }
  /** Kroki do wykonania po kolei; `where` to miejsce w aplikacji (menu, przycisk), `shot` to zrzut do kroku. */
  | { steps: { title: string; body: string; where?: string; shot?: StepShotKey }[] }
  | { list: string[] }
  /** Ramka z uwagą; `warn` dla ograniczeń i rzeczy, których aplikacja jeszcze nie robi. */
  | { note: string; tone?: 'info' | 'warn' }
  | { table: { head: string[]; rows: string[][] } }
  | { shot: ShotKey; caption: string }

export type GuideSection = { id: string; title: string; blocks: Block[] }

export type KbFormat = 'blocks' | 'markdown'
export type KbGroup = 'start' | 'validation' | 'oversight' | 'cases'
export const KB_GROUPS: readonly KbGroup[] = ['start', 'validation', 'oversight', 'cases']

export type Guide = {
  /** Ostatni człon adresu: /baza-wiedzy/<slug>, /en/knowledge-base/<slug>. */
  slug: string
  /** Etykieta w okruszkach i na liście poradników. */
  short: string
  h1: string
  /** <title> do 60 znaków, fraza na początku. */
  metaTitle: string
  /** Opis do 160 znaków (meta description i lista poradników). */
  description: string
  lead: string
  /** Dla kogo jest poradnik (role w VAGLIO). */
  audience: string
  minutes: number
  /** Format treści wybrany przez redaktora: bloki (`sections`) albo Markdown (`markdown`, bez surowego HTML). */
  format: KbFormat
  sections: GuideSection[]
  markdown: string
}

export type KbArticle = { key: string; group: KbGroup; position: number; publishedAt?: string; pl: Guide; en: Guide }
/** Opublikowana treść (GET /api/public/kb, kb/content.json). */
export type KbContent = { version: 1; articles: KbArticle[]; redirects: { lang: 'pl' | 'en'; from: string; key: string }[] }
