import * as Sentry from '@sentry/react'

/**
 * Raportowanie błędów frontu do Sentry.
 * Włącza się tylko, gdy build dostał VITE_SENTRY_DSN; lokalnie i w testach nic nie wysyła.
 *
 * Prywatność: bez danych osobowych (sendDefaultPii: false), bez nagrywania sesji (Replay),
 * a z adresów usuwamy parametry zapytań i fragmenty, w których mogłyby być identyfikatory lub tokeny.
 */
const dsn = import.meta.env.VITE_SENTRY_DSN

const stripQuery = (url?: string) => (url ? url.split(/[?#]/)[0] : url)

if (dsn) {
  Sentry.init({
    dsn,
    environment: import.meta.env.VITE_SENTRY_ENV || 'production',
    release: import.meta.env.VITE_RELEASE || undefined,
    sendDefaultPii: false,
    integrations: [Sentry.browserTracingIntegration()],
    tracesSampleRate: 0.1,
    // Nagłówek śledzenia tylko do własnego API, nigdy do usług zewnętrznych (Firebase, Plausible)
    tracePropagationTargets: [/^\/api\//],
    beforeSend(event) {
      if (event.request) {
        event.request.url = stripQuery(event.request.url)
        delete event.request.cookies
        delete event.request.headers
      }
      return event
    },
    // Ślady wydajności: adres strony i adresy żądań w spanach też bez zapytań i fragmentów
    beforeSendTransaction(event) {
      if (event.request) {
        event.request.url = stripQuery(event.request.url)
        delete event.request.query_string
        delete event.request.cookies
        delete event.request.headers
      }
      if (event.transaction) event.transaction = stripQuery(event.transaction)
      for (const span of event.spans ?? []) {
        if (span.description) span.description = span.description.replace(/[?#]\S*/g, '')
        const data = span.data as Record<string, unknown> | undefined
        if (!data) continue
        for (const k of ['url', 'http.url', 'url.full']) if (typeof data[k] === 'string') data[k] = stripQuery(data[k] as string)
        for (const k of ['http.query', 'http.fragment', 'url.query', 'url.fragment']) delete data[k]
      }
      return event
    },
    beforeBreadcrumb(crumb) {
      if (crumb.data?.url) crumb.data.url = stripQuery(String(crumb.data.url))
      if (crumb.data?.to) crumb.data.to = stripQuery(String(crumb.data.to))
      if (crumb.data?.from) crumb.data.from = stripQuery(String(crumb.data.from))
      return crumb
    },
  })
}

export { Sentry }
export const sentryEnabled = Boolean(dsn)
