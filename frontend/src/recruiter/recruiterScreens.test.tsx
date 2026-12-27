// @vitest-environment jsdom
// The recruiter screens (Phase 9, task 12, step 3). The first half pins the English text they
// have always shown; the second half checks they follow the language, including text made
// inside requests and callbacks (toasts, error sentences, the helper functions).

import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { AxiosError, AxiosHeaders, type AxiosResponse } from 'axios'
import toast from 'react-hot-toast'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { registerLanguage, setLanguage } from '../i18n'
import {
  recruiterAPI,
  type CandidateRankingItem,
  type CandidateRankingResponse,
  type HiringRecommendationResponse,
  type JDSummary,
  type RecruiterQuestionsResponse,
} from '../services/api'
import CandidateDetail from './CandidateDetail'
import CandidateRankings from './CandidateRankings'
import Dashboard from './Dashboard'

vi.mock('react-hot-toast', () => ({
  default: Object.assign(vi.fn(), { error: vi.fn(), success: vi.fn() }),
}))

const ROUTER_FUTURE = { v7_startTransition: true, v7_relativeSplatPath: true }

registerLanguage(
  { code: 'xx', name: 'Test language', dir: 'ltr' },
  {
    common: { signOut: 'XX-sign-out', tryAgain: 'XX-try-again', cancel: 'XX-cancel' },
    jobs: {
      hiring: 'XX-hiring',
      headline_one: 'XX-{{count}}-role',
      headline_other: 'XX-{{count}}-roles',
      added: 'XX-added-{{when}}',
      today: 'XX-today',
      daysAgo_other: 'XX-{{count}}-days-ago',
      uploadJd: 'XX-upload-jd',
      uploadTitle: 'XX-upload-title',
      dropFile: 'XX-drop <browse>XX-browse</browse> XX-here',
      badType: 'XX-bad-type',
      emptyFile: 'XX-empty-file',
      tooBig: 'XX-too-big',
      addedReview: 'XX-added-review',
      addedOk: 'XX-added-ok',
      uploadFailed: 'XX-upload-failed',
      loadFailed: 'XX-load-failed',
      untitled: 'XX-untitled',
    },
    ranking: {
      eyebrow: 'XX-ranking',
      showing_one: 'XX-showing-{{shown}}-of-{{count}}-one',
      showing_other: 'XX-showing-{{shown}}-of-{{count}}-many',
      allCandidates: 'XX-all-candidates',
      topN: 'XX-top-{{count}}',
      notScored: 'XX-not-scored',
      rankN: 'XX-rank-{{rank}}',
      notFound: 'XX-rank-not-found',
      forbidden: 'XX-rank-forbidden',
      tooMany: 'XX-rank-too-many',
      failed: 'XX-rank-failed',
      skills: 'XX-skills',
    },
    review: {
      hireBlurb: 'XX-hire-blurb',
      flagNoInterview: 'XX-flag-no-interview',
      templateNote: 'XX-template-note',
      aiNote: 'XX-ai-note',
      decisionNotice: 'XX-decision-notice',
      idLine: 'XX-id-{{id}}',
      whyAsk: 'XX-why-ask',
      notFound: 'XX-detail-not-found',
      forbidden: 'XX-detail-forbidden',
      tooMany: 'XX-detail-too-many',
      loadRecommendationFailed: 'XX-load-rec-failed',
      loadQuestionsFailed: 'XX-load-questions-failed',
      questionsFailed: 'XX-questions-failed',
      weighing: 'XX-weighing',
    },
  },
)

afterEach(async () => {
  cleanup()
  vi.restoreAllMocks()
  vi.clearAllMocks()
  localStorage.clear()
  await setLanguage('en')
})

const ok = <T,>(data: T) => ({ data }) as AxiosResponse<T>

function httpError(status: number, data: unknown = {}): AxiosError {
  const config = { headers: new AxiosHeaders() }
  const response = { status, statusText: '', headers: {}, config, data } as AxiosResponse
  return new AxiosError('failed', 'ERR_BAD_REQUEST', config, undefined, response)
}

const daysAgo = (n: number) => new Date(Date.now() - n * 86_400_000 - 60_000).toISOString()

const role = (change: Partial<JDSummary> = {}): JDSummary => ({
  jd_id: 'j1',
  title: 'Support Executive',
  created_at: new Date().toISOString(),
  ...change,
})

const candidate = (change: Partial<CandidateRankingItem> = {}): CandidateRankingItem => ({
  rank: 1,
  candidate_id: 'c1',
  resume_id: 'r1',
  name: 'Asha Rao',
  match_score: 82.4,
  skill_match: 90,
  experience_match: 70,
  semantic_match: 60,
  semantic_available: true,
  matching_skills: ['Excel', 'SQL'],
  missing_skills: ['Tableau'],
  matching_preferred: [],
  summary: 'Strong analyst.',
  interview_score: 7.46,
  ...change,
})

