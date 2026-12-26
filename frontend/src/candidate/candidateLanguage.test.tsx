// @vitest-environment jsdom
// The candidate screens follow the language (Phase 9, task 12, step 2). A made-up language
// "xx" gives a few keys its own words; every other key must still read in English. The
// screens are rendered once and the language is changed under them, so this also proves
// that they draw again by themselves, and that the helper functions in the model files
// read the language each time they are called, not once at load.

import { act, cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it } from 'vitest'
import type { DeliveryNumbers, DeliveryReport } from '../services/api'
import { registerLanguage, setLanguage } from '../i18n'
import DeliveryCard from './DeliveryCard'
import { describeAnswer, describeFillers, describePauses, formatSeconds } from './deliveryFormat'
import { dimensionsOf } from './feedbackDimensions'
import { kindLabel, planSettingsLine, resourceTypeLabel } from './learningPlanModel'
import PlanSettings from './PlanSettings'
import { atsBasisNote, checkProfile, emptyForm, resumeCardCaption } from './profileModel'
import ResumeUpload from './ResumeUpload'
import { roleAtCompany } from './interviewSetupLine'
import SearchablePicker from './SearchablePicker'

registerLanguage(
  { code: 'xx', name: 'Test language', dir: 'ltr' },
  {
    delivery: {
      title: 'XX-how-you-sounded',
      notScored: 'XX-not-scored',
      paceHint: 'XX-pace-hint',
      methodNote: 'XX-method',
      seconds_one: 'XX-{{text}}-sec',
      seconds_other: 'XX-{{text}}-secs',
      longPauses_one: 'XX-{{count}}-pause',
      longPauses_other: 'XX-{{count}}-pauses',
      fillersAtLeast_one: 'XX-atleast-{{count}}-filler',
      fillersAtLeast_other: 'XX-atleast-{{count}}-fillers',
      answerLine: '{{fillers}} / {{pace}} / {{pauses}}',
      atLeast: 'XX-atleast-{{count}}',
    },
    planSettings: { update: 'XX-update', hoursLabel: 'XX-hours' },
    plan: {
      kinds: { tool: 'XX-tool' },
      resourceTypes: { book: 'XX-book', examGuide: 'XX-exam-guide' },
      upToHours: 'XX-upto-{{hours}}',
      freeOnly: 'XX-free',
      settingsJoin: '{{second}} + {{first}}',
    },
    feedback: { dimensions: { communication: { label: 'XX-communication', short: 'XX-comm' } } },
    profile: {
      errors: { skillsRequired: 'XX-add-a-skill', tooLong: 'XX-long-{{text}}-{{max}}' },
      typedCaption: 'XX-typed-{{when}}',
      atsDeclaredNote: 'XX-ats-note',
    },
    resume: { dropPdf: 'XX-drop <browse>XX-browse</browse> XX-here', addResumeTitle: 'XX-upload-a-pdf' },
    picker: { clearSearch: 'XX-clear', shownOf: 'XX-{{matches}}-of-{{total}}' },
    setup: { roleAtCompany: '{{company}} / {{role}}' },
  },
)

afterEach(async () => {
  cleanup()
  await setLanguage('en')
})

const numbers = (change: Partial<DeliveryNumbers> = {}): DeliveryNumbers => ({
  words: 120,
  speaking_seconds: 50,
  pace_wpm: 144,
  fillers: { um: 4 },
  filler_count: 4,
  filler_per_100: 3,
  long_pauses: 1,
  longest_pause_seconds: 1,
  ...change,
})

const report = (): DeliveryReport => ({
  answers_spoken: 2,
  answers_total: 2,
  overall: numbers(),
  per_answer: [
    { answer: 1, ...numbers() },
    { answer: 2, ...numbers() },
  ],
})

