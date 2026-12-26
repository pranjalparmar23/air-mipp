// @vitest-environment jsdom
import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import type { AxiosResponse } from 'axios'
import toast from 'react-hot-toast'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import {
  candidateAPI,
  type ATSScoreResponse,
  type LearningPlanResponse,
  type RoadmapWeek,
} from '../services/api'
import { auditScreen } from '../shared/screenAuditFixture'
import AnalysisView from './AnalysisView'

vi.mock('react-hot-toast', () => ({ default: Object.assign(vi.fn(), { error: vi.fn() }) }))

// ── Helpers ───────────────────────────────────────────────────────────────────

// Opt in to the next router version's behaviour, which also keeps its warnings out of the test output.
const ROUTER_FUTURE = { v7_startTransition: true, v7_relativeSplatPath: true }

const ok = <T,>(data: T) => ({ data }) as AxiosResponse<T>

const ats: ATSScoreResponse = {
  resume_id: 'r1',
  jd_id: 'j1',
  ats_score: 70,
  matching_keywords: [],
  missing_keywords: [],
  formatting_issues: [],
  recommendations: [],
  summary: null,
}

const week = (change: Partial<RoadmapWeek> = {}): RoadmapWeek => ({
  week: 1,
  topic: 'Triage basics',
  kind: 'skill',
  goal: 'Sort five cases by urgency and explain each choice.',
  tasks: ['Read the triage scale', 'Sort five written cases'],
  resources: [{ title: 'Official triage guide', url: '', type: 'documentation' }],
  estimated_hours: 8,
  ...change,
})

const plan = (change: Partial<LearningPlanResponse> = {}): LearningPlanResponse => ({
  resume_id: 'r1',
  jd_id: 'j1',
  target_role: 'Staff Nurse',
  role_family: 'healthcare',
  total_weeks: 2,
  total_hours: 14,
  hours_per_week: null,
  free_only: true,
  weeks: [week(), week({ week: 2, topic: 'Basic life support', kind: 'certification', estimated_hours: 6 })],
  summary: 'A two-week plan.',
  sources: [],
  notice: null,
  ...change,
})

function open(first: LearningPlanResponse | Error | Promise<AxiosResponse<LearningPlanResponse>> = plan()) {
  vi.spyOn(candidateAPI, 'getATSScore').mockResolvedValue(ok(ats))
  const get = vi.spyOn(candidateAPI, 'getLearningPlan')
  if (first instanceof Error) get.mockRejectedValue(first)
  else if (first instanceof Promise) get.mockReturnValue(first)
  else get.mockResolvedValue(ok(first))
  render(
    <MemoryRouter initialEntries={['/analysis?resume=r1&jd=j1']} future={ROUTER_FUTURE}>
      <Routes>
        <Route path="/analysis" element={<AnalysisView />} />
        <Route path="/candidate" element={<p>Workspace page</p>} />
      </Routes>
    </MemoryRouter>,
  )
  return get
}

async function openPlan(first?: LearningPlanResponse | Error | Promise<AxiosResponse<LearningPlanResponse>>) {
  const get = open(first)
  await screen.findByText('70')
  fireEvent.click(screen.getByRole('tab', { name: /Learning plan/ }))
  return get
}

const hours = () => screen.getByLabelText('Hours per week') as HTMLInputElement
const toggle = () => screen.getByRole('switch', { name: 'Free resources only' })
const update = () => screen.getByRole('button', { name: /^(Update plan|Updating…)$/ })

beforeEach(() => {
  vi.mocked(toast.error).mockClear()
})

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
})

// ── The plan, as before and with the new fields ───────────────────────────────

