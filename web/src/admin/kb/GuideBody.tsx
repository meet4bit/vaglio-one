/**
 * Treść poradnika bazy wiedzy: spis treści i artykuł w formacie wybranym w CMS (bloki albo Markdown).
 * Wspólna dla strony (Guide.tsx, prerender) i podglądu w panelu (admin/KbEditor.tsx), więc podgląd wygląda
 * jak strona. Cała treść trafia do Reacta jako tekst: nie ma dangerouslySetInnerHTML ani HTML z CMS.
 */
import { useState, type ReactNode } from 'react'
import { useTranslation } from 'react-i18next'
import type { TFunction } from 'i18next'
import type Token from 'markdown-it/lib/token.mjs'
import type { Block, Guide, ShotKey, StepShotKey } from './types'
import { isExternal, mdImage, mdSections, noteTone, safeHref } from './markdown'

type Lang = 'pl' | 'en'

function Shot({ k, lang, caption }: { k: ShotKey; lang: Lang; caption: string }) {
  const { t } = useTranslation(undefined, { lng: lang })
  const [missing, setMissing] = useState(false)
  return (
    <figure className="lp-shot lp-kb-shot">
      {missing ? (
        <p className="lp-player-msg">{t('landing.modules.shotMissing')}</p>
      ) : (
        <img src={`/media/module-${k}-${lang}.jpg`} width={1366} height={854} loading="lazy" decoding="async"
          alt={t('landing.modules.shotAlt', { name: t(`landing.modules.item.${k}.name`) })} onError={() => setMissing(true)} />
      )}
      {caption && <figcaption>{caption}</figcaption>}
    </figure>
  )
}

/** Wycinek ekranu pod krokiem; klik otwiera pełny rozmiar. Gdy pliku nie ma, krok zostaje bez obrazka. */
function StepShot({ k, lang, title }: { k: StepShotKey; lang: Lang; title: string }) {
  const { t } = useTranslation(undefined, { lng: lang })
  const [missing, setMissing] = useState(false)
  if (missing) return null
  const src = `/media/kb-${k}-${lang}.jpg`
  return (
    <figure className="lp-kb-stepshot">
      <a href={src} target="_blank" rel="noopener" title={t('site.kb.stepShotOpen')}>
        <img src={src} loading="lazy" decoding="async" alt={t('site.kb.stepShotAlt', { step: title })} onError={() => setMissing(true)} />
      </a>
    </figure>
  )
}

function GuideBlock({ b, lang }: { b: Block; lang: Lang }) {
  const { t } = useTranslation(undefined, { lng: lang })
  if ('p' in b) return <p>{b.p}</p>
  if ('list' in b) return <ul className="lp-kb-ul">{b.list.map((x, i) => <li key={i}>{x}</li>)}</ul>
  if ('steps' in b) {
    return (
      <ol className="lp-mod-steps lp-kb-steps">
        {b.steps.map((s, i) => (
          <li key={i}>
            <p className="lp-kb-step-title">{s.title}</p>
            <p>{s.body}</p>
            {s.where && <p className="lp-kb-where"><span>{t('site.kb.where')}:</span> {s.where}</p>}
            {s.shot && <StepShot k={s.shot} lang={lang} title={s.title} />}
          </li>
        ))}
      </ol>
    )
  }
  if ('note' in b) {
    const tone = b.tone ?? 'info'
    return (
      <aside className={`lp-kb-note lp-kb-note-${tone}`}>
        <p className="lp-kb-note-label">{t(tone === 'warn' ? 'site.kb.noteWarn' : 'site.kb.noteInfo')}</p>
        <p>{b.note}</p>
      </aside>
    )
  }
  if ('table' in b) {
    return (
      <div className="lp-kb-table" tabIndex={0} role="region" aria-label={b.table.head.join(', ')}>
        <table>
          <thead><tr>{b.table.head.map((h, i) => <th key={i} scope="col">{h}</th>)}</tr></thead>
          <tbody>{b.table.rows.map((r, i) => <tr key={i}>{r.map((c, j) => (j === 0 ? <th key={j} scope="row">{c}</th> : <td key={j}>{c}</td>))}</tr>)}</tbody>
        </table>
      </div>
    )
  }
  return <Shot k={b.shot} lang={lang} caption={b.caption} />
}

// --- Markdown: tokeny markdown-it → elementy Reacta ----------------------------------------------------

/** Zakres tokenów do zamknięcia otwartego elementu (licznik zagnieżdżenia). */
function closeIndex(tokens: Token[], open: number): number {
  let depth = 0
  for (let j = open; j < tokens.length; j++) {
    depth += tokens[j].nesting
    if (depth === 0) return j
  }
  return tokens.length - 1
}

