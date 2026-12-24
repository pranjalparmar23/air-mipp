import { describe, expect, it } from 'vitest'
import type { FeedbackRubric, RubricDimension } from '../services/api'
import { dimensionsOf, LEGACY_DIMENSIONS } from './feedbackDimensions'

const dimension = (key: string, change: Partial<RubricDimension> = {}): RubricDimension => ({
  key,
  label: `Label of ${key}`,
  short: `Short ${key}`,
  weight: 0.25,
  ...change,
})

const rubric = (dimensions: unknown): { rubric: FeedbackRubric } => ({
  rubric: { id: 'technical', version: 1, ref: 'technical-v1', dimensions: dimensions as RubricDimension[] },
})

const LEGACY = [
  { key: 'communication', label: 'Communication', short: 'Comm.' },
  { key: 'technical_knowledge', label: 'Technical knowledge', short: 'Technical' },
  { key: 'problem_solving', label: 'Problem solving', short: 'Problem solving' },
  { key: 'confidence', label: 'Confidence', short: 'Confidence' },
]

describe('the four fixed dimensions', () => {
  it('are the four the app always scored, with their names', () => {
    expect([...LEGACY_DIMENSIONS]).toEqual(LEGACY)
  })
})

describe('the dimensions of feedback with no rubric', () => {
  it.each([
    ['a missing rubric', {}],
    ['a null rubric', { rubric: null }],
    ['an undefined rubric', { rubric: undefined }],
  ])('are the four fixed ones for %s', (_name, feedback) => {
    expect(dimensionsOf(feedback)).toEqual(LEGACY)
  })

  it('gives a copy, so changing it does not change the four', () => {
    const first = dimensionsOf({})
    first.pop()
    first[0]!.label = 'Changed'

    expect(dimensionsOf({})).toEqual(LEGACY)
    expect([...LEGACY_DIMENSIONS]).toEqual(LEGACY)
  })
})

describe('the dimensions of feedback with a rubric', () => {
  it('are the rubric dimensions, in the order the server gave them', () => {
    const got = dimensionsOf(rubric([dimension('structuring'), dimension('analysis'), dimension('advice')]))

    expect(got.map((d) => d.key)).toEqual(['structuring', 'analysis', 'advice'])
  })

  it('carry the label and the short name of the rubric, and nothing else', () => {
    const got = dimensionsOf(
      rubric([dimension('field_knowledge', { label: 'Knowledge of the field', short: 'Knowledge', weight: 0.3 })]),
    )

    expect(got).toEqual([{ key: 'field_knowledge', label: 'Knowledge of the field', short: 'Knowledge' }])
  })

  it('do not include the four fixed ones', () => {
    const got = dimensionsOf(rubric([dimension('judgement'), dimension('ethics'), dimension('procedure')]))

    expect(got.map((d) => d.key)).not.toContain('communication')
    expect(got).toHaveLength(3)
  })

  it('can be one to five dimensions long', () => {
    for (const n of [1, 3, 5]) {
      const list = Array.from({ length: n }, (_, i) => dimension(`d${i}`))
      expect(dimensionsOf(rubric(list))).toHaveLength(n)
    }
  })

  it('take the key for a missing or blank label, and the label for a missing short name', () => {
    const got = dimensionsOf(
      rubric([
        { key: 'a', short: 'A short', weight: 0.5 },
        { key: 'b', label: '   ', short: '', weight: 0.5 },
        { key: 'c', label: 'Cee', weight: 0.5 },
      ]),
    )

    expect(got).toEqual([
      { key: 'a', label: 'a', short: 'A short' },
      { key: 'b', label: 'b', short: 'b' },
      { key: 'c', label: 'Cee', short: 'Cee' },
    ])
  })

  it('trim the text', () => {
    const got = dimensionsOf(rubric([{ key: ' a ', label: ' Aye ', short: ' A ', weight: 1 }]))

    expect(got).toEqual([{ key: 'a', label: 'Aye', short: 'A' }])
  })

  it('leave out an item with no usable key, and show a repeated key once', () => {
    const got = dimensionsOf(
      rubric([
        dimension('a'),
        { label: 'No key', short: 'N', weight: 1 },
        { key: '', label: 'Blank', short: 'B', weight: 1 },
        { key: 7, label: 'Number', short: 'N', weight: 1 },
        null,
        'a string',
        dimension('a', { label: 'Again' }),
        dimension('b'),
      ]),
    )

    expect(got.map((d) => d.key)).toEqual(['a', 'b'])
    expect(got[0]!.label).toBe('Label of a')
  })

  it.each([
    ['an empty list', []],
    ['a list with nothing usable in it', [null, { label: 'No key' }, { key: '  ' }]],
    ['something that is not a list', { key: 'a' }],
    ['null', null],
    ['a string', 'communication'],
  ])('are the four fixed ones for %s', (_name, dimensions) => {
    expect(dimensionsOf(rubric(dimensions))).toEqual(LEGACY)
  })
})