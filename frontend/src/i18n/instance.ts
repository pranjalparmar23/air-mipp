// The one i18next instance. Importing this file starts it, in English, with every
// catalog loaded (they are small), so a component that renders without any provider,
// as in the tests, still shows English text.

import i18next from 'i18next'
import { initReactI18next } from 'react-i18next'
import { getLanguageDef, DEFAULT_LANGUAGE } from './languages'
import { LOCALES } from './locales'

const resources = Object.fromEntries(
  LOCALES.map((entry) => [entry.code, { translation: entry.catalog }]),
)

/** Keeps `<html lang dir>` in step with the language, whoever changed it. */
export function applyDocumentLanguage(code: string | undefined): void {
  if (typeof document === 'undefined') return
  const def = getLanguageDef(code) ?? getLanguageDef(DEFAULT_LANGUAGE)
  if (!def) return
  document.documentElement.lang = def.code
  document.documentElement.dir = def.dir
}

i18next.use(initReactI18next).init({
  lng: DEFAULT_LANGUAGE,
  fallbackLng: DEFAULT_LANGUAGE,
  resources,
  defaultNS: 'translation',
  ns: ['translation'],
  // The resources are in memory, so i18next starts at once: `t()` works right after import.
  // React escapes what it renders, and a second escape would show "&amp;".
  interpolation: { escapeValue: false },
  returnNull: false,
  react: { useSuspense: false },
})

i18next.on('languageChanged', applyDocumentLanguage)
applyDocumentLanguage(i18next.language)

export const i18n = i18next