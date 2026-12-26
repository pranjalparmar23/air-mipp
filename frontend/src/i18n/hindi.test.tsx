// @vitest-environment jsdom
// The Hindi pilot (Phase 9, task 12, step 4): the catalog really is Hindi, the screens show it,
// and dates and numbers are written the Indian way. Key, placeholder and tag parity with
// English is checked for every language in catalogs.test.ts.

import { act, cleanup, render, screen } from '@testing-library/react'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { afterEach, describe, expect, it } from 'vitest'
import Login from '../auth/Login'
import { flatten } from './catalogTools'
import {
  formatDate,
  formatDecimal,
  formatNumber,
  formatShortDate,
  getLanguage,
  getLanguageDef,
  setLanguage,
  t,
} from './index'
import { en } from './locales/en'
import { hi } from './locales/hi'

const ROUTER_FUTURE = { v7_startTransition: true, v7_relativeSplatPath: true }
const DEVANAGARI = /[\u0900-\u097F]/

// Text that is the same in both languages on purpose: the product name, a unit, a number
// pattern, an e-mail example and the like. Anything else must be translated.
const SAME_ON_PURPOSE = new Set([
  'common.appName',
  'delivery.answerLine',
  'feedback.outOfTen',
  'feedback.scoreOfName',
  'plan.settingsJoin',
  'profileForm.countOf',
  'resume.titlePlaceholder',
  'resume.sizeBytes',
  'resume.sizeKb',
  'resume.sizeMb',
  'workspace.ats',
  'chat.leadThenQuestion',
  'analysis.labelCount',
  'auth.emailPlaceholder',
  'review.idLine',
])

afterEach(async () => {
  cleanup()
  localStorage.clear()
  await setLanguage('en')
})

describe('the Hindi catalog', () => {
  const english = flatten(en)
  const hindi = flatten(hi)

  it('is registered as Hindi, written left to right, with its own name', () => {
    expect(getLanguageDef('hi')).toEqual({
      code: 'hi',
      name: 'हिन्दी',
      dir: 'ltr',
      locale: 'hi-IN',
    })
  })

  it.each([...english.keys()].filter((key) => !SAME_ON_PURPOSE.has(key)))(
    '%s is translated',
    (key) => {
      expect(hindi.get(key)).not.toBe(english.get(key))
      expect(hindi.get(key)).toMatch(DEVANAGARI)
    },
  )

  it.each([...SAME_ON_PURPOSE])('%s is the same on purpose', (key) => {
    expect(hindi.get(key)).toBe(english.get(key))
  })

  it('has no key that is not a real English key', () => {
    expect([...hindi.keys()].filter((key) => !english.has(key))).toEqual([])
  })

  it('writes the plural forms of a count the way Hindi does (one and many)', async () => {
    await setLanguage('hi')
    expect(t('workspace.resumeCount', { count: 1 })).toBe('1 रिज़्यूमे')
    expect(t('workspace.resumeCount', { count: 3 })).toBe('3 रिज़्यूमे')
    expect(t('ranking.showing', { count: 5, shown: 2 })).toBe('5 उम्मीदवारों में से 2 दिख रहे हैं')
    expect(t('ranking.showing', { count: 1, shown: 1 })).toBe('1 उम्मीदवार में से 1 दिख रहे हैं')
  })
})

describe('dates and numbers in Hindi', () => {
  const day = new Date(2026, 11, 26, 14, 15)

  it('writes a date in Hindi, and English as before', async () => {
    const english = formatShortDate(day)
    await setLanguage('hi')
    const hindi = formatShortDate(day)
    expect(hindi).toMatch(/26/)
    expect(hindi).toMatch(DEVANAGARI)
    expect(hindi).not.toBe(english)
    expect(formatDate(day)).toMatch(/2026/)
    await setLanguage('en')
    expect(formatShortDate(day)).toBe(english)
  })

  it('keeps the digits and the fixed decimals, and groups large numbers the Indian way', async () => {
    await setLanguage('hi')
    expect(formatDecimal(7.5, 1)).toBe('7.5')
    expect(formatDecimal(0.15, 1)).toBe('0.1')
    expect(formatDecimal(82, 0)).toBe('82')
    expect(formatNumber(1234567)).toBe('12,34,567')
  })

  it('leaves English numbers as they were', async () => {
    await setLanguage('en')
    expect(formatDecimal(7.5, 1)).toBe('7.5')
    expect(formatNumber(1234567)).toBe('1,234,567')
  })
})

describe('a screen in Hindi', () => {
  function renderLogin() {
    return render(
      <MemoryRouter initialEntries={['/login']} future={ROUTER_FUTURE}>
        <Routes>
          <Route path="/login" element={<Login />} />
        </Routes>
      </MemoryRouter>,
    )
  }

  it('shows the sign-in page in Hindi, and the page language follows', async () => {
    renderLogin()
    expect(screen.getByRole('button', { name: 'Sign In' })).toBeTruthy()
    await act(async () => {
      await setLanguage('hi')
    })
    expect(getLanguage()).toBe('hi')
    expect(screen.getByRole('button', { name: 'साइन इन' })).toBeTruthy()
    expect(screen.getByText('अपने खाते में साइन इन करें')).toBeTruthy()
    expect(screen.getByLabelText('पासवर्ड')).toBeTruthy()
    expect(document.documentElement.lang).toBe('hi')
    expect(document.documentElement.dir).toBe('ltr')
    await act(async () => {
      await setLanguage('en')
    })
    expect(screen.getByRole('button', { name: 'Sign In' })).toBeTruthy()
    expect(document.documentElement.lang).toBe('en')
  })
})

