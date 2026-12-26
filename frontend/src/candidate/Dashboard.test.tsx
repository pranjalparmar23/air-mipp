// @vitest-environment jsdom
import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import type { AxiosResponse } from 'axios'
import toast from 'react-hot-toast'
import { MemoryRouter, Route, Routes, useLocation } from 'react-router-dom'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { setLanguage } from '../i18n'
import { auditScreen } from '../shared/screenAuditFixture'
import { candidateAPI, type JDSummary, type ResumeSummary } from '../services/api'
import Dashboard from './Dashboard'

vi.mock('react-hot-toast', () => ({
  default: Object.assign(vi.fn(), { error: vi.fn(), success: vi.fn() }),
}))

// ── Helpers ───────────────────────────────────────────────────────────────────

// Opt in to the next router version's behaviour, which also keeps its warnings out of the test output.
const ROUTER_FUTURE = { v7_startTransition: true, v7_relativeSplatPath: true }

const ok = <T,>(data: T) => ({ data }) as AxiosResponse<T>

const now = () => new Date().toISOString()

const uploaded = (change: Partial<ResumeSummary> = {}): ResumeSummary => ({
  resume_id: 'r-pdf',
  name: 'Asha Rao',
  source: 'resume',
  ats_score: 71,
  created_at: now(),
  ...change,
})

const typed = (change: Partial<ResumeSummary> = {}): ResumeSummary => ({
  resume_id: 'r-typed',
  name: 'Profile without a resume',
  source: 'declared',
  ats_score: null,
  created_at: now(),
  ...change,
})

const role = (change: Partial<JDSummary> = {}): JDSummary => ({
  jd_id: 'j1',
  title: 'Support Executive',
  created_at: now(),
  ...change,
})

function Where() {
  const location = useLocation()
  return <p data-testid="where">{location.pathname + location.search}</p>
}

function open(resumes: ResumeSummary[], jds: JDSummary[] = []) {
  const listResumes = vi.spyOn(candidateAPI, 'listResumes').mockResolvedValue(ok(resumes))
  const listJDs = vi.spyOn(candidateAPI, 'listJDs').mockResolvedValue(ok(jds))
  render(
    <MemoryRouter initialEntries={['/candidate']} future={ROUTER_FUTURE}>
      <Routes>
        <Route path="/candidate" element={<Dashboard />} />
        <Route path="/candidate/analysis" element={<Where />} />
      </Routes>
    </MemoryRouter>,
  )
  return { listResumes, listJDs }
}

const dialog = () => screen.queryByRole('dialog', { name: 'Tell us what you know' })

async function loaded() {
  await waitFor(() => expect(screen.queryByText('Loading workspace…')).toBeNull())
}

beforeEach(() => {
  vi.mocked(toast.error).mockClear()
  vi.mocked(toast.success).mockClear()
})

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
})

// ── The two ways in ───────────────────────────────────────────────────────────

describe('with no resume yet', () => {
  it('offers the PDF and the typed profile side by side', async () => {
    open([])
    await loaded()

    expect(screen.getByText('No resumes yet')).toBeTruthy()
    expect(
      screen.getByText(/Upload a PDF to get started, or type your skills if you have no resume yet/),
    ).toBeTruthy()
    // One Upload PDF in the column header and one in the empty state
    expect(screen.getAllByRole('button', { name: 'Upload PDF' })).toHaveLength(2)
    expect(screen.getByRole('button', { name: 'I have no resume yet' })).toBeTruthy()
    expect(screen.getByRole('button', { name: 'No resume yet?' })).toBeTruthy()
  })

  it('opens the form from the empty state', async () => {
    open([])
    await loaded()
    expect(dialog()).toBeNull()

    fireEvent.click(screen.getByRole('button', { name: 'I have no resume yet' }))

    expect(dialog()).toBeTruthy()
  })

  it('opens the form from the column header', async () => {
    open([])
    await loaded()

    fireEvent.click(screen.getByRole('button', { name: 'No resume yet?' }))

    expect(dialog()).toBeTruthy()
  })

  it.each([
    ['the column header', 0],
    ['the empty state', 1],
  ])('still opens the upload from %s', async (_, index) => {
    open([])
    await loaded()

    fireEvent.click(screen.getAllByRole('button', { name: 'Upload PDF' })[index]!)

    expect(screen.getByRole('heading', { name: 'Upload a PDF' })).toBeTruthy()
    expect(dialog()).toBeNull()
  })

  it('says in the status line that a typed profile is possible', async () => {
    open([])
    await loaded()

    expect(
      screen.getByText(/Upload a resume, or type your skills if you have none yet, and paste a target job description/),
    ).toBeTruthy()
  })

  it('says it too when only a target role is saved', async () => {
    open([], [role()])
    await loaded()

    expect(screen.getByRole('heading', { level: 1 }).textContent).toBe('1 target role, no resume yet.')
    expect(
      screen.getByText('Upload your resume, or type your skills if you have none yet, to run an analysis.'),
    ).toBeTruthy()
  })
})

describe('with resumes already', () => {
  it('keeps the typed-profile entry in the header', async () => {
    open([uploaded()])
    await loaded()

    fireEvent.click(screen.getByRole('button', { name: 'No resume yet?' }))

    expect(dialog()).toBeTruthy()
  })

  it('does not show the empty state', async () => {
    open([uploaded()])
    await loaded()

    expect(screen.queryByText('No resumes yet')).toBeNull()
    expect(screen.queryByRole('button', { name: 'I have no resume yet' })).toBeNull()
  })
})

// ── The cards ─────────────────────────────────────────────────────────────────

describe('the resume cards', () => {
  it('say Typed for a typed profile and Uploaded for a resume', async () => {
    open([typed(), uploaded()])
    await loaded()

    expect(screen.getByText('Typed today')).toBeTruthy()
    expect(screen.getByText('Uploaded today')).toBeTruthy()
  })

  it('say Uploaded for an older server that sends no source', async () => {
    open([uploaded({ source: undefined })])
    await loaded()

    expect(screen.getByText('Uploaded today')).toBeTruthy()
    expect(screen.queryByText(/Typed/)).toBeNull()
  })

  it('show the name of a typed profile, and its score only when it has one', async () => {
    open([typed({ name: 'Ravi K' }), uploaded()])
    await loaded()

    expect(screen.getByText('Ravi K')).toBeTruthy()
    expect(screen.getAllByText('ATS')).toHaveLength(1) // only the uploaded one has a score
  })
})

// ── Saving a profile ──────────────────────────────────────────────────────────

describe('saving a typed profile', () => {
  async function save(skills: string) {
    fireEvent.click(screen.getByRole('button', { name: 'No resume yet?' }))
    fireEvent.change(screen.getByLabelText(/^Skills/), { target: { value: skills } })
    fireEvent.click(screen.getByRole('button', { name: 'Save profile' }))
  }

  it('closes the form, reloads the list and shows the new profile', async () => {
    const { listResumes } = open([])
    await loaded()
    const create = vi.spyOn(candidateAPI, 'createProfile').mockResolvedValue(
      ok({ resume_id: 'r-typed', parsed_data: {}, source: 'declared' }),
    )
    listResumes.mockResolvedValue(ok([typed()]))

    await save('Excel, Tally')

    await waitFor(() => expect(dialog()).toBeNull())
    expect(create).toHaveBeenCalledWith({ skills: ['Excel', 'Tally'], experience_years: 0 })
    expect(listResumes).toHaveBeenCalledTimes(2)
    expect(await screen.findByText('Typed today')).toBeTruthy()
    expect(screen.queryByText('No resumes yet')).toBeNull()
  })

  it('keeps the form open and does not reload when the server refuses', async () => {
    const { listResumes } = open([])
    await loaded()
    vi.spyOn(candidateAPI, 'createProfile').mockRejectedValue(new Error('down'))

    await save('Excel')

    expect(await screen.findByText("Couldn't save this profile")).toBeTruthy()
    expect(dialog()).toBeTruthy()
    expect(listResumes).toHaveBeenCalledTimes(1)
  })

  it('closes the form on Cancel without saving or reloading', async () => {
    const { listResumes } = open([])
    await loaded()
    const create = vi.spyOn(candidateAPI, 'createProfile')
    fireEvent.click(screen.getByRole('button', { name: 'No resume yet?' }))

    fireEvent.click(within(dialog()!).getByRole('button', { name: 'Cancel' }))

    expect(dialog()).toBeNull()
    expect(create).not.toHaveBeenCalled()
    expect(listResumes).toHaveBeenCalledTimes(1)
  })

  it('opens a fresh form each time', async () => {
    open([])
    await loaded()
    fireEvent.click(screen.getByRole('button', { name: 'No resume yet?' }))
    fireEvent.change(screen.getByLabelText(/^Skills/), { target: { value: 'Typed once' } })
    fireEvent.click(within(dialog()!).getByRole('button', { name: 'Cancel' }))

    fireEvent.click(screen.getByRole('button', { name: 'No resume yet?' }))

    expect((screen.getByLabelText(/^Skills/) as HTMLTextAreaElement).value).toBe('')
  })
})

// ── Analysing with a typed profile ────────────────────────────────────────────

describe('analysing a typed profile', () => {
  it('goes to the analysis with its id, like any resume', async () => {
    open([typed()], [role()])
    await loaded()

    fireEvent.click(screen.getByText('Profile without a resume'))
    fireEvent.click(screen.getByText('Support Executive'))
    fireEvent.click(screen.getByRole('button', { name: /Analyze/ }))

    expect((await screen.findByTestId('where')).textContent).toBe(
      '/candidate/analysis?resume=r-typed&jd=j1',
    )
  })

  it('has no Analyze bar until both a profile and a role are picked', async () => {
    open([typed()], [role()])
    await loaded()

    fireEvent.click(screen.getByText('Profile without a resume'))

    expect(screen.queryByRole('button', { name: /Analyze/ })).toBeNull()
  })
})

describe('when the workspace cannot be loaded', () => {
  it('says so and still offers the way in', async () => {
    vi.spyOn(candidateAPI, 'listResumes').mockRejectedValue(new Error('down'))
    vi.spyOn(candidateAPI, 'listJDs').mockRejectedValue(new Error('down'))
    render(
      <MemoryRouter initialEntries={['/candidate']} future={ROUTER_FUTURE}>
        <Routes>
          <Route path="/candidate" element={<Dashboard />} />
        </Routes>
      </MemoryRouter>,
    )

    await waitFor(() => expect(toast.error).toHaveBeenCalledWith("Couldn't load your workspace"))
    expect(screen.getByRole('button', { name: 'No resume yet?' })).toBeTruthy()
  })
})

describe('the language menu', () => {
  afterEach(async () => {
    localStorage.clear()
    await setLanguage('en')
  })

  it('is in the nav, and Hindi from it words the page', async () => {
    open([])
    await loaded()
    const menu = screen.getByRole('combobox', { name: 'Language' }) as HTMLSelectElement
    expect(menu.value).toBe('en')

    fireEvent.change(menu, { target: { value: 'hi' } })
    await waitFor(() => expect(screen.getByRole('button', { name: 'साइन आउट' })).toBeTruthy())
    expect(screen.getByRole('button', { name: 'मॉक इंटरव्यू' })).toBeTruthy()
    expect(screen.getByRole('combobox', { name: 'भाषा' })).toBeTruthy()
    expect(document.documentElement.lang).toBe('hi')
  })
})

// ── What a screen reader finds (Phase 9, task 13) ─────────────────────────────

describe('what a screen reader finds', () => {
  beforeEach(() => {
    document.title = 'The app'
  })

  it('is a page with one main, one h1, a name on everything and a title', async () => {
    open([uploaded()], [role()])
    await loaded()

    expect(auditScreen(document.body, { page: true })).toEqual([])
    expect(screen.getByRole('main')).toBeTruthy()
    expect(document.title).toBe('Your workspace')
  })

  it('has no gaps in the page with nothing on it either', async () => {
    open([])
    await loaded()

    expect(auditScreen(document.body, { page: true })).toEqual([])
  })

  it('names each column by a heading', async () => {
    open([uploaded()], [role()])
    await loaded()

    const headings = screen.getAllByRole('heading', { level: 2 }).map((h) => h.textContent)
    expect(headings).toEqual(['Resumes', 'Target roles'])
    expect(screen.getByRole('region', { name: 'Resumes' })).toBeTruthy()
    expect(screen.getByRole('region', { name: 'Target roles' })).toBeTruthy()
  })

  it('says which resume and which role are chosen', async () => {
    open([uploaded()], [role()])
    await loaded()
    const resume = screen.getByRole('button', { name: /Asha Rao/ })
    const target = screen.getByRole('button', { name: /Support Executive/ })
    expect([resume.getAttribute('aria-pressed'), target.getAttribute('aria-pressed')]).toEqual(['false', 'false'])

    fireEvent.click(resume)

    expect([resume.getAttribute('aria-pressed'), target.getAttribute('aria-pressed')]).toEqual(['true', 'false'])
  })
})

// What is said aloud as the workspace loads and changes (Phase 9, task 13, step 4). The headline
// is a status sentence: it appears when the load ends and changes when a resume is added.
describe('what a screen reader is told as the workspace loads and changes', () => {
  afterEach(async () => {
    await setLanguage('en')
  })

  // The line of the page itself: the profile form has a line of its own while it is open.
  const spoken = () => screen.getByRole('main').querySelector('[role="status"]') as HTMLElement
  const headline = () => screen.getByRole('heading', { level: 1 }).textContent

  it('says the workspace is loading, and marks it busy, then says the headline', async () => {
    open([uploaded()], [role()])
    const main = screen.getByRole('main')
    expect(main.getAttribute('aria-busy')).toBe('true')
    expect(spoken().textContent).toBe('Loading workspace…')

    await loaded()

    expect(main.getAttribute('aria-busy')).toBe('false')
    expect(spoken().textContent).toBe('1 resume, 1 target role.')
    expect(spoken().textContent).toBe(headline())
  })

  it('says the new headline when a profile is added', async () => {
    const { listResumes } = open([])
    await loaded()
    const before = spoken().textContent
    expect(before).toBe(headline())
    vi.spyOn(candidateAPI, 'createProfile').mockResolvedValue(
      ok({ resume_id: 'r-typed', parsed_data: {}, source: 'declared' }),
    )
    listResumes.mockResolvedValue(ok([typed()]))

    fireEvent.click(screen.getByRole('button', { name: 'No resume yet?' }))
    fireEvent.change(screen.getByLabelText(/^Skills/), { target: { value: 'Excel' } })
    fireEvent.click(screen.getByRole('button', { name: 'Save profile' }))

    await waitFor(() => expect(spoken().textContent).not.toBe(before))
    expect(spoken().textContent).toBe(headline())
  })

  it('says the headline in the new language', async () => {
    open([uploaded()], [role()])
    await loaded()
    const english = spoken().textContent

    await act(async () => {
      await setLanguage('hi')
    })

    expect(spoken().textContent).not.toBe(english)
    expect(spoken().textContent).toBe(headline())
  })
})