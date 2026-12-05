/**
 * Tłumaczenia interfejsu.
 *
 * Dodanie języka:
 *  1. skopiuj src/locales/pl.json do src/locales/<kod>.json i przetłumacz wartości (klucze zostają),
 *  2. dopisz język do LANGUAGES poniżej,
 *  3. uruchom `npm run i18n:check`, który wskaże brakujące lub nadmiarowe klucze.
 *
 * API zwraca wyłącznie kody (statusy, klasy AI Act, błędy), a tłumaczenie robi interfejs.
 * Daty i liczby formatuje Intl według bieżącego języka (src/lib/format.ts).
 */
import i18n from 'i18next'
import LanguageDetector from 'i18next-browser-languagedetector'
import { initReactI18next } from 'react-i18next'
import en from '../locales/en.json'
import pl from '../locales/pl.json'

export const LANGUAGES = [
  { code: 'pl', label: 'Polski', resources: pl },
  { code: 'en', label: 'English', resources: en },
] as const

export type LanguageCode = (typeof LANGUAGES)[number]['code']

i18n
  .use(LanguageDetector)
  .use(initReactI18next)
  .init({
    resources: Object.fromEntries(LANGUAGES.map((l) => [l.code, { translation: l.resources }])),
    supportedLngs: LANGUAGES.map((l) => l.code),
    fallbackLng: 'pl',
    nonExplicitSupportedLngs: true,
    interpolation: { escapeValue: false },
    detection: {
      order: ['localStorage', 'navigator'],
      lookupLocalStorage: 'vaglio.lang',
      caches: ['localStorage'],
    },
    returnNull: false,
  })

const syncHtmlLang = (lng: string) => {
  if (typeof document !== 'undefined') document.documentElement.lang = lng
}
syncHtmlLang(i18n.resolvedLanguage ?? 'pl')
i18n.on('languageChanged', syncHtmlLang)

export default i18n
