/**
 * Przełącznik „Bloki | Markdown” w edytorze Bazy wiedzy: konwersja treści w obie strony.
 *
 * Bloki → Markdown nie gubi treści: sekcje to nagłówki ## z {#id}, kroki to lista numerowana z pogrubionym tytułem,
 * „Gdzie” to wiersz kursywą, zrzuty to obrazki shot:/step:, ramki to cytaty [!NOTE]/[!WARNING], tabele w składni GFM.
 * Markdown → bloki rozpoznaje te same konstrukcje. Formatowanie w tekście (pogrubienia, linki, kod, nagłówki ###)
 * bloki zapisują jako zwykły tekst: funkcja zwraca listę takich strat, a edytor pyta o zgodę przed zmianą.
 */
import type Token from 'markdown-it/lib/token.mjs'
import { mdImage, mdSections, noteTone, slugify } from './kb/markdown'
import type { Block, GuideSection, StepShotKey } from './kb/types'

const WHERE = { pl: 'Gdzie', en: 'Where' } as const
type Lang = 'pl' | 'en'

/** Tekst dosłowny w Markdown: znaki składni poprzedzone \ (także na początku wiersza: #, >, -, +, 1.). */
export function escapeMd(text: string): string {
  return text
    .replace(/([\\`*_[\]<>|~!])/g, '\\$1')
    .split('\n')
    .map((line) => line.replace(/^(\s*)([#>+-])/, '$1\\$2').replace(/^(\s*\d+)([.)])/, '$1\\$2'))
    .join('\n')
}

const indent = (text: string, pad: string) => text.split('\n').map((l) => (l ? pad + l : l)).join('\n')

function blockToMd(b: Block, lang: Lang): string {
  if ('p' in b) return escapeMd(b.p)
  if ('list' in b) return b.list.map((x) => `- ${escapeMd(x).replace(/\n/g, '\n  ')}`).join('\n')
  if ('steps' in b) {
    return b.steps.map((s, i) => {
      const parts = [`**${escapeMd(s.title)}**`]
      if (s.body) parts.push(escapeMd(s.body))
      if (s.where) parts.push(`*${WHERE[lang]}: ${escapeMd(s.where)}*`)
      if (s.shot) parts.push(`![${escapeMd(s.title)}](step:${s.shot})`)
      const prefix = `${i + 1}. `
      return prefix + indent(parts.join('\n\n'), ' '.repeat(prefix.length)).trimStart()
    }).join('\n\n')
  }
  if ('note' in b) return `> [!${b.tone === 'warn' ? 'WARNING' : 'NOTE'}]\n${b.note.split('\n').map((l) => `> ${escapeMd(l)}`).join('\n')}`
  if ('table' in b) {
    const row = (cells: string[]) => `| ${cells.map((c) => escapeMd(c).replace(/\n/g, ' ')).join(' | ')} |`
    return [row(b.table.head), `| ${b.table.head.map(() => '---').join(' | ')} |`, ...b.table.rows.map(row)].join('\n')
  }
  return `![${escapeMd(b.caption)}](shot:${b.shot})`
}

export function blocksToMarkdown(sections: GuideSection[], lang: Lang): string {
  return sections.map((s) => {
    const id = s.id && s.id !== slugify(s.title) ? ` {#${s.id}}` : ''
    return [`## ${escapeMd(s.title)}${id}`, ...s.blocks.map((b) => blockToMd(b, lang))].join('\n\n')
  }).join('\n\n') + '\n'
}

// --- Markdown → bloki ------------------------------------------------------------------------------------

export type ToBlocks = { sections: GuideSection[]; lost: string[] }

function closeIndex(tokens: Token[], open: number): number {
  let depth = 0
  for (let j = open; j < tokens.length; j++) {
    depth += tokens[j].nesting
    if (depth === 0) return j
  }
  return tokens.length - 1
}

/** Tekst z tokenów inline; formatowanie odnotowane w `lost`. */
function inlineText(tok: Token | undefined, lost: Set<string>): string {
  return (tok?.children ?? []).map((x) => {
    switch (x.type) {
      case 'text': return x.content
      case 'softbreak': return '\n'
      case 'hardbreak': return '\n'
      case 'code_inline': lost.add('kod w tekście'); return x.content
      case 'strong_open': case 'em_open': case 's_open': lost.add('pogrubienia i kursywa'); return ''
      case 'link_open': lost.add('linki (zostaje sam tekst)'); return ''
      case 'image': lost.add('obrazki w tekście'); return ''
      default: return ''
    }
  }).join('').trim()
}

/** Elementy listy: każdy to lista bloków (akapity, obrazki, zagnieżdżone listy). */
function listItems(tokens: Token[]): Token[][] {
  const items: Token[][] = []
  for (let i = 0; i < tokens.length; i++) {
    if (tokens[i].type !== 'list_item_open') continue
    const end = closeIndex(tokens, i)
    items.push(tokens.slice(i + 1, end))
    i = end
  }
  return items
}

const paragraphs = (tokens: Token[]) => tokens.filter((x) => x.type === 'inline')

function soleImage(inline: Token): { src: string; alt: string } | null {
  const kids = (inline.children ?? []).filter((x) => !(x.type === 'text' && !x.content.trim()) && x.type !== 'softbreak')
  if (kids.length !== 1 || kids[0].type !== 'image') return null
  return { src: kids[0].attrGet('src') ?? '', alt: (kids[0].children ?? []).map((c) => c.content).join('') }
}

function toBlocks(tokens: Token[], lost: Set<string>): Block[] {
  const out: Block[] = []
  for (let i = 0; i < tokens.length; i++) {
    const tok = tokens[i]
    if (tok.nesting !== 1) {
      if (tok.type === 'fence' || tok.type === 'code_block') { lost.add('bloki kodu (zostają jako akapit)'); out.push({ p: tok.content.trimEnd() }) }
      else if (tok.type === 'hr') lost.add('linie poziome')
      continue
    }
    const end = closeIndex(tokens, i)
    const inner = tokens.slice(i + 1, end)
    i = end
    switch (tok.type) {
      case 'paragraph_open': {
        const img = inner[0] && soleImage(inner[0])
        const shot = img && mdImage(img.src)
        if (shot?.kind === 'shot') out.push({ shot: shot.key, caption: img!.alt })
        else if (img) lost.add('obrazki spoza listy zrzutów')
        else {
          const text = inlineText(inner[0], lost)
          if (text) out.push({ p: text })
        }
        break
      }
      case 'heading_open': lost.add('nagłówki ### (zostają jako akapit)'); out.push({ p: inlineText(inner[0], lost) }); break
      case 'bullet_list_open': {
        const items = listItems(inner).map((item) => {
          if (item.some((x) => x.type === 'bullet_list_open' || x.type === 'ordered_list_open')) lost.add('listy zagnieżdżone (spłaszczone)')
          return paragraphs(item).map((p) => inlineText(p, lost)).filter(Boolean).join('\n')
        })
        out.push({ list: items })
        break
      }
      case 'ordered_list_open': {
        const steps = listItems(inner).map((item) => {
          const ps = paragraphs(item)
          let shot: StepShotKey | undefined
          let where: string | undefined
          const texts: string[] = []
          let title = ''
          ps.forEach((p, idx) => {
            const img = soleImage(p)
            const st = img && mdImage(img.src)
            if (st?.kind === 'step') { shot = st.key; return }
            // markdown-it zostawia puste tokeny tekstu wokół ** i *, więc pomijamy je przy rozpoznawaniu
            const kids = (p.children ?? []).filter((k) => !(k.type === 'text' && !k.content))
            // Tytuł kroku: pierwszy akapit w całości pogrubiony
            if (idx === 0 && kids[0]?.type === 'strong_open' && kids[kids.length - 1]?.type === 'strong_close') {
              title = kids.filter((k) => k.type === 'text').map((k) => k.content).join('').trim()
              return
            }
            // „Gdzie: …” kursywą
            if (kids[0]?.type === 'em_open' && kids[kids.length - 1]?.type === 'em_close') {
              const m = /^(Gdzie|Where):\s*(.*)$/s.exec(kids.filter((k) => k.type === 'text').map((k) => k.content).join(''))
              if (m) { where = m[2].trim(); return }
            }
            texts.push(inlineText(p, lost))
          })
          if (!title) title = texts.shift() ?? ''
          return { title, body: texts.filter(Boolean).join('\n\n'), ...(where ? { where } : {}), ...(shot ? { shot } : {}) }
        })
        out.push({ steps })
        break
      }
      case 'blockquote_open': {
        const ps = paragraphs(inner)
        const first = ps[0]?.content ?? ''
        const note = noteTone(first)
        if (!note) lost.add('cytaty (zostają jako ramka z informacją)')
        const text = ps.map((p) => inlineText(p, lost)).join('\n\n')
        out.push({ note: note ? (noteTone(text)?.rest ?? text).trim() : text, ...(note?.tone === 'warn' ? { tone: 'warn' as const } : {}) })
        break
      }
      case 'table_open': {
        const rows: string[][] = []
        let current: string[] | null = null
        for (const x of inner) {
          if (x.type === 'tr_open') current = []
          else if (x.type === 'tr_close' && current) { rows.push(current); current = null }
          else if (x.type === 'inline' && current) current.push(inlineText(x, lost))
        }
        out.push({ table: { head: rows[0] ?? [], rows: rows.slice(1) } })
        break
      }
      default: out.push(...toBlocks(inner, lost))
    }
  }
  return out
}

export function markdownToBlocks(source: string, lang: Lang): ToBlocks {
  const lost = new Set<string>()
  const sections = mdSections(source).map((s): GuideSection => {
    if (!s.title) lost.add(lang === 'en' ? 'tekst przed pierwszym nagłówkiem (trafia do sekcji „Introduction”)' : 'tekst przed pierwszym nagłówkiem (trafia do sekcji „Wstęp”)')
    return { id: s.id || (lang === 'en' ? 'introduction' : 'wstep'), title: s.title || (lang === 'en' ? 'Introduction' : 'Wstęp'), blocks: toBlocks(s.tokens, lost) }
  })
  if (/<[a-z/!]/i.test(source)) lost.add('znaczniki HTML (na stronie i tak są zwykłym tekstem)')
  return { sections, lost: [...lost] }
}