describe('the first plan', () => {
  it('is asked for with the two ids and nothing else, as it always was', async () => {
    const get = await openPlan()
    await screen.findByText('Triage basics')

    expect(get).toHaveBeenCalledTimes(1)
    expect(get.mock.calls[0]).toEqual(['r1', 'j1'])
  })

  it('shows the weeks, the goals and the tasks', async () => {
    await openPlan()

    expect(await screen.findByText('Triage basics')).toBeTruthy()
    // Both weeks of the sample carry the same goal and tasks
    expect(screen.getAllByText('Sort five cases by urgency and explain each choice.')).toHaveLength(2)
    expect(screen.getAllByText('Read the triage scale')).toHaveLength(2)
    expect(screen.getByText('Basic life support')).toBeTruthy()
  })

  it('names the kind of each week', async () => {
    await openPlan()
    await screen.findByText('Triage basics')

    expect(screen.getByText('Skill')).toBeTruthy()
    expect(screen.getByText('Certification')).toBeTruthy()
  })

  it('shows "Skill" for a week from an older server that sends no kind', async () => {
    await openPlan(plan({ weeks: [week({ kind: undefined })], total_hours: 8 }))

    await screen.findByText('Triage basics')
    expect(screen.getByText('Skill')).toBeTruthy()
  })

  it('shows the type of a resource before its title', async () => {
    await openPlan(
      plan({
        weeks: [
          week({
            resources: [
              { title: 'Mock exam', url: '', type: 'exam-guide' },
              { title: 'Local study group', url: '', type: 'community' },
              { title: 'Something', url: '', type: 'resource' },
            ],
          }),
        ],
      }),
    )

    await screen.findByText('Triage basics')
    expect(screen.getByText('Exam guide')).toBeTruthy()
    expect(screen.getByText('Community')).toBeTruthy()
    expect(screen.getByText('Mock exam')).toBeTruthy()
    // The catch-all type adds no word.
    expect(screen.queryByText('Resource')).toBeNull()
    expect(screen.getByText('Something')).toBeTruthy()
  })

  it('links a resource that has a page, with its type', async () => {
    await openPlan(
      plan({
        weeks: [
          week({
            resources: [{ title: 'Syllabus', url: 'https://example.com/syllabus', type: 'exam-guide' }],
          }),
        ],
      }),
    )

    const link = (await screen.findByText('Syllabus')).closest('a')!
    expect(link.getAttribute('href')).toBe('https://example.com/syllabus')
    expect(within(link).getByText('Exam guide')).toBeTruthy()
  })

  it("shows the server's total hours, not the weeks' sum", async () => {
    await openPlan(plan({ total_hours: 9 })) // the weeks say 8 + 6 = 14
    await screen.findByText('Triage basics')

    const heading = screen.getByRole('heading', { level: 2 })
    expect(heading.textContent).toBe('2weeks9hours total')
  })

  it('adds the weeks up for an older server with no total', async () => {
    await openPlan(plan({ total_hours: undefined }))
    await screen.findByText('Triage basics')

    expect(screen.getByRole('heading', { level: 2 }).textContent).toBe('2weeks14hours total')
  })

  it('says what the plan was made with', async () => {
    await openPlan(plan({ hours_per_week: 8, free_only: true }))

    expect(await screen.findByText('Up to 8 hours a week · Free resources only')).toBeTruthy()
  })

  it('says nothing about settings for an older server', async () => {
    await openPlan(plan({ free_only: undefined, hours_per_week: undefined }))
    await screen.findByText('Triage basics')

    // The line under the heading is a paragraph; the switch label is not
    expect(screen.queryByText(/Free resources only|Paid options|hours a week/, { selector: 'p' })).toBeNull()
  })

  it('shows the settings above the plan', async () => {
    await openPlan()
    await screen.findByText('Triage basics')

    expect(screen.getByRole('form', { name: 'Plan settings' })).toBeTruthy()
    expect(hours().value).toBe('')
    expect(toggle().getAttribute('aria-checked')).toBe('true')
  })

  it('does not ask again when the tab is opened a second time', async () => {
    const get = await openPlan()
    await screen.findByText('Triage basics')

    fireEvent.click(screen.getByRole('tab', { name: /ATS score/ }))
    fireEvent.click(screen.getByRole('tab', { name: /Learning plan/ }))

    expect(get).toHaveBeenCalledTimes(1)
  })
})

// ── Changing the settings ─────────────────────────────────────────────────────

