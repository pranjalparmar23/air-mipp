// @vitest-environment jsdom
// Dates and numbers (Phase 9, task 12, step 1). English must stay exactly as the app has
// always shown it; another language formats in its own way.

import { afterEach, describe, expect, it } from 'vitest'
import {
  dateLocale,
  formatDate,
  formatDateTime,
  formatDecimal,
  formatNumber,
  formatShortDate,
  numberLocale,
  registerLanguage,
  setLanguage,
} from './index'

// A test language that formats like Hindi (India), under a code of its own.
registerLanguage({ code: 'zz', name: 'Test Hindi', dir: 'ltr', locale: 'hi-IN' }, {})

afterEach(async () => {
  await setLanguage('en')
})

const ISO = '2026-12-26T10:15:00Z'
const DEVANAGARI = /[\u0900-\u097F]/

describe('English keeps the old output', () => {
  it('has no date locale of its own, so dates follow the browser, as before', () => {
    expect(dateLocale()).toBeUndefined()
    expect(numberLocale()).toBe('en-US')
  })

  it('formats a short date as the dashboard always did', () => {
    const old = new Date(ISO).toLocaleDateString(undefined, { month: 'short', day: 'numeric' })
    expect(formatShortDate(ISO)).toBe(old)
  })

  it('formats a decimal as toFixed does, over a wide sweep', () => {
    const values: number[] = [0, 0.04, 0.05, 0.15, 0.25, 0.35, 1.005, 2.675, 7.5, 7.45, 9.95, 10, 99.99, 100]
    let seed = 12345
    const next = () => {
      seed = (seed * 1664525 + 1013904223) % 4294967296
      return seed / 4294967296
    }
    for (let i = 0; i < 2000; i++) values.push((next() - 0.5) * 2000)
    for (const digits of [0, 1, 2, 3]) {
      for (const value of values) {
        for (const signed of [value, -value]) {
          if (Object.is(signed, -0)) continue
          expect(formatDecimal(signed, digits), `${signed}.toFixed(${digits})`).toBe(signed.toFixed(digits))
        }
      }
    }
  })

  it('shows negative zero as zero, like toFixed', () => {
    expect((-0).toFixed(1)).toBe('0.0')
    expect(formatDecimal(-0, 1)).toBe('0.0')
  })

  it('keeps the sign of a small negative number that rounds to zero, like toFixed', () => {
    expect((-0.04).toFixed(1)).toBe('-0.0')
    expect(formatDecimal(-0.04, 1)).toBe('-0.0')
  })

  it('never adds a thousands separator to a decimal', () => {
    expect(formatDecimal(1234567.891, 1)).toBe('1234567.9')
  })

  it('formats a number with grouping', () => {
    expect(formatNumber(1234567)).toBe('1,234,567')
  })
})

describe('dates', () => {
  it('formats a date with its year', () => {
    const out = formatDate(ISO)
    expect(out).toContain('2026')
    expect(out).toBe(
      new Date(ISO).toLocaleDateString(undefined, { year: 'numeric', month: 'short', day: 'numeric' }),
    )
  })

  it('formats a date and time', () => {
    const out = formatDateTime(ISO)
    expect(out).toContain('2026')
    expect(out).toMatch(/\d{1,2}:\d{2}/)
  })

  it.each([
    ['a Date', new Date(ISO)],
    ['a timestamp', new Date(ISO).getTime()],
    ['an ISO string', ISO],
  ])('reads %s', (_name, value) => {
    expect(formatShortDate(value)).not.toBe('')
    expect(formatDate(value)).not.toBe('')
    expect(formatDateTime(value)).not.toBe('')
  })

  it.each([
    ['null', null],
    ['undefined', undefined],
    ['an empty string', ''],
    ['words', 'not a date'],
    ['an invalid Date', new Date('nope')],
    ['NaN', Number.NaN],
    ['an object', {}],
    ['a list', []],
    ['a boolean', true],
  ])('gives the fallback for %s', (_name, value) => {
    expect(formatShortDate(value)).toBe('')
    expect(formatDate(value)).toBe('')
    expect(formatDateTime(value)).toBe('')
    expect(formatShortDate(value, '—')).toBe('—')
    expect(formatDate(value, '—')).toBe('—')
    expect(formatDateTime(value, '—')).toBe('—')
  })
})

describe('numbers', () => {
  it.each([
    ['null', null],
    ['undefined', undefined],
    ['a string', '7.5'],
    ['NaN', Number.NaN],
    ['infinity', Number.POSITIVE_INFINITY],
    ['a boolean', true],
    ['an object', {}],
  ])('gives the fallback for %s', (_name, value) => {
    expect(formatDecimal(value)).toBe('')
    expect(formatDecimal(value, 1, '—')).toBe('—')
    expect(formatNumber(value)).toBe('')
    expect(formatNumber(value, '—')).toBe('—')
  })

  it('uses 1 decimal by default', () => {
    expect(formatDecimal(7)).toBe('7.0')
  })

  it.each([
    [-3, 0],
    [0.9, 0],
    [2.7, 2],
    [25, 20],
    [Number.NaN, 0],
  ])('keeps the digits %j in range (as %j)', (digits, used) => {
    expect(formatDecimal(1.23456789, digits)).toBe(formatDecimal(1.23456789, used))
  })
})

describe('another language formats in its own way', () => {
  it('uses its date locale', async () => {
    await setLanguage('zz')
    expect(dateLocale()).toBe('hi-IN')
    expect(numberLocale()).toBe('hi-IN')
    expect(formatShortDate(ISO)).toMatch(DEVANAGARI)
    expect(formatDate(ISO)).toMatch(DEVANAGARI)
    expect(formatShortDate(ISO)).toBe(
      new Date(ISO).toLocaleDateString('hi-IN', { month: 'short', day: 'numeric' }),
    )
  })

  it('groups a number the way its locale does', async () => {
    await setLanguage('zz')
    expect(formatNumber(1234567)).toBe('12,34,567')
  })

  it('keeps a decimal point and no grouping for a decimal', async () => {
    await setLanguage('zz')
    expect(formatDecimal(1234.5, 1)).toBe('1234.5')
  })

  it('goes back to English output when the language goes back', async () => {
    await setLanguage('zz')
    await setLanguage('en')
    expect(dateLocale()).toBeUndefined()
    expect(formatNumber(1234567)).toBe('1,234,567')
  })
})