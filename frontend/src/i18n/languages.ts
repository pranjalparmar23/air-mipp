// The registry of supported languages: plain data and lookups, no i18next in here.

import { LOCALES, type LocaleEntry } from './locales'

export const DEFAULT_LANGUAGE = 'en'

export type LanguageDef = Omit<LocaleEntry, 'catalog'>

const registry = new Map<string, LanguageDef>()

export function addLanguageDef(def: LanguageDef): void {
  registry.set(def.code, { code: def.code, name: def.name, dir: def.dir, locale: def.locale })
}

for (const { catalog: _catalog, ...def } of LOCALES) {
  void _catalog
  addLanguageDef(def)
}

/** The supported languages, in the order they were added (English first). */
export function listLanguages(): LanguageDef[] {
  return [...registry.values()]
}

export function getLanguageDef(code: string | null | undefined): LanguageDef | undefined {
  return registry.get(code ?? '')
}

export function isSupportedLanguage(code: unknown): code is string {
  return typeof code === 'string' && registry.has(code)
}

/**
 * Turns what a browser or a saved setting gives ("en-US", "HI_in", " hi ") into a
 * supported code ("en", "hi"), or `undefined` when the language is not supported.
 */
export function normalizeLanguage(value: unknown): string | undefined {
  if (typeof value !== 'string') return undefined
  const base = value.trim().toLowerCase().split(/[-_]/)[0] ?? ''
  return registry.has(base) ? base : undefined
}