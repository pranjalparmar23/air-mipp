import { describe, expect, it } from 'vitest'
import type { LearningPlanResponse } from '../services/api'
import {
  MAX_HOURS_PER_WEEK,
  MIN_HOURS_PER_WEEK,
  RESOURCE_TYPE_LABELS,
  WEEK_KIND_LABELS,
  appliedChoice,
  kindLabel,
  parseHoursInput,
  planSettingsLine,
  planTotalHours,
  resourceTypeLabel,
  sameChoice,
} from './learningPlanModel'

const plan = (change: Partial<LearningPlanResponse> = {}): LearningPlanResponse => ({
  resume_id: 'r1',
  jd_id: 'j1',
  target_role: 'Staff Nurse',
  weeks: [],
  summary: null,
  sources: [],
  notice: null,
  ...change,
})

const week = (hours: number | null) => ({
  week: 1,
  topic: 'T',
  tasks: [],
  resources: [],
  estimated_hours: hours,
})

describe('the hours range', () => {
  it('is the range of the backend', () => {
    expect([MIN_HOURS_PER_WEEK, MAX_HOURS_PER_WEEK]).toEqual([2, 40])
  })
})

describe('kindLabel', () => {
  it.each([
    ['skill', 'Skill'],
    ['tool', 'Tool'],
    ['soft_skill', 'Soft skill'],
    ['certification', 'Certification'],
    ['domain_knowledge', 'Domain knowledge'],
  ])('names %s', (kind, label) => {
    expect(kindLabel(kind)).toBe(label)
  })

  it('has a label for exactly the five kinds', () => {
    expect(Object.keys(WEEK_KIND_LABELS).sort()).toEqual([
      'certification',
      'domain_knowledge',
      'skill',
      'soft_skill',
      'tool',
    ])
  })

  it.each([' Tool ', 'TOOL'])('forgives spelling: %j', (kind) => {
    expect(kindLabel(kind)).toBe('Tool')
  })

  it.each([undefined, null, '', '  ', 'hobby', 'constructor', '__proto__', 'toString'])(
    'is "Skill" for %j',
    (kind) => {
      expect(kindLabel(kind)).toBe('Skill')
    },
  )
})

describe('resourceTypeLabel', () => {
  it.each([
    ['roadmap', 'Roadmap'],
    ['tutorial', 'Tutorial'],
    ['book', 'Book'],
    ['documentation', 'Docs'],
    ['video', 'Video'],
    ['course', 'Course'],
    ['article', 'Article'],
    ['practice', 'Practice'],
    ['exam-guide', 'Exam guide'],
    ['community', 'Community'],
  ])('names %s', (type, label) => {
    expect(resourceTypeLabel(type)).toBe(label)
  })

  it('has a label for exactly the ten types', () => {
    expect(Object.keys(RESOURCE_TYPE_LABELS)).toHaveLength(10)
  })

  it('forgives case and spaces', () => {
    expect(resourceTypeLabel(' Exam-Guide ')).toBe('Exam guide')
  })

  it.each([undefined, null, '', ' ', 'resource', 'podcast', 'constructor', '__proto__'])(
    'says nothing for %j',
    (type) => {
      expect(resourceTypeLabel(type)).toBe('')
    },
  )
})

describe('parseHoursInput', () => {
  it.each(['', '   '])('treats %j as no limit', (text) => {
    expect(parseHoursInput(text)).toEqual({ ok: true, value: null })
  })

  it.each([
    ['2', 2],
    ['8', 8],
    ['40', 40],
    [' 12 ', 12],
    ['07', 7],
  ])('accepts %j as %i', (text, value) => {
    expect(parseHoursInput(text)).toEqual({ ok: true, value })
  })

  it.each(['1', '0', '41', '100', '999', '-5', '7.5', '1e1', 'many', '8h', '+8', '0x10', '1,5', '٣'])(
    'refuses %j',
    (text) => {
      expect(parseHoursInput(text)).toEqual({ ok: false })
    },
  )

  it('refuses a very long number without turning it into a huge value', () => {
    expect(parseHoursInput('9'.repeat(40))).toEqual({ ok: false })
  })
})

describe('appliedChoice and sameChoice', () => {
  it('reads the settings the server reports', () => {
    expect(appliedChoice(plan({ hours_per_week: 8, free_only: false }))).toEqual({
      hours: 8,
      freeOnly: false,
    })
  })

  it('is no limit and free only for an older server that says nothing', () => {
    expect(appliedChoice(plan())).toEqual({ hours: null, freeOnly: true })
  })

  it.each([null, Number.NaN, Number.POSITIVE_INFINITY])('is no limit for hours %j', (hours) => {
    expect(appliedChoice(plan({ hours_per_week: hours })).hours).toBeNull()
  })

  it('compares both settings', () => {
    const base = { hours: 8, freeOnly: true }
    expect(sameChoice(base, { hours: 8, freeOnly: true })).toBe(true)
    expect(sameChoice(base, { hours: 9, freeOnly: true })).toBe(false)
    expect(sameChoice(base, { hours: null, freeOnly: true })).toBe(false)
    expect(sameChoice(base, { hours: 8, freeOnly: false })).toBe(false)
  })
})

describe('planTotalHours', () => {
  it("uses the server's total, not the weeks'", () => {
    expect(planTotalHours(plan({ total_hours: 22, weeks: [week(50), week(50)] }))).toBe(22)
  })

  it('uses a total of 0', () => {
    expect(planTotalHours(plan({ total_hours: 0, weeks: [week(5)] }))).toBe(0)
  })

  it('adds the weeks up when the server sends no total', () => {
    expect(planTotalHours(plan({ weeks: [week(8), week(null), week(6)] }))).toBe(14)
  })

  it.each([Number.NaN, -3, Number.POSITIVE_INFINITY])(
    'does not trust a total of %j',
    (total_hours) => {
      expect(planTotalHours(plan({ total_hours, weeks: [week(8)] }))).toBe(8)
    },
  )
})

describe('planSettingsLine', () => {
  it('names both settings', () => {
    expect(planSettingsLine(plan({ hours_per_week: 8, free_only: true }))).toBe(
      'Up to 8 hours a week · Free resources only',
    )
  })

  it('names the paid wording when free only is off', () => {
    expect(planSettingsLine(plan({ hours_per_week: null, free_only: false }))).toBe(
      'Paid options allowed',
    )
  })

  it('leaves out the hours when there is no limit', () => {
    expect(planSettingsLine(plan({ hours_per_week: null, free_only: true }))).toBe(
      'Free resources only',
    )
  })

  it('says nothing for an older server', () => {
    expect(planSettingsLine(plan())).toBe('')
  })
})