describe('Update plan', () => {
  it('asks again with the hours and free only, and shows the new plan', async () => {
    const get = await openPlan()
    await screen.findByText('Triage basics')
    get.mockResolvedValue(
      ok(
        plan({
          hours_per_week: 8,
          free_only: false,
          total_hours: 11,
          weeks: [week({ topic: 'A shorter week', estimated_hours: 8 })],
        }),
      ),
    )

    fireEvent.change(hours(), { target: { value: '8' } })
    fireEvent.click(toggle())
    fireEvent.click(update())

    expect(await screen.findByText('A shorter week')).toBeTruthy()
    expect(get).toHaveBeenCalledTimes(2)
    expect(get.mock.calls[1]).toEqual(['r1', 'j1', { hoursPerWeek: 8, freeOnly: false }])
    expect(screen.queryByText('Triage basics')).toBeNull()
    expect(screen.getByText('Up to 8 hours a week · Paid options allowed')).toBeTruthy()
  })

  it('sends no limit as null', async () => {
    const get = await openPlan(plan({ hours_per_week: 8 }))
    await screen.findByText('Triage basics')

    fireEvent.change(hours(), { target: { value: '' } })
    fireEvent.click(update())
    await waitFor(() => expect(get).toHaveBeenCalledTimes(2))

    expect(get.mock.calls[1]![2]).toEqual({ hoursPerWeek: null, freeOnly: true })
  })

  it('is off until something changes, and with a number that is not allowed', async () => {
    const get = await openPlan()
    await screen.findByText('Triage basics')

    expect(update().matches(':disabled')).toBe(true)
    fireEvent.change(hours(), { target: { value: '99' } })
    expect(update().matches(':disabled')).toBe(true)
    fireEvent.click(update())

    expect(get).toHaveBeenCalledTimes(1)
  })

  it('is off again once the new plan has the settings that were asked for', async () => {
    const get = await openPlan()
    await screen.findByText('Triage basics')
    get.mockResolvedValue(ok(plan({ hours_per_week: 10 })))

    fireEvent.change(hours(), { target: { value: '10' } })
    fireEvent.click(update())
    await screen.findByText('Up to 10 hours a week · Free resources only')

    expect(update().matches(':disabled')).toBe(true)
    expect(hours().value).toBe('10')
  })

  it('keeps the settings on screen, and locked, while the new plan is built', async () => {
    const get = await openPlan()
    await screen.findByText('Triage basics')
    let arrive!: (value: AxiosResponse<LearningPlanResponse>) => void
    get.mockReturnValue(new Promise((resolve) => (arrive = resolve)))

    fireEvent.change(hours(), { target: { value: '6' } })
    fireEvent.click(update())

    // The words on the panel, and the same words said aloud.
    expect(await screen.findAllByText('Analyzing…')).toHaveLength(2)
    expect(screen.getByRole('form', { name: 'Plan settings' })).toBeTruthy()
    expect(update().textContent).toBe('Updating…')
    expect(update().matches(':disabled')).toBe(true)
    expect(hours().matches(':disabled')).toBe(true)
    expect(toggle().matches(':disabled')).toBe(true)
    expect(screen.queryByText('Triage basics')).toBeNull()

    await act(async () => arrive(ok(plan({ hours_per_week: 6 }))))
    expect(await screen.findByText('Triage basics')).toBeTruthy()
    expect(update().textContent).toBe('Update plan')
  })

  it('keeps the old plan and says so when the new one cannot be made', async () => {
    const get = await openPlan()
    await screen.findByText('Triage basics')
    get.mockRejectedValue(new Error('network'))

    fireEvent.change(hours(), { target: { value: '6' } })
    fireEvent.click(update())

    await waitFor(() => expect(toast.error).toHaveBeenCalledWith('Analysis failed'))
    expect(await screen.findByText('Triage basics')).toBeTruthy()
    // What was typed is kept, so it can be tried again.
    expect(hours().value).toBe('6')
    expect(update().matches(':disabled')).toBe(false)
  })

  it('can be tried again after a failure', async () => {
    const get = await openPlan()
    await screen.findByText('Triage basics')
    get.mockRejectedValueOnce(new Error('network'))

    fireEvent.change(hours(), { target: { value: '6' } })
    fireEvent.click(update())
    await waitFor(() => expect(toast.error).toHaveBeenCalled())

    get.mockResolvedValue(ok(plan({ hours_per_week: 6, weeks: [week({ topic: 'Second try' })] })))
    fireEvent.click(update())

    expect(await screen.findByText('Second try')).toBeTruthy()
  })
})

// ── A plan with no weeks ──────────────────────────────────────────────────────

describe('a plan that could not be made', () => {
  const empty = () =>
    plan({ weeks: [], total_weeks: 0, total_hours: 0, summary: 'Roadmap unavailable — please try again' })

  it('shows the message and still lets the settings be changed', async () => {
    await openPlan(empty())

    expect(await screen.findByText('Roadmap unavailable — please try again')).toBeTruthy()
    expect(screen.getByRole('form', { name: 'Plan settings' })).toBeTruthy()
  })

  it('can be retried with other settings', async () => {
    const get = await openPlan(empty())
    await screen.findByText('Roadmap unavailable — please try again')
    get.mockResolvedValue(ok(plan({ hours_per_week: 5 })))

    fireEvent.click(toggle())
    fireEvent.click(update())

    expect(await screen.findByText('Triage basics')).toBeTruthy()
  })

  it('has a message even when the server sends none', async () => {
    await openPlan(plan({ weeks: [], summary: null }))

    expect(await screen.findByText('No plan available — try again in a moment.')).toBeTruthy()
  })
})

