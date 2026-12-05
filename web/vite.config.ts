import react from '@vitejs/plugin-react'
import { defineConfig, type Plugin } from 'vite'

/**
 * Plausible (analityka bez ciasteczek) tylko w buildzie z VITE_PLAUSIBLE_DOMAIN, np. vaglio.one.
 * Skrypt liczy też przejścia w SPA, linki wychodzące i pobrania.
 * Krótki skrypt inline (kolejka zdarzeń przed załadowaniem) dostaje skrót w CSP (scripts/csp.mjs).
 */
function plausible(): Plugin {
  const domain = process.env.VITE_PLAUSIBLE_DOMAIN
  return {
    name: 'vaglio-plausible',
    apply: 'build',
    transformIndexHtml() {
      if (!domain) return []
      return [
        { tag: 'script', attrs: { defer: true, 'data-domain': domain, src: 'https://plausible.io/js/script.file-downloads.outbound-links.tagged-events.js' }, injectTo: 'head' },
        { tag: 'script', children: 'window.plausible=window.plausible||function(){(window.plausible.q=window.plausible.q||[]).push(arguments)}', injectTo: 'head' },
      ]
    },
  }
}

// Przeglądarka rozmawia z API przez /api (ten sam origin), więc nie potrzebujemy CORS w trybie dev.
export default defineConfig({
  plugins: [react(), plausible()],
  // Drugi punkt wejścia: panel operatora instancji (organizacje, licencje, CMS; src/admin)
  build: { rollupOptions: { input: { main: 'index.html', admin: 'admin.html' } } },
  server: {
    host: '0.0.0.0',
    port: 5173,
    strictPort: true,
    watch: { usePolling: true, interval: 300, ignored: ['**/._*'] },
    proxy: {
      '/api': {
        target: process.env.API_PROXY_TARGET ?? 'http://localhost:8001',
        changeOrigin: true,
        rewrite: (p) => p.replace(/^\/api/, ''),
      },
    },
  },
})
