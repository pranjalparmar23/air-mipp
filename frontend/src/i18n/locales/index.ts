// The languages the app ships with. To add one: write its catalog (typed `Catalog`, so the
// compiler lists what is missing), add an entry here, and the parity tests pick it up.

import { en, type Catalog } from './en'
import { hi } from './hi'

export interface LocaleEntry {
  /** Two-letter code, lowercase (the base of a BCP 47 tag): "en", "hi". */
  code: string
  /** The language's own name, as its speakers write it. Never translated. */
  name: string
  /** Writing direction. */
  dir: 'ltr' | 'rtl'
  /**
   * The BCP 47 tag used to format dates. Left out for English on purpose: today's dates
   * follow the browser's own locale, and English must not change.
   */
  locale?: string
  catalog: Catalog
}

export const LOCALES: readonly LocaleEntry[] = [
  { code: 'en', name: 'English', dir: 'ltr', catalog: en },
  { code: 'hi', name: 'हिन्दी', dir: 'ltr', locale: 'hi-IN', catalog: hi },
]

export type { Catalog }