const ranking = (
  items: CandidateRankingItem[],
  change: Partial<CandidateRankingResponse> = {},
): CandidateRankingResponse => ({
  jd_id: 'j1',
  jd_title: 'Support Executive',
  total_candidates: items.length,
  ranked_candidates: items,
  ...change,
})

const recommendation = (
  change: Partial<HiringRecommendationResponse> = {},
): HiringRecommendationResponse => ({
  jd_id: 'j1',
  candidate_id: 'c1',
  recommendation: 'HIRE',
  confidence: 80,
  combined_score: 77.6,
  match_score: 82.4,
  interview_score: 7.46,
  flags: ['no_interview'],
  reasoning: 'Solid across the board.',
  strengths: ['Clear communicator'],
  risks: ['Limited tooling'],
  reasoning_source: 'template',
  decision_support_notice: 'The server\'s English notice.',
  ...change,
})

const questions = (change: Partial<RecruiterQuestionsResponse> = {}): RecruiterQuestionsResponse => ({
  jd_id: 'j1',
  candidate_id: 'c1',
  parse_error: false,
  questions: [
    { question: 'Tell me about a hard ticket.', category: 'problem-solving', difficulty: 'hard', rationale: 'Probes depth.' },
  ],
  ...change,
})

function openDashboard(jds: JDSummary[]) {
  vi.spyOn(recruiterAPI, 'listJDs').mockResolvedValue(ok(jds))
  return render(
    <MemoryRouter initialEntries={['/recruiter']} future={ROUTER_FUTURE}>
      <Routes>
        <Route path="/recruiter" element={<Dashboard />} />
        <Route path="/login" element={<p>login page</p>} />
      </Routes>
    </MemoryRouter>,
  )
}

function openRankings(result: Promise<AxiosResponse<CandidateRankingResponse>>) {
  const rank = vi.spyOn(recruiterAPI, 'rankCandidates').mockReturnValue(result)
  render(
    <MemoryRouter initialEntries={['/recruiter/jd/j1']} future={ROUTER_FUTURE}>
      <Routes>
        <Route path="/recruiter/jd/:jdId" element={<CandidateRankings />} />
      </Routes>
    </MemoryRouter>,
  )
  return rank
}

function openDetail(
  rec: Promise<AxiosResponse<HiringRecommendationResponse>>,
  qs: Promise<AxiosResponse<RecruiterQuestionsResponse>>,
) {
  vi.spyOn(recruiterAPI, 'getRecommendation').mockReturnValue(rec)
  vi.spyOn(recruiterAPI, 'getQuestions').mockReturnValue(qs)
  render(
    <MemoryRouter initialEntries={['/recruiter/jd/j1/candidate/c1234567890']} future={ROUTER_FUTURE}>
      <Routes>
        <Route path="/recruiter/jd/:jdId/candidate/:candidateId" element={<CandidateDetail />} />
      </Routes>
    </MemoryRouter>,
  )
}

const pdf = (name = 'role.pdf', size = 100, type = 'application/pdf') =>
  new File([new Uint8Array(size)], name, { type })

function pickFile(file: File) {
  const input = document.querySelector('input[type="file"]') as HTMLInputElement
  fireEvent.change(input, { target: { files: [file] } })
}

// ── Roles ─────────────────────────────────────────────────────────────────────

// The "Show" menu of the ranking page. The language menu in the nav is a combobox too, so a
// bare getByRole('combobox') finds two.
function showSelect(): HTMLElement {
  const found = screen
    .getAllByRole('combobox')
    .find((el) => el.querySelector('option[value="5"]'))
  if (!found) throw new Error('the Show menu is not on the page')
  return found
}

