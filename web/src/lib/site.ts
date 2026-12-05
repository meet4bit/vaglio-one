/**
 * Adresy poza aplikacją, z konfiguracji buildu. Pusta wartość ukrywa element, który z niej korzysta,
 * więc wdrożenie samodzielne nie prowadzi nigdzie do serwisów meet4bit.
 *   VITE_SITE_URL     strona produktu (link „Wróć na stronę” przy logowaniu, podgląd bazy wiedzy w panelu)
 */
const clean = (v: string | undefined) => (v || '').replace(/\/+$/, '')
export const SITE_URL = clean(import.meta.env.VITE_SITE_URL)
