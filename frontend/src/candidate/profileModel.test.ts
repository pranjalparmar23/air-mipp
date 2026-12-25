import { describe, expect, it } from 'vitest'
import {
  EMPTY_EDUCATION_ROW,
  MAX_CERTIFICATIONS,
  MAX_CERTIFICATION_CHARS,
  MAX_EDUCATION,
  MAX_EXPERIENCE_YEARS,
  MAX_SKILLS,
  MAX_SKILL_CHARS,
  MAX_TEXT_CHARS,
  atsBasisNote,
  checkProfile,
  emptyForm,
  isDeclared,
  parseYears,
  resumeCardCaption,
  serverErrors,
  splitList,
  usedEducation,
  type ProfileForm,
} from './profileModel'

const form = (change: Partial<ProfileForm> = {}): ProfileForm => ({
  ...emptyForm(),
  skills: 'Excel',
  ...change,
})

const row = (institution = '', degree = '', field = '') => ({ institution, degree, field })

describe('the limits', () => {
  it('are the backend limits', () => {
    expect([MAX_SKILLS, MAX_SKILL_CHARS]).toEqual([40, 60])
    expect([MAX_CERTIFICATIONS, MAX_CERTIFICATION_CHARS]).toEqual([20, 100])
    expect([MAX_EDUCATION, MAX_TEXT_CHARS, MAX_EXPERIENCE_YEARS]).toEqual([5, 100, 60])
  })
})

describe('emptyForm', () => {
  it('has nothing in it and a new object every time', () => {
    expect(emptyForm()).toEqual({
      skills: '',
      name: '',
      years: '',
      education: [],
      certifications: '',
    })
    expect(emptyForm()).not.toBe(emptyForm())
    expect(emptyForm().education).not.toBe(emptyForm().education)
  })

  it('has an empty education row to copy', () => {
    expect(EMPTY_EDUCATION_ROW).toEqual({ institution: '', degree: '', field: '' })
  })
})

describe('splitList', () => {
  it('splits at commas', () => {
    expect(splitList('Excel, Word,Tally')).toEqual(['Excel', 'Word', 'Tally'])
  })

  it('splits at new lines of any kind', () => {
    expect(splitList('Excel\nWord\r\nTally\rSAP')).toEqual(['Excel', 'Word', 'Tally', 'SAP'])
  })

  it('does not split at semicolons or spaces', () => {
    expect(splitList('Customer service; Data entry')).toEqual(['Customer service; Data entry'])
  })

  it('trims and folds white space', () => {
    expect(splitList('  Data \t  entry  ,  Excel ')).toEqual(['Data entry', 'Excel'])
  })

  it('drops empty items', () => {
    expect(splitList(',, ,\n\n ,Excel,')).toEqual(['Excel'])
  })

  it('drops a repeat in any case and keeps the first', () => {
    expect(splitList('Excel, excel, EXCEL , Word')).toEqual(['Excel', 'Word'])
  })

  it('gives an empty list for nothing', () => {
    expect(splitList('')).toEqual([])
    expect(splitList('  \n , ')).toEqual([])
  })

  it('keeps accents and other scripts', () => {
    expect(splitList('Gestión, डेटा विश्लेषण')).toEqual(['Gestión', 'डेटा विश्लेषण'])
  })
})

describe('parseYears', () => {
  it('reads nothing as 0, a fresher', () => {
    expect(parseYears('')).toEqual({ ok: true, value: 0 })
    expect(parseYears('   ')).toEqual({ ok: true, value: 0 })
  })

  it.each([
    ['0', 0],
    ['2', 2],
    ['2.5', 2.5],
    ['1.25', 1.25],
    ['60', 60],
    [' 7 ', 7],
    ['05', 5],
  ])('reads %j as %d', (text, value) => {
    expect(parseYears(text)).toEqual({ ok: true, value })
  })

  it.each(['61', '99', '-1', '1e1', '2,5', 'two', '2 years', '1.234', '.5', '5.', '100', '+3', '0x10'])(
    'refuses %j',
    (text) => {
      expect(parseYears(text)).toEqual({ ok: false })
    },
  )
})

describe('usedEducation', () => {
  it('trims every part', () => {
    expect(usedEducation([row(' AIIMS ', ' BSc ', ' Nursing ')])).toEqual([
      row('AIIMS', 'BSc', 'Nursing'),
    ])
  })

  it('drops rows with nothing in them, also ones with only spaces', () => {
    expect(usedEducation([row(), row('  ', ' ', ''), row('', 'MBA')])).toEqual([row('', 'MBA')])
  })

  it('does not change the rows it is given', () => {
    const rows = [row(' A ')]
    usedEducation(rows)
    expect(rows[0]!.institution).toBe(' A ')
  })
})