describe('the roles page in English', () => {
  it('says there are no roles yet', async () => {
    openDashboard([])
    expect(screen.getByText('Loading roles…')).toBeTruthy()
    await waitFor(() => expect(screen.getByText('No open roles yet.')).toBeTruthy())
    expect(screen.getByText('Recruiter')).toBeTruthy()
    expect(screen.getByText('Hiring')).toBeTruthy()
    expect(screen.getByText('AIR-MIPP')).toBeTruthy()
    expect(
      screen.getByText('Upload a job description to rank your candidates against it.'),
    ).toBeTruthy()
    expect(screen.getByText('No roles yet')).toBeTruthy()
    expect(screen.getByText('Upload a job description (PDF or text) to get started.')).toBeTruthy()
    expect(screen.getByText('Open roles')).toBeTruthy()
    expect(screen.getByRole('button', { name: 'Sign out' })).toBeTruthy()
  })

  it('counts the roles and says when each was added', async () => {
    openDashboard([role({ jd_id: 'a', created_at: daysAgo(3) }), role({ jd_id: 'b', title: '' })])
    await waitFor(() => expect(screen.getByText('2 open roles.')).toBeTruthy())
    expect(
      screen.getByText('Open a role to rank candidates, get interview questions and a hiring recommendation.'),
    ).toBeTruthy()
    expect(screen.getByText('Added today')).toBeTruthy()
    expect(screen.getByText('Added 3 days ago')).toBeTruthy()
    expect(screen.getByText('Untitled JD')).toBeTruthy()
    expect(screen.getAllByText('Rank candidates')).toHaveLength(2)
  })

  it('says one role in the singular, and yesterday, and a short date for an older role', async () => {
    openDashboard([role({ created_at: daysAgo(1) })])
    await waitFor(() => expect(screen.getByText('1 open role.')).toBeTruthy())
    expect(screen.getByText('Added yesterday')).toBeTruthy()
    cleanup()
    const old = daysAgo(30)
    openDashboard([role({ created_at: old })])
    const when = new Date(old).toLocaleDateString(undefined, { month: 'short', day: 'numeric' })
    await waitFor(() => expect(screen.getByText(`Added ${when}`)).toBeTruthy())
  })

  it('shows a load failure with its own sentence, and a Retry button', async () => {
    vi.spyOn(recruiterAPI, 'listJDs').mockRejectedValue(new Error('down'))
    render(
      <MemoryRouter initialEntries={['/recruiter']} future={ROUTER_FUTURE}>
        <Dashboard />
      </MemoryRouter>,
    )
    await waitFor(() => expect(screen.getByText("Couldn't load your job descriptions.")).toBeTruthy())
    expect(screen.getByRole('button', { name: 'Retry' })).toBeTruthy()
  })

  it('signs out', async () => {
    openDashboard([])
    localStorage.setItem('access_token', 'x')
    await waitFor(() => expect(screen.getByText('No open roles yet.')).toBeTruthy())
    fireEvent.click(screen.getByRole('button', { name: 'Sign out' }))
    expect(screen.getByText('login page')).toBeTruthy()
    expect(localStorage.getItem('access_token')).toBeNull()
  })
})

describe('the upload window in English', () => {
  const clickUpload = () => fireEvent.click(screen.getAllByRole('button', { name: 'Upload JD' })[0]!)
  const openModal = async () => {
    openDashboard([])
    await waitFor(() => expect(screen.getByText('No open roles yet.')).toBeTruthy())
    clickUpload()
  }

  it('shows its words', async () => {
    await openModal()
    const dialog = screen.getByRole('dialog', { name: 'Upload job description' })
    expect(within(dialog).getByText('Add role', { selector: 'div' })).toBeTruthy()
    expect(within(dialog).getByText('Upload a job description')).toBeTruthy()
    expect(within(dialog).getByText('browse')).toBeTruthy()
    expect(dialog.textContent).toContain('Drop a file here, or browse')
    expect(within(dialog).getByText('PDF, .txt or .md · max 5 MB')).toBeTruthy()
    expect(
      within(dialog).getByText("The role title is read from the document. Scanned PDFs won't parse."),
    ).toBeTruthy()
    expect(within(dialog).getByRole('button', { name: 'Close' })).toBeTruthy()
    expect(within(dialog).getByRole('button', { name: 'Cancel' })).toBeTruthy()
    expect(within(dialog).getByRole('button', { name: 'Add role' })).toBeTruthy()
  })

  it('refuses a file of the wrong kind, an empty file and a big file', async () => {
    await openModal()
    pickFile(pdf('photo.png', 100, 'image/png'))
    expect(toast.error).toHaveBeenLastCalledWith('Upload a PDF, .txt or .md file')
    pickFile(pdf('role.pdf', 0))
    expect(toast.error).toHaveBeenLastCalledWith('That file is empty')
    pickFile(pdf('role.pdf', 5 * 1024 * 1024 + 1))
    expect(toast.error).toHaveBeenLastCalledWith('File exceeds 5 MB limit')
  })

  it('shows the chosen file with its size, and lets it be removed', async () => {
    await openModal()
    pickFile(pdf('role.pdf', 1536))
    expect(screen.getByText('role.pdf')).toBeTruthy()
    expect(screen.getByText('1.5 KB')).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: 'Remove file' }))
    expect(screen.queryByText('role.pdf')).toBeNull()
    pickFile(pdf('big.pdf', 2 * 1024 * 1024))
    expect(screen.getByText('2.0 MB')).toBeTruthy()
  })

  it('says when the role was added, with or without a parse problem, and when it failed', async () => {
    await openModal()
    const upload = vi.spyOn(recruiterAPI, 'uploadJD')
    upload.mockResolvedValueOnce(ok({ parse_error: false }) as never)
    pickFile(pdf())
    fireEvent.click(screen.getByRole('button', { name: 'Add role' }))
    await waitFor(() => expect(toast.success).toHaveBeenCalledWith('Job description added'))

    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
    clickUpload()
    upload.mockResolvedValueOnce(ok({ parse_error: true }) as never)
    pickFile(pdf())
    fireEvent.click(screen.getByRole('button', { name: 'Add role' }))
    await waitFor(() =>
      expect(toast).toHaveBeenCalledWith('Added, but some fields need review.', { icon: '⚠️' }),
    )

    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
    clickUpload()
    upload.mockRejectedValueOnce(new Error('down'))
    pickFile(pdf())
    fireEvent.click(screen.getByRole('button', { name: 'Add role' }))
    await waitFor(() => expect(toast.error).toHaveBeenCalledWith('Upload failed'))
  })

  it('shows "Analyzing" while the file is read', async () => {
    await openModal()
    vi.spyOn(recruiterAPI, 'uploadJD').mockReturnValue(new Promise(() => {}))
    pickFile(pdf())
    fireEvent.click(screen.getByRole('button', { name: 'Add role' }))
    await waitFor(() => expect(screen.getByText('Analyzing')).toBeTruthy())
  })
})

