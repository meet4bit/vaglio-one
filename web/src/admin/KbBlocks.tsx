/**
 * Edytor treści w formacie „Bloki”: sekcje (tytuł, identyfikator kotwicy) z blokami tego samego typu co na stronie
 * (admin/kb/types.ts). Każdy blok to zwykły tekst; formatowanie inline daje dopiero format Markdown.
 */
import { useId } from 'react'
import { SHOT_KEYS, STEP_SHOT_KEYS, slugify } from './kb/markdown'
import type { Block, GuideSection } from './kb/types'

type Step = { title: string; body: string; where?: string; shot?: (typeof STEP_SHOT_KEYS)[number] }

const BLOCK_TYPES: { kind: string; label: string; make: () => Block }[] = [
  { kind: 'p', label: 'Akapit', make: () => ({ p: '' }) },
  { kind: 'list', label: 'Lista', make: () => ({ list: [''] }) },
  { kind: 'steps', label: 'Kroki', make: () => ({ steps: [{ title: '', body: '' }] }) },
  { kind: 'note', label: 'Ramka', make: () => ({ note: '' }) },
  { kind: 'table', label: 'Tabela', make: () => ({ table: { head: ['Kolumna 1', 'Kolumna 2'], rows: [['', '']] } }) },
  { kind: 'shot', label: 'Zrzut ekranu', make: () => ({ shot: 'dashboard', caption: '' }) },
]
const kindOf = (b: Block) => ('p' in b ? 'p' : 'list' in b ? 'list' : 'steps' in b ? 'steps' : 'note' in b ? 'note' : 'table' in b ? 'table' : 'shot')
const LABEL: Record<string, string> = Object.fromEntries(BLOCK_TYPES.map((t) => [t.kind, t.label]))

function move<T>(list: T[], i: number, d: -1 | 1): T[] {
  const j = i + d
  if (j < 0 || j >= list.length) return list
  const out = [...list]
  ;[out[i], out[j]] = [out[j], out[i]]
  return out
}

function Tools({ i, n, onMove, onRemove, what }: { i: number; n: number; onMove: (d: -1 | 1) => void; onRemove: () => void; what: string }) {
  return (
    <div className="row kb-tools">
      <button type="button" className="btn ghost small" disabled={i === 0} onClick={() => onMove(-1)} aria-label={`${what}: wyżej`}>↑</button>
      <button type="button" className="btn ghost small" disabled={i === n - 1} onClick={() => onMove(1)} aria-label={`${what}: niżej`}>↓</button>
      <button type="button" className="btn ghost small" onClick={() => { if (window.confirm(`Usunąć: ${what.toLowerCase()}?`)) onRemove() }}>Usuń</button>
    </div>
  )
}

/** Tabela jako tekst: wiersz = linia, komórki rozdzielone „|”, pierwsza linia to nagłówek. */
const tableToText = (t: { head: string[]; rows: string[][] }) => [t.head, ...t.rows].map((r) => r.join(' | ')).join('\n')
const textToTable = (text: string) => {
  const rows = text.split('\n').filter((l) => l.trim()).map((l) => l.split('|').map((c) => c.trim()))
  return { head: rows[0] ?? [], rows: rows.slice(1) }
}

