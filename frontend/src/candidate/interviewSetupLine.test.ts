import { describe, expect, it } from 'vitest'
import type { InterviewConfig } from '../services/api'
import { roleAndCompany, roleAtCompany, setupLine, setupParts } from './interviewSetupLine'

const PANEL: InterviewConfig = {
  role_family: 'healthcare',
  role_family_label: 'Healthcare',
  level: 'senior',
  level_label: 'Senior',
  interview_type: 'panel',
  interview_type_label: 'Panel interview',
  max_questions: 6,
  minutes: 45,
  language: 'en',
  voice: false,
}

const DEFAULT: InterviewConfig = {
  ...PANEL,
  role_family: 'general',
  role_family_label: 'General',
  level: 'mid',
  level_label: 'Mid level',
  interview_type: 'general',
  interview_type_label: 'Mixed mock interview',
}

describe('setupParts', () => {
  it('is the type, the level and the field, in that order', () => {
    expect(setupParts(PANEL)).toEqual(['Panel interview', 'Senior', 'Healthcare'])
  })

  it('leaves out the "general" field, which only means none was chosen', () => {
    expect(setupParts(DEFAULT)).toEqual(['Mixed mock interview', 'Mid level'])
  })

  it('shows a field that merely has the word general in its name', () => {
    const config = { ...PANEL, role_family: 'general-services', role_family_label: 'General services' }

    expect(setupParts(config)).toEqual(['Panel interview', 'Senior', 'General services'])
  })

  it.each([null, undefined])('is empty for %s', (config) => {
    expect(setupParts(config)).toEqual([])
  })

  it('drops a part that is blank, and trims the others', () => {
    const config = { ...PANEL, interview_type_label: '  Panel interview ', level_label: '   ' }

    expect(setupParts(config)).toEqual(['Panel interview', 'Healthcare'])
  })

  it('does not break on a label that is missing', () => {
    const config = { ...PANEL, level_label: undefined as unknown as string }

    expect(setupParts(config)).toEqual(['Panel interview', 'Healthcare'])
  })
})

describe('setupLine', () => {
  it('joins the parts with a middle dot', () => {
    expect(setupLine(PANEL)).toBe('Panel interview · Senior · Healthcare')
  })

  it('is an empty text, not null, when there is no set-up', () => {
    expect(setupLine(null)).toBe('')
    expect(setupLine(undefined)).toBe('')
  })
})

describe('roleAndCompany', () => {
  it('joins the role and the company with what it is given', () => {
    expect(roleAndCompany('Staff Nurse', 'Acme', ' · ')).toBe('Staff Nurse · Acme')
    expect(roleAndCompany('Staff Nurse', 'Acme', ' at ')).toBe('Staff Nurse at Acme')
  })

  it.each(['', '   ', null, undefined])('is just the role when the company is %j', (company) => {
    expect(roleAndCompany('Staff Nurse', company, ' · ')).toBe('Staff Nurse')
  })

  it('trims both', () => {
    expect(roleAndCompany('  Staff Nurse ', ' Acme  ', ' at ')).toBe('Staff Nurse at Acme')
  })

  it('is just the company when there is no role', () => {
    expect(roleAndCompany('', 'Acme', ' at ')).toBe('Acme')
    expect(roleAndCompany(null, 'Acme', ' at ')).toBe('Acme')
  })

  it('is empty when there is neither', () => {
    expect(roleAndCompany('', '', ' at ')).toBe('')
    expect(roleAndCompany(undefined, undefined, ' at ')).toBe('')
  })
})

describe('roleAtCompany', () => {
  it('says the role at the company', () => {
    expect(roleAtCompany('Staff Nurse', 'Acme')).toBe('Staff Nurse at Acme')
  })

  it('trims both', () => {
    expect(roleAtCompany('  Staff Nurse ', ' Acme  ')).toBe('Staff Nurse at Acme')
  })

  it.each([null, undefined, '', '   '])('gives just the role when the company is %j', (company) => {
    expect(roleAtCompany('Staff Nurse', company)).toBe('Staff Nurse')
  })

  it.each([null, undefined, '', '   '])('gives just the company when the role is %j', (role) => {
    expect(roleAtCompany(role, 'Acme')).toBe('Acme')
  })

  it('gives nothing when there is neither', () => {
    expect(roleAtCompany('', '')).toBe('')
    expect(roleAtCompany(null, undefined)).toBe('')
  })
})
