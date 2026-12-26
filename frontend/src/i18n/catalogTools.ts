// Small helpers for reading a catalog, used by the tests that keep every language in step
// with English (and later by the guard against text written straight into a screen).

export type FlatCatalog = Map<string, string>

/** `{ a: { b: 'x' } }` becomes `a.b -> 'x'`. Anything that is not text is skipped. */
export function flatten(catalog: unknown, prefix = '', out: FlatCatalog = new Map()): FlatCatalog {
  if (catalog === null || typeof catalog !== 'object' || Array.isArray(catalog)) return out
  for (const [key, value] of Object.entries(catalog as Record<string, unknown>)) {
    const path = prefix ? `${prefix}.${key}` : key
    if (typeof value === 'string') out.set(path, value)
    else flatten(value, path, out)
  }
  return out
}

/** The i18next plural suffixes (CLDR categories). */
const PLURAL_SUFFIX = /_(zero|one|two|few|many|other)$/

/** `files_one` and `files_other` are both `files`; other keys are unchanged. */
export function pluralBase(key: string): string {
  return key.replace(PLURAL_SUFFIX, '')
}

export function isPluralKey(key: string): boolean {
  return PLURAL_SUFFIX.test(key)
}

/** A simple tag such as `<link>` or `</link>`: letters and digits only, no attributes. */
const TAG = /<(\/?)([a-z][a-z0-9]*)>/g

/**
 * The tag names a value uses, one for each pair, sorted: "Drop a PDF, or <link>browse</link>"
 * gives `link`. A tag that is not closed (or closed with no opening) is reported as `?name`
 * so that a test can see it.
 */
export function tagsOf(text: string): string[] {
  const open = new Map<string, number>()
  for (const match of text.matchAll(TAG)) {
    const name = match[2] ?? ''
    open.set(name, (open.get(name) ?? 0) + (match[1] === '/' ? -1 : 1))
  }
  const names: string[] = []
  for (const [name, balance] of open) names.push(balance === 0 ? name : `?${name}`)
  return names.sort()
}

/** True when `<` or `>` is left once the simple tags are taken out (real HTML, for example). */
export function hasStrayMarkup(text: string): boolean {
  return /[<>]/.test(text.replace(TAG, ''))
}

/** The placeholder names in a value, sorted and without repeats: "{{a}} {{b}} {{a}}" gives a, b. */
export function placeholdersOf(text: string): string[] {
  const names = new Set<string>()
  for (const match of text.matchAll(/\{\{\s*([^{}\s,]+)[^{}]*\}\}/g)) {
    if (match[1]) names.add(match[1])
  }
  return [...names].sort()
}