describe('a screen drawn again when the language changes', () => {
  it('shows the delivery card in the new language, with English for what is missing', async () => {
    render(<DeliveryCard delivery={report()} />)
    expect(screen.getByText('How you sounded')).toBeTruthy()
    expect(screen.getByText('Pace')).toBeTruthy()

    await act(async () => {
      await setLanguage('xx')
    })

    expect(screen.getByText('XX-how-you-sounded')).toBeTruthy()
    expect(screen.queryByText('How you sounded')).toBeNull()
    // the key xx does not have
    expect(screen.getByText('Pace')).toBeTruthy()
    expect(screen.getByText(/XX-not-scored/)).toBeTruthy()
    expect(screen.getByText('XX-pace-hint')).toBeTruthy()
    expect(screen.getByText('XX-method')).toBeTruthy()

    await act(async () => {
      await setLanguage('en')
    })
    expect(screen.getByText('How you sounded')).toBeTruthy()
  })

  it('shows the plan settings in the new language', async () => {
    render(<PlanSettings applied={{ hours: null, freeOnly: true }} busy={false} onApply={() => {}} />)
    expect(screen.getByRole('button', { name: 'Update plan' })).toBeTruthy()

    await act(async () => {
      await setLanguage('xx')
    })

    expect(screen.getByRole('button', { name: 'XX-update' })).toBeTruthy()
    expect(screen.getByText('XX-hours')).toBeTruthy()
    expect(screen.getByText('Free resources only')).toBeTruthy()
  })

  it('shows a tagged sentence with its real element, in the new language', async () => {
    const { container } = render(<ResumeUpload mode="resume" onClose={() => {}} onSuccess={() => {}} />)
    expect(container.textContent).toContain('Drop a PDF here, or browse')

    await act(async () => {
      await setLanguage('xx')
    })

    expect(container.textContent).toContain('XX-drop XX-browse XX-here')
    const word = screen.getByText('XX-browse')
    expect(word.tagName).toBe('SPAN')
    expect(word.className).toContain('text-[#7CFFC4]')
    expect(screen.getByRole('heading', { name: 'XX-upload-a-pdf' })).toBeTruthy()
  })

  it("shows the picker's own words in the new language", async () => {
    const items = [
      { id: 'a', label: 'Alpha' },
      { id: 'b', label: 'Beta' },
    ]
    const { container } = render(
      <SearchablePicker name="p" legend="Pick" items={items} value={null} onChange={() => {}} searchable />,
    )
    const search = container.querySelector('input[type="search"]') as HTMLInputElement
    fireEvent.change(search, { target: { value: 'alp' } })
    expect(screen.getByRole('button', { name: 'Clear search' })).toBeTruthy()
    expect(screen.getByRole('status').textContent).toBe('1 of 2 shown')

    await act(async () => {
      await setLanguage('xx')
    })

    expect(screen.getByRole('button', { name: 'XX-clear' })).toBeTruthy()
    expect(screen.getByRole('status').textContent).toBe('XX-1-of-2')
    // a key xx does not have stays in English
    expect(search.placeholder).toBe('Search')
  })
})

describe('words made by the model files, read when asked for', () => {
  it('uses the plural rules and words of the language', async () => {
    expect(formatSeconds(1)).toBe('1 second')
    expect(formatSeconds(2)).toBe('2 seconds')
    await setLanguage('xx')
    expect(formatSeconds(1)).toBe('XX-1-sec')
    expect(formatSeconds(2)).toBe('XX-2-secs')
    expect(describePauses(numbers({ long_pauses: 1 })).headline).toBe('XX-1-pause')
    expect(describePauses(numbers({ long_pauses: 3 })).headline).toBe('XX-3-pauses')
    expect(describeFillers(numbers()).headline).toBe('XX-atleast-4')
  })

  it('lets the language order the parts of a sentence', async () => {
    expect(describeAnswer(numbers())).toBe('144 words a minute · at least 4 fillers · 1 long pause')
    await setLanguage('xx')
    expect(describeAnswer(numbers())).toBe('XX-atleast-4-fillers / 144 words a minute / XX-1-pause')
    expect(roleAtCompany('Nurse', 'Acme')).toBe('Acme / Nurse')
  })

  it('reads the label tables as live values', async () => {
    expect(kindLabel('tool')).toBe('Tool')
    expect(resourceTypeLabel('exam-guide')).toBe('Exam guide')
    await setLanguage('xx')
    expect(kindLabel('tool')).toBe('XX-tool')
    expect(kindLabel('skill')).toBe('Skill')
    expect(resourceTypeLabel('book')).toBe('XX-book')
    expect(resourceTypeLabel('exam-guide')).toBe('XX-exam-guide')
    expect(resourceTypeLabel('resource')).toBe('')
  })

  it('reads the fixed feedback axes in the language, and each page gets its own copy', async () => {
    await setLanguage('xx')
    const [first] = dimensionsOf({ rubric: undefined } as never)
    expect(first).toEqual({ key: 'communication', label: 'XX-communication', short: 'XX-comm' })
    await setLanguage('en')
    // a copy taken earlier is plain text and does not change by itself
    expect(first?.label).toBe('XX-communication')
    expect(dimensionsOf({ rubric: undefined } as never)[0]?.label).toBe('Communication')
  })

  it('says the plan settings in the language, and in its order', async () => {
    const plan = { hours_per_week: 6, free_only: true } as never
    expect(planSettingsLine(plan)).toBe('Up to 6 hours a week · Free resources only')
    await setLanguage('xx')
    expect(planSettingsLine(plan)).toBe('XX-free + XX-upto-6')
    expect(planSettingsLine({ hours_per_week: null, free_only: true } as never)).toBe('XX-free')
  })

  it('says form errors and captions in the language', async () => {
    await setLanguage('xx')
    const check = checkProfile(emptyForm())
    expect(check.ok).toBe(false)
    if (!check.ok) expect(check.errors.skills).toBe('XX-add-a-skill')

    const long = checkProfile({ ...emptyForm(), skills: 'x'.repeat(61) })
    if (!long.ok) expect(long.errors.skills).toBe(`XX-long-${'x'.repeat(24)}…-60`)

    expect(resumeCardCaption({ source: 'declared' }, 'today')).toBe('XX-typed-today')
    expect(resumeCardCaption({ source: null }, 'today')).toBe('Uploaded today')
    expect(atsBasisNote({ basis: 'declared' })).toBe('XX-ats-note')
    expect(atsBasisNote({ basis: 'resume' })).toBeNull()
  })
})
