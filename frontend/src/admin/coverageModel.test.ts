import { afterEach, describe, expect, it } from 'vitest'
import { setLanguage } from '../i18n'
import {
  DEFAULT_MINIMUM,
  GAPS_SHOWN,
  MINIMUM_CHOICES,
  TONE_CLASSES,
  cellKey,
  cellView,
  indexCells,
} from './coverageModel'
import { cell, coverage } from './coverageFixture'

afterEach(async () => {
  await setLanguage('en')
})

describe('cellView', () => {
  it('shows a plain number for a cell with enough documents', () => {
    expect(cellView(cell('marketing', 'technical', 4, 'ok'))).toEqual({
      text: '4',
      label: 'marketing, technical: 4 documents, enough',
      tone: 'ok',
    })
  })

  it('says "thin" in words, not only in colour', () => {
    expect(cellView(cell('marketing', 'behavioral', 1, 'thin'))).toEqual({
      text: '1 · thin',
      label: 'marketing, behavioral: 1 document, thin',
      tone: 'thin',
    })
  })

  it('says "none" in words, not only in colour', () => {
    expect(cellView(cell('healthcare', 'technical', 0, 'gap'))).toEqual({
      text: '0 · none',
      label: 'healthcare, technical: 0 documents, none',
      tone: 'gap',
    })
  })

  it('puts a cell that is not judged in brackets, whatever its count', () => {
    const view = cellView(cell('sales', 'case', 2, 'ok', { recommended: false }))
    expect(view.text).toBe('(2)')
    expect(view.tone).toBe('muted')
    expect(view.label).toBe('sales, case: 2 documents, not judged')
  })

  it('does not call a cell that is not judged thin or missing', () => {
    const view = cellView(cell('sales', 'case', 0, 'gap', { recommended: false }))
    expect(view.text).toBe('(0)')
    expect(view.label).toBe('sales, case: 0 documents, not judged')
  })

  it('shows a dash for a type that needs no content', () => {
    const view = cellView(cell('sales', 'aptitude', 0, 'not_needed', { content_types: [] }))
    expect(view.text).toBe('–')
    expect(view.tone).toBe('muted')
    expect(view.label).toBe('sales, aptitude: 0 documents, needs no content')
  })

  it('checks the dash before the brackets', () => {
    const view = cellView(
      cell('sales', 'aptitude', 0, 'not_needed', { recommended: false, content_types: [] }),
    )
    expect(view.text).toBe('–')
    expect(view.label).toBe('sales, aptitude: 0 documents, needs no content')
  })

  it('reads "1 document" and "2 documents" in the label', () => {
    expect(cellView(cell('a', 'b', 1, 'thin')).label).toContain('1 document,')
    expect(cellView(cell('a', 'b', 2, 'thin')).label).toContain('2 documents,')
  })

  it('writes the words in Hindi when the language is Hindi', async () => {
    await setLanguage('hi')
    const thin = cellView(cell('marketing', 'behavioral', 1, 'thin'))
    expect(thin.text).toContain('कम')
    expect(thin.label).toContain('दस्तावेज़')
    expect(cellView(cell('a', 'b', 0, 'gap')).text).toContain('कोई नहीं')
  })

  it('groups large numbers the way the language does', () => {
    expect(cellView(cell('a', 'b', 1234, 'ok')).text).toBe('1,234')
  })
})

describe('indexCells', () => {
  it('finds a cell by family and type', () => {
    const found = indexCells(coverage()).get(cellKey('healthcare', 'technical'))
    expect(found?.status).toBe('gap')
  })

  it('does not mix up a family and a type that share their letters', () => {
    expect(cellKey('ab', 'c')).not.toBe(cellKey('a', 'bc'))
  })

  it('has one entry per cell', () => {
    expect(indexCells(coverage()).size).toBe(6)
  })
})

describe('the choices', () => {
  it('start from what the server uses', () => {
    expect(DEFAULT_MINIMUM).toBe(3)
    expect(MINIMUM_CHOICES).toContain(DEFAULT_MINIMUM)
  })

  it('stay inside what the server accepts, in order, with no repeats', () => {
    for (const n of MINIMUM_CHOICES) {
      expect(Number.isInteger(n) && n >= 1 && n <= 100).toBe(true)
    }
    expect([...MINIMUM_CHOICES]).toEqual([...new Set(MINIMUM_CHOICES)].sort((a, b) => a - b))
  })

  it('list a few gaps before "show all"', () => {
    expect(GAPS_SHOWN).toBeGreaterThan(0)
  })

  it('give every tone its own classes, none of them without a text colour', () => {
    for (const tone of ['ok', 'thin', 'gap', 'muted'] as const) {
      expect(TONE_CLASSES[tone]).toMatch(/text-/)
    }
    expect(new Set(Object.values(TONE_CLASSES)).size).toBe(4)
    expect(TONE_CLASSES.muted).not.toMatch(/bg-/)
  })
})