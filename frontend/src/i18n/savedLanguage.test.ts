// @vitest-environment jsdom
// The saved language (Phase 9, task 12, step 4): what is written, and which language the app
// starts in. It is a file of its own because each start-up test imports the scaffold afresh
// (vi.resetModules), which must not touch the instance the other test files share.

import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { LANGUAGE_STORAGE_KEY, readSavedLanguage, saveLanguage } from './storage'

beforeEach(() => {
  localStorage.clear()
  vi.resetModules()
})

afterEach(() => {
  vi.restoreAllMocks()
  localStorage.clear()
})

describe('the saved choice', () => {
  it('is kept under one key in this browser', () => {
    expect(LANGUAGE_STORAGE_KEY).toBe('airmipp.language')
    expect(readSavedLanguage()).toBeUndefined()
    expect(saveLanguage('hi')).toBe(true)
    expect(localStorage.getItem('airmipp.language')).toBe('hi')
    expect(readSavedLanguage()).toBe('hi')
  })

  it('gives nothing, and does not throw, when the browser refuses', () => {
    vi.spyOn(Storage.prototype, 'getItem').mockImplementation(() => {
      throw new Error('blocked')
    })
    vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => {
      throw new Error('blocked')
    })
    expect(readSavedLanguage()).toBeUndefined()
    expect(saveLanguage('hi')).toBe(false)
  })
})

describe('the language the app starts in', () => {
  async function start() {
    return import('./index')
  }

  it('is English when nothing is saved', async () => {
    const fresh = await start()
    expect(fresh.getLanguage()).toBe('en')
    expect(document.documentElement.lang).toBe('en')
  })

  it('is the saved language, with the page language and the words to match', async () => {
    localStorage.setItem(LANGUAGE_STORAGE_KEY, 'hi')
    const fresh = await start()
    expect(fresh.i18n.isInitialized).toBe(true)
    expect(fresh.getLanguage()).toBe('hi')
    expect(fresh.t('common.signOut')).toBe('साइन आउट')
    expect(document.documentElement.lang).toBe('hi')
  })

  it.each(['fr', 'HI', 'hi-IN', ' hi', '', 'constructor'])(
    'is English when the saved value is %j, which is not one of the languages',
    async (saved) => {
      localStorage.setItem(LANGUAGE_STORAGE_KEY, saved)
      const fresh = await start()
      expect(fresh.getLanguage()).toBe('en')
      expect(fresh.t('common.signOut')).toBe('Sign out')
    },
  )

  it('is English when the browser will not be read', async () => {
    vi.spyOn(Storage.prototype, 'getItem').mockImplementation(() => {
      throw new Error('blocked')
    })
    const fresh = await start()
    expect(fresh.getLanguage()).toBe('en')
  })

  it('does not take the browser language: a person who has not chosen gets English', async () => {
    vi.spyOn(window.navigator, 'language', 'get').mockReturnValue('hi-IN')
    vi.spyOn(window.navigator, 'languages', 'get').mockReturnValue(['hi-IN', 'hi'])
    const fresh = await start()
    expect(fresh.getLanguage()).toBe('en')
  })

  it('saves a change, and the next start-up reads it', async () => {
    const first = await start()
    await first.setLanguage('hi')
    expect(localStorage.getItem(LANGUAGE_STORAGE_KEY)).toBe('hi')
    vi.resetModules()
    const second = await start()
    expect(second.getLanguage()).toBe('hi')
  })

  it('does not save a language that is not supported', async () => {
    const fresh = await start()
    expect(await fresh.setLanguage('fr')).toBe(false)
    expect(localStorage.getItem(LANGUAGE_STORAGE_KEY)).toBeNull()
  })
})