// ── The first load ────────────────────────────────────────────────────────────

describe('while the first plan is built', () => {
  it('shows the loading state and no settings yet', async () => {
    let arrive!: (value: AxiosResponse<LearningPlanResponse>) => void
    await openPlan(new Promise((resolve) => (arrive = resolve)))

    // The words on the panel, and the same words said aloud.
    expect(await screen.findAllByText('Analyzing…')).toHaveLength(2)
    expect(screen.queryByRole('form', { name: 'Plan settings' })).toBeNull()

    await act(async () => arrive(ok(plan())))
    expect(await screen.findByRole('form', { name: 'Plan settings' })).toBeTruthy()
  })

  it('shows the error when the first plan fails', async () => {
    await openPlan(new Error('boom'))

    await waitFor(() => expect(toast.error).toHaveBeenCalledWith('Analysis failed'))
  })
})

// ── The tabs, with the keyboard ───────────────────────────────────────────────

describe('the tabs', () => {
  const tabs = () => screen.getAllByRole('tab')

  async function openTabs() {
    const gap = vi.spyOn(candidateAPI, 'getSkillGap')
    open()
    await screen.findByText('70')
    return gap
  }

  it('are three tabs in a tab list, with only the open one in the Tab order', async () => {
    await openTabs()

    expect(screen.getByRole('tablist')).toBeTruthy()
    expect(tabs().map((tab) => tab.textContent)).toEqual(['ATS score', 'Skill gap', 'Learning plan'])
    expect(tabs().map((tab) => tab.getAttribute('aria-selected'))).toEqual(['true', 'false', 'false'])
    expect(tabs().map((tab) => tab.tabIndex)).toEqual([0, -1, -1])
  })

  it('point at the panel they open, and the panel is named by its tab', async () => {
    await openTabs()
    const [ats, gap] = tabs()
    const panel = screen.getByRole('tabpanel')

    expect(ats!.getAttribute('aria-controls')).toBe(panel.id)
    expect(panel.getAttribute('aria-labelledby')).toBe(ats!.id)
    expect(gap!.getAttribute('aria-controls')).not.toBe(panel.id)
  })

  it('open a panel when pressed, and move the tab stop with them', async () => {
    const gap = await openTabs()
    gap.mockResolvedValue(ok({ missing_skills: [], matching_skills: [] } as never))

    fireEvent.click(screen.getByRole('tab', { name: 'Skill gap' }))

    expect(tabs().map((tab) => tab.getAttribute('aria-selected'))).toEqual(['false', 'true', 'false'])
    expect(tabs().map((tab) => tab.tabIndex)).toEqual([-1, 0, -1])
    expect(screen.getByRole('tabpanel').getAttribute('aria-labelledby')).toBe(tabs()[1]!.id)
  })

  it.each([
    ['ArrowRight', 0, 1],
    ['ArrowRight', 2, 0],
    ['ArrowLeft', 1, 0],
    ['ArrowLeft', 0, 2],
    ['Home', 2, 0],
    ['End', 0, 2],
  ])('move the focus on %s from tab %i to tab %i, without opening it', async (key, from, to) => {
    const gap = await openTabs()
    tabs()[from]!.focus()

    const notPrevented = fireEvent.keyDown(tabs()[from]!, { key })

    expect(notPrevented).toBe(false)
    expect(document.activeElement).toBe(tabs()[to])
    expect(tabs().map((tab) => tab.getAttribute('aria-selected'))).toEqual(['true', 'false', 'false'])
    expect(gap).not.toHaveBeenCalled()
  })

  it('leave other keys alone', async () => {
    await openTabs()
    tabs()[0]!.focus()

    const notPrevented = fireEvent.keyDown(tabs()[0]!, { key: 'a' })

    expect(notPrevented).toBe(true)
    expect(document.activeElement).toBe(tabs()[0])
  })
})

// ── What a screen reader finds (Phase 9, task 13) ─────────────────────────────

