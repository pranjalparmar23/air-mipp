// Remembers the language the person chose, in this browser only (nothing goes to the server).
// Every call is guarded: storage can be missing (a server, a private window) or full.

export const LANGUAGE_STORAGE_KEY = 'airmipp.language'

/** The saved language code as it was written, or `undefined` when nothing usable is saved. */
export function readSavedLanguage(): string | undefined {
  try {
    const value = globalThis.localStorage?.getItem(LANGUAGE_STORAGE_KEY)
    return value ? value : undefined
  } catch {
    return undefined
  }
}

/** Saves the choice. Gives `false` when the browser would not keep it; the language still changes. */
export function saveLanguage(code: string): boolean {
  try {
    if (!globalThis.localStorage) return false
    globalThis.localStorage.setItem(LANGUAGE_STORAGE_KEY, code)
    return true
  } catch {
    return false
  }
}
