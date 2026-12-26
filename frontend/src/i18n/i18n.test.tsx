// @vitest-environment jsdom
// The i18n scaffold (Phase 9, task 12, step 1): start-up in English, `t`, `useT`,
// switching languages, English fallback, `<html lang dir>`, and the language list.

import { afterEach, describe, expect, it } from 'vitest'
import { act, cleanup, render, renderHook, screen } from '@testing-library/react'
import {
  DEFAULT_LANGUAGE,
  getLanguage,
  getLanguageDef,
  i18n,
  isSupportedLanguage,
  listLanguages,
  normalizeLanguage,
  registerLanguage,
  setLanguage,
  t,
  useLanguage,
  useT,
} from './index'
import { flatten } from './catalogTools'
import { en } from './locales/en'

// `t` is checked against the English catalog by the compiler; these tests also need keys
// that are not in it (plural and placeholder forms), so they go through this loose view.
const raw = i18n.t.bind(i18n) as unknown as (key: string, options?: object) => string

function Cancel() {
  const translate = useT()
  return <button>{translate('common.cancel')}</button>
}

function Current() {
  const code = useLanguage()
  return <span data-testid="code">{code}</span>
}

registerLanguage(
  { code: 'xx', name: 'Test language', dir: 'rtl', locale: 'ar' },
  { common: { cancel: 'XX-cancel' } },
)

afterEach(async () => {
  cleanup()
  await setLanguage('en')
})

describe('start-up', () => {
  it('starts in English with nothing set up', () => {
    expect(getLanguage()).toBe('en')
    expect(DEFAULT_LANGUAGE).toBe('en')
    expect(i18n.isInitialized).toBe(true)
  })

  it('sets the page language and direction', () => {
    expect(document.documentElement.lang).toBe('en')
    expect(document.documentElement.dir).toBe('ltr')
  })

  it('translates at once, with no provider and no wait', () => {
    expect(t('common.cancel')).toBe('Cancel')
    render(<Cancel />)
    expect(screen.getByRole('button').textContent).toBe('Cancel')
  })

  it('gives the English text of every key in the catalog, never the key', () => {
    for (const [key, value] of flatten(en)) {
      expect(raw(key), key).toBe(value)
    }
  })

  it('lists English first, with its own name', () => {
    const [first] = listLanguages()
    expect(first).toMatchObject({ code: 'en', name: 'English', dir: 'ltr' })
    expect(first?.locale).toBeUndefined()
  })
})

describe('text', () => {
  it('shows an unknown key as itself and does not throw', () => {
    expect(raw('no.such.key')).toBe('no.such.key')
  })

  it('fills a placeholder and leaves markup characters alone', () => {
    i18n.addResources('en', 'translation', { qa: { hello: 'Hello {{name}}' } })
    expect(raw('qa.hello', { name: '<b>Asha & co</b>' })).toBe('Hello <b>Asha & co</b>')
  })

  it('keeps a placeholder with no value visible instead of dropping it', () => {
    i18n.addResources('en', 'translation', { qa: { hello: 'Hello {{name}}' } })
    expect(raw('qa.hello')).toBe('Hello {{name}}')
  })

  it('picks the plural form for the count', () => {
    i18n.addResources('en', 'translation', {
      qa: { files_one: '{{count}} file', files_other: '{{count}} files' },
    })
    expect(raw('qa.files', { count: 0 })).toBe('0 files')
    expect(raw('qa.files', { count: 1 })).toBe('1 file')
    expect(raw('qa.files', { count: 2 })).toBe('2 files')
  })

  it('rejects an unknown key at compile time', () => {
    // @ts-expect-error no such key in the English catalog
    const missing = t('common.noSuchKey')
    expect(missing).toBe('common.noSuchKey')
  })

  it('rejects a key that is a group and not a text, at compile time', () => {
    // @ts-expect-error `common` is a group of keys
    const group = t('common')
    expect(typeof group).toBe('string')
  })
})

