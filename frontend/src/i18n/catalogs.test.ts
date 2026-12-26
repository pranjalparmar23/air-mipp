// Every language catalog stays in step with English (Phase 9, task 12, step 1).
// English is checked on its own; every other language is checked against it. The
// compiler already refuses a missing or extra key (the type is `Catalog`); these tests
// also check what a type cannot: placeholders, plural forms and empty text.

import { describe, expect, it } from 'vitest'
import {
  flatten,
  hasStrayMarkup,
  isPluralKey,
  placeholdersOf,
  pluralBase,
  tagsOf,
} from './catalogTools'
import { LOCALES } from './locales'
import { en } from './locales/en'

const english = flatten(en)

describe('the English catalog', () => {
  it('has text', () => {
    expect(english.size).toBeGreaterThan(0)
  })

  it.each([...english])('%s is written as a clean sentence or label', (_key, value) => {
    expect(value.trim()).toBe(value)
    expect(value).not.toBe('')
    expect(hasStrayMarkup(value)).toBe(false)
    expect(tagsOf(value).filter((name) => name.startsWith('?'))).toEqual([])
    expect(value).not.toMatch(/\s{2,}/)
  })

  it.each([...english.keys()])('%s is a camelCase key', (key) => {
    for (const part of key.split('.')) {
      expect(part).toMatch(/^[a-z][A-Za-z0-9]*(_(zero|one|two|few|many|other))?$/)
    }
  })

  it('has an "other" form for every plural', () => {
    const bases = new Set([...english.keys()].filter(isPluralKey).map(pluralBase))
    for (const base of bases) {
      expect(english.has(`${base}_other`), `${base}_other`).toBe(true)
    }
  })

  it('writes placeholders in the {{name}} form only', () => {
    for (const [key, value] of english) {
      expect(value.replace(/\{\{\s*[A-Za-z][A-Za-z0-9]*\s*\}\}/g, ''), key).not.toMatch(/[{}]/)
    }
  })

  it('does not mix a text key with a group of the same name', () => {
    for (const key of english.keys()) {
      const parts = key.split('.')
      for (let i = 1; i < parts.length; i++) {
        expect(english.has(parts.slice(0, i).join('.')), key).toBe(false)
      }
    }
  })
})

describe('the language list', () => {
  it('starts with English', () => {
    expect(LOCALES[0]?.code).toBe('en')
  })

  it('has one entry for each code, in lowercase', () => {
    const codes = LOCALES.map((l) => l.code)
    expect(new Set(codes).size).toBe(codes.length)
    for (const code of codes) expect(code).toMatch(/^[a-z]{2}$/)
  })

  it.each(LOCALES.map((l) => [l.code, l] as const))('%s has a name, a direction and a catalog', (_code, locale) => {
    expect(locale.name.trim()).not.toBe('')
    expect(['ltr', 'rtl']).toContain(locale.dir)
    expect(flatten(locale.catalog).size).toBeGreaterThan(0)
  })
})

describe.each(LOCALES.filter((l) => l.code !== 'en').map((l) => [l.code, l] as const))(
  'the %s catalog against English',
  (_code, locale) => {
    const own = flatten(locale.catalog)
    const baseKeys = (m: Map<string, string>) => new Set([...m.keys()].map(pluralBase))

    it('has every key of English and no other', () => {
      expect([...baseKeys(own)].sort()).toEqual([...baseKeys(english)].sort())
    })

    it('has text for every key (no empty value)', () => {
      for (const [key, value] of own) {
        expect(value.trim(), key).not.toBe('')
        expect(value.trim(), key).toBe(value)
      }
    })

    it('uses the same placeholders as English for each text', () => {
      for (const base of baseKeys(english)) {
        const englishForms = [...english].filter(([k]) => pluralBase(k) === base)
        const ownForms = [...own].filter(([k]) => pluralBase(k) === base)
        const wanted = new Set(englishForms.flatMap(([, v]) => placeholdersOf(v)))
        for (const [key, value] of ownForms) {
          for (const name of placeholdersOf(value)) expect(wanted.has(name), `${key}: {{${name}}}`).toBe(true)
        }
        // every placeholder English needs appears in at least one form (a form such as
        // "one" may say "a file" and need no number)
        const used = new Set(ownForms.flatMap(([, v]) => placeholdersOf(v)))
        for (const name of wanted) expect(used.has(name), `${base}: {{${name}}} is missing`).toBe(true)
      }
    })

    it('has no markup other than the simple tags English has', () => {
      for (const [key, value] of own) {
        expect(hasStrayMarkup(value), key).toBe(false)
        expect(tagsOf(value).filter((name) => name.startsWith('?')), key).toEqual([])
      }
    })

    it('uses the same tags as English in each text', () => {
      for (const base of baseKeys(english)) {
        const wanted = new Set(
          [...english].filter(([k]) => pluralBase(k) === base).flatMap(([, v]) => tagsOf(v)),
        )
        for (const [key, value] of [...own].filter(([k]) => pluralBase(k) === base)) {
          expect(new Set(tagsOf(value)), key).toEqual(wanted)
        }
      }
    })
  },
)

describe('the catalog helpers', () => {
  it('flattens nested groups', () => {
    expect([...flatten({ a: { b: 'x', c: { d: 'y' } }, e: 'z' })]).toEqual([
      ['a.b', 'x'],
      ['a.c.d', 'y'],
      ['e', 'z'],
    ])
  })

  it.each([null, undefined, 5, 'text', []])('flattens %j to nothing', (value) => {
    expect(flatten(value).size).toBe(0)
  })

  it('skips values that are not text', () => {
    expect([...flatten({ a: 1, b: null, c: ['x'], d: 'ok' })]).toEqual([['d', 'ok']])
  })

  it('finds plural bases', () => {
    expect(pluralBase('files_one')).toBe('files')
    expect(pluralBase('files_other')).toBe('files')
    expect(pluralBase('files_few')).toBe('files')
    expect(pluralBase('files')).toBe('files')
    expect(pluralBase('a.once')).toBe('a.once')
    expect(isPluralKey('files_one')).toBe(true)
    expect(isPluralKey('files')).toBe(false)
  })

  it('finds the tags of a text', () => {
    expect(tagsOf('Drop a PDF, or <link>browse</link>')).toEqual(['link'])
    expect(tagsOf('<b>a</b> and <i>b</i> and <b>c</b>')).toEqual(['b', 'i'])
    expect(tagsOf('no tags')).toEqual([])
    expect(tagsOf('<b>never closed')).toEqual(['?b'])
    expect(tagsOf('closed only</b>')).toEqual(['?b'])
  })

  it('finds markup that is not a simple tag', () => {
    expect(hasStrayMarkup('<link>fine</link>')).toBe(false)
    expect(hasStrayMarkup('<a href="x">no</a>')).toBe(true)
    expect(hasStrayMarkup('1 < 2')).toBe(true)
    expect(hasStrayMarkup('plain')).toBe(false)
  })

  it('lists placeholder names once each, sorted', () => {
    expect(placeholdersOf('{{b}} and {{a}} and {{b}}')).toEqual(['a', 'b'])
    expect(placeholdersOf('{{ spaced }}')).toEqual(['spaced'])
    expect(placeholdersOf('no placeholders')).toEqual([])
    expect(placeholdersOf('{{count, number}}')).toEqual(['count'])
  })
})
