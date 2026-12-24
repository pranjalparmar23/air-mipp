// @vitest-environment jsdom
import { act, cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import type { AxiosResponse } from 'axios'
import toast from 'react-hot-toast'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import {
  candidateAPI,
  type DeliveryNumbers,
  type DeliveryReport,
  type FeedbackRubric,
  type InterviewConfig,
  type InterviewSession,
  type InterviewFeedback as Feedback,
} from '../services/api'
import InterviewFeedback from './InterviewFeedback'

vi.mock('react-hot-toast', () => ({ default: Object.assign(vi.fn(), { error: vi.fn() }) }))

// ── Helpers ───────────────────────────────────────────────────────────────────

// Opt in to the next router version's behaviour, which also keeps its warnings out of the test output.
const ROUTER_FUTURE = { v7_startTransition: true, v7_relativeSplatPath: true }
const SESSION = 's1'

const numbers = (change: Partial<DeliveryNumbers> = {}): DeliveryNumbers => ({
  words: 120,
  speaking_seconds: 50,
  pace_wpm: 144,
  fillers: { um: 4 },
  filler_count: 4,
  filler_per_100: 3.3,
  long_pauses: 1,
  longest_pause_seconds: 2.4,
  ...change,
})

const delivery = (change: Partial<DeliveryReport> = {}): DeliveryReport => ({
  answers_spoken: 2,
  answers_total: 4,
  overall: numbers(),
  per_answer: [
    { answer: 1, ...numbers() },
    { answer: 2, ...numbers({ pace_wpm: 120 }) },
  ],
  ...change,
})

const feedback = (change: Partial<Feedback> = {}): Feedback => ({
  scores: { communication: 8, technical_knowledge: 7, problem_solving: 6, confidence: 9 },
  overall_score: 7.5,
  strengths: ['Clear structure'],
  improvements: ['Give a number'],
  summary: 'A solid interview.',
  parse_error: false,
  ...change,
})

// What the nine shipped rubrics score, in order: key, label, short name. The labels are
// shortened here; the keys and the short names are the ones of backend/app/llm/rubrics.
const RUBRICS: Record<string, [string, string][]> = {
  behavioral: [['structure', 'Structure'], ['ownership', 'Ownership'], ['conflict_pressure', 'Conflict'], ['self_awareness', 'Self-awareness'], ['motivation_fit', 'Motivation']],
  board: [['field_and_rules', 'Field & rules'], ['judgement_ethics', 'Judgement'], ['composure', 'Composure'], ['record', 'Record'], ['staying_on_question', 'On the question']],
  'campus-hr': [['self_introduction', 'Introduction'], ['strengths_gaps', 'Strengths & gaps'], ['studies_projects', 'Studies'], ['company_motivation', 'Company fit'], ['communication', 'Communication']],
  case: [['structuring', 'Structure'], ['analysis', 'Analysis'], ['prioritising', 'Priorities'], ['recommendation', 'Recommendation'], ['communication', 'Communication']],
  general: [['communication', 'Comm.'], ['technical_knowledge', 'Technical'], ['problem_solving', 'Problem solving'], ['confidence', 'Confidence']],
  panel: [['consistency', 'Consistency'], ['addressing_each_person', 'Each person'], ['follow_ups', 'Follow-ups'], ['composure', 'Composure']],
  'phone-screen': [['introduction', 'Introduction'], ['motivation', 'Motivation'], ['requirements', 'Requirements'], ['logistics', 'Availability'], ['concision', 'Concision']],
  situational: [['judgement', 'Judgement'], ['prioritising', 'Priorities'], ['procedure', 'Procedure'], ['communication_under_pressure', 'Under pressure'], ['ethics', 'Ethics']],
  technical: [['field_knowledge', 'Knowledge'], ['problem_solving', 'Problem solving'], ['application', 'Application'], ['explanation', 'Explaining']],
}

/** Feedback scored by a rubric: scores are 8, 7, 6, 5, 4 in the order of its dimensions. */
const scoredBy = (id: string, change: Partial<Feedback> = {}): Feedback => {
  const dims = RUBRICS[id]!
  const rubric: FeedbackRubric = {
    id,
    version: 1,
    ref: `${id}-v1`,
    dimensions: dims.map(([key, short]) => ({
      key,
      label: `${short} (full)`,
      short,
      weight: 1 / dims.length,
    })),
  }
  const scores = Object.fromEntries(dims.map(([key], i) => [key, 8 - i]))
  return feedback({ scores, rubric, ...change })
}

const ok = <T,>(data: T) => ({ data }) as AxiosResponse<T>

async function open(
  data: Feedback | Error = feedback(),
  about: InterviewSession | Error | Promise<AxiosResponse<InterviewSession>> = new Error('no session'),
) {
  const get = vi.spyOn(candidateAPI, 'getInterviewFeedback')
  if (data instanceof Error) get.mockRejectedValue(data)
  else get.mockResolvedValue(ok(data))
  const session = vi.spyOn(candidateAPI, 'getInterviewSession')
  if (about instanceof Error) session.mockRejectedValue(about)
  else if (about instanceof Promise) session.mockReturnValue(about)
  else session.mockResolvedValue(ok(about))
  const view = render(
    <MemoryRouter initialEntries={[`/candidate/interview/${SESSION}/feedback`]} future={ROUTER_FUTURE}>
      <Routes>
        <Route path="/candidate/interview/:sessionId/feedback" element={<InterviewFeedback />} />
        <Route path="/candidate/interview/:sessionId" element={<p>Interview page</p>} />
        <Route path="/candidate/interview" element={<p>Interview setup page</p>} />
        <Route path="/candidate" element={<p>Dashboard page</p>} />
      </Routes>
    </MemoryRouter>,
  )
  return { ...view, get, session }
}

const card = () => screen.queryByTestId('delivery-card')

beforeEach(() => {
  vi.mocked(toast.error).mockClear()
})

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
})

