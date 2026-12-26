// The i18n scaffold (Phase 9, task 12). Screens use it like this:
//
//   const t = useT()                       // inside a component
//   <button>{t('common.cancel')}</button>
//   t('profile.maxSkills', { max: 40 })    // a placeholder
//
//   import { t } from '../i18n'            // outside a component (a model file)
//
// Importing this file starts i18next in English (see instance.ts).
//
// Which one to use:
//   - Text that is drawn (JSX, a placeholder, an aria-label): `const t = useT()` in the
//     component, so it is drawn again when the language changes.
//   - Text made when something happens (a toast, a message announced, an error from a
//     request) and text made by a plain function in a model file: the `t` of this module,
//     which reads the language at the moment it is called. A callback that took the hook's
//     `t` would change identity with the language, and an effect that depends on it would
//     run again (a request sent a second time).
//   - A function that makes words must not keep them in a constant read once at load
//     (`const HINT = t('...')`): make it a function, or a getter.

import { Trans, useTranslation } from 'react-i18next'
import type { TFunction } from 'i18next'
import { i18n } from './instance'
import { saveLanguage } from './storage'
import {
  DEFAULT_LANGUAGE,
  addLanguageDef,
  getLanguageDef,
  isSupportedLanguage,
  listLanguages,
  normalizeLanguage,
  type LanguageDef,
} from './languages'
import type { Catalog } from './locales'

/** A text with tags in it, such as "Drop a PDF, or <link>browse</link>", rendered with real elements. */
export { Trans }

export {
  DEFAULT_LANGUAGE,
  getLanguageDef,
  isSupportedLanguage,
  listLanguages,
  normalizeLanguage,
  i18n,
}
export type { Catalog, LanguageDef }
export {
  dateLocale,
  formatDate,
  formatDateTime,
  formatDecimal,
  formatNumber,
  formatShortDate,
  numberLocale,
} from './format'

/** Translates outside a component. It reads the active language each time it is called. */
export const t: TFunction = i18n.t

/** Translates inside a component, and renders it again when the language changes. */
export function useT(): TFunction {
  return useTranslation().t
}

/** The active language code, and a re-render when it changes. */
export function useLanguage(): string {
  const { i18n: instance } = useTranslation()
  return getLanguageDef(instance.language)?.code ?? DEFAULT_LANGUAGE
}

/** The active language code. */
export function getLanguage(): string {
  return getLanguageDef(i18n.language)?.code ?? DEFAULT_LANGUAGE
}

/**
 * Switches the language and remembers the choice in this browser. A code that is not
 * supported changes nothing and gives `false`. `<html lang dir>` follows by itself
 * (instance.ts).
 */
export async function setLanguage(code: string): Promise<boolean> {
  if (!isSupportedLanguage(code)) return false
  await i18n.changeLanguage(code)
  saveLanguage(code)
  return true
}

/** Adds a language at run time: the same step a new entry in `locales/index.ts` takes. */
export function registerLanguage(def: LanguageDef, catalog: unknown): void {
  addLanguageDef(def)
  i18n.addResourceBundle(def.code, 'translation', catalog as object, true, true)
}