function BlockEditor({ b, onChange, uid }: { b: Block; onChange: (b: Block) => void; uid: string }) {
  if ('p' in b) {
    return <textarea aria-label="Akapit" value={b.p} rows={4} onChange={(e) => onChange({ p: e.target.value })} />
  }
  if ('list' in b) {
    return (
      <div className="field">
        <textarea aria-label="Punkty listy" value={b.list.join('\n')} rows={Math.max(3, b.list.length + 1)}
          onChange={(e) => onChange({ list: e.target.value.split('\n') })} />
        <span className="hint">Jeden punkt w wierszu.</span>
      </div>
    )
  }
  if ('note' in b) {
    return (
      <div className="stack-sm">
        <select aria-label="Rodzaj ramki" value={b.tone ?? 'info'} style={{ width: 'auto' }}
          onChange={(e) => onChange(e.target.value === 'warn' ? { note: b.note, tone: 'warn' } : { note: b.note })}>
          <option value="info">Informacja</option>
          <option value="warn">Ograniczenie albo ostrzeżenie</option>
        </select>
        <textarea aria-label="Treść ramki" value={b.note} rows={3} onChange={(e) => onChange({ ...b, note: e.target.value })} />
      </div>
    )
  }
  if ('table' in b) {
    return (
      <div className="field">
        <textarea className="mono" aria-label="Tabela" value={tableToText(b.table)} rows={Math.max(3, b.table.rows.length + 2)}
          onChange={(e) => onChange({ table: textToTable(e.target.value) })} />
        <span className="hint">Wiersz w linii, komórki rozdzielone „|”. Pierwsza linia to nagłówki kolumn, pierwsza kolumna to nagłówek wiersza.</span>
      </div>
    )
  }
  if ('shot' in b) {
    return (
      <div className="grid-2">
        <div className="field"><label htmlFor={`${uid}-shot`}>Zrzut modułu</label>
          <select id={`${uid}-shot`} value={b.shot} onChange={(e) => onChange({ ...b, shot: e.target.value as typeof b.shot })}>
            {SHOT_KEYS.map((k) => <option key={k} value={k}>{k}</option>)}
          </select></div>
        <div className="field"><label htmlFor={`${uid}-cap`}>Podpis</label>
          <input id={`${uid}-cap`} type="text" value={b.caption} maxLength={500} onChange={(e) => onChange({ ...b, caption: e.target.value })} /></div>
      </div>
    )
  }
  const steps = b.steps as Step[]
  const setStep = (i: number, s: Step) => onChange({ steps: steps.map((x, j) => (j === i ? s : x)) })
  return (
    <ol className="kb-steps-edit">
      {steps.map((s, i) => (
        <li key={i} className="stack-sm">
          <div className="row between">
            <strong className="small">Krok {i + 1}</strong>
            <Tools i={i} n={steps.length} what={`Krok ${i + 1}`} onMove={(d) => onChange({ steps: move(steps, i, d) })}
              onRemove={() => onChange({ steps: steps.filter((_, j) => j !== i) })} />
          </div>
          <input type="text" aria-label={`Krok ${i + 1}: tytuł`} placeholder="Tytuł kroku" value={s.title} maxLength={300}
            onChange={(e) => setStep(i, { ...s, title: e.target.value })} />
          <textarea aria-label={`Krok ${i + 1}: opis`} placeholder="Opis" value={s.body} rows={3}
            onChange={(e) => setStep(i, { ...s, body: e.target.value })} />
          <div className="grid-2">
            <input type="text" aria-label={`Krok ${i + 1}: gdzie w aplikacji`} placeholder="Gdzie w aplikacji (opcjonalnie)" value={s.where ?? ''} maxLength={300}
              onChange={(e) => { const { where: _w, ...rest } = s; void _w; setStep(i, e.target.value ? { ...rest, where: e.target.value } : rest) }} />
            <select aria-label={`Krok ${i + 1}: wycinek ekranu`} value={s.shot ?? ''}
              onChange={(e) => { const { shot: _s, ...rest } = s; void _s; setStep(i, e.target.value ? { ...rest, shot: e.target.value as Step['shot'] } : rest) }}>
              <option value="">Bez wycinka ekranu</option>
              {STEP_SHOT_KEYS.map((k) => <option key={k} value={k}>{k}</option>)}
            </select>
          </div>
        </li>
      ))}
      <li><button type="button" className="btn secondary small" onClick={() => onChange({ steps: [...steps, { title: '', body: '' }] })}>+ Krok</button></li>
    </ol>
  )
}

export function SectionsEditor({ sections, onChange }: { sections: GuideSection[]; onChange: (s: GuideSection[]) => void }) {
  const uid = useId()
  const setSection = (i: number, s: GuideSection) => onChange(sections.map((x, j) => (j === i ? s : x)))
  return (
    <div className="stack">
      {sections.map((s, i) => {
        const autoId = !s.id || s.id === slugify(s.title)
        return (
          <fieldset key={i} className="kb-section">
            <legend className="sr-only">Sekcja {i + 1}</legend>
            <div className="row between">
              <strong>Sekcja {i + 1}</strong>
              <Tools i={i} n={sections.length} what={`Sekcja ${i + 1}`} onMove={(d) => onChange(move(sections, i, d))}
                onRemove={() => onChange(sections.filter((_, j) => j !== i))} />
            </div>
            <div className="grid-2">
              <div className="field"><label htmlFor={`${uid}-s${i}-t`}>Tytuł sekcji</label>
                <input id={`${uid}-s${i}-t`} type="text" value={s.title} maxLength={300}
                  onChange={(e) => setSection(i, { ...s, title: e.target.value, id: autoId ? slugify(e.target.value) : s.id })} /></div>
              <div className="field"><label htmlFor={`${uid}-s${i}-id`}>Kotwica w adresie</label>
                <input id={`${uid}-s${i}-id`} type="text" className="mono" value={s.id} maxLength={80} pattern="[a-z0-9]+(-[a-z0-9]+)*"
                  onChange={(e) => setSection(i, { ...s, id: e.target.value })} />
                <span className="hint">#{s.id || '…'}; powstaje z tytułu. Zmiana psuje istniejące linki do sekcji.</span></div>
            </div>
            {s.blocks.map((b, j) => (
              <div key={j} className="kb-block">
                <div className="row between">
                  <span className="badge info">{LABEL[kindOf(b)]}</span>
                  <Tools i={j} n={s.blocks.length} what={LABEL[kindOf(b)]} onMove={(d) => setSection(i, { ...s, blocks: move(s.blocks, j, d) })}
                    onRemove={() => setSection(i, { ...s, blocks: s.blocks.filter((_, k) => k !== j) })} />
                </div>
                <BlockEditor b={b} uid={`${uid}-s${i}-b${j}`} onChange={(nb) => setSection(i, { ...s, blocks: s.blocks.map((x, k) => (k === j ? nb : x)) })} />
              </div>
            ))}
            <div className="row kb-add" role="group" aria-label={`Dodaj blok do sekcji ${i + 1}`}>
              <span className="muted small">Dodaj:</span>
              {BLOCK_TYPES.map((t) => (
                <button key={t.kind} type="button" className="btn secondary small" onClick={() => setSection(i, { ...s, blocks: [...s.blocks, t.make()] })}>{t.label}</button>
              ))}
            </div>
          </fieldset>
        )
      })}
      <div><button type="button" className="btn secondary" onClick={() => onChange([...sections, { id: '', title: '', blocks: [{ p: '' }] }])}>+ Sekcja</button></div>
    </div>
  )
}