describe('what a screen reader finds', () => {
  beforeEach(() => {
    document.title = 'The app'
  })

  it('on the first tab: one main, one h1, a name on everything, a title and a named tab list', async () => {
    open()
    await screen.findByText('70')

    expect(auditScreen(document.body, { page: true })).toEqual([])
    expect(screen.getByRole('main')).toBeTruthy()
    expect(screen.getByRole('heading', { level: 1 })).toBeTruthy()
    expect(screen.getByRole('tablist', { name: 'Parts of the analysis' })).toBeTruthy()
    expect(document.title).toBe('Resume analysis')
  })

  it('while the numbers are still coming', () => {
    vi.spyOn(candidateAPI, 'getATSScore').mockReturnValue(new Promise(() => {}))
    render(
      <MemoryRouter initialEntries={['/analysis?resume=r1&jd=j1']} future={ROUTER_FUTURE}>
        <Routes>
          <Route path="/analysis" element={<AnalysisView />} />
        </Routes>
      </MemoryRouter>,
    )

    expect(auditScreen(document.body, { page: true })).toEqual([])
  })

  it('on the learning plan tab, with its settings and weeks', async () => {
    await openPlan()
    await screen.findByText('Triage basics')

    expect(auditScreen(document.body, { page: true })).toEqual([])
  })

  it('on the skill gap tab', async () => {
    vi.spyOn(candidateAPI, 'getSkillGap').mockResolvedValue(
      ok({ resume_id: 'r1', jd_id: 'j1', missing_skills: ['Triage'], matching_skills: ['Charting'], gap_percentage: 50 }),
    )
    open()
    await screen.findByText('70')

    fireEvent.click(screen.getByRole('tab', { name: 'Skill gap' }))
    await screen.findByText('Triage')

    expect(auditScreen(document.body, { page: true })).toEqual([])
  })

  it('on the first tab with keywords, advice and formatting notes, each with a heading', async () => {
    vi.spyOn(candidateAPI, 'getATSScore').mockResolvedValue(
      ok({
        ...ats,
        matching_keywords: ['triage'],
        missing_keywords: ['ventilator'],
        recommendations: ['Add a skills section'],
        formatting_issues: ['Two columns'],
      }),
    )
    render(
      <MemoryRouter initialEntries={['/analysis?resume=r1&jd=j1']} future={ROUTER_FUTURE}>
        <Routes>
          <Route path="/analysis" element={<AnalysisView />} />
        </Routes>
      </MemoryRouter>,
    )
    await screen.findByText('Add a skills section')

    expect(auditScreen(document.body, { page: true })).toEqual([])
    expect(screen.getAllByRole('heading', { level: 2 }).length).toBeGreaterThanOrEqual(4)
  })
})

// What is said aloud while a part of the analysis is made (Phase 9, task 13, step 4). Only the
// part on show is spoken about, and a part that failed is left to the toast.
describe('what a screen reader is told while a part is made', () => {
  const spoken = () => screen.getByRole('main').querySelector('[role="status"]') as HTMLElement
  const panel = () => screen.getByRole('tabpanel')

  it('says "Analyzing…" and marks the panel busy, then says the analysis is ready', async () => {
    let arrive!: (value: AxiosResponse<ATSScoreResponse>) => void
    vi.spyOn(candidateAPI, 'getATSScore').mockReturnValue(new Promise((resolve) => (arrive = resolve)))
    render(
      <MemoryRouter initialEntries={['/analysis?resume=r1&jd=j1']} future={ROUTER_FUTURE}>
        <Routes>
          <Route path="/analysis" element={<AnalysisView />} />
        </Routes>
      </MemoryRouter>,
    )
    await waitFor(() => expect(spoken().textContent).toBe('Analyzing…'))
    expect(panel().getAttribute('aria-busy')).toBe('true')

    await act(async () => arrive(ok(ats)))

    await waitFor(() => expect(spoken().textContent).toBe('Analysis ready'))
    expect(panel().getAttribute('aria-busy')).toBe('false')
  })

  it('says it again when the plan is made again', async () => {
    const get = await openPlan()
    await screen.findByText('Triage basics')
    expect(spoken().textContent).toBe('Analysis ready')
    let arrive!: (value: AxiosResponse<LearningPlanResponse>) => void
    get.mockReturnValue(new Promise((resolve) => (arrive = resolve)))

    fireEvent.change(hours(), { target: { value: '6' } })
    fireEvent.click(update())
    await waitFor(() => expect(spoken().textContent).toBe('Analyzing…'))
    expect(panel().getAttribute('aria-busy')).toBe('true')

    await act(async () => arrive(ok(plan())))
    await waitFor(() => expect(spoken().textContent).toBe('Analysis ready'))
  })

  it('does not say "ready" for a part that failed', async () => {
    await openPlan(new Error('down'))

    await waitFor(() => expect(toast.error).toHaveBeenCalledWith('Analysis failed'))
    expect(spoken().textContent).toBe('')
    expect(panel().getAttribute('aria-busy')).toBe('false')
  })
})