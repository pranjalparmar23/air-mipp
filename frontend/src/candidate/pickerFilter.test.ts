import { describe, expect, it } from 'vitest'
import { filterItems, matchesQuery, normaliseQuery, type PickerItem } from './pickerFilter'

const HEALTHCARE: PickerItem = {
  id: 'healthcare',
  label: 'Healthcare',
  description: 'Caring for patients and supporting clinical and health services.',
  searchText: ['Staff Nurse', 'Physician', 'Pharmacist'],
}
const FINANCE: PickerItem = {
  id: 'finance',
  label: 'Finance and accounting',
  searchText: ['Accountant', 'Auditor'],
}
const CAFE: PickerItem = { id: 'cafe', label: 'Café and catering' }
const ITEMS = [HEALTHCARE, FINANCE, CAFE]

const ids = (items: PickerItem[]) => items.map((i) => i.id)

describe('normaliseQuery', () => {
  it.each([
    ['  Nurse  ', 'nurse'],
    ['NURSE', 'nurse'],
    ['Café', 'cafe'],
    ['Zoë Müller', 'zoe muller'],
    ['', ''],
    ['   ', ''],
  ])('turns %j into %j', (text, expected) => {
    expect(normaliseQuery(text)).toBe(expected)
  })
})

describe('matchesQuery', () => {
  it('matches everything when there are no words', () => {
    for (const query of ['', '   ', '\n\t']) expect(matchesQuery(HEALTHCARE, query)).toBe(true)
  })

  it('finds an item by a part of its label, in any case', () => {
    expect(matchesQuery(HEALTHCARE, 'health')).toBe(true)
    expect(matchesQuery(HEALTHCARE, 'HEALTHCARE')).toBe(true)
    expect(matchesQuery(HEALTHCARE, 'lthca')).toBe(true)
  })

  it('finds an item by its description', () => {
    expect(matchesQuery(HEALTHCARE, 'patients')).toBe(true)
  })

  it('finds an item by one of its extra words, such as an example job title', () => {
    expect(matchesQuery(HEALTHCARE, 'nurse')).toBe(true)
    expect(matchesQuery(FINANCE, 'auditor')).toBe(true)
  })

  it('needs every word to be found, in any order', () => {
    expect(matchesQuery(HEALTHCARE, 'nurse health')).toBe(true)
    expect(matchesQuery(HEALTHCARE, 'health nurse')).toBe(true)
    expect(matchesQuery(HEALTHCARE, 'nurse banking')).toBe(false)
  })

  it('does not find a word that is nowhere in the item', () => {
    expect(matchesQuery(HEALTHCARE, 'accountant')).toBe(false)
    expect(matchesQuery(FINANCE, 'nurse')).toBe(false)
  })

  it('ignores accents on both sides', () => {
    expect(matchesQuery(CAFE, 'cafe')).toBe(true)
    expect(matchesQuery(CAFE, 'Café')).toBe(true)
    expect(matchesQuery({ id: 'x', label: 'Cafe' }, 'café')).toBe(true)
  })

  it('works for an item with no description or extra words', () => {
    expect(matchesQuery({ id: 'a', label: 'Alpha' }, 'alp')).toBe(true)
    expect(matchesQuery({ id: 'a', label: 'Alpha' }, 'undefined')).toBe(false)
  })

  it('does not read the id', () => {
    expect(matchesQuery({ id: 'zzz-secret', label: 'Alpha' }, 'zzz')).toBe(false)
  })
})

describe('filterItems', () => {
  it('keeps every item, in order, when nothing is typed', () => {
    expect(ids(filterItems(ITEMS, ''))).toEqual(['healthcare', 'finance', 'cafe'])
  })

  it('keeps the items that answer, in their own order', () => {
    expect(ids(filterItems(ITEMS, 'and'))).toEqual(['healthcare', 'finance', 'cafe'])
    expect(ids(filterItems(ITEMS, 'accountant'))).toEqual(['finance'])
  })

  it('gives nothing when nothing answers', () => {
    expect(filterItems(ITEMS, 'astronaut')).toEqual([])
  })

  it('keeps the chosen item even when it does not answer, in its place', () => {
    expect(ids(filterItems(ITEMS, 'accountant', 'cafe'))).toEqual(['finance', 'cafe'])
    expect(ids(filterItems(ITEMS, 'astronaut', 'healthcare'))).toEqual(['healthcare'])
  })

  it('does not add a chosen id that is not in the list', () => {
    expect(filterItems(ITEMS, 'astronaut', 'ghost')).toEqual([])
  })

  it('does not change the list it is given', () => {
    const copy = [...ITEMS]
    filterItems(ITEMS, 'nurse')
    expect(ITEMS).toEqual(copy)
  })

  it('keeps the type of the items', () => {
    const rich = [{ id: 'a', label: 'Alpha', extra: 7 }]
    expect(filterItems(rich, 'alp')[0]!.extra).toBe(7)
  })
})