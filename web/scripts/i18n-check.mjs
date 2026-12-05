// Porównuje klucze wszystkich plików tłumaczeń z językiem bazowym (pl). Kod wyjścia 1 przy różnicach.
import { readdirSync, readFileSync } from 'node:fs'
import { join } from 'node:path'

const dir = join(import.meta.dirname, '..', 'src', 'locales')
const flat = (obj, prefix = '') =>
  Object.entries(obj).flatMap(([k, v]) =>
    v && typeof v === 'object' ? flat(v, `${prefix}${k}.`) : [`${prefix}${k}`],
  )
// Formy liczby mnogiej różnią się między językami (pl: _one/_few/_many, en: _one/_other)
const base = (key) => key.replace(/_(zero|one|two|few|many|other)$/, '')

const files = readdirSync(dir).filter((f) => f.endsWith('.json') && !f.startsWith('._'))
const load = (f) => new Set(flat(JSON.parse(readFileSync(join(dir, f), 'utf8'))).map(base))
const ref = load('pl.json')
let failed = false
for (const f of files.filter((f) => f !== 'pl.json')) {
  const keys = load(f)
  const missing = [...ref].filter((k) => !keys.has(k))
  const extra = [...keys].filter((k) => !ref.has(k))
  if (missing.length || extra.length) failed = true
  console.log(`${f}: ${keys.size} kluczy, brakuje ${missing.length}, nadmiarowych ${extra.length}`)
  missing.slice(0, 50).forEach((k) => console.log(`  - brak: ${k}`))
  extra.slice(0, 50).forEach((k) => console.log(`  + nadmiar: ${k}`))
}
console.log(`pl.json: ${ref.size} kluczy (bazowy)`)

// Klucze zapisane w kodzie dosłownie, np. t('nav.systems'), muszą istnieć w pl.json
const srcDir = join(import.meta.dirname, '..', 'src')
const walk = (d) =>
  readdirSync(d, { withFileTypes: true }).flatMap((e) =>
    e.name.startsWith('._') ? [] : e.isDirectory() ? walk(join(d, e.name)) : /\.(tsx?|jsx?)$/.test(e.name) ? [join(d, e.name)] : [],
  )
const used = new Set()
for (const file of walk(srcDir)) {
  for (const m of readFileSync(file, 'utf8').matchAll(/\bt\(\s*['"]([a-zA-Z0-9_.]+\.[a-zA-Z0-9_.]+)['"]/g)) used.add(m[1])
}
const missingInCode = [...used].filter((k) => !ref.has(k))
missingInCode.forEach((k) => console.log(`  ! użyty w kodzie, brak w pl.json: ${k}`))
console.log(`kod: ${used.size} kluczy dosłownych, brakujących ${missingInCode.length}`)
process.exit(failed || missingInCode.length ? 1 : 0)
