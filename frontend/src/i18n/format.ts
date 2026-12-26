// Dates and numbers in the active language.
//
// English is kept exactly as the app has always shown it:
//   - dates follow the browser's own locale (the old `toLocaleDateString(undefined, ...)`),
//   - numbers use a dot and no grouping (the old `toFixed`), whatever the browser's locale.
// Another language formats both its own way.

import { i18n } from './instance'
import { DEFAULT_LANGUAGE, getLanguageDef } from './languages'

function active() {
  return getLanguageDef(i18n.language) ?? getLanguageDef(DEFAULT_LANGUAGE)
}

/** The tag for dates: the language's own, or `undefined` (the browser's) for English. */
export function dateLocale(): string | undefined {
  return active()?.locale
}

/** The tag for numbers: the language's own, or "en-US" for English. */
export function numberLocale(): string {
  return active()?.locale ?? 'en-US'
}

function toDate(value: unknown): Date | null {
  if (value instanceof Date) return Number.isNaN(value.getTime()) ? null : value
  if (typeof value === 'string' || typeof value === 'number') {
    const date = new Date(value)
    return Number.isNaN(date.getTime()) ? null : date
  }
  return null
}

/** A date such as "Dec 26". An unreadable value gives `fallback` (empty by default). */
export function formatShortDate(value: unknown, fallback = ''): string {
  const date = toDate(value)
  if (!date) return fallback
  return date.toLocaleDateString(dateLocale(), { month: 'short', day: 'numeric' })
}

/** A date with its year, such as "Dec 26, 2026". */
export function formatDate(value: unknown, fallback = ''): string {
  const date = toDate(value)
  if (!date) return fallback
  return date.toLocaleDateString(dateLocale(), {
    year: 'numeric',
    month: 'short',
    day: 'numeric',
  })
}

/** A date and time such as "Dec 26, 2026, 2:15 PM". */
export function formatDateTime(value: unknown, fallback = ''): string {
  const date = toDate(value)
  if (!date) return fallback
  return date.toLocaleString(dateLocale(), {
    year: 'numeric',
    month: 'short',
    day: 'numeric',
    hour: 'numeric',
    minute: '2-digit',
  })
}

/**
 * A number with a fixed count of decimals and no thousands separator. In English it is
 * exactly `value.toFixed(digits)`, as the app has always shown it (`Intl` alone rounds
 * 0.15 to "0.2" where `toFixed` gives "0.1", so the digits are fixed by `toFixed` first
 * and only then written the way the language writes them). A value that is not a finite
 * number gives `fallback`.
 */
export function formatDecimal(value: unknown, digits = 1, fallback = ''): string {
  if (typeof value !== 'number' || !Number.isFinite(value)) return fallback
  const places = Number.isFinite(digits) ? Math.min(Math.max(Math.trunc(digits), 0), 20) : 0
  const fixed = Number(value.toFixed(places))
  return new Intl.NumberFormat(numberLocale(), {
    minimumFractionDigits: places,
    maximumFractionDigits: places,
    useGrouping: false,
  }).format(fixed)
}

/** A whole or decimal number with the language's own grouping ("1,234" or "1,23,456"). */
export function formatNumber(value: unknown, fallback = ''): string {
  if (typeof value !== 'number' || !Number.isFinite(value)) return fallback
  return new Intl.NumberFormat(numberLocale()).format(value)
}