// ── The page ──────────────────────────────────────────────────────────────────

describe('loading the feedback', () => {
  it('asks for the feedback of this interview and waits', async () => {
    const { get } = await open()

    expect(screen.getByText('Reviewing your interview…')).toBeTruthy()
    await screen.findByText('Overall score')
    expect(get).toHaveBeenCalledWith(SESSION)
  })

  it('shows the scores, the summary and the two lists', async () => {
    await open()

    expect(await screen.findByText('7.5')).toBeTruthy()
    expect(screen.getByText('A solid interview.')).toBeTruthy()
    expect(screen.getByText('Clear structure')).toBeTruthy()
    expect(screen.getByText('Give a number')).toBeTruthy()
    expect(screen.getByText('Communication')).toBeTruthy()
  })

  it('says it could not score the interview when the review was not usable, and tries again', async () => {
    const { get } = await open(feedback({ parse_error: true }))

    expect(await screen.findByText("We couldn't score this one.")).toBeTruthy()
    get.mockResolvedValue(ok(feedback()))
    fireEvent.click(screen.getByRole('button', { name: /Try again/ }))

    expect(await screen.findByText('Overall score')).toBeTruthy()
    expect(get).toHaveBeenCalledTimes(2)
  })

  it('says so, and shows the error, when the call fails', async () => {
    await open(new Error('down'))

    expect(await screen.findByText("We couldn't score this one.")).toBeTruthy()
    expect(toast.error).toHaveBeenCalledTimes(1)
  })

  it('does not show the delivery card when the review could not be read', async () => {
    await open(feedback({ parse_error: true, delivery: delivery() }))

    await screen.findByText("We couldn't score this one.")
    expect(card()).toBeNull()
  })
})

// ── The delivery card on the page ─────────────────────────────────────────────