// ── Ranking ───────────────────────────────────────────────────────────────────

describe('the ranking page in English', () => {
  it('shows the title, the count and a card for each candidate', async () => {
    openRankings(Promise.resolve(ok(ranking([candidate(), candidate({ rank: 2, candidate_id: 'c2', name: null, match_score: null, interview_score: null, summary: null, matching_skills: [], missing_skills: [], semantic_available: false })], { total_candidates: 3 }))))
    expect(screen.getByText('Ranking candidates…')).toBeTruthy()
    await waitFor(() => expect(screen.getByText('Support Executive')).toBeTruthy())
    expect(screen.getByText('Candidate ranking')).toBeTruthy()
    expect(screen.getByText(/Showing 2 of 3 candidates/)).toBeTruthy()
    expect(screen.getByText('All roles')).toBeTruthy()
    expect(screen.getByText('Re-rank')).toBeTruthy()
    expect(screen.getByLabelText('Rank 1')).toBeTruthy()
    expect(screen.getByText('Asha Rao')).toBeTruthy()
    expect(screen.getByText('Unnamed candidate')).toBeTruthy()
    expect(screen.getByText('Not scored')).toBeTruthy()
    expect(screen.getByText('Skills')).toBeTruthy()
    expect(screen.getByText('Experience')).toBeTruthy()
    expect(screen.getByText('Semantic')).toBeTruthy()
    expect(screen.getAllByText('Match')).toHaveLength(2)
    expect(screen.getByText('Interview')).toBeTruthy()
    expect(screen.getByText('No interview')).toBeTruthy()
    expect(screen.getByText('7.5')).toBeTruthy()
    expect(screen.getByText('/10')).toBeTruthy()
  })

  it('says "n/a" for a score it does not have', async () => {
    openRankings(Promise.resolve(ok(ranking([candidate({ semantic_available: false })]))))
    await waitFor(() => expect(screen.getByText('n/a')).toBeTruthy())
  })

  it('says one candidate in the singular, and lists the Show choices', async () => {
    openRankings(Promise.resolve(ok(ranking([candidate()]))))
    await waitFor(() => expect(screen.getByText(/Showing 1 of 1 candidate$/)).toBeTruthy())
    const labels = Array.from(showSelect().querySelectorAll('option')).map(
      (o) => o.textContent,
    )
    expect(labels).toEqual(['All candidates', 'Top 5', 'Top 10', 'Top 25', 'Top 50', 'Top 100'])
  })

  it('says there is nobody to rank, and that it is scoring while it waits', async () => {
    openRankings(Promise.resolve(ok(ranking([]))))
    expect(screen.getByText('Scoring resumes against this role…')).toBeTruthy()
    await waitFor(() => expect(screen.getByText('No candidates to rank yet')).toBeTruthy())
    expect(
      screen.getByText('Candidates appear here once they have uploaded a resume that was parsed successfully.'),
    ).toBeTruthy()
  })

  it('titles a role without a name "Untitled JD"', async () => {
    openRankings(Promise.resolve(ok(ranking([candidate()], { jd_title: null }))))
    await waitFor(() => expect(screen.getByText('Untitled JD')).toBeTruthy())
  })

  it.each([
    [404, 'This job description was not found.'],
    [403, 'Only recruiter accounts can rank candidates.'],
    [429, 'Too many requests. Wait a minute and try again.'],
    [500, "Couldn't rank candidates. Please try again."],
  ])('explains a %i error', async (status, sentence) => {
    openRankings(Promise.reject(httpError(status)))
    await waitFor(() => expect(screen.getByText(sentence)).toBeTruthy())
    expect(screen.getByRole('button', { name: 'Try again' })).toBeTruthy()
  })

  it("shows the server's own sentence for another error", async () => {
    openRankings(Promise.reject(httpError(400, { detail: 'No resumes yet' })))
    await waitFor(() => expect(screen.getByText('No resumes yet')).toBeTruthy())
  })
})