describe('switching language', () => {
  it('changes the text, the page language and the direction', async () => {
    expect(await setLanguage('xx')).toBe(true)

    expect(getLanguage()).toBe('xx')
    expect(t('common.cancel')).toBe('XX-cancel')
    expect(document.documentElement.lang).toBe('xx')
    expect(document.documentElement.dir).toBe('rtl')

    expect(await setLanguage('en')).toBe(true)
    expect(t('common.cancel')).toBe('Cancel')
    expect(document.documentElement.lang).toBe('en')
    expect(document.documentElement.dir).toBe('ltr')
  })

  it('falls back to English for a key the language does not have', async () => {
    await setLanguage('xx')
    expect(t('common.close')).toBe('Close')
    expect(t('common.tryAgain')).toBe('Try again')
  })

  it('renders a mounted component again', async () => {
    render(
      <>
        <Cancel />
        <Current />
      </>,
    )
    expect(screen.getByRole('button').textContent).toBe('Cancel')
    expect(screen.getByTestId('code').textContent).toBe('en')

    await act(async () => {
      await setLanguage('xx')
    })

    expect(screen.getByRole('button').textContent).toBe('XX-cancel')
    expect(screen.getByTestId('code').textContent).toBe('xx')
  })

  it('keeps the page language in step when i18next is changed directly', async () => {
    await i18n.changeLanguage('xx')
    expect(document.documentElement.lang).toBe('xx')
    expect(document.documentElement.dir).toBe('rtl')
  })

  it.each(['fr', '', 'EN', 'en-US', ' en'])('refuses %j and changes nothing', async (code) => {
    expect(await setLanguage(code)).toBe(false)
    expect(getLanguage()).toBe('en')
    expect(document.documentElement.lang).toBe('en')
  })

  it.each([null, undefined, 5, {}, []])('refuses %j without throwing', async (code) => {
    expect(await setLanguage(code as never)).toBe(false)
    expect(getLanguage()).toBe('en')
  })

  it('does not change the language when the same one is chosen again', async () => {
    expect(await setLanguage('en')).toBe(true)
    expect(getLanguage()).toBe('en')
  })
})

describe('hooks', () => {
  it('useT gives the same text as t', () => {
    const { result } = renderHook(() => useT())
    expect(result.current('common.close')).toBe(t('common.close'))
  })

  it('useLanguage follows the language', async () => {
    const { result } = renderHook(() => useLanguage())
    expect(result.current).toBe('en')
    await act(async () => {
      await setLanguage('xx')
    })
    expect(result.current).toBe('xx')
  })

  it('useLanguage gives English for a code the registry does not know', async () => {
    await i18n.changeLanguage('qq')
    const { result } = renderHook(() => useLanguage())
    expect(result.current).toBe('en')
    expect(getLanguage()).toBe('en')
    expect(document.documentElement.lang).toBe('en')
    expect(document.documentElement.dir).toBe('ltr')
  })
})

describe('the language list', () => {
  it('knows a registered language', () => {
    expect(isSupportedLanguage('xx')).toBe(true)
    expect(getLanguageDef('xx')).toEqual({
      code: 'xx',
      name: 'Test language',
      dir: 'rtl',
      locale: 'ar',
    })
    expect(listLanguages().map((l) => l.code)).toEqual(expect.arrayContaining(['en', 'xx']))
  })

  it('registering a code again replaces its text, not the list', async () => {
    const before = listLanguages().length
    registerLanguage(
      { code: 'xx', name: 'Test language', dir: 'rtl', locale: 'ar' },
      { common: { cancel: 'XX-cancel-2' } },
    )
    await setLanguage('xx')
    expect(t('common.cancel')).toBe('XX-cancel-2')
    expect(listLanguages()).toHaveLength(before)
  })

  it.each([null, undefined, 5, {}, 'fr', ''])('does not support %j', (code) => {
    expect(isSupportedLanguage(code)).toBe(false)
    expect(getLanguageDef(code as never)).toBeUndefined()
  })

  it.each([
    ['en', 'en'],
    ['en-US', 'en'],
    ['EN_gb', 'en'],
    ['  en  ', 'en'],
    ['xx-YY', 'xx'],
  ])('reads %j as %j', (value, expected) => {
    expect(normalizeLanguage(value)).toBe(expected)
  })

  it.each([null, undefined, 5, {}, '', 'fr', 'fr-CA', '-', 'e'])(
    'does not read %j as a language',
    (value) => {
      expect(normalizeLanguage(value)).toBeUndefined()
    },
  )
})