describe('the delivery card', () => {
  it('is on the page when answers were spoken', async () => {
    await open(feedback({ delivery: delivery() }))

    expect(await screen.findByText('How you sounded')).toBeTruthy()
    expect(screen.getByText('144 words a minute')).toBeTruthy()
  })

  it.each([
    ['null', null],
    ['missing', undefined],
  ])('is not on the page when delivery is %s (an interview that was typed)', async (_name, value) => {
    await open(feedback({ delivery: value }))

    await screen.findByText('Overall score')
    expect(card()).toBeNull()
    expect(screen.queryByText('How you sounded')).toBeNull()
  })

  it('is not on the page when the report is not usable, and the rest of the page still is', async () => {
    await open(feedback({ delivery: { answers_spoken: 'two' } as never }))

    await screen.findByText('Overall score')
    expect(card()).toBeNull()
    expect(screen.getByText('Clear structure')).toBeTruthy()
  })

  it('comes after the breakdown and before what worked', async () => {
    await open(feedback({ delivery: delivery() }))

    const breakdown = await screen.findByText('Breakdown')
    const sounded = screen.getByText('How you sounded')
    const worked = screen.getByText('What worked')
    const before = (a: Node, b: Node) =>
      Boolean(a.compareDocumentPosition(b) & Node.DOCUMENT_POSITION_FOLLOWING)
    expect(before(breakdown, sounded)).toBe(true)
    expect(before(sounded, worked)).toBe(true)
  })

  it('does not change the scores or the lists', async () => {
    const view = await open(feedback({ delivery: null }))
    await screen.findByText('Overall score')
    const without = view.container.querySelectorAll('section').length
    cleanup()

    await open(feedback({ delivery: delivery() }))
    await screen.findByText('How you sounded')

    expect(screen.getByText('7.5')).toBeTruthy()
    expect(screen.getByText('Clear structure')).toBeTruthy()
    expect(document.querySelectorAll('section').length).toBe(without + 1)
  })

  it('says the numbers are not part of the score', async () => {
    await open(feedback({ delivery: delivery() }))

    expect(await screen.findByText(/Not part of your score\./)).toBeTruthy()
  })
})

// ── Keyboard, headings and titles (task 13) ───────────────────────────────────
//
// jsdom cannot run a screen reader or draw a focus ring, so these check what the page gives
// one: headings, landmarks, tab order, where focus lands, names and the page title. How it
// sounds and looks is part of the manual check in docs/architecture/voice.md.

const classesOf = (el: Element) => (el.getAttribute('class') ?? '').split(/\s+/)
const levels = () =>
  screen.getAllByRole('heading').map((h) => [Number(h.tagName.slice(1)), h.textContent] as const)
const stops = () =>
  [
    ...document.querySelectorAll(
      'button:not([disabled]), a[href], input, select, textarea, [tabindex]:not([tabindex="-1"])',
    ),
  ].map((el) => el.textContent?.trim())