// ── One candidate ─────────────────────────────────────────────────────────────

describe('the candidate page in English', () => {
  it('shows the recommendation and the questions', async () => {
    openDetail(Promise.resolve(ok(recommendation())), Promise.resolve(ok(questions())))
    expect(screen.getByText('Weighing the evidence…')).toBeTruthy()
    expect(screen.getByText('Writing questions tailored to this candidate…')).toBeTruthy()
    await waitFor(() => expect(screen.getByText('HIRE')).toBeTruthy())
    expect(screen.getByText('Candidate review')).toBeTruthy()
    expect(screen.getByRole('heading', { name: 'Candidate' })).toBeTruthy()
    expect(screen.getByText('ID c1234567…')).toBeTruthy()
    expect(screen.getByText('Back to ranking')).toBeTruthy()
    expect(screen.getByText('Hiring recommendation')).toBeTruthy()
    expect(screen.getByText('Suggested interview questions')).toBeTruthy()
    expect(screen.getByText('Strong fit — move forward.')).toBeTruthy()
    expect(screen.getByText('80%')).toBeTruthy()
    expect(screen.getByText('Confidence')).toBeTruthy()
    expect(screen.getByText('Combined')).toBeTruthy()
    expect(screen.getByText('Resume match')).toBeTruthy()
    expect(screen.getByText('Interview')).toBeTruthy()
    expect(screen.getByText('78')).toBeTruthy()
    expect(screen.getByText('7.5')).toBeTruthy()
    expect(screen.getByText('No mock interview taken')).toBeTruthy()
    expect(screen.getByText('Strengths')).toBeTruthy()
    expect(screen.getByText('Risks')).toBeTruthy()
    expect(
      screen.getByText('The verdict comes from fixed scoring rules; this explanation is a standard template.'),
    ).toBeTruthy()
    await waitFor(() => expect(screen.getByText('Tell me about a hard ticket.')).toBeTruthy())
    expect(screen.getByText('Why ask:')).toBeTruthy()
    expect(screen.getByText('problem solving')).toBeTruthy()
    expect(screen.getByText('hard')).toBeTruthy()
  })

  it('says the explanation was written by AI, and the other verdicts', async () => {
    openDetail(
      Promise.resolve(
        ok(recommendation({ recommendation: 'CONSIDER', reasoning_source: 'llm', flags: ['insufficient_data', 'weird_flag'] })),
      ),
      Promise.resolve(ok(questions())),
    )
    await waitFor(() => expect(screen.getByText('Promising — worth a closer look.')).toBeTruthy())
    expect(screen.getByText(/the explanation was written by AI\.$/)).toBeTruthy()
    expect(screen.getByText('Not enough data')).toBeTruthy()
    expect(screen.getByText('weird flag')).toBeTruthy()
    cleanup()
    openDetail(
      Promise.resolve(ok(recommendation({ recommendation: 'REJECT', flags: ['no_match_score', 'downgraded_weak_interview'], interview_score: null, combined_score: null }))),
      Promise.resolve(ok(questions())),
    )
    await waitFor(() => expect(screen.getByText('Weak fit for this role.')).toBeTruthy())
    expect(screen.getByText('Resume could not be scored')).toBeTruthy()
    expect(screen.getByText('Downgraded: weak interview')).toBeTruthy()
  })

  it('says the questions could not be made, and the load errors', async () => {
    openDetail(Promise.resolve(ok(recommendation())), Promise.resolve(ok(questions({ parse_error: true }))))
    await waitFor(() => expect(screen.getByText("Questions couldn't be generated this time.")).toBeTruthy())
    cleanup()
    openDetail(Promise.reject(httpError(404)), Promise.reject(httpError(403)))
    await waitFor(() => expect(screen.getByText('This candidate or job description was not found.')).toBeTruthy())
    await waitFor(() => expect(screen.getByText('Only recruiter accounts can view this.')).toBeTruthy())
    cleanup()
    openDetail(Promise.reject(httpError(429)), Promise.reject(new Error('down')))
    await waitFor(() => expect(screen.getByText('Too many requests. Wait a minute and try again.')).toBeTruthy())
    await waitFor(() => expect(screen.getByText("Couldn't load the questions. Please try again.")).toBeTruthy())
    cleanup()
    openDetail(Promise.reject(new Error('down')), Promise.resolve(ok(questions())))
    await waitFor(() => expect(screen.getByText("Couldn't load the recommendation. Please try again.")).toBeTruthy())
  })
})