describe('checkProfile: a good form', () => {
  it('needs only a skill, and sends 0 years', () => {
    expect(checkProfile(form())).toEqual({
      ok: true,
      request: { skills: ['Excel'], experience_years: 0 },
    })
  })

  it('sends the skills as a list', () => {
    const result = checkProfile(form({ skills: 'Excel, Word\nTally' }))
    expect(result.ok && result.request.skills).toEqual(['Excel', 'Word', 'Tally'])
  })

  it('leaves out what was not filled in', () => {
    const result = checkProfile(form({ name: '  ', education: [row()], certifications: ' , ' }))

    expect(result).toEqual({ ok: true, request: { skills: ['Excel'], experience_years: 0 } })
    expect(result.ok && Object.keys(result.request).sort()).toEqual(['experience_years', 'skills'])
  })

  it('sends everything that was filled in', () => {
    const result = checkProfile(
      form({
        skills: 'Triage, BLS',
        name: ' Asha Rao ',
        years: '1.5',
        education: [row('AIIMS', 'BSc Nursing', ''), row(), row('', '', 'Biology')],
        certifications: 'BLS, ACLS',
      }),
    )

    expect(result).toEqual({
      ok: true,
      request: {
        skills: ['Triage', 'BLS'],
        name: 'Asha Rao',
        experience_years: 1.5,
        education: [
          { institution: 'AIIMS', degree: 'BSc Nursing' },
          { field: 'Biology' },
        ],
        certifications: ['BLS', 'ACLS'],
      },
    })
  })

  it('does not change the form', () => {
    const f = form({ education: [row(' A ')], skills: ' Excel , excel ' })
    const before = JSON.stringify(f)
    checkProfile(f)
    expect(JSON.stringify(f)).toBe(before)
  })
})

describe('checkProfile: the limits themselves are allowed', () => {
  const many = (n: number, size = 1) =>
    Array.from({ length: n }, (_, i) => `${i}`.padEnd(size, 'x')).join(',')

  it.each([
    ['40 skills', { skills: many(MAX_SKILLS) }],
    ['a skill of 60 characters', { skills: 'x'.repeat(MAX_SKILL_CHARS) }],
    ['a name of 100 characters', { name: 'n'.repeat(MAX_TEXT_CHARS) }],
    ['60 years', { years: '60' }],
    ['0 years', { years: '0' }],
    ['5 education lines', { education: Array.from({ length: 5 }, (_, i) => row(`S${i}`)) }],
    ['a degree of 100 characters', { education: [row('', 'd'.repeat(MAX_TEXT_CHARS))] }],
    ['20 certificates', { certifications: many(MAX_CERTIFICATIONS) }],
    ['a certificate of 100 characters', { certifications: 'c'.repeat(MAX_CERTIFICATION_CHARS) }],
  ])('%s', (_, change) => {
    expect(checkProfile(form(change)).ok).toBe(true)
  })
})

describe('checkProfile: what is refused', () => {
  const errorsOf = (change: Partial<ProfileForm>) => {
    const result = checkProfile(form(change))
    return result.ok ? null : result.errors
  }
  const many = (n: number) => Array.from({ length: n }, (_, i) => `s${i}`).join(',')

  it('no skill', () => {
    expect(errorsOf({ skills: '' })).toEqual({ skills: 'Add at least one skill.' })
    expect(errorsOf({ skills: ' , \n ,' })).toEqual({ skills: 'Add at least one skill.' })
  })

  it('repeats do not count as extra skills', () => {
    expect(checkProfile(form({ skills: 'a, A, a ,A' })).ok).toBe(true)
    expect(errorsOf({ skills: `${many(MAX_SKILLS)},${many(MAX_SKILLS)}` })).toBeNull()
  })

  it('41 skills', () => {
    expect(errorsOf({ skills: many(MAX_SKILLS + 1) })).toEqual({ skills: 'Up to 40 skills.' })
  })

  it('a skill over 60 characters, named and cut short in the message', () => {
    const errors = errorsOf({ skills: `Excel, ${'y'.repeat(61)}` })
    expect(errors?.skills).toBe(`"${'y'.repeat(24)}…" is longer than 60 characters.`)
  })

  it('a name over 100 characters', () => {
    expect(errorsOf({ name: 'n'.repeat(101) })).toEqual({ name: 'Up to 100 characters.' })
  })

  it.each(['61', '-1', 'two', '1e1', '2,5'])('years %j', (years) => {
    expect(errorsOf({ years })).toEqual({ years: 'A number from 0 to 60, such as 2 or 1.5.' })
  })

  it('six education lines', () => {
    const education = Array.from({ length: 6 }, (_, i) => row(`S${i}`))
    expect(errorsOf({ education })).toEqual({ education: 'Up to 5 lines of education.' })
  })

  it('blank education rows are not counted', () => {
    const education = [...Array.from({ length: 5 }, (_, i) => row(`S${i}`)), row(), row(' ')]
    expect(checkProfile(form({ education })).ok).toBe(true)
  })

  it('an education part over 100 characters', () => {
    const errors = errorsOf({ education: [row('', '', 'f'.repeat(101))] })
    expect(errors?.education).toContain('is longer than 100 characters.')
  })

  it('21 certificates', () => {
    expect(errorsOf({ certifications: many(MAX_CERTIFICATIONS + 1) })).toEqual({
      certifications: 'Up to 20 certificates.',
    })
  })

  it('a certificate over 100 characters', () => {
    const errors = errorsOf({ certifications: 'c'.repeat(101) })
    expect(errors?.certifications).toContain('is longer than 100 characters.')
  })

  it('says everything that is wrong at once', () => {
    const errors = errorsOf({
      skills: '',
      name: 'n'.repeat(101),
      years: 'x',
      certifications: many(25),
    })
    expect(Object.keys(errors ?? {}).sort()).toEqual(['certifications', 'name', 'skills', 'years'])
  })
})