describe('the headings of the page', () => {
  it('has one level 1 heading, which names the page', async () => {
    await open()
    await screen.findByText('Overall score')

    const h1 = screen.getAllByRole('heading', { level: 1 })

    expect(h1).toHaveLength(1)
    expect(h1[0]!.textContent).toBe('Your interview feedback')
    expect(classesOf(h1[0]!)).toContain('sr-only')
  })

  it('has a level 2 heading for each part, in reading order', async () => {
    await open()
    await screen.findByText('Overall score')

    expect(levels()).toEqual([
      [1, 'Your interview feedback'],
      [2, 'Overall score'],
      [2, 'Breakdown'],
      [2, 'What worked'],
      [2, 'Work on next'],
    ])
  })

  it('puts the delivery card between the breakdown and what worked', async () => {
    await open(feedback({ delivery: delivery() }))
    await screen.findByText('How you sounded')

    expect(levels().map(([, text]) => text)).toEqual([
      'Your interview feedback',
      'Overall score',
      'Breakdown',
      'How you sounded',
      'What worked',
      'Work on next',
    ])
  })

  it('never skips a level', async () => {
    await open(feedback({ delivery: delivery() }))
    await screen.findByText('How you sounded')

    let before = 0
    for (const [level, text] of levels()) {
      expect(level, String(text)).toBeLessThanOrEqual(before + 1)
      before = level
    }
  })

  it('keeps the parts in a main landmark, and the buttons to leave in a navigation before it', async () => {
    await open(feedback({ delivery: delivery() }))
    await screen.findByText('How you sounded')

    const main = screen.getByRole('main')
    const nav = screen.getByRole('navigation')

    expect(main.contains(screen.getByRole('heading', { name: 'Overall score' }))).toBe(true)
    expect(main.contains(screen.getByTestId('delivery-card'))).toBe(true)
    expect(main.contains(screen.getByRole('heading', { name: 'Work on next' }))).toBe(true)
    expect(main.contains(nav)).toBe(false)
    expect(nav.compareDocumentPosition(main) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
  })

  it('has a level 1 heading when the review could not be read', async () => {
    await open(feedback({ parse_error: true }))

    expect(await screen.findByRole('heading', { level: 1, name: "We couldn't score this one." })).toBeTruthy()
  })
})

describe('moving through the page with the keyboard', () => {
  it('has the two buttons to leave, in that order, before a page with no delivery card', async () => {
    await open()
    await screen.findByText('Overall score')

    expect(stops()).toEqual(['Workspace', 'Practise again'])
  })

  it('goes on to the By answer button, and nowhere else, when the card has one', async () => {
    await open(feedback({ delivery: delivery() }))
    await screen.findByText('How you sounded')

    expect(stops()).toEqual(['Workspace', 'Practise again', 'By answer'])
  })

  it('shows a focus ring on every button and makes each 44 px', async () => {
    await open(feedback({ delivery: delivery() }))
    await screen.findByText('How you sounded')

    for (const name of ['Workspace', 'Practise again', 'By answer']) {
      const c = classesOf(screen.getByRole('button', { name }))
      expect(c, name).toContain('focus-visible:outline')
      expect(c, name).toContain('focus-visible:outline-[#7CFFC4]')
      expect(c, name).toContain('min-h-[44px]')
      expect(c, name).toContain('min-w-[44px]')
    }
  })

  it('shows a focus ring on the buttons of the page that could not score', async () => {
    await open(feedback({ parse_error: true }))
    await screen.findByText("We couldn't score this one.")

    expect(stops()).toEqual(['Try again', 'Back to interview'])
    for (const name of ['Try again', 'Back to interview']) {
      const c = classesOf(screen.getByRole('button', { name }))
      expect(c, name).toContain('focus-visible:outline-[#7CFFC4]')
      expect(c, name).toContain('min-h-[44px]')
    }
  })

  it.each([
    ['Workspace', 'Dashboard page'],
    ['Practise again', 'Interview setup page'],
  ])('%s leads to the right page', async (name, page) => {
    await open()
    await screen.findByText('Overall score')

    fireEvent.click(screen.getByRole('button', { name }))

    expect(await screen.findByText(page)).toBeTruthy()
  })

  it('Back to interview leads to the interview', async () => {
    await open(feedback({ parse_error: true }))
    await screen.findByText("We couldn't score this one.")

    fireEvent.click(screen.getByRole('button', { name: 'Back to interview' }))

    expect(await screen.findByText('Interview page')).toBeTruthy()
  })
})

describe('where the focus goes when the page appears', () => {
  it('stays off the page while it is loading', async () => {
    await open()

    expect(document.activeElement).toBe(document.body)
  })

  it('lands on the heading of the feedback', async () => {
    await open()
    await screen.findByText('Overall score')

    await waitFor(() =>
      expect(document.activeElement).toBe(screen.getByRole('heading', { level: 1 })),
    )
  })

  it('lands on the heading of the page that could not score', async () => {
    await open(feedback({ parse_error: true }))
    await screen.findByText("We couldn't score this one.")

    await waitFor(() =>
      expect(document.activeElement).toBe(screen.getByRole('heading', { level: 1 })),
    )
  })

  it('moves on to the heading of the feedback after Try again', async () => {
    const { get } = await open(feedback({ parse_error: true }))
    await screen.findByText("We couldn't score this one.")
    get.mockResolvedValue(ok(feedback()))

    fireEvent.click(screen.getByRole('button', { name: /Try again/ }))

    await screen.findByText('Overall score')
    await waitFor(() =>
      expect(document.activeElement).toBe(
        screen.getByRole('heading', { level: 1, name: 'Your interview feedback' }),
      ),
    )
  })

  it('is on a heading that the keyboard does not stop at, and that shows no ring of its own', async () => {
    await open(feedback({ parse_error: true }))
    const h1 = await screen.findByRole('heading', { level: 1 })

    expect(h1.getAttribute('tabindex')).toBe('-1')
    expect(classesOf(h1)).toContain('outline-none')
  })
})

describe('the name of the page', () => {
  beforeEach(() => {
    document.title = 'The app'
  })
  afterEach(() => {
    document.title = ''
  })

  it('says it is reviewing, and announces that as a status, while loading', async () => {
    await open()

    expect(document.title).toBe('Reviewing your interview…')
    expect(screen.getByRole('status').textContent).toContain('Reviewing your interview…')
  })

  it('is "Your interview feedback" once it is shown', async () => {
    await open()
    await screen.findByText('Overall score')

    expect(document.title).toBe('Your interview feedback')
  })

  it('says it could not score when it could not', async () => {
    await open(feedback({ parse_error: true }))
    await screen.findByText("We couldn't score this one.")

    expect(document.title).toBe("Couldn't score this interview")
  })

  it('goes back to the title of the app when the page is left', async () => {
    const view = await open()
    await screen.findByText('Overall score')

    view.unmount()

    expect(document.title).toBe('The app')
  })
})

describe('the chart and the bars for a screen reader and for less motion', () => {
  it('describes the chart with the full names of the scores, out of 10', async () => {
    await open()
    await screen.findByText('Overall score')

    const label = screen.getByRole('img').getAttribute('aria-label')

    expect(label).toBe(
      'Radar chart of your scores out of 10: Communication 8, Technical knowledge 7, Problem solving 6, Confidence 9',
    )
  })

  it('stands the loading spinner still when motion is not welcome', async () => {
    const { container } = await open()

    const spinner = container.querySelector('svg')!

    expect(classesOf(spinner)).toContain('animate-spin')
    expect(classesOf(spinner)).toContain('motion-reduce:animate-none')
  })

  it('does not slide the score bars when motion is not welcome', async () => {
    const { container } = await open()
    await screen.findByText('Overall score')

    const bars = container.querySelectorAll('.transition-all')

    expect(bars).toHaveLength(4)
    for (const bar of bars) expect(classesOf(bar)).toContain('motion-reduce:transition-none')
  })
})

// ── The words and colour for a score (task 14) ─────────────────────────────────

const MINT = 'rgb(124, 255, 196)'
const AMBER = 'rgb(255, 200, 87)'
const RED = 'rgb(255, 122, 122)'

describe('what the overall score is called, and its colour', () => {
  it.each([
    [10, 'Offer-ready performance', MINT],
    [8.5, 'Offer-ready performance', MINT],
    [8.4, 'Strong — a few things to sharpen', MINT],
    [7.5, 'Strong — a few things to sharpen', MINT],
    [7, 'Strong — a few things to sharpen', AMBER],
    [6.9, 'Promising, with clear room to grow', AMBER],
    [5, 'Promising, with clear room to grow', AMBER],
    [4.9, 'Needs focused practice', RED],
    [0, 'Needs focused practice', RED],
  ])('a score of %s is called "%s" and shown in %s', async (score, words, colour) => {
    await open(feedback({ overall_score: score }))

    const line = await screen.findByText(words)

    expect((line as HTMLElement).style.color).toBe(colour)
  })

  it('colours each score bar by its own number', async () => {
    const { container } = await open(
      feedback({
        scores: { communication: 9, technical_knowledge: 6, problem_solving: 3, confidence: 7.5 },
      }),
    )
    await screen.findByText('Overall score')

    const bars = [...container.querySelectorAll<HTMLElement>('.transition-all')]

    expect(bars.map((bar) => bar.style.background)).toEqual([MINT, AMBER, RED, MINT])
    expect(bars.map((bar) => bar.style.width)).toEqual(['90%', '60%', '30%', '75%'])
  })
})

describe('a review with parts missing', () => {
  it('shows a score that was not given as zero', async () => {
    const { container } = await open(
      feedback({ scores: { communication: 8 } }),
    )
    await screen.findByText('Overall score')

    const bars = [...container.querySelectorAll<HTMLElement>('.transition-all')]

    expect(bars).toHaveLength(4)
    expect(bars.map((bar) => bar.style.width)).toEqual(['80%', '0%', '0%', '0%'])
    expect(bars[1]!.style.background).toBe(RED)
  })

  it('says so when there are no strengths and no improvements', async () => {
    await open(feedback({ strengths: [], improvements: [] }))

    expect(await screen.findByText('No standout strengths were identified.')).toBeTruthy()
    expect(screen.getByText('No specific improvements were identified.')).toBeTruthy()
  })

  it('does not ask for a review when the address has no interview number', async () => {
    const get = vi.spyOn(candidateAPI, 'getInterviewFeedback')

    render(
      <MemoryRouter initialEntries={['/candidate/feedback-without-number']} future={ROUTER_FUTURE}>
        <Routes>
          <Route path="/candidate/feedback-without-number" element={<InterviewFeedback />} />
        </Routes>
      </MemoryRouter>,
    )
    await act(async () => {})

    expect(screen.queryByText('Overall score')).toBeNull()
    expect(get).not.toHaveBeenCalled()
  })
})

// ── The dimensions come from the rubric (Phase 9, task 8) ───────────────────────

const bars = (container: HTMLElement) => [...container.querySelectorAll<HTMLElement>('.transition-all')]
const axisTexts = (container: HTMLElement) =>
  [...container.querySelectorAll('svg[role="img"] text')].map((t) => t.textContent)

describe('a review scored by a rubric', () => {
  it('shows the labels of the rubric in the breakdown, and not the four fixed ones', async () => {
    await open(scoredBy('board'))

    for (const name of ['Field & rules (full)', 'Judgement (full)', 'Composure (full)', 'Record (full)', 'On the question (full)']) {
      expect(await screen.findByText(name)).toBeTruthy()
    }
    expect(screen.queryByText('Technical knowledge')).toBeNull()
    expect(screen.queryByText('Communication')).toBeNull()
  })

  it('draws one bar for each dimension, with its own score', async () => {
    const { container } = await open(scoredBy('board'))
    await screen.findByText('Overall score')

    expect(bars(container).map((bar) => bar.style.width)).toEqual(['80%', '70%', '60%', '50%', '40%'])
  })

  it('draws the short names beside the chart, in order', async () => {
    const { container } = await open(scoredBy('campus-hr'))
    await screen.findByText('Overall score')

    expect(axisTexts(container)).toEqual(['Introduction', 'Strengths & gaps', 'Studies', 'Company fit', 'Communication'])
  })

  it('describes the chart with the full labels and the scores', async () => {
    await open(scoredBy('panel'))
    await screen.findByText('Overall score')

    expect(screen.getByRole('img').getAttribute('aria-label')).toBe(
      'Radar chart of your scores out of 10: Consistency (full) 8, Each person (full) 7, Follow-ups (full) 6, Composure (full) 5',
    )
  })

  it('draws one corner for each dimension, whether there are four or five', async () => {
    for (const [id, corners] of [['panel', 4], ['behavioral', 5]] as const) {
      const { container, unmount } = await open(scoredBy(id))
      await screen.findByText('Overall score')

      const shape = container.querySelector('svg[role="img"] polygon[stroke="#7CFFC4"]')!
      expect(shape.getAttribute('points')!.split(' ')).toHaveLength(corners)
      expect(container.querySelectorAll('svg[role="img"] circle')).toHaveLength(corners)
      unmount()
    }
  })

  it('shows a dimension the review did not score as zero, and ignores a score the rubric does not have', async () => {
    const data = scoredBy('technical', { scores: { field_knowledge: 9, communication: 10 } })
    const { container } = await open(data)
    await screen.findByText('Overall score')

    expect(bars(container).map((bar) => bar.style.width)).toEqual(['90%', '0%', '0%', '0%'])
    expect(screen.queryByText('Communication')).toBeNull()
  })

  it('colours each bar by its own number', async () => {
    const data = scoredBy('situational', {
      scores: { judgement: 9, prioritising: 6, procedure: 3, communication_under_pressure: 7.5, ethics: 5 },
    })
    const { container } = await open(data)
    await screen.findByText('Overall score')

    expect(bars(container).map((bar) => bar.style.background)).toEqual([MINT, AMBER, RED, MINT, AMBER])
  })

  it('shows the overall score, the summary and the two lists as before', async () => {
    await open(scoredBy('case', { overall_score: 6.4, summary: 'A careful case.' }))

    expect(await screen.findByText('6.4')).toBeTruthy()
    expect(screen.getByText('A careful case.')).toBeTruthy()
    expect(screen.getByText('Clear structure')).toBeTruthy()
    expect(screen.getByText('Promising, with clear room to grow')).toBeTruthy()
  })

  it('uses the labels of the general rubric when that is what scored it', async () => {
    const data = scoredBy('general')
    await open(data)

    expect(await screen.findByText('Technical (full)')).toBeTruthy()
    expect(screen.getAllByText(/\(full\)$/)).toHaveLength(4)
  })
})

describe('a review with no rubric', () => {
  it.each([
    ['null', { rubric: null }],
    ['missing', {}],
    ['with no dimensions', { rubric: { id: 'x', version: 1, ref: 'x-v1', dimensions: [] } }],
  ])('shows the four fixed dimensions when the rubric is %s', async (_name, change) => {
    const { container } = await open(feedback(change))
    await screen.findByText('Overall score')

    expect(screen.getByText('Technical knowledge')).toBeTruthy()
    expect(bars(container).map((bar) => bar.style.width)).toEqual(['80%', '70%', '60%', '90%'])
    expect(axisTexts(container)).toEqual(['Comm.', 'Technical', 'Problem solving', 'Confidence'])
  })
})

describe('the chart fits its names', () => {
  // The names are about 6.3 px a character at the size of the chart: a conservative width.
  const CHARACTER = 6.3

  it.each(Object.keys(RUBRICS))('keeps every axis name of the %s rubric inside the picture', async (id) => {
    const { container } = await open(scoredBy(id))
    await screen.findByText('Overall score')

    const svg = container.querySelector('svg[role="img"]')!
    const [, , width] = svg.getAttribute('viewBox')!.split(' ').map(Number)
    for (const text of svg.querySelectorAll('text')) {
      const x = Number(text.getAttribute('x'))
      const size = text.textContent!.length * CHARACTER
      const anchor = text.getAttribute('text-anchor')
      const from = anchor === 'end' ? x - size : anchor === 'middle' ? x - size / 2 : x
      expect(from, text.textContent!).toBeGreaterThanOrEqual(0)
      expect(from + size, text.textContent!).toBeLessThanOrEqual(width!)
    }
  })

  it('is wide enough for the longest short name beside a side corner', async () => {
    const { container } = await open(scoredBy('campus-hr'))
    await screen.findByText('Overall score')

    expect(container.querySelector('svg[role="img"]')!.getAttribute('viewBox')).toBe('0 0 480 320')
  })

  it('is allowed to be as wide as it is drawn, so the names are not shrunk', async () => {
    const { container } = await open(scoredBy('campus-hr'))
    await screen.findByText('Overall score')

    expect(classesOf(container.querySelector('svg[role="img"]')!)).toContain('max-w-[480px]')
  })
})

// ── What the interview was, above the score (Phase 9, task 8) ──────────────────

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

const interview = (change: Partial<InterviewSession> = {}): InterviewSession => ({
  session_id: SESSION,
  company: 'Acme',
  role: 'Staff Nurse',
  messages: [],
  question_number: 6,
  max_questions: 6,
  session_complete: true,
  feedback_ready: true,
  sources: [],
  notice: null,
  config: PANEL,
  ...change,
})

describe('what the interview was', () => {
  const strip = () => screen.queryByText(/Panel interview|Mixed mock|Staff Nurse/)

  it('asks for the interview of this feedback', async () => {
    const { session } = await open(feedback(), interview())
    await screen.findByText('Overall score')

    expect(session).toHaveBeenCalledWith(SESSION)
  })

  it('shows the role, the company, the type, the level and the field', async () => {
    await open(feedback(), interview())
    await screen.findByText('Overall score')

    expect((await screen.findByText(/Staff Nurse/)).textContent).toBe(
      'Staff Nurse at Acme · Panel interview · Senior · Healthcare',
    )
  })

  it('shows the role alone when there was no company', async () => {
    await open(feedback(), interview({ company: '' }))
    await screen.findByText('Overall score')

    expect((await screen.findByText(/Staff Nurse/)).textContent).toBe(
      'Staff Nurse · Panel interview · Senior · Healthcare',
    )
  })

  it('shows only the role and the company when the interview has no set-up', async () => {
    await open(feedback(), interview({ config: null }))
    await screen.findByText('Overall score')

    expect((await screen.findByText(/Staff Nurse/)).textContent).toBe('Staff Nurse at Acme')
  })

  it('shows nothing, and says nothing, when the interview cannot be read', async () => {
    await open(feedback(), new Error('gone'))
    await screen.findByText('Overall score')
    await act(async () => {})

    expect(strip()).toBeNull()
    expect(toast.error).not.toHaveBeenCalled()
    expect(screen.getByText('A solid interview.')).toBeTruthy()
  })

  it('shows nothing when the interview has no role, no company and no set-up', async () => {
    await open(feedback(), interview({ role: '', company: '', config: null }))
    await screen.findByText('Overall score')
    await act(async () => {})

    expect(document.querySelector('main > p')).toBeNull()
  })

  it('adds the line when the interview comes after the feedback', async () => {
    let arrive!: (value: AxiosResponse<InterviewSession>) => void
    await open(feedback(), new Promise((resolve) => (arrive = resolve)))
    await screen.findByText('Overall score')
    expect(strip()).toBeNull()

    await act(async () => arrive(ok(interview())))

    expect(strip()).not.toBeNull()
  })

  it('does not ask for the interview again when the feedback is tried again', async () => {
    const { get, session } = await open(feedback({ parse_error: true }), interview())
    await screen.findByText("We couldn't score this one.")
    get.mockResolvedValue(ok(feedback()))

    fireEvent.click(screen.getByRole('button', { name: 'Try again' }))
    await screen.findByText('Overall score')

    expect(session).toHaveBeenCalledTimes(1)
  })

  it('does not show the line on the page that says the review failed', async () => {
    await open(feedback({ parse_error: true }), interview())
    await screen.findByText("We couldn't score this one.")

    expect(strip()).toBeNull()
  })
})