function plainText(tokens: Token[] | null): string {
  return (tokens ?? []).map((x) => (x.type === 'text' || x.type === 'code_inline' ? x.content : x.type === 'softbreak' ? ' ' : '')).join('')
}

function renderInline(tokens: Token[], ctx: MdCtx): ReactNode[] {
  const out: ReactNode[] = []
  for (let i = 0; i < tokens.length; i++) {
    const tok = tokens[i]
    const key = i
    if (tok.nesting === 1) {
      const end = closeIndex(tokens, i)
      const inner = renderInline(tokens.slice(i + 1, end), ctx)
      i = end
      if (tok.type === 'strong_open') out.push(<strong key={key}>{inner}</strong>)
      else if (tok.type === 'em_open') out.push(<em key={key}>{inner}</em>)
      else if (tok.type === 's_open') out.push(<s key={key}>{inner}</s>)
      else if (tok.type === 'link_open') {
        const href = safeHref(tok.attrGet('href') ?? '')
        if (!href) out.push(<span key={key}>{inner}</span>)
        else if (isExternal(href)) out.push(<a key={key} href={href} target="_blank" rel="noopener noreferrer">{inner}</a>)
        else out.push(<a key={key} href={href}>{inner}</a>)
      } else out.push(<span key={key}>{inner}</span>)
      continue
    }
    if (tok.type === 'text' || tok.type === 'html_inline') out.push(tok.content)
    else if (tok.type === 'softbreak') out.push('\n')
    else if (tok.type === 'hardbreak') out.push(<br key={key} />)
    else if (tok.type === 'code_inline') out.push(<code key={key}>{tok.content}</code>)
    // Obrazek w środku tekstu: tylko tekst alternatywny (zrzuty stoją w osobnym akapicie)
    else if (tok.type === 'image') out.push(plainText(tok.children))
  }
  return out
}

type MdCtx = { lang: Lang; t: TFunction }

/** Akapit z samym obrazkiem shot:/step: to zrzut ekranu, nie tekst. */
function imageParagraph(inline: Token | undefined, ctx: MdCtx, key: number): ReactNode | undefined {
  const kids = (inline?.children ?? []).filter((x) => !(x.type === 'text' && !x.content.trim()) && x.type !== 'softbreak')
  if (kids.length !== 1 || kids[0].type !== 'image') return undefined
  const img = mdImage(kids[0].attrGet('src') ?? '')
  const alt = plainText(kids[0].children)
  if (img?.kind === 'shot') return <Shot key={key} k={img.key} lang={ctx.lang} caption={alt} />
  if (img?.kind === 'step') return <StepShot key={key} k={img.key} lang={ctx.lang} title={alt} />
  return null
}

function renderBlocks(tokens: Token[], ctx: MdCtx): ReactNode[] {
  const out: ReactNode[] = []
  for (let i = 0; i < tokens.length; i++) {
    const tok = tokens[i]
    const key = i
    if (tok.nesting !== 1) {
      if (tok.type === 'inline') out.push(...renderInline(tok.children ?? [], ctx))
      else if (tok.type === 'fence' || tok.type === 'code_block') out.push(<pre key={key} className="lp-kb-pre"><code>{tok.content}</code></pre>)
      else if (tok.type === 'hr') out.push(<hr key={key} className="lp-kb-hr" />)
      else if (tok.type === 'html_block') out.push(<p key={key}>{tok.content}</p>)
      continue
    }
    const end = closeIndex(tokens, i)
    const inner = tokens.slice(i + 1, end)
    i = end
    switch (tok.type) {
      case 'paragraph_open': {
        const image = imageParagraph(inner[0], ctx, key)
        if (image !== undefined) out.push(image)
        else if (tok.hidden) out.push(...renderBlocks(inner, ctx))
        else out.push(<p key={key}>{renderBlocks(inner, ctx)}</p>)
        break
      }
      case 'heading_open': out.push(<h3 key={key} className="lp-kb-h3">{renderBlocks(inner, ctx)}</h3>); break
      case 'bullet_list_open': out.push(<ul key={key} className="lp-kb-ul">{renderBlocks(inner, ctx)}</ul>); break
      case 'ordered_list_open': {
        const start = Number(tok.attrGet('start') ?? 1)
        out.push(<ol key={key} className="lp-kb-ol" start={start > 1 ? start : undefined}>{renderBlocks(inner, ctx)}</ol>)
        break
      }
      case 'list_item_open': out.push(<li key={key}>{renderBlocks(inner, ctx)}</li>); break
      case 'blockquote_open': out.push(renderQuote(inner, ctx, key)); break
      case 'table_open': {
        const head = inner.filter((x) => x.type === 'inline').slice(0, 1).map((x) => x.content).join('')
        out.push(<div key={key} className="lp-kb-table" tabIndex={0} role="region" aria-label={head}><table>{renderBlocks(inner, ctx)}</table></div>)
        break
      }
      case 'thead_open': out.push(<thead key={key}>{renderBlocks(inner, ctx)}</thead>); break
      case 'tbody_open': out.push(<tbody key={key}>{renderBlocks(inner, ctx)}</tbody>); break
      case 'tr_open': out.push(<tr key={key}>{renderBlocks(inner, ctx)}</tr>); break
      case 'th_open': out.push(<th key={key} scope="col">{renderBlocks(inner, ctx)}</th>); break
      case 'td_open': out.push(<td key={key}>{renderBlocks(inner, ctx)}</td>); break
      default: out.push(...renderBlocks(inner, ctx))
    }
  }
  return out
}

