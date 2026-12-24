import { describe, expect, it } from 'vitest'
import { interviewOptions } from './interviewOptionsFixture'
import {
  NO_CHOICES,
  estimateMinutes,
  isRecommended,
  questionCount,
  startChoices,
} from './interviewSetupModel'

const options = interviewOptions()
const technical = options.interview_types[0]! // 30 minutes, 3 to 10 questions, usually 6
const panel = options.interview_types[1]! // mid and above only
const campus = options.interview_types[2]! // 20 minutes, 4 to 8 questions, intern and entry

describe('isRecommended', () => {
  it('is false when nothing has been chosen', () => {
    expect(isRecommended(technical, null, null)).toBe(false)
  })

  it('is true when the family is on the type list and no level is chosen', () => {
    expect(isRecommended(campus, 'finance', null)).toBe(true)
  })

  it('is false when the family is not on the type list', () => {
    expect(isRecommended(campus, 'healthcare', null)).toBe(false)
  })

  it('is true when the level is on the type list and no family is chosen', () => {
    expect(isRecommended(campus, null, 'entry')).toBe(true)
  })

  it('is false when the level is not on the type list', () => {
    expect(isRecommended(campus, null, 'senior')).toBe(false)
    expect(isRecommended(panel, null, 'entry')).toBe(false)
  })

  it('needs both to fit when both are chosen', () => {
    expect(isRecommended(campus, 'finance', 'entry')).toBe(true)
    expect(isRecommended(campus, 'finance', 'senior')).toBe(false)
    expect(isRecommended(campus, 'healthcare', 'entry')).toBe(false)
    expect(isRecommended(campus, 'healthcare', 'senior')).toBe(false)
  })

  it('is false for an id the lists have never heard of', () => {
    expect(isRecommended(technical, 'astronaut', null)).toBe(false)
    expect(isRecommended(technical, null, 'wizard')).toBe(false)
  })

  it('is false when the type has empty lists', () => {
    const bare = { ...technical, recommended_families: [], recommended_levels: [] }

    expect(isRecommended(bare, 'finance', 'mid')).toBe(false)
  })
})

describe('questionCount', () => {
  it('is the type usual number when nothing was chosen', () => {
    expect(questionCount(technical, null)).toBe(6)
    expect(questionCount(campus, null)).toBe(6)
  })

  it('keeps a number inside the range as it is', () => {
    expect(questionCount(technical, 3)).toBe(3)
    expect(questionCount(technical, 8)).toBe(8)
    expect(questionCount(technical, 10)).toBe(10)
  })

  it('keeps a number inside the range of the type', () => {
    expect(questionCount(technical, 2)).toBe(3)
    expect(questionCount(technical, 99)).toBe(10)
    expect(questionCount(campus, 10)).toBe(8)
    expect(questionCount(campus, 3)).toBe(4)
  })

  it('rounds a number that is not whole', () => {
    expect(questionCount(technical, 5.4)).toBe(5)
    expect(questionCount(technical, 5.6)).toBe(6)
  })

  it('falls back to the usual number for something that is not a number', () => {
    expect(questionCount(technical, Number.NaN)).toBe(6)
    expect(questionCount(technical, Number.POSITIVE_INFINITY)).toBe(6)
  })
})

describe('estimateMinutes', () => {
  it('is the server figure for the default interview when no type is chosen', () => {
    expect(estimateMinutes(null, 6, 30)).toBe(30)
    expect(estimateMinutes(null, 6, 32)).toBe(30)
  })

  it('is the minutes of the type at its usual number of questions', () => {
    expect(estimateMinutes(technical, 6, 30)).toBe(30)
    expect(estimateMinutes(panel, 6, 30)).toBe(45)
    expect(estimateMinutes(campus, 6, 30)).toBe(20)
  })

  it('grows and shrinks with the number of questions', () => {
    expect(estimateMinutes(technical, 10, 30)).toBe(50)
    expect(estimateMinutes(technical, 3, 30)).toBe(15)
  })

  it('rounds to the nearest five', () => {
    expect(estimateMinutes(campus, 4, 30)).toBe(15) // 13.3
    expect(estimateMinutes(campus, 8, 30)).toBe(25) // 26.7
  })

  it('is never under five', () => {
    const quick = { ...technical, minutes: 3, questions: { minimum: 1, default: 6, maximum: 6 } }

    expect(estimateMinutes(quick, 1, 30)).toBe(5)
    expect(estimateMinutes(null, 1, 0)).toBe(5)
  })

  it('does not divide by zero when a type usual number is zero', () => {
    const odd = { ...technical, questions: { minimum: 0, default: 0, maximum: 5 } }

    expect(estimateMinutes(odd, 3, 30)).toBe(30)
  })
})

describe('startChoices', () => {
  it('chooses nothing when nothing was chosen', () => {
    expect(startChoices(options, NO_CHOICES)).toEqual({
      role_family: null,
      level: null,
      interview_type: null,
      max_questions: null,
      language: null,
      voice: null,
    })
  })

  it('passes the family and the level on', () => {
    const got = startChoices(options, { ...NO_CHOICES, familyId: 'finance', levelId: 'senior' })

    expect(got.role_family).toBe('finance')
    expect(got.level).toBe('senior')
  })

  it('sends the type, and no number of questions until one was picked', () => {
    const got = startChoices(options, { ...NO_CHOICES, typeId: 'panel' })

    expect(got.interview_type).toBe('panel')
    expect(got.max_questions).toBeNull()
  })

  it('sends the number picked, kept inside the range of the type', () => {
    expect(startChoices(options, { ...NO_CHOICES, typeId: 'panel', questions: 9 }).max_questions).toBe(9)
    expect(startChoices(options, { ...NO_CHOICES, typeId: 'campus-hr', questions: 9 }).max_questions).toBe(8)
  })

  it('sends no number of questions when there is no type', () => {
    expect(startChoices(options, { ...NO_CHOICES, questions: 7 }).max_questions).toBeNull()
  })

  it('sends no type the server did not offer', () => {
    const got = startChoices(options, { ...NO_CHOICES, typeId: 'karaoke', questions: 5 })

    expect(got.interview_type).toBeNull()
    expect(got.max_questions).toBeNull()
  })

  it('sends no type when the choices could not be loaded', () => {
    const got = startChoices(null, { ...NO_CHOICES, typeId: 'panel', questions: 5 })

    expect(got.interview_type).toBeNull()
    expect(got.max_questions).toBeNull()
  })

  it('sends the language that was picked', () => {
    expect(startChoices(options, { ...NO_CHOICES, language: 'en' }).language).toBe('en')
  })

  it('sends voice only when it was switched on', () => {
    expect(startChoices(options, { ...NO_CHOICES, voice: true }).voice).toBe(true)
    expect(startChoices(options, { ...NO_CHOICES, voice: false }).voice).toBeNull()
  })
})