// ── The language ──────────────────────────────────────────────────────────────

describe('the recruiter screens follow the language', () => {
  it('draws the roles page again, and words its date, headline and toasts when they are made', async () => {
    openDashboard([role({ jd_id: 'a', created_at: daysAgo(3) }), role({ jd_id: 'b', title: '' })])
    await waitFor(() => expect(screen.getByText('2 open roles.')).toBeTruthy())
    await act(async () => {
      await setLanguage('xx')
    })
    expect(screen.getByText('XX-2-roles')).toBeTruthy()
    expect(screen.getByText('XX-hiring')).toBeTruthy()
    expect(screen.getByText('XX-added-XX-today')).toBeTruthy()
    expect(screen.getByText('XX-added-XX-3-days-ago')).toBeTruthy()
    expect(screen.getByText('XX-untitled')).toBeTruthy()
    expect(screen.getByRole('button', { name: 'XX-sign-out' })).toBeTruthy()
    // a key xx does not have
    expect(screen.getByText('Open roles')).toBeTruthy()

    fireEvent.click(screen.getAllByRole('button', { name: 'XX-upload-jd' })[0]!)
    expect(screen.getByText('XX-upload-title')).toBeTruthy()
    expect(screen.getByText('XX-browse')).toBeTruthy()
    expect(screen.queryByText('browse')).toBeNull()
    expect(screen.getByRole('button', { name: 'XX-cancel' })).toBeTruthy()

    pickFile(pdf('photo.png', 100, 'image/png'))
    expect(toast.error).toHaveBeenLastCalledWith('XX-bad-type')
    pickFile(pdf('role.pdf', 0))
    expect(toast.error).toHaveBeenLastCalledWith('XX-empty-file')
    pickFile(pdf('role.pdf', 5 * 1024 * 1024 + 1))
    expect(toast.error).toHaveBeenLastCalledWith('XX-too-big')

    const upload = vi.spyOn(recruiterAPI, 'uploadJD')
    upload.mockResolvedValueOnce(ok({ parse_error: true }) as never)
    pickFile(pdf())
    fireEvent.click(screen.getByRole('button', { name: 'Add role' }))
    await waitFor(() => expect(toast).toHaveBeenCalledWith('XX-added-review', { icon: '⚠️' }))
  })

  it('words the upload result and failure in the language active at that moment', async () => {
    openDashboard([])
    await waitFor(() => expect(screen.getByText('No open roles yet.')).toBeTruthy())
    await act(async () => {
      await setLanguage('xx')
    })
    fireEvent.click(screen.getAllByRole('button', { name: 'XX-upload-jd' })[0]!)
    const upload = vi.spyOn(recruiterAPI, 'uploadJD')
    upload.mockResolvedValueOnce(ok({ parse_error: false }) as never)
    pickFile(pdf())
    fireEvent.click(screen.getByRole('button', { name: 'Add role' }))
    await waitFor(() => expect(toast.success).toHaveBeenCalledWith('XX-added-ok'))
  })

  it('words the upload failure and the load failure', async () => {
    vi.spyOn(recruiterAPI, 'listJDs').mockRejectedValue(new Error('down'))
    render(
      <MemoryRouter initialEntries={['/recruiter']} future={ROUTER_FUTURE}>
        <Dashboard />
      </MemoryRouter>,
    )
    await waitFor(() => expect(screen.getByText("Couldn't load your job descriptions.")).toBeTruthy())
    await act(async () => {
      await setLanguage('xx')
    })
    // the sentence made before the switch stays as it was made
    expect(screen.getByText("Couldn't load your job descriptions.")).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: 'Retry' }))
    await waitFor(() => expect(screen.getByText('XX-load-failed')).toBeTruthy())
  })

  it('draws the ranking page again and words its errors in the new language', async () => {
    openRankings(Promise.resolve(ok(ranking([candidate(), candidate({ candidate_id: 'c2', match_score: null })], { total_candidates: 3 }))))
    await waitFor(() => expect(screen.getByText(/Showing 2 of 3 candidates/)).toBeTruthy())
    await act(async () => {
      await setLanguage('xx')
    })
    expect(screen.getByText('XX-ranking')).toBeTruthy()
    expect(screen.getByText(/XX-showing-2-of-3-many/)).toBeTruthy()
    expect(screen.getAllByLabelText('XX-rank-1').length).toBeGreaterThan(0)
    expect(screen.getByText('XX-not-scored')).toBeTruthy()
    expect(screen.getAllByText('XX-skills').length).toBeGreaterThan(0)
    const labels = Array.from(showSelect().querySelectorAll('option')).map(
      (o) => o.textContent,
    )
    expect(labels).toEqual(['XX-all-candidates', 'XX-top-5', 'XX-top-10', 'XX-top-25', 'XX-top-50', 'XX-top-100'])
  })

  it.each([
    [404, 'XX-rank-not-found'],
    [403, 'XX-rank-forbidden'],
    [429, 'XX-rank-too-many'],
    [500, 'XX-rank-failed'],
  ])('words a %i ranking error as it is made', async (status, sentence) => {
    await setLanguage('xx')
    openRankings(Promise.reject(httpError(status)))
    await waitFor(() => expect(screen.getByText(sentence)).toBeTruthy())
    expect(screen.getByRole('button', { name: 'XX-try-again' })).toBeTruthy()
  })

  it('draws the candidate page again in the new language', async () => {
    openDetail(
      Promise.resolve(ok(recommendation({ reasoning_source: 'llm' }))),
      Promise.resolve(ok(questions())),
    )
    await waitFor(() => expect(screen.getByText('HIRE')).toBeTruthy())
    await waitFor(() => expect(screen.getByText('Why ask:')).toBeTruthy())
    await act(async () => {
      await setLanguage('xx')
    })
    expect(screen.getByText('XX-hire-blurb')).toBeTruthy()
    expect(screen.getByText('XX-flag-no-interview')).toBeTruthy()
    expect(screen.getByText('XX-ai-note')).toBeTruthy()
    expect(screen.getByText('XX-decision-notice')).toBeTruthy()
    expect(screen.getByText('XX-id-c1234567')).toBeTruthy()
    expect(screen.getByText('XX-why-ask')).toBeTruthy()
    // the server's words stay as they are
    expect(screen.getByText('HIRE')).toBeTruthy()
    expect(screen.getByText('Solid across the board.')).toBeTruthy()
    expect(screen.getByText('hard')).toBeTruthy()
  })

  it.each([
    [404, 403, 'XX-detail-not-found', 'XX-detail-forbidden'],
    [429, 500, 'XX-detail-too-many', 'XX-load-questions-failed'],
  ])('words the candidate page errors %i and %i as they are made', async (a, b, first, second) => {
    await setLanguage('xx')
    openDetail(Promise.reject(httpError(a)), Promise.reject(httpError(b)))
    await waitFor(() => expect(screen.getByText(first)).toBeTruthy())
    await waitFor(() => expect(screen.getByText(second)).toBeTruthy())
  })

  it('words the recommendation load failure and the questions that could not be made', async () => {
    await setLanguage('xx')
    openDetail(Promise.reject(new Error('down')), Promise.resolve(ok(questions({ parse_error: true }))))
    await waitFor(() => expect(screen.getByText('XX-load-rec-failed')).toBeTruthy())
    await waitFor(() => expect(screen.getByText('XX-questions-failed')).toBeTruthy())
  })
})

// ── The language menu ─────────────────────────────────────────────────────────

describe('the language menu in the recruiter nav', () => {
  const menu = () => screen.getByRole('combobox', { name: 'Language' }) as HTMLSelectElement

  it('is on the roles page, and Hindi from it words the page and is remembered', async () => {
    openDashboard([role()])
    await waitFor(() => expect(screen.getByText('1 open role.')).toBeTruthy())
    expect(menu().value).toBe('en')
    // (this file also registers the made-up language xx, so check the two real ones are first)
    expect(Array.from(menu().options).map((o) => o.textContent).slice(0, 2)).toEqual(['English', 'हिन्दी'])

    fireEvent.change(menu(), { target: { value: 'hi' } })
    await waitFor(() => expect(screen.getByRole('button', { name: 'साइन आउट' })).toBeTruthy())
    expect(screen.getByRole('combobox', { name: 'भाषा' })).toBeTruthy()
    expect(screen.getByText('1 खुला पद।')).toBeTruthy()
    expect(screen.getByText('खुले पद')).toBeTruthy()
    expect(document.documentElement.lang).toBe('hi')
    expect(localStorage.getItem('airmipp.language')).toBe('hi')
  })

  it('is on the ranking page', async () => {
    openRankings(Promise.resolve(ok(ranking([candidate()]))))
    await waitFor(() => expect(screen.getByText(/Showing 1 of 1 candidate$/)).toBeTruthy())
    fireEvent.change(menu(), { target: { value: 'hi' } })
    await waitFor(() => expect(screen.getByRole('button', { name: 'साइन आउट' })).toBeTruthy())
    expect(screen.getByText('सभी पद')).toBeTruthy()
  })

  it('is on the candidate page', async () => {
    openDetail(Promise.resolve(ok(recommendation())), Promise.resolve(ok(questions())))
    await waitFor(() => expect(screen.getByText('HIRE')).toBeTruthy())
    fireEvent.change(menu(), { target: { value: 'hi' } })
    await waitFor(() => expect(screen.getByRole('button', { name: 'साइन आउट' })).toBeTruthy())
    expect(screen.getByText('भर्ती की सिफ़ारिश')).toBeTruthy()
    // the verdict is the server's word, and stays English
    expect(screen.getByText('HIRE')).toBeTruthy()
    // the notice is in Hindi too: this is decision support, and a person decides
    expect(screen.getByText(/यह निर्णय में मदद है, निर्णय नहीं।/)).toBeTruthy()
    expect(screen.getByText(/अंतिम फ़ैसला करे/)).toBeTruthy()
  })
})