describe('serverErrors', () => {
  it('puts a message beside the field it names', () => {
    const detail = [{ type: 'value_error', loc: ['body', 'skills'], msg: 'Add at least one skill.' }]
    expect(serverErrors(detail)).toEqual({
      fields: { skills: 'Add at least one skill.' },
      general: null,
    })
  })

  it.each([
    ['skills', 'skills'],
    ['name', 'name'],
    ['experience_years', 'years'],
    ['education', 'education'],
    ['certifications', 'certifications'],
  ])('maps %s to the %s field', (loc, field) => {
    const result = serverErrors([{ loc: ['body', loc, 0], msg: 'Bad' }])
    expect(result.fields).toEqual({ [field]: 'Bad' })
  })

  it('keeps the first message for a field', () => {
    const detail = [
      { loc: ['body', 'skills', 3], msg: 'First' },
      { loc: ['body', 'skills', 4], msg: 'Second' },
    ]
    expect(serverErrors(detail).fields.skills).toBe('First')
  })

  it('keeps several fields', () => {
    const detail = [
      { loc: ['body', 'name'], msg: 'A' },
      { loc: ['body', 'experience_years'], msg: 'B' },
    ]
    expect(serverErrors(detail).fields).toEqual({ name: 'A', years: 'B' })
  })

  it('puts a message that names no field of the form in the general one', () => {
    const result = serverErrors([{ loc: ['body'], msg: 'Field required' }])
    expect(result).toEqual({ fields: {}, general: 'Field required' })
  })

  it('does not take a name from the prototype for a field', () => {
    for (const name of ['constructor', '__proto__', 'toString', 'hasOwnProperty']) {
      const result = serverErrors([{ loc: ['body', name], msg: 'Odd' }])
      expect(result).toEqual({ fields: {}, general: 'Odd' })
    }
  })

  it('reads a text detail as the general message', () => {
    expect(serverErrors('Rate limit exceeded')).toEqual({
      fields: {},
      general: 'Rate limit exceeded',
    })
  })

  it.each([undefined, null, 5, {}, '', '   ', [], [null], [{}], [{ loc: ['body', 'skills'] }], [{ msg: 5 }]])(
    'is never silent for %j',
    (detail) => {
      expect(serverErrors(detail)).toEqual({ fields: {}, general: "Couldn't save this profile" })
    },
  )

  it('skips a message with no text but keeps the others', () => {
    const detail = [{ loc: ['body', 'name'], msg: ' ' }, { loc: ['body', 'skills'], msg: 'Bad' }]
    expect(serverErrors(detail).fields).toEqual({ skills: 'Bad' })
  })
})

describe('isDeclared', () => {
  it('is true for a typed profile only', () => {
    expect(isDeclared({ source: 'declared' })).toBe(true)
    expect(isDeclared({ source: 'resume' })).toBe(false)
    expect(isDeclared({ source: 'Declared' })).toBe(false)
    expect(isDeclared({ source: null })).toBe(false)
    expect(isDeclared({})).toBe(false)
    expect(isDeclared(null)).toBe(false)
    expect(isDeclared(undefined)).toBe(false)
  })
})

describe('resumeCardCaption', () => {
  it('says typed for a profile and uploaded for anything else', () => {
    expect(resumeCardCaption({ source: 'declared' }, 'today')).toBe('Typed today')
    expect(resumeCardCaption({ source: 'resume' }, 'today')).toBe('Uploaded today')
    expect(resumeCardCaption({}, 'yesterday')).toBe('Uploaded yesterday')
  })
})

describe('atsBasisNote', () => {
  it('has a note for a typed profile', () => {
    expect(atsBasisNote({ basis: 'declared' })).toBe(
      'Scored on the skills you typed, not on a resume. Formatting and job titles are not part of this score.',
    )
  })

  it.each([{ basis: 'resume' }, { basis: null }, {}, null, undefined])(
    'has none for %j',
    (ats) => {
      expect(atsBasisNote(ats)).toBeNull()
    },
  )
})