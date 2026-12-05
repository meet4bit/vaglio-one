/**
 * Edytor artykułu Bazy wiedzy (/kb/:id): pola obu języków, treść jako bloki albo Markdown
 * (przełącznik nad polem treści), podgląd jak na stronie, publikacja, ukrycie i historia publikacji.
 *
 * Kontrola wersji przy zapisie (409, gdy ktoś zmienił artykuł),
 * kopia niezapisanych zmian w sessionStorage z propozycją przywrócenia, ostrzeżenie przy zamykaniu karty.
 * Inaczej niż tam: zapis nie zmienia strony, robi to dopiero „Opublikuj”.
 */
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { SITE_URL } from '../lib/site'
import { useEffect, useId, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router'
import { useTranslation } from 'react-i18next'
import './kb/landing.css'
import { GuideArticle } from './kb/GuideBody'
import { slugify } from './kb/markdown'
import type { Guide } from './kb/types'
import { KB_GROUP_LABEL, KB_STATUS, PlatformError, fmtDateTime, kbErrorText, papi, type KbContentDoc, type KbFull } from './api'
import { SectionsEditor } from './KbBlocks'
import { blocksToMarkdown, markdownToBlocks } from './kbConvert'
import './kb.css'

type Lang = 'pl' | 'en'
const LANGS: Lang[] = ['pl', 'en']
const KB_BASE = { pl: '/baza-wiedzy', en: '/en/knowledge-base' } as const
const same = (a: unknown, b: unknown) => JSON.stringify(a) === JSON.stringify(b)
const backupKey = (id: string) => `vaglio-kb-draft:${id}`

export default function KbEditor() {
  const { id = '' } = useParams()
  const q = useQuery({ queryKey: ['p-kb', id], queryFn: () => papi.get<KbFull>(`/kb/articles/${id}`), retry: false, staleTime: Infinity })
  // Edytor startuje od nowa tylko po świadomym „Wczytaj aktualną wersję” (nie po każdym odświeżeniu danych)
  const [nonce, setNonce] = useState(0)
  if (q.isLoading) return <p className="muted">Wczytywanie…</p>
  if (q.error) return <><p><Link to="/kb">← Baza wiedzy</Link></p><div className="notice fail" role="alert">{kbErrorText(q.error)}</div></>
  return <Editor key={`${q.data!.id}:${nonce}`} initial={q.data!} reload={() => q.refetch().then(() => setNonce((n) => n + 1))} />
}

function Editor({ initial, reload }: { initial: KbFull; reload: () => void }) {
  const client = useQueryClient()
  const navigate = useNavigate()
  const [base, setBase] = useState(initial)
  const [draft, setDraft] = useState<KbContentDoc>(initial.draft)
  const [lang, setLang] = useState<Lang>('pl')
  const [view, setView] = useState<'edit' | 'preview'>('edit')
  const [notice, setNotice] = useState<string | null>(null)
  const [backup, setBackup] = useState<KbContentDoc | null>(() => {
    try {
      const saved = JSON.parse(sessionStorage.getItem(backupKey(initial.id)) ?? 'null') as { draft: KbContentDoc } | null
      return saved && !same(saved.draft, initial.draft) ? saved.draft : null
    } catch { return null }
  })
  const dirty = !same(draft, base.draft)

  // Kopia niezapisanych zmian w tej karcie (np. po wygaśnięciu sesji) i ostrzeżenie przy zamykaniu
  useEffect(() => {
    if (backup) return
    if (dirty) sessionStorage.setItem(backupKey(base.id), JSON.stringify({ version: base.version, draft }))
    else sessionStorage.removeItem(backupKey(base.id))
  }, [draft, dirty, base, backup])
  useEffect(() => {
    if (!dirty) return
    const warn = (e: BeforeUnloadEvent) => { e.preventDefault() }
    window.addEventListener('beforeunload', warn)
    return () => window.removeEventListener('beforeunload', warn)
  }, [dirty])

  const applied = (a: KbFull, message: string) => {
    setBase(a)
    setDraft(a.draft)
    setNotice(message)
    client.invalidateQueries({ queryKey: ['p-kb'] })
    client.setQueryData(['p-kb', a.id], a)
  }
  const save = useMutation({
    mutationFn: () => papi.put<KbFull>(`/kb/articles/${base.id}`, { version: base.version, draft }),
    onSuccess: (a) => applied(a, 'Zapisano wersję roboczą. Strona vaglio.one się nie zmieniła.'),
  })
  const publish = useMutation({
    mutationFn: async () => {
      let version = base.version
      if (dirty) version = (await papi.put<KbFull>(`/kb/articles/${base.id}`, { version, draft })).version
      return papi.post<KbFull>(`/kb/articles/${base.id}/publish`, { version })
    },
    onSuccess: (a) => applied(a, 'Opublikowano. vaglio.one pokaże zmiany po automatycznej przebudowie strony (zwykle do 10 minut).'),
    onError: () => client.invalidateQueries({ queryKey: ['p-kb'] }),
  })
  const action = useMutation({
    mutationFn: ({ path, body, message }: { path: string; body: object; message: string }) =>
      papi.post<KbFull>(`/kb/articles/${base.id}/${path}`, { version: base.version, ...body }).then((a) => ({ a, message })),
    onSuccess: ({ a, message }) => applied(a, message),
  })
  const remove = useMutation({
    mutationFn: () => papi.del(`/kb/articles/${base.id}?version=${base.version}`),
    onSuccess: () => { sessionStorage.removeItem(backupKey(base.id)); client.invalidateQueries({ queryKey: ['p-kb'] }); navigate('/kb') },
  })
  const error = save.error ?? publish.error ?? action.error ?? remove.error
  const busy = save.isPending || publish.isPending || action.isPending || remove.isPending
  const conflict = error instanceof PlatformError && error.code === 'kb_conflict'

  const doc = draft[lang]
  const setDoc = (d: Guide) => setDraft({ ...draft, [lang]: d })
  const st = KB_STATUS[base.status]
  const title = draft.pl.h1 || draft.en.h1 || 'Nowy artykuł'

  return (
    <>
      <p className="small"><Link to="/kb">← Baza wiedzy</Link></p>
      <div className="page-head row between" style={{ alignItems: 'flex-end', gap: 16, flexWrap: 'wrap' }}>
        <div>
          <h1>{title}</h1>
          <p className="lead">
            <span className={`badge ${st.tone}`}>{st.label}</span>{' '}
            {base.changed && !dirty && <span className="badge warn">Zmiany czekają na publikację</span>}{' '}
            {dirty && <span className="badge warn">Niezapisane zmiany</span>}{' '}
            <span className="small muted">Zapis: {base.updated_by}, {fmtDateTime(base.updated_at)}
              {base.published_at && <> · publikacja {fmtDateTime(base.published_at)}</>}</span>
          </p>
        </div>
        <div className="row kb-actions">
          <button className="btn secondary" disabled={!dirty || busy} onClick={() => save.mutate()}>Zapisz wersję roboczą</button>
          <button className="btn" disabled={busy || (!dirty && !base.changed && base.status === 'published')} onClick={() => {
            if (window.confirm(`Opublikować „${title}” w PL i EN na vaglio.one?`)) publish.mutate()
          }}>{base.status === 'published' ? 'Opublikuj zmiany' : 'Opublikuj'}</button>
        </div>
      </div>

      {backup && (
        <div className="notice warn" role="status">
          <p>W tej karcie została niezapisana wersja tego artykułu (np. po wygaśnięciu sesji). Mogła powstać na starszej wersji.</p>
          <div className="row" style={{ gap: 8, marginTop: 8 }}>
            <button className="btn small" onClick={() => { setDraft(backup); setBackup(null) }}>Przywróć niezapisane zmiany</button>
            <button className="btn secondary small" onClick={() => { sessionStorage.removeItem(backupKey(base.id)); setBackup(null) }}>Odrzuć</button>
          </div>
        </div>
      )}
      {notice && !error && <div className="notice pass" role="status">{notice}</div>}
      {error && (
        <div className="notice fail" role="alert">
          {kbErrorText(error)}
          {conflict && <div style={{ marginTop: 8 }}><button className="btn small secondary" onClick={() => {
            if (!dirty || window.confirm('Wczytać aktualną wersję? Twoje zmiany zostaną w kopii tej karty i będzie można je przywrócić.')) reload()
          }}>Wczytaj aktualną wersję</button></div>}
        </div>
      )}

      <section className="card stack">
        <div className="grid-2">
          <div className="field"><label htmlFor="kb-group">Grupa w spisie</label>
            <select id="kb-group" value={draft.group} onChange={(e) => setDraft({ ...draft, group: e.target.value as KbContentDoc['group'] })}>
              {Object.entries(KB_GROUP_LABEL).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
            </select></div>
          <div className="field"><label htmlFor="kb-pos">Pozycja w grupie</label>
            <input id="kb-pos" type="number" min={0} max={100000} step={10} value={draft.position}
              onChange={(e) => setDraft({ ...draft, position: Math.max(0, Number(e.target.value) || 0) })} />
            <span className="hint">Mniejsza liczba = wyżej. Poradniki z migracji mają 10, 20, 30.</span></div>
        </div>
      </section>

      <div className="row between kb-bar">
        <div className="tabs" role="tablist" aria-label="Wersja językowa">
          {LANGS.map((l) => (
            <button key={l} role="tab" className="tab" aria-selected={lang === l} onClick={() => setLang(l)}>
              {l === 'pl' ? 'Polski (PL)' : 'Angielski (EN)'}{draft[l].h1 ? '' : ' · pusty'}
            </button>
          ))}
        </div>
        <div className="kb-switch" role="group" aria-label="Widok">
          <button type="button" aria-pressed={view === 'edit'} onClick={() => setView('edit')}>Edycja</button>
          <button type="button" aria-pressed={view === 'preview'} onClick={() => setView('preview')}>Podgląd</button>
        </div>
      </div>

      {view === 'preview'
        ? <Preview doc={doc} lang={lang} />
        : <DocEditor key={lang} doc={doc} lang={lang} onChange={setDoc} publishedSlug={base.published?.[lang].slug ?? null} />}

      <section className="card stack">
        <div className="card-head"><h2>Na stronie i w historii</h2></div>
        <div className="row kb-actions">
          {base.status === 'published' && (
            <button className="btn secondary small" disabled={busy} onClick={() => {
              if (window.confirm('Ukryć artykuł na vaglio.one? Wersje zostają, można go opublikować ponownie.')) action.mutate({ path: 'unpublish', body: {}, message: 'Artykuł ukryty. Zniknie z vaglio.one po przebudowie strony.' })
            }}>Ukryj na stronie</button>
          )}
          {base.published && (base.changed || dirty) && (
            <button className="btn secondary small" disabled={busy} onClick={() => {
              if (window.confirm('Odrzucić wszystkie zmiany i wrócić do opublikowanej wersji?')) action.mutate({ path: 'discard', body: {}, message: 'Wersja robocza wróciła do opublikowanej.' })
            }}>Odrzuć zmiany</button>
          )}
          {base.status === 'draft' && (
            <button className="btn danger small" disabled={busy} onClick={() => {
              if (window.confirm('Usunąć ten szkic na stałe? Tego nie da się cofnąć.')) remove.mutate()
            }}>Usuń szkic</button>
          )}
        </div>
        {base.revisions.length === 0 ? <p className="muted small">Artykuł nie był jeszcze publikowany.</p> : (
          <div className="table-wrap"><table className="table">
            <thead><tr><th>Publikacja</th><th>Kto</th><th /></tr></thead>
            <tbody>
              {base.revisions.map((r, i) => (
                <tr key={r.id}>
                  <td>{fmtDateTime(r.published_at)}{i === 0 && base.status === 'published' && <span className="badge pass kb-badge-gap">na stronie</span>}</td>
                  <td className="small">{r.published_by}</td>
                  <td><button className="btn ghost small" disabled={busy} onClick={() => {
                    if (window.confirm('Wczytać tę wersję do wersji roboczej? Strona się nie zmieni, dopóki jej nie opublikujesz.')) {
                      action.mutate({ path: 'restore', body: { revision_id: r.id }, message: 'Wersja z historii jest w wersji roboczej. Sprawdź ją i opublikuj.' })
                    }
                  }}>Przywróć do wersji roboczej</button></td>
                </tr>
              ))}
            </tbody>
          </table></div>
        )}
      </section>
    </>
  )
}

function Counter({ value, max }: { value: string; max: number }) {
  return <span className={`hint${value.length > max ? ' kb-over' : ''}`}>{value.length}/{max} znaków</span>
}

function DocEditor({ doc, lang, onChange, publishedSlug }: { doc: Guide; lang: Lang; onChange: (d: Guide) => void; publishedSlug: string | null }) {
  const uid = useId()
  const set = <K extends keyof Guide>(k: K, v: Guide[K]) => onChange({ ...doc, [k]: v })
  const f = (k: string) => `${uid}-${k}`

  const switchFormat = (format: Guide['format']) => {
    if (format === doc.format) return
    if (format === 'markdown') {
      const empty = doc.sections.length === 0
      if (!empty && !window.confirm('Przekształcić bloki w Markdown? Treść zostanie zachowana; zrzuty, kroki i ramki dostaną składnię Markdown.')) return
      onChange({ ...doc, format, markdown: empty ? doc.markdown : blocksToMarkdown(doc.sections, lang), sections: [] })
      return
    }
    if (!doc.markdown.trim()) { onChange({ ...doc, format, markdown: '', sections: doc.sections }); return }
    const { sections, lost } = markdownToBlocks(doc.markdown, lang)
    const warning = lost.length
      ? `Część formatowania nie przeniesie się do bloków:\n• ${lost.join('\n• ')}\n\nPrzekształcić mimo to? (Do zapisu możesz wrócić do Markdown przyciskiem „Odrzuć zmiany” albo wczytując stronę ponownie.)`
      : 'Przekształcić Markdown w bloki?'
    if (!window.confirm(warning)) return
    onChange({ ...doc, format, sections, markdown: '' })
  }

  return (
    <section className="card stack">
      <div className="grid-2">
        <div className="field"><label htmlFor={f('h1')}>Tytuł (H1)</label>
          <input id={f('h1')} type="text" maxLength={200} value={doc.h1} onChange={(e) => set('h1', e.target.value)} /></div>
        <div className="field"><label htmlFor={f('short')}>Etykieta w okruszkach i menu</label>
          <input id={f('short')} type="text" maxLength={80} value={doc.short} onChange={(e) => set('short', e.target.value)} /></div>
      </div>
      <div className="field"><label htmlFor={f('slug')}>Adres (slug)</label>
        <div className="row" style={{ gap: 8 }}>
          <span className="mono small muted nowrap">{SITE_URL}{KB_BASE[lang]}/</span>
          <input id={f('slug')} type="text" className="mono" maxLength={120} pattern="[a-z0-9]+(-[a-z0-9]+)*" value={doc.slug}
            onChange={(e) => set('slug', e.target.value)} />
          <button type="button" className="btn secondary small nowrap" onClick={() => set('slug', slugify(doc.h1))} disabled={!doc.h1}>Z tytułu</button>
        </div>
        {publishedSlug && publishedSlug !== doc.slug
          ? <span className="hint">Po publikacji stary adres /{publishedSlug} przekieruje na nowy (301).</span>
          : <span className="hint">Małe litery, cyfry, myślniki. Adres jest w wynikach wyszukiwania: zmieniaj go rzadko.</span>}
      </div>
      <div className="grid-2">
        <div className="field"><label htmlFor={f('mt')}>Tytuł strony (SEO, &lt;title&gt;)</label>
          <input id={f('mt')} type="text" maxLength={90} value={doc.metaTitle} onChange={(e) => set('metaTitle', e.target.value)} />
          <Counter value={doc.metaTitle} max={60} /></div>
        <div className="field"><label htmlFor={f('desc')}>Opis (SEO i lista poradników)</label>
          <textarea id={f('desc')} rows={2} maxLength={260} value={doc.description} onChange={(e) => set('description', e.target.value)} />
          <Counter value={doc.description} max={160} /></div>
      </div>
      <div className="field"><label htmlFor={f('lead')}>Wstęp pod tytułem</label>
        <textarea id={f('lead')} rows={3} maxLength={2000} value={doc.lead} onChange={(e) => set('lead', e.target.value)} /></div>
      <div className="grid-2">
        <div className="field"><label htmlFor={f('aud')}>Dla kogo (role w VAGLIO)</label>
          <input id={f('aud')} type="text" maxLength={300} value={doc.audience} onChange={(e) => set('audience', e.target.value)} /></div>
        <div className="field"><label htmlFor={f('min')}>Czas czytania (minuty)</label>
          <input id={f('min')} type="number" min={1} max={180} value={doc.minutes} onChange={(e) => set('minutes', Math.min(180, Math.max(1, Number(e.target.value) || 1)))} /></div>
      </div>

      <div className="kb-format">
        <div className="row between" style={{ gap: 12, flexWrap: 'wrap' }}>
          <span className="label kb-format-label" id={f('fmt')}>Treść artykułu</span>
          <div className="kb-switch" role="group" aria-labelledby={f('fmt')}>
            <button type="button" aria-pressed={doc.format === 'blocks'} onClick={() => switchFormat('blocks')}>Bloki</button>
            <button type="button" aria-pressed={doc.format === 'markdown'} onClick={() => switchFormat('markdown')}>Markdown</button>
          </div>
        </div>
        {doc.format === 'markdown' ? (
          <div className="field">
            <textarea className="mono kb-md" aria-labelledby={f('fmt')} rows={28} maxLength={150000} value={doc.markdown}
              onChange={(e) => set('markdown', e.target.value)} />
            <details className="small">
              <summary>Składnia</summary>
              <ul className="kb-help">
                <li><code>## Tytuł sekcji</code> — sekcja w spisie treści; <code>## Tytuł {'{#kotwica}'}</code> ustala adres sekcji</li>
                <li><code>**pogrubienie**</code>, <code>*kursywa*</code>, <code>[tekst](https://…)</code>, listy <code>-</code> i <code>1.</code>, tabele <code>| a | b |</code></li>
                <li><code>&gt; [!NOTE]</code> albo <code>&gt; [!WARNING]</code> w pierwszym wierszu cytatu — ramka z uwagą</li>
                <li><code>![podpis](shot:registry)</code> — zrzut modułu; <code>![tytuł kroku](step:add-1)</code> — wycinek ekranu</li>
                <li>HTML nie działa: znaczniki pokażą się jako zwykły tekst.</li>
              </ul>
            </details>
          </div>
        ) : (
          <SectionsEditor sections={doc.sections} onChange={(sections) => set('sections', sections)} />
        )}
      </div>
    </section>
  )
}

/** Podgląd jak na vaglio.one: te same style i ten sam komponent artykułu (admin/kb/GuideBody.tsx, kopia komponentu strony produktu). */
function Preview({ doc, lang }: { doc: Guide; lang: Lang }) {
  const { t } = useTranslation(undefined, { lng: lang })
  return (
    <div className="kb-preview" lang={lang}>
      <div className="lp-root">
        <div className="lp-hero">
          <section className="lp-wrap lp-mods-head" aria-label="Podgląd nagłówka">
            <p className="lp-crumbs"><span>{t('site.common.home')}</span><span aria-hidden> / </span><span>{t('site.nav.kb')}</span><span aria-hidden> / </span><span>{doc.short}</span></p>
            <h1 className="lp-d">{doc.h1 || '(bez tytułu)'}</h1>
            <p className="lp-hero-lead">{doc.lead}</p>
            <p className="lp-kb-meta lp-kb-meta-hero">
              <span><span className="lp-kb-k">{t('site.kb.audience')}:</span> {doc.audience}</span>
              <span>{t('site.kb.minutes', { count: doc.minutes })}</span>
            </p>
          </section>
        </div>
        <GuideArticle doc={doc} lang={lang} />
      </div>
      <p className="muted small kb-preview-note">Wynik wyszukiwania: <strong>{doc.metaTitle}</strong> — {doc.description}</p>
    </div>
  )
}