// ── The decision-support notice ───────────────────────────────────────────────

const NOTICE_EN =
  'This is decision support, not a decision. It is built from a resume match and a mock interview score, and either can be wrong. A person must review this candidate and make the final call. Do not use it alone to reject anyone.'

describe('the decision-support notice on the candidate page', () => {
  it.each(['HIRE', 'CONSIDER', 'REJECT'] as const)('is shown with a %s verdict', async (verdict) => {
    openDetail(
      Promise.resolve(ok(recommendation({ recommendation: verdict }))),
      Promise.resolve(ok(questions())),
    )
    await waitFor(() => expect(screen.getByText(verdict)).toBeTruthy())
    expect(screen.getByRole('note').textContent).toBe(NOTICE_EN)
  })

  it('is shown whether the explanation is a template or was written by AI', async () => {
    openDetail(
      Promise.resolve(ok(recommendation({ reasoning_source: 'llm' }))),
      Promise.resolve(ok(questions())),
    )
    await waitFor(() => expect(screen.getByText('HIRE')).toBeTruthy())
    expect(screen.getByRole('note').textContent).toBe(NOTICE_EN)
  })

  it('is shown when there is no data to decide on', async () => {
    openDetail(
      Promise.resolve(
        ok(recommendation({ recommendation: 'CONSIDER', flags: ['insufficient_data'], reasoning: '', strengths: [], risks: [] })),
      ),
      Promise.resolve(ok(questions())),
    )
    await waitFor(() => expect(screen.getByText('CONSIDER')).toBeTruthy())
    expect(screen.getByRole('note').textContent).toBe(NOTICE_EN)
  })

  it('comes straight after the verdict, before the numbers and the explanation', async () => {
    openDetail(Promise.resolve(ok(recommendation())), Promise.resolve(ok(questions())))
    await waitFor(() => expect(screen.getByText('HIRE')).toBeTruthy())
    const before = (a: Node, b: Node) => Boolean(a.compareDocumentPosition(b) & Node.DOCUMENT_POSITION_FOLLOWING)
    const note = screen.getByRole('note')
    expect(before(screen.getByText('HIRE'), note)).toBe(true)
    expect(before(note, screen.getByText('Combined'))).toBe(true)
    expect(before(note, screen.getByText('Solid across the board.'))).toBe(true)
  })

  it("shows this screen's own words, not the server's", async () => {
    openDetail(Promise.resolve(ok(recommendation())), Promise.resolve(ok(questions())))
    await waitFor(() => expect(screen.getByText('HIRE')).toBeTruthy())
    expect(screen.queryByText("The server's English notice.")).toBeNull()
  })

  it('is not an action: the page has no button that hires, rejects or shortlists', async () => {
    openDetail(Promise.resolve(ok(recommendation())), Promise.resolve(ok(questions())))
    await waitFor(() => expect(screen.getByText('HIRE')).toBeTruthy())
    const names = screen.queryAllByRole('button').map((b) => b.textContent ?? '')
    expect(names.filter((n) => /hire|reject|shortlist|offer|decline/i.test(n))).toEqual([])
  })
})
