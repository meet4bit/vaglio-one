/**
 * Markdown w poradnikach bazy wiedzy (format „markdown” w CMS). Parser markdown-it z `html: false`:
 * surowy HTML zostaje zwykłym tekstem, a niebezpieczne adresy (javascript:, vbscript:, file:, data:) odrzuca
 * validateLink. Nie składamy HTML z tekstu: tokeny zamienia na elementy Reacta GuideBody.tsx, który dodatkowo
 * dopuszcza tylko adresy http(s), mailto, względne i kotwice.
 *
 * Konwencje (te same w konwersji bloki ↔ Markdown, admin/kbConvert.ts):
 *   ## Tytuł sekcji {#id}        sekcja ze spisu treści; {#id} opcjonalnie, inaczej id z tytułu
 *   > [!NOTE] / > [!WARNING]     ramka z uwagą (info / ograniczenie)
 *   ![podpis](shot:registry)     zrzut modułu z web/public/media; ![…](step:add-1) wycinek ekranu do kroku
 */
import MarkdownIt from 'markdown-it'
import type Token from 'markdown-it/lib/token.mjs'
import type { ShotKey, StepShotKey } from './types'

export const md = new MarkdownIt('commonmark', { html: false, linkify: false, typographer: false })
  .enable(['table', 'strikethrough'])

export const SHOT_KEYS: readonly ShotKey[] = ['dashboard', 'registry', 'intake', 'risks', 'validation', 'exceptions',
  'vendors', 'impact', 'changes', 'monitoring', 'incidents', 'evidence']
export const STEP_SHOT_KEYS: readonly StepShotKey[] = ['add-1', 'add-2', 'add-3', 'add-4', 'risk-1', 'risk-2', 'risk-3',
  'risk-4', 'risk-5', 'risk-6', 'risk-7', 'risk-8', 'risk-9', 'saas-1', 'saas-2', 'saas-3']

export type MdImage = { kind: 'shot'; key: ShotKey } | { kind: 'step'; key: StepShotKey } | null
/** Obrazek w Markdown to tylko zrzut z listy (shot:/step:); inne adresy obrazków pomijamy (CSP, prywatność). */
export function mdImage(src: string): MdImage {
  const [kind, key] = src.split(':', 2)
  if (kind === 'shot' && (SHOT_KEYS as readonly string[]).includes(key)) return { kind, key: key as ShotKey }
  if (kind === 'step' && (STEP_SHOT_KEYS as readonly string[]).includes(key)) return { kind, key: key as StepShotKey }
  return null
}

/** Adres linku dopuszczony na stronie: http(s), mailto, ścieżka względna od / albo kotwica. */
export function safeHref(href: string): string | null {
  const h = href.trim()
  if (/^(https?:\/\/|mailto:)/i.test(h)) return h
  if (/^\/(?!\/)/.test(h) || h.startsWith('#')) return h
  return null
}

export const isExternal = (href: string) => /^https?:\/\//i.test(href) && !/^https?:\/\/([a-z0-9-]+\.)*vaglio\.one(\/|$)/i.test(href)

const PL: Record<string, string> = { ą: 'a', ć: 'c', ę: 'e', ł: 'l', ń: 'n', ó: 'o', ś: 's', ź: 'z', ż: 'z' }
/** Identyfikator z tekstu: małe litery, polskie znaki bez ogonków, myślniki (jak slugi poradników). */
export function slugify(text: string): string {
  return text.toLowerCase().replace(/[ąćęłńóśźż]/g, (c) => PL[c]).normalize('NFKD').replace(/[̀-ͯ]/g, '')
    .replace(/[^a-z0-9]+/g, '-').replace(/^-+|-+$/g, '').slice(0, 80)
}

/** Tytuł nagłówka bez znacznika {#id} oraz id z tego znacznika (jeśli poprawny). */
export function splitHeadingId(text: string): { title: string; id: string | null } {
  const m = /\s*\{#([a-z0-9]+(?:-[a-z0-9]+)*)\}\s*$/.exec(text)
  return m ? { title: text.slice(0, m.index).trim(), id: m[1] } : { title: text.trim(), id: null }
}

export type MdSection = { id: string; title: string; tokens: Token[] }

/**
 * Podział na sekcje po nagłówkach poziomu 1–2. Tekst przed pierwszym nagłówkiem to wstęp bez tytułu
 * (id pusty, nie trafia do spisu treści). Identyfikatory są unikalne w dokumencie.
 */
export function mdSections(source: string): MdSection[] {
  const tokens = md.parse(source, {})
  const out: MdSection[] = [{ id: '', title: '', tokens: [] }]
  const used = new Set<string>()
  for (let i = 0; i < tokens.length; i++) {
    const tok = tokens[i]
    if (tok.type === 'heading_open' && (tok.tag === 'h1' || tok.tag === 'h2')) {
      const { title, id } = splitHeadingId(tokens[i + 1]?.content ?? '')
      const root = id ?? (slugify(title) || 'sekcja')
      let base = root
      let n = 2
      while (used.has(base)) base = `${root}-${n++}`
      used.add(base)
      out.push({ id: base, title, tokens: [] })
      i += 2 // inline + heading_close
      continue
    }
    out[out.length - 1].tokens.push(tok)
  }
  return out.filter((s, i) => i > 0 || s.tokens.length > 0)
}

/** Ramka z uwagą: cytat zaczynający się od [!NOTE] albo [!WARNING] (składnia alertów GitHub). */
export function noteTone(text: string): { tone: 'info' | 'warn'; rest: string } | null {
  const m = /^\s*\[!(NOTE|INFO|TIP|WARNING|CAUTION|IMPORTANT)\]\s*/i.exec(text)
  if (!m) return null
  return { tone: /^(WARNING|CAUTION|IMPORTANT)$/i.test(m[1]) ? 'warn' : 'info', rest: text.slice(m[0].length) }
}