/** Cytat; z [!NOTE] albo [!WARNING] na początku staje się ramką z uwagą jak w blokach. */
function renderQuote(inner: Token[], ctx: MdCtx, key: number): ReactNode {
  const first = inner.find((x) => x.type === 'inline')
  const note = first ? noteTone(first.content) : null
  if (!first || !note) return <blockquote key={key} className="lp-kb-quote">{renderBlocks(inner, ctx)}</blockquote>
  // Kopia tokenu akapitu bez znacznika [!…] (i bez złamania wiersza tuż po nim)
  const kids = [...(first.children ?? [])]
  if (kids[0]?.type === 'text') {
    const rest = noteTone(kids[0].content)?.rest ?? kids[0].content
    kids[0] = Object.assign(Object.create(Object.getPrototypeOf(kids[0])), kids[0], { content: rest })
    if (!rest && kids[1]?.type === 'softbreak') kids.splice(0, 2)
  }
  const patched = Object.assign(Object.create(Object.getPrototypeOf(first)), first, { children: kids })
  const body = inner.map((x) => (x === first ? patched : x))
  return (
    <aside key={key} className={`lp-kb-note lp-kb-note-${note.tone}`}>
      <p className="lp-kb-note-label">{ctx.t(note.tone === 'warn' ? 'site.kb.noteWarn' : 'site.kb.noteInfo')}</p>
      {renderBlocks(body, ctx)}
    </aside>
  )
}

// --- Artykuł --------------------------------------------------------------------------------------------

/** Spis treści: sekcje z tytułem (w Markdown: nagłówki ##). */
export function guideToc(doc: Guide): { id: string; title: string }[] {
  if (doc.format === 'markdown') return mdSections(doc.markdown).filter((s) => s.title).map(({ id, title }) => ({ id, title }))
  return doc.sections.map(({ id, title }) => ({ id, title }))
}

export function GuideArticle({ doc, lang, labelledBy, after, tocLabel }: { doc: Guide; lang: Lang; labelledBy?: string; after?: ReactNode; tocLabel?: string }) {
  const { t } = useTranslation(undefined, { lng: lang })
  const toc = guideToc(doc)
  return (
    <div className="lp-wrap lp-kb-layout">
      <nav className="lp-kb-toc" aria-labelledby="h-kb-toc">
        <p id="h-kb-toc" className="lp-kb-toc-h">{tocLabel ?? t('site.kb.contents')}</p>
        <ol>{toc.map((s) => <li key={s.id}><a href={`#${s.id}`}>{s.title}</a></li>)}</ol>
      </nav>

      <article className="lp-kb-article" aria-labelledby={labelledBy}>
        {doc.format === 'markdown'
          ? mdSections(doc.markdown).map((s, i) => (s.title ? (
            <section key={s.id} id={s.id} aria-labelledby={`h-${s.id}`}>
              <h2 id={`h-${s.id}`} className="lp-d">{s.title}</h2>
              {renderBlocks(s.tokens, { lang, t })}
            </section>
          ) : <section key={`intro-${i}`}>{renderBlocks(s.tokens, { lang, t })}</section>))
          : doc.sections.map((s) => (
            <section key={s.id} id={s.id} aria-labelledby={`h-${s.id}`}>
              <h2 id={`h-${s.id}`} className="lp-d">{s.title}</h2>
              {s.blocks.map((b, i) => <GuideBlock key={i} b={b} lang={lang} />)}
            </section>
          ))}
        {after}
      </article>
    </div>
  )
}
