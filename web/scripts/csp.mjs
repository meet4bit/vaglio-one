/**
 * Generuje nagłówki bezpieczeństwa nginx dla zbudowanego frontu (dist/).
 * CSP dopuszcza tylko skrypty z własnej domeny i inline'owe skrypty o znanym skrócie SHA-256
 * (np. ustawienie motywu przed pierwszym renderem), więc wstrzyknięty skrypt nie wykona się.
 * Użycie: node scripts/csp.mjs dist nginx-security.conf
 */
import { createHash } from 'node:crypto'
import { readdirSync, readFileSync, statSync, writeFileSync } from 'node:fs'
import { join } from 'node:path'

const [dist = 'dist', out = 'nginx-security.conf'] = process.argv.slice(2)

const htmlFiles = (dir) => readdirSync(dir).flatMap((name) => {
  const p = join(dir, name)
  if (statSync(p).isDirectory()) return htmlFiles(p)
  return name.endsWith('.html') ? [p] : []
})

// Wykonywalne skrypty inline: bez src i bez typu danych (JSON-LD nie podlega CSP script-src)
const hashes = new Set()
for (const file of htmlFiles(dist)) {
  const html = readFileSync(file, 'utf8')
  for (const m of html.matchAll(/<script(\s[^>]*)?>([\s\S]*?)<\/script\b[^>]*>/gi)) {
    const attrs = m[1] || ''
    if (/\ssrc=/.test(attrs) || /type=["']application\/(ld\+)?json["']/.test(attrs)) continue
    if (!m[2].trim()) continue
    hashes.add(`'sha256-${createHash('sha256').update(m[2]).digest('base64')}'`)
  }
}

// Emulator Auth tylko w lokalnym podglądzie; w produkcji wyłącznie usługi Firebase Auth
const connect = ["'self'", 'https://identitytoolkit.googleapis.com', 'https://securetoken.googleapis.com']
const emulator = process.env.VITE_FIREBASE_AUTH_EMULATOR
if (emulator) connect.push(new URL(emulator).origin)
// Sentry (ingest w regionie UE) i Plausible tylko wtedy, gdy build je włącza
const scripts = ["'self'"]
if (process.env.VITE_SENTRY_DSN) connect.push(new URL(process.env.VITE_SENTRY_DSN).origin)
if (process.env.VITE_PLAUSIBLE_DOMAIN) {
  scripts.push('https://plausible.io')
  connect.push('https://plausible.io')
}

const csp = [
  "default-src 'self'",
  `script-src ${scripts.join(' ')} ${[...hashes].join(' ')}`.trim(),
  // Atrybuty style z prerenderu Reacta wymagają 'unsafe-inline' dla stylów (skrypty go nie mają)
  "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com",
  "font-src 'self' https://fonts.gstatic.com",
  "img-src 'self' data: blob:",
  "media-src 'self'",
  `connect-src ${connect.join(' ')}`,
  "object-src 'none'",
  "base-uri 'self'",
  "form-action 'self'",
  "frame-ancestors 'none'",
].join('; ')

const conf = `# Wygenerowane przez scripts/csp.mjs przy buildzie, nie edytować ręcznie.
add_header Content-Security-Policy "${csp}" always;
add_header Strict-Transport-Security "max-age=31536000; includeSubDomains" always;
add_header X-Frame-Options DENY always;
add_header X-Content-Type-Options nosniff always;
add_header Referrer-Policy strict-origin-when-cross-origin always;
add_header Permissions-Policy "camera=(), microphone=(), geolocation=(), payment=(), usb=()" always;
add_header Cross-Origin-Opener-Policy same-origin always;
`
writeFileSync(out, conf)
console.log(`[csp] ${hashes.size} skrót(ów) skryptów inline → ${out}`)
