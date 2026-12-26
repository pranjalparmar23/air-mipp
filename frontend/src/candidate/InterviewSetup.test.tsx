// @vitest-environment jsdom
import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import {
  AxiosError,
  AxiosHeaders,
  type AxiosResponse,
  type InternalAxiosRequestConfig,
} from 'axios'
import toast from 'react-hot-toast'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import {
  candidateAPI,
  type InterviewOptions,
  type InterviewStartResponse,
  type InterviewSuggestion,
  type VoiceConfig,
} from '../services/api'
import { auditScreen } from '../shared/screenAuditFixture'
import InterviewSetup from './InterviewSetup'
import { interviewOptions } from './interviewOptionsFixture'

// ── Helpers ───────────────────────────────────────────────────────────────────

const ok = <T,>(data: T) => ({ data }) as AxiosResponse<T>
const config = { headers: new AxiosHeaders() } as InternalAxiosRequestConfig

function failure(status: number, data: unknown): AxiosError {
  return new AxiosError('Request failed', 'ERR_BAD_REQUEST', config, null, {
    status,
    statusText: '',
    data,
    headers: {},
    config,
  })
}

const NOTHING: InterviewSuggestion = { role_family: null, level: null }
const NURSE: InterviewSuggestion = {
  role_family: { id: 'healthcare', label: 'Healthcare' },
  level: { id: 'senior', label: 'Senior' },
}

function voiceConfig(enabled: boolean): VoiceConfig {
  return {
    enabled,
    tts_provider: 'browser',
    max_recording_seconds: 120,
    consent: { given: false, version: 'v1', accepted_at: null, outdated: false },
  }
}

function started(): InterviewStartResponse {
  return {
    session_id: 's1',
    question: 'Tell me about yourself.',
    question_number: 1,
    max_questions: 6,
    sources: [],
    notice: null,
  }
}

interface Setup {
  options?: InterviewOptions | Error | 'pending'
  voice?: boolean | Error
  suggestion?: InterviewSuggestion | Error
  start?: (() => Promise<AxiosResponse<InterviewStartResponse>>) | 'pending'
}

function mount(set: Setup = {}) {
  const options = set.options ?? interviewOptions()
  const getOptions = vi.spyOn(candidateAPI, 'getInterviewOptions').mockImplementation(() => {
    if (options === 'pending') return new Promise(() => {})
    if (options instanceof Error) return Promise.reject(options)
    return Promise.resolve(ok(options))
  })
  const suggest = vi.spyOn(candidateAPI, 'suggestInterview').mockImplementation(async () => {
    const answer = set.suggestion ?? NOTHING
    if (answer instanceof Error) throw answer
    return ok(answer)
  })
  const voice = vi.spyOn(candidateAPI, 'getVoiceConfig').mockImplementation(async () => {
    const enabled = set.voice ?? false
    if (enabled instanceof Error) throw enabled
    return ok(voiceConfig(enabled))
  })
  const start = vi.spyOn(candidateAPI, 'startInterview').mockImplementation(() => {
    if (set.start === 'pending') return new Promise(() => {})
    return set.start ? set.start() : Promise.resolve(ok(started()))
  })
  const view = render(
    <MemoryRouter initialEntries={['/candidate/interview']}>
      <Routes>
        <Route path="/candidate" element={<p>Workspace page</p>} />
        <Route path="/candidate/interview" element={<InterviewSetup />} />
        <Route path="/candidate/interview/:sessionId" element={<p>Interview room</p>} />
      </Routes>
    </MemoryRouter>,
  )
  return { ...view, getOptions, suggest, voice, start }
}

/** Waits for the lists to come. */
const lists = () => screen.findByRole('group', { name: 'Field' })

const typeRole = (text: string) =>
  fireEvent.change(screen.getByLabelText('Role'), { target: { value: text } })
const typeCompany = (text: string) =>
  fireEvent.change(screen.getByLabelText('Company (optional)'), { target: { value: text } })
const startButton = () => screen.getByRole('button', { name: /Start interview|Preparing/ })
const radio = (name: RegExp | string) => screen.getByRole('radio', { name }) as HTMLInputElement
const pick = (name: RegExp | string) => fireEvent.click(radio(name))
const disabled = (el: Element) => el.matches(':disabled')

const NO_CHOICES = {
  role_family: null,
  level: null,
  interview_type: null,
  max_questions: null,
  language: null,
  voice: null,
}

beforeEach(() => {
  vi.spyOn(toast, 'error').mockImplementation(() => '')
})

afterEach(() => {
  cleanup()
  vi.useRealTimers()
  vi.restoreAllMocks()
})

// ── What the screen shows ─────────────────────────────────────────────────────

describe('InterviewSetup: the page', () => {
  it('asks for a role and an optional company', async () => {
    mount()
    await lists()

    expect(screen.getByLabelText('Role')).toBeTruthy()
    expect(screen.getByLabelText('Company (optional)')).toBeTruthy()
    expect(screen.getByText('Leave it blank for a general interview.')).toBeTruthy()
  })

  it('says nothing of six questions, and offers no company or role list of its own', async () => {
    mount()
    await lists()

    expect(screen.queryByText(/six questions/i)).toBeNull()
    for (const name of ['Amazon', 'Google', 'Meta', 'Netflix', 'Backend Engineer', 'Data Scientist']) {
      expect(screen.queryByRole('button', { name })).toBeNull()
      expect(screen.queryByRole('radio', { name })).toBeNull()
    }
  })

  it('limits the role and the company to 100 characters, as the server does', async () => {
    mount()
    await lists()

    expect(screen.getByLabelText('Role').getAttribute('maxlength')).toBe('100')
    expect(screen.getByLabelText('Company (optional)').getAttribute('maxlength')).toBe('100')
  })

  it('goes back to the workspace', async () => {
    mount()
    await lists()

    fireEvent.click(screen.getByRole('button', { name: 'Workspace' }))

    expect(screen.getByText('Workspace page')).toBeTruthy()
  })

  it('shows what to do first, and cannot start, with no role', async () => {
    mount()
    await lists()

    expect(screen.getByText('Type the role you are preparing for to begin')).toBeTruthy()
    expect(disabled(startButton())).toBe(true)
  })

  it('cannot start with a role of only spaces', async () => {
    mount()
    await lists()

    typeRole('     ')

    expect(disabled(startButton())).toBe(true)
  })

  it('can start with a role and no company', async () => {
    mount()
    await lists()

    typeRole('Staff Nurse')

    expect(disabled(startButton())).toBe(false)
  })
})

describe('InterviewSetup: the lists come from the server', () => {
  it('asks for the choices once', async () => {
    const { getOptions } = mount()
    await lists()

    expect(getOptions).toHaveBeenCalledTimes(1)
  })

  it('shows the fields of the server, each with its description', async () => {
    mount()
    const field = await lists()

    expect(within(field).getByRole('radio', { name: /^Software engineering/ })).toBeTruthy()
    expect(within(field).getByRole('radio', { name: /^Finance and accounting/ })).toBeTruthy()
    expect(within(field).getByRole('radio', { name: /^Healthcare/ })).toBeTruthy()
    expect(within(field).getByText(/Caring for patients/)).toBeTruthy()
  })

  it('shows whatever the server says, not a fixed list', async () => {
    const data = interviewOptions({
      families: [{ id: 'law', label: 'Law', track: 'non_technical', description: 'Legal work.', example_roles: [] }],
      levels: [{ id: 'junior', label: 'Junior', years_min: 0, years_max: 2 }],
    })
    mount({ options: data })
    const field = await lists()

    expect(within(field).getByRole('radio', { name: /^Law/ })).toBeTruthy()
    expect(within(field).queryByRole('radio', { name: /^Healthcare/ })).toBeNull()
    expect(radio('Junior')).toBeTruthy()
    expect(screen.queryByRole('radio', { name: 'Senior' })).toBeNull()
  })

  it('lets each of the six levels be picked', async () => {
    mount()
    await lists()
    const level = screen.getByRole('group', { name: 'Level' })

    for (const name of ['Intern or trainee', 'Entry level (fresher)', 'Mid level', 'Senior', 'Lead or staff', 'Director or executive']) {
      expect(within(level).getByRole('radio', { name })).toBeTruthy()
    }
  })

  it('shows the interview types with their lengths', async () => {
    mount()
    await lists()
    const types = screen.getByRole('group', { name: 'Interview type' })

    expect(within(types).getByRole('radio', { name: /^Technical interview/ })).toBeTruthy()
    expect(within(types).getByText(/About 45 minutes/)).toBeTruthy()
  })

  it('leaves each list on "not sure" until something is picked', async () => {
    mount()
    await lists()

    expect(radio('Not sure (General)').checked).toBe(true)
    expect(radio('Not sure (Mid level)').checked).toBe(true)
    expect(radio('No preference (Mixed mock interview)').checked).toBe(true)
  })

  it('narrows the fields by what is typed, and finds a family by its job titles', async () => {
    mount()
    const field = await lists()

    fireEvent.change(within(field).getByRole('searchbox', { name: 'Search fields' }), {
      target: { value: 'nurse' },
    })

    expect(within(field).getByRole('radio', { name: /^Healthcare/ })).toBeTruthy()
    expect(within(field).queryByRole('radio', { name: /^Finance/ })).toBeNull()
  })

  it('shows that the choices are loading, and cannot start until they are', async () => {
    mount({ options: 'pending' })

    expect(screen.getByText(/Loading the interview choices/).getAttribute('role')).toBe('status')
    typeRole('Staff Nurse')
    expect(disabled(startButton())).toBe(true)
    expect(screen.queryByRole('group', { name: 'Field' })).toBeNull()
  })

  it('lets the role and company be typed while the choices load', () => {
    mount({ options: 'pending' })

    typeRole('Staff Nurse')
    typeCompany('Acme')

    expect((screen.getByLabelText('Role') as HTMLInputElement).value).toBe('Staff Nurse')
    expect((screen.getByLabelText('Company (optional)') as HTMLInputElement).value).toBe('Acme')
  })
})

// ── Starting ──────────────────────────────────────────────────────────────────

describe('InterviewSetup: starting', () => {
  it('starts with a role alone, and the server fills in the rest', async () => {
    const { start } = mount()
    await lists()

    typeRole('Staff Nurse')
    fireEvent.click(startButton())

    await screen.findByText('Interview room')
    expect(start).toHaveBeenCalledTimes(1)
    expect(start).toHaveBeenCalledWith('', 'Staff Nurse', NO_CHOICES)
  })

  it('sends the company and the role without the space around them', async () => {
    const { start } = mount()
    await lists()

    typeRole('  Staff Nurse  ')
    typeCompany('  Acme  ')
    fireEvent.click(startButton())

    await screen.findByText('Interview room')
    expect(start).toHaveBeenCalledWith('  Acme  ', 'Staff Nurse', NO_CHOICES)
  })

  it('goes to the interview of the session that was made', async () => {
    mount({ start: () => Promise.resolve(ok({ ...started(), session_id: 'abc-123' })) })
    await lists()

    typeRole('Staff Nurse')
    fireEvent.click(startButton())

    expect(await screen.findByText('Interview room')).toBeTruthy()
  })

  it('sends everything that was chosen', async () => {
    const { start } = mount()
    await lists()

    typeRole('Staff Nurse')
    typeCompany('Acme')
    pick(/^Healthcare/)
    pick('Senior')
    pick(/^Panel interview/)
    fireEvent.change(screen.getByRole('slider', { name: 'Number of questions' }), {
      target: { value: '8' },
    })
    fireEvent.click(startButton())

    await screen.findByText('Interview room')
    expect(start).toHaveBeenCalledWith('Acme', 'Staff Nurse', {
      role_family: 'healthcare',
      level: 'senior',
      interview_type: 'panel',
      max_questions: 8,
      language: null,
      voice: null,
    })
  })

  it('does not send a number of questions the candidate did not move', async () => {
    const { start } = mount()
    await lists()

    typeRole('Staff Nurse')
    pick(/^Panel interview/)
    fireEvent.click(startButton())

    await screen.findByText('Interview room')
    expect(start.mock.calls[0]![2]).toMatchObject({ interview_type: 'panel', max_questions: null })
  })

  it('goes back to "not sure" when that choice is picked again', async () => {
    const { start } = mount()
    await lists()

    typeRole('Staff Nurse')
    pick(/^Healthcare/)
    pick('Not sure (General)')
    fireEvent.click(startButton())

    await screen.findByText('Interview room')
    expect(start.mock.calls[0]![2]).toMatchObject({ role_family: null })
  })

  it('starts when Enter is pressed in the role box', async () => {
    const { start } = mount()
    await lists()

    typeRole('Staff Nurse')
    fireEvent.keyDown(screen.getByLabelText('Role'), { key: 'Enter' })

    await screen.findByText('Interview room')
    expect(start).toHaveBeenCalledTimes(1)
  })

  it('starts when Enter is pressed in the company box', async () => {
    const { start } = mount()
    await lists()

    typeRole('Staff Nurse')
    fireEvent.keyDown(screen.getByLabelText('Company (optional)'), { key: 'Enter' })

    await screen.findByText('Interview room')
    expect(start).toHaveBeenCalledTimes(1)
  })

  it('does nothing when Enter is pressed with no role', async () => {
    const { start } = mount()
    await lists()

    fireEvent.keyDown(screen.getByLabelText('Role'), { key: 'Enter' })
    fireEvent.keyDown(screen.getByLabelText('Company (optional)'), { key: 'Enter' })

    expect(start).not.toHaveBeenCalled()
  })

  it('does not start when another key is pressed', async () => {
    const { start } = mount()
    await lists()

    typeRole('Staff Nurse')
    fireEvent.keyDown(screen.getByLabelText('Role'), { key: 'a' })

    expect(start).not.toHaveBeenCalled()
  })

  it('does not start when Enter is pressed in a search box', async () => {
    const { start } = mount()
    const field = await lists()

    typeRole('Staff Nurse')
    fireEvent.keyDown(within(field).getByRole('searchbox'), { key: 'Enter' })

    expect(start).not.toHaveBeenCalled()
  })

  it('shows that it is working, locks the screen, and starts only once', async () => {
    const { start } = mount({ start: 'pending' })
    await lists()
    typeRole('Staff Nurse')

    fireEvent.click(startButton())
    fireEvent.click(startButton())
    fireEvent.keyDown(screen.getByLabelText('Role'), { key: 'Enter' })

    expect(start).toHaveBeenCalledTimes(1)
    expect(startButton().textContent).toContain('Preparing your interviewer')
    expect(disabled(startButton())).toBe(true)
    expect(disabled(screen.getByLabelText('Role'))).toBe(true)
    expect(disabled(screen.getByLabelText('Company (optional)'))).toBe(true)
    expect(disabled(radio(/^Healthcare/))).toBe(true)
    expect(disabled(radio('Senior'))).toBe(true)
    expect(disabled(radio(/^Panel interview/))).toBe(true)
  })

  it('cannot be started while the choices are loading, even by pressing Enter', () => {
    const { start } = mount({ options: 'pending' })

    typeRole('Staff Nurse')
    fireEvent.keyDown(screen.getByLabelText('Role'), { key: 'Enter' })

    expect(start).not.toHaveBeenCalled()
  })
})

// ── The questions and the summary ─────────────────────────────────────────────

describe('InterviewSetup: how many questions', () => {
  it('has no slider until a type is chosen, and says the number', async () => {
    mount()
    await lists()

    expect(screen.queryByRole('slider')).toBeNull()
    expect(screen.getByText(/6 questions\. Choose an interview type to change this\./)).toBeTruthy()
  })

  it('has a slider for the range of the chosen type, at its usual number', async () => {
    mount()
    await lists()

    pick(/^Campus/)
    const slider = screen.getByRole('slider', { name: 'Number of questions' }) as HTMLInputElement

    expect(slider.min).toBe('4')
    expect(slider.max).toBe('8')
    expect(slider.value).toBe('6')
    expect(slider.getAttribute('aria-valuetext')).toBe('6 questions')
    expect(screen.getByText('4 to 8 for this type.')).toBeTruthy()
  })

  it('follows the slider', async () => {
    mount()
    await lists()
    pick(/^Technical interview/)

    fireEvent.change(screen.getByRole('slider'), { target: { value: '9' } })

    expect((screen.getByRole('slider') as HTMLInputElement).value).toBe('9')
    expect(screen.getByText('9 questions')).toBeTruthy()
  })

  it('goes back to the usual number of a type when another type is chosen', async () => {
    mount()
    await lists()
    pick(/^Technical interview/)
    fireEvent.change(screen.getByRole('slider'), { target: { value: '9' } })

    pick(/^Campus/)

    expect((screen.getByRole('slider') as HTMLInputElement).value).toBe('6')
  })

  it('goes back to the server number with no type', async () => {
    mount()
    await lists()
    pick(/^Technical interview/)
    fireEvent.change(screen.getByRole('slider'), { target: { value: '9' } })

    pick('No preference (Mixed mock interview)')

    expect(screen.queryByRole('slider')).toBeNull()
    expect(screen.getByText(/6 questions\. Choose/)).toBeTruthy()
  })
})

describe('InterviewSetup: the summary bar', () => {
  const bar = () => document.querySelector('.fixed')!.textContent ?? ''

  it('names the role, the default interview and its length', async () => {
    mount()
    await lists()

    typeRole('Staff Nurse')

    expect(bar()).toContain('Staff Nurse · Mixed mock interview · 6 questions · about 30 minutes')
  })

  it('adds the company, the choices and the length they make', async () => {
    mount()
    await lists()

    typeRole('Staff Nurse')
    typeCompany('Acme')
    pick(/^Healthcare/)
    pick('Senior')
    pick(/^Panel interview/)
    fireEvent.change(screen.getByRole('slider'), { target: { value: '8' } })

    expect(bar()).toContain(
      'Staff Nurse at Acme · Healthcare · Senior · Panel interview · 8 questions · about 60 minutes',
    )
  })

  it('shows the length of a shorter type', async () => {
    mount()
    await lists()

    typeRole('Fresher')
    pick(/^Campus/)

    expect(bar()).toContain('Campus / fresher HR interview · 6 questions · about 20 minutes')
  })

  it('leaves out a company that is only spaces', async () => {
    mount()
    await lists()

    typeRole('Staff Nurse')
    typeCompany('   ')

    expect(bar()).not.toContain(' at ')
  })

  it('names only the role when the choices could not be loaded', async () => {
    mount({ options: new Error('down') })
    await screen.findByText(/Couldn't load the interview choices/)

    typeRole('Staff Nurse')

    expect(bar()).toBe('Staff Nurse' + 'Start interview')
  })
})

// ── Advice that never blocks ──────────────────────────────────────────────────

describe('InterviewSetup: recommended types', () => {
  const types = () => screen.getByRole('group', { name: 'Interview type' })

  it('recommends nothing before a field or a level is chosen', async () => {
    mount()
    await lists()

    expect(within(types()).queryByText('Recommended')).toBeNull()
  })

  it('recommends the types that fit the field and the level', async () => {
    mount()
    await lists()

    pick(/^Finance/)
    pick('Entry level (fresher)')

    expect(within(radioLabel(/^Technical interview/)).queryByText('Recommended')).not.toBeNull()
    expect(within(radioLabel(/^Campus/)).queryByText('Recommended')).not.toBeNull()
    expect(within(radioLabel(/^Panel interview/)).queryByText('Recommended')).toBeNull()
  })

  it('changes as the choices change', async () => {
    mount()
    await lists()
    pick('Senior')
    expect(within(radioLabel(/^Panel interview/)).queryByText('Recommended')).not.toBeNull()

    pick('Intern or trainee')

    expect(within(radioLabel(/^Panel interview/)).queryByText('Recommended')).toBeNull()
    expect(within(radioLabel(/^Campus/)).queryByText('Recommended')).not.toBeNull()
  })

  it('lets a type that is not recommended be chosen and sent', async () => {
    const { start } = mount()
    await lists()
    typeRole('Fresher')
    pick('Intern or trainee')

    pick(/^Panel interview/)
    fireEvent.click(startButton())

    await screen.findByText('Interview room')
    expect(start.mock.calls[0]![2]).toMatchObject({ level: 'intern', interview_type: 'panel' })
  })

  function radioLabel(name: RegExp): HTMLElement {
    return radio(name).closest('div') as HTMLElement
  }
})

// ── The suggestion for a typed role ───────────────────────────────────────────

describe('InterviewSetup: the suggestion', () => {
  const tick = (ms: number) =>
    act(async () => {
      await vi.advanceTimersByTimeAsync(ms)
    })

  async function mountWithTimers(set: Setup = {}) {
    vi.useFakeTimers()
    const view = mount(set)
    await tick(0)
    return view
  }

  it('offers nothing while the role is short or the server cannot tell', async () => {
    const { suggest } = await mountWithTimers()

    typeRole('Nu')
    await tick(2000)
    typeRole('Staff Nurse')
    await tick(2000)

    expect(suggest).toHaveBeenCalledTimes(1)
    expect(screen.queryByText(/This looks like/)).toBeNull()
    expect(screen.queryByRole('button', { name: 'Use this' })).toBeNull()
  })

  it('offers the field and the level the server thinks the role means', async () => {
    await mountWithTimers({ suggestion: NURSE })

    typeRole('Senior Staff Nurse')
    await tick(600)

    expect(screen.getByText(/This looks like/).textContent).toContain('Healthcare · Senior')
    expect(within(radio(/^Healthcare/).closest('div')!).getByText('Suggested')).toBeTruthy()
    expect(within(radio(/^Senior/).closest('div')!).getByText('Suggested')).toBeTruthy()
  })

  it('chooses nothing until the candidate says so', async () => {
    await mountWithTimers({ suggestion: NURSE })

    typeRole('Senior Staff Nurse')
    await tick(600)

    expect(radio('Not sure (General)').checked).toBe(true)
    expect(radio('Not sure (Mid level)').checked).toBe(true)
  })

  it('chooses the field and the level when "Use this" is pressed, and sends them', async () => {
    const { start } = await mountWithTimers({ suggestion: NURSE })
    typeRole('Senior Staff Nurse')
    await tick(600)

    fireEvent.click(screen.getByRole('button', { name: 'Use this' }))

    expect(radio(/^Healthcare/).checked).toBe(true)
    expect(radio('Senior').checked).toBe(true)
    expect(screen.queryByText(/This looks like/)).toBeNull()
    fireEvent.click(startButton())
    await tick(0)
    expect(start.mock.calls[0]![2]).toMatchObject({ role_family: 'healthcare', level: 'senior' })
  })

  it('offers only the part that is not chosen already', async () => {
    await mountWithTimers({ suggestion: NURSE })
    pick(/^Healthcare/)

    typeRole('Senior Staff Nurse')
    await tick(600)

    const text = screen.getByText(/This looks like/).textContent ?? ''
    expect(text).toContain('Senior')
    expect(text).not.toContain('Healthcare')
  })

  it('keeps what the candidate chose for the part it does not offer', async () => {
    await mountWithTimers({ suggestion: NURSE })
    pick(/^Healthcare/)
    typeRole('Senior Staff Nurse')
    await tick(600)

    fireEvent.click(screen.getByRole('button', { name: 'Use this' }))

    expect(radio(/^Healthcare/).checked).toBe(true)
    expect(radio('Senior').checked).toBe(true)
  })

  it('offers nothing when both parts are chosen already', async () => {
    await mountWithTimers({ suggestion: NURSE })
    pick(/^Healthcare/)
    pick('Senior')

    typeRole('Senior Staff Nurse')
    await tick(600)

    expect(screen.queryByText(/This looks like/)).toBeNull()
  })

  it('keeps a chosen field when only the level is offered', async () => {
    await mountWithTimers({
      suggestion: { role_family: { id: 'astronomy', label: 'Astronomy' }, level: NURSE.level },
    })
    pick(/^Finance/)
    typeRole('Senior star gazer')
    await tick(600)

    fireEvent.click(screen.getByRole('button', { name: 'Use this' }))

    expect(radio(/^Finance/).checked).toBe(true)
    expect(radio('Senior').checked).toBe(true)
  })

  it('keeps a chosen level when only the field is offered', async () => {
    await mountWithTimers({ suggestion: { role_family: NURSE.role_family, level: null } })
    pick('Lead or staff')
    typeRole('Staff Nurse')
    await tick(600)

    fireEvent.click(screen.getByRole('button', { name: 'Use this' }))

    expect(radio(/^Healthcare/).checked).toBe(true)
    expect(radio('Lead or staff').checked).toBe(true)
  })

  it('cannot be pressed while the interview is starting', async () => {
    await mountWithTimers({ suggestion: NURSE, start: 'pending' })
    typeRole('Senior Staff Nurse')
    await tick(600)

    fireEvent.click(startButton())

    expect(disabled(screen.getByRole('button', { name: 'Use this' }))).toBe(true)
  })

  it('can change a choice that was made differently', async () => {
    await mountWithTimers({ suggestion: NURSE })
    pick(/^Finance/)
    typeRole('Senior Staff Nurse')
    await tick(600)

    fireEvent.click(screen.getByRole('button', { name: 'Use this' }))

    expect(radio(/^Healthcare/).checked).toBe(true)
    expect(radio(/^Finance/).checked).toBe(false)
  })

  it('ignores a suggestion for a field or level the lists do not have', async () => {
    await mountWithTimers({
      suggestion: {
        role_family: { id: 'astronomy', label: 'Astronomy' },
        level: { id: 'wizard', label: 'Wizard' },
      },
    })

    typeRole('Star gazer')
    await tick(600)

    expect(screen.queryByText(/This looks like/)).toBeNull()
  })

  it('offers only the part the lists know', async () => {
    await mountWithTimers({
      suggestion: { role_family: { id: 'astronomy', label: 'Astronomy' }, level: NURSE.level },
    })

    typeRole('Senior star gazer')
    await tick(600)

    const text = screen.getByText(/This looks like/).textContent ?? ''
    expect(text).toContain('Senior')
    expect(text).not.toContain('Astronomy')
  })

  it('takes the offer away when the role changes', async () => {
    await mountWithTimers({ suggestion: NURSE })
    typeRole('Senior Staff Nurse')
    await tick(600)
    expect(screen.queryByText(/This looks like/)).not.toBeNull()

    typeRole('Senior Staff Nurse and')

    expect(screen.queryByText(/This looks like/)).toBeNull()
  })

  it('works without a suggestion when the call fails', async () => {
    const { start } = await mountWithTimers({ suggestion: new Error('429') })

    typeRole('Staff Nurse')
    await tick(600)
    pick(/^Healthcare/)
    fireEvent.click(startButton())
    await tick(0)

    expect(screen.queryByText(/This looks like/)).toBeNull()
    expect(start).toHaveBeenCalledTimes(1)
  })

  it('asks once for a role typed in steps', async () => {
    const { suggest } = await mountWithTimers({ suggestion: NURSE })

    for (const text of ['Sen', 'Seni', 'Senio', 'Senior', 'Senior S']) {
      typeRole(text)
      await tick(100)
    }
    await tick(600)

    expect(suggest).toHaveBeenCalledTimes(1)
  })

  it('offers nothing before the lists have come', async () => {
    vi.useFakeTimers()
    mount({ options: 'pending', suggestion: NURSE })

    typeRole('Senior Staff Nurse')
    await tick(600)

    expect(screen.queryByText(/This looks like/)).toBeNull()
  })
})

// ── When the choices cannot be loaded ─────────────────────────────────────────

describe('InterviewSetup: the choices fail to load', () => {
  it('says so, offers a retry, and still lets a general interview start', async () => {
    const { start } = mount({ options: new Error('down') })

    await screen.findByText(/Couldn't load the interview choices/)
    expect(screen.queryByRole('group', { name: 'Field' })).toBeNull()
    typeRole('Staff Nurse')
    fireEvent.click(startButton())

    await screen.findByText('Interview room')
    expect(start).toHaveBeenCalledWith('', 'Staff Nurse', NO_CHOICES)
  })

  it('says so when the answer cannot be used', async () => {
    mount({ options: { families: [] } as unknown as InterviewOptions })

    expect(await screen.findByText(/Couldn't load the interview choices/)).toBeTruthy()
  })

  it('does not say the choices are loading once they have failed', async () => {
    mount({ options: new Error('down') })
    await screen.findByText(/Couldn't load the interview choices/)

    expect(screen.queryByText('Loading the interview choices…')).toBeNull()
  })

  it('shows the lists when "Try again" works', async () => {
    const { getOptions } = mount({ options: new Error('down') })
    await screen.findByText(/Couldn't load the interview choices/)
    getOptions.mockImplementation(() => Promise.resolve(ok(interviewOptions())))

    fireEvent.click(screen.getByRole('button', { name: 'Try again' }))

    expect(await lists()).toBeTruthy()
    expect(screen.queryByText(/Couldn't load the interview choices/)).toBeNull()
    expect(getOptions).toHaveBeenCalledTimes(2)
  })

  it('keeps what was typed through a retry', async () => {
    const { getOptions } = mount({ options: new Error('down') })
    await screen.findByText(/Couldn't load the interview choices/)
    typeRole('Staff Nurse')
    typeCompany('Acme')
    getOptions.mockImplementation(() => Promise.resolve(ok(interviewOptions())))

    fireEvent.click(screen.getByRole('button', { name: 'Try again' }))
    await lists()

    expect((screen.getByLabelText('Role') as HTMLInputElement).value).toBe('Staff Nurse')
    expect((screen.getByLabelText('Company (optional)') as HTMLInputElement).value).toBe('Acme')
  })
})

// ── Language and voice ────────────────────────────────────────────────────────

describe('InterviewSetup: language', () => {
  it('shows English as plain text when it is the only language', async () => {
    const { start } = mount()
    await lists()

    expect(screen.queryByRole('group', { name: 'Language' })).toBeNull()
    expect(screen.getByText('English')).toBeTruthy()
    typeRole('Staff Nurse')
    fireEvent.click(startButton())
    await screen.findByText('Interview room')
    expect(start.mock.calls[0]![2]).toMatchObject({ language: null })
  })

  it('shows a list when the server offers more than one, starting on its default', async () => {
    mount({
      options: interviewOptions({
        languages: [
          { id: 'en', label: 'English' },
          { id: 'hi', label: 'Hindi' },
        ],
      }),
    })
    await lists()

    const group = screen.getByRole('group', { name: 'Language' })

    expect((within(group).getByRole('radio', { name: 'English' }) as HTMLInputElement).checked).toBe(true)
    expect((within(group).getByRole('radio', { name: 'Hindi' }) as HTMLInputElement).checked).toBe(false)
  })

  it('sends the language that was picked', async () => {
    const { start } = mount({
      options: interviewOptions({
        languages: [
          { id: 'en', label: 'English' },
          { id: 'hi', label: 'Hindi' },
        ],
      }),
    })
    await lists()
    typeRole('Staff Nurse')

    pick('Hindi')
    fireEvent.click(startButton())

    await screen.findByText('Interview room')
    expect(start.mock.calls[0]![2]).toMatchObject({ language: 'hi' })
  })
})

describe('InterviewSetup: voice', () => {
  const voiceBox = () => screen.findByRole('checkbox', { name: /answer by voice/ })

  it('is hidden when the server has voice off', async () => {
    const { voice } = mount({ voice: false })
    await lists()
    await waitFor(() => expect(voice).toHaveBeenCalled())
    await act(async () => {})

    expect(screen.queryByRole('checkbox')).toBeNull()
  })

  it('is hidden when the settings cannot be read', async () => {
    const { voice } = mount({ voice: new Error('down') })
    await lists()
    await waitFor(() => expect(voice).toHaveBeenCalled())
    await act(async () => {})

    expect(screen.queryByRole('checkbox')).toBeNull()
  })

  it('is offered, and off, when the server has voice on', async () => {
    mount({ voice: true })
    await lists()

    expect(((await voiceBox()) as HTMLInputElement).checked).toBe(false)
    expect(screen.getByText('You can switch voice on or off during the interview.')).toBeTruthy()
  })

  it('is sent when it is switched on', async () => {
    const { start } = mount({ voice: true })
    await lists()
    typeRole('Staff Nurse')

    fireEvent.click(await voiceBox())
    fireEvent.click(startButton())

    await screen.findByText('Interview room')
    expect(start.mock.calls[0]![2]).toMatchObject({ voice: true })
  })

  it('is not sent when it is switched on and off again', async () => {
    const { start } = mount({ voice: true })
    await lists()
    typeRole('Staff Nurse')

    fireEvent.click(await voiceBox())
    fireEvent.click(await voiceBox())
    fireEvent.click(startButton())

    await screen.findByText('Interview room')
    expect(start.mock.calls[0]![2]).toMatchObject({ voice: null })
  })
})

// ── When the server turns a choice down ───────────────────────────────────────

describe('InterviewSetup: the server refuses', () => {
  const refused = (...items: Array<[string, string]>) =>
    failure(422, {
      detail: items.map(([field, msg]) => ({ type: 'value_error', loc: ['body', field], msg })),
    })

  async function tryStart(error: unknown, before?: () => void) {
    const view = mount({ start: () => Promise.reject(error) })
    await lists()
    typeRole('Staff Nurse')
    before?.()
    fireEvent.click(startButton())
    await waitFor(() => expect(view.start).toHaveBeenCalled())
    await act(async () => {})
    return view
  }

  it('shows each message under the choice it is about, and no toast', async () => {
    await tryStart(
      refused(['interview_type', 'Pick one of: technical, panel.'], ['level', 'Not a level.']),
      () => {
        pick(/^Panel interview/)
        pick('Senior')
      },
    )

    const types = screen.getByRole('group', { name: 'Interview type' }).parentElement!
    const level = screen.getByRole('group', { name: 'Level' }).parentElement!
    expect(within(types).getByRole('alert').textContent).toBe('Pick one of: technical, panel.')
    expect(within(level).getByRole('alert').textContent).toBe('Not a level.')
    expect(toast.error).not.toHaveBeenCalled()
  })

  it('shows the message for the role under the role', async () => {
    await tryStart(refused(['role', 'must not be blank']))

    const roleBox = screen.getByLabelText('Role').parentElement!
    expect(within(roleBox).getByRole('alert').textContent).toBe('must not be blank')
    expect(screen.getByLabelText('Role').getAttribute('aria-invalid')).toBe('true')
  })

  it('shows the message for the company under the company', async () => {
    await tryStart(refused(['company', 'must not be blank']))

    const companyBox = screen.getByLabelText('Company (optional)').parentElement!
    expect(within(companyBox).getByRole('alert').textContent).toBe('must not be blank')
  })

  it('shows a message for the field list under the field list', async () => {
    await tryStart(refused(['role_family', 'Not a field.']), () => pick(/^Healthcare/))

    const field = screen.getByRole('group', { name: 'Field' }).parentElement!
    expect(within(field).getByRole('alert').textContent).toBe('Not a field.')
  })

  it('shows a message for the number of questions beside the slider', async () => {
    await tryStart(refused(['max_questions', 'Between 4 and 8.']), () => pick(/^Campus/))

    expect(screen.getByText('Between 4 and 8.')).toBeTruthy()
  })

  it('shows a message for a choice that is not on the screen at the top', async () => {
    await tryStart(refused(['language', 'Not a language.']))

    const alerts = screen.getAllByRole('alert')
    expect(alerts).toHaveLength(1)
    expect(alerts[0]!.textContent).toBe('Not a language.')
  })

  it('shows a message for voice at the top when the voice choice is not offered', async () => {
    await tryStart(refused(['voice', 'Voice is off.']))

    expect(screen.getByText('Voice is off.')).toBeTruthy()
  })

  it('shows a message for a field it does not know at the top too', async () => {
    await tryStart(refused(['surprise', 'Something else is wrong.']))

    expect(screen.getByText('Something else is wrong.')).toBeTruthy()
  })

  it('lets the candidate change the choice and try again', async () => {
    const { start } = await tryStart(refused(['interview_type', 'Pick another.']), () =>
      pick(/^Panel interview/),
    )
    expect(disabled(startButton())).toBe(false)
    expect(startButton().textContent).toContain('Start interview')
    start.mockImplementation(() => Promise.resolve(ok(started())))

    pick(/^Technical interview/)
    fireEvent.click(startButton())

    await screen.findByText('Interview room')
    expect(start).toHaveBeenCalledTimes(2)
  })

  it('takes a message away when its choice is changed, and keeps the others', async () => {
    await tryStart(refused(['interview_type', 'Pick another.'], ['level', 'Not a level.']), () => {
      pick(/^Panel interview/)
      pick('Senior')
    })

    pick(/^Technical interview/)

    expect(screen.queryByText('Pick another.')).toBeNull()
    expect(screen.getByText('Not a level.')).toBeTruthy()
  })

  it.each([
    ['role_family', 'Not a field.', () => pick(/^Finance/)],
    ['level', 'Not a level.', () => pick('Mid level')],
    ['interview_type', 'Not a type.', () => pick(/^Technical interview/)],
  ])('takes the message for %s away when that choice is changed', async (field, message, change) => {
    await tryStart(refused([field, message]))

    change()

    expect(screen.queryByText(message)).toBeNull()
  })

  it('takes the message for the number of questions away when the slider moves', async () => {
    await tryStart(refused(['max_questions', 'Between 4 and 8.']), () => pick(/^Campus/))

    fireEvent.change(screen.getByRole('slider'), { target: { value: '7' } })

    expect(screen.queryByText('Between 4 and 8.')).toBeNull()
  })

  it('takes the message for the language away when another language is picked', async () => {
    const view = mount({
      options: interviewOptions({
        languages: [
          { id: 'en', label: 'English' },
          { id: 'hi', label: 'Hindi' },
        ],
      }),
      start: () => Promise.reject(refused(['language', 'Not offered.'])),
    })
    await lists()
    typeRole('Staff Nurse')
    fireEvent.click(startButton())
    await waitFor(() => expect(view.start).toHaveBeenCalled())
    await act(async () => {})
    const group = screen.getByRole('group', { name: 'Language' }).parentElement!
    expect(within(group).getByRole('alert').textContent).toBe('Not offered.')

    pick('Hindi')

    expect(screen.queryByText('Not offered.')).toBeNull()
  })

  it('takes the message for voice away when voice is switched', async () => {
    const view = mount({ voice: true, start: () => Promise.reject(refused(['voice', 'Not now.'])) })
    await lists()
    typeRole('Staff Nurse')
    fireEvent.click(await screen.findByRole('checkbox', { name: /answer by voice/ }))
    fireEvent.click(startButton())
    await waitFor(() => expect(view.start).toHaveBeenCalled())
    await act(async () => {})
    const box = screen.getByRole('checkbox').closest('div')!.parentElement!
    expect(within(box).getByRole('alert').textContent).toBe('Not now.')

    fireEvent.click(screen.getByRole('checkbox'))

    expect(screen.queryByText('Not now.')).toBeNull()
  })

  it('takes the message for the role away when the role is typed again', async () => {
    await tryStart(refused(['role', 'must not be blank']))

    typeRole('Staff Nurse II')

    expect(screen.queryByText('must not be blank')).toBeNull()
  })

  it('takes the message for the company away when the company is typed again', async () => {
    await tryStart(refused(['company', 'must not be blank']))

    typeCompany('Acme')

    expect(screen.queryByText('must not be blank')).toBeNull()
  })

  it('clears the old messages when it tries again', async () => {
    const { start } = await tryStart(refused(['level', 'Not a level.']), () => pick('Senior'))
    start.mockImplementation(() => new Promise(() => {}))

    fireEvent.click(startButton())

    expect(screen.queryByText('Not a level.')).toBeNull()
  })

  it('uses a toast for an error that is not about a field', async () => {
    await tryStart(failure(500, { detail: 'The interviewer is busy.' }))

    expect(toast.error).toHaveBeenCalledWith('The interviewer is busy.')
    expect(screen.queryByRole('alert')).toBeNull()
  })

  it('uses a toast, with words of its own, when there is no answer at all', async () => {
    await tryStart(new Error('Network Error'))

    expect(toast.error).toHaveBeenCalledWith("Couldn't start the interview. Please try again.")
  })

  it('keeps what was chosen after an error', async () => {
    await tryStart(failure(500, { detail: 'Busy.' }), () => {
      typeCompany('Acme')
      pick(/^Healthcare/)
      pick('Senior')
      pick(/^Panel interview/)
    })

    expect((screen.getByLabelText('Company (optional)') as HTMLInputElement).value).toBe('Acme')
    expect((screen.getByLabelText('Role') as HTMLInputElement).value).toBe('Staff Nurse')
    expect(radio(/^Healthcare/).checked).toBe(true)
    expect(radio('Senior').checked).toBe(true)
    expect(radio(/^Panel interview/).checked).toBe(true)
  })
})

// ── What a screen reader finds (Phase 9, task 13) ─────────────────────────────

describe('what a screen reader finds', () => {
  beforeEach(() => {
    document.title = 'The app'
  })

  it('is a page with one main, one h1, a name on everything and a title', async () => {
    mount({ voice: true })
    await lists()

    expect(auditScreen(document.body, { page: true })).toEqual([])
    expect(screen.getByRole('main')).toBeTruthy()
    expect(document.title).toBe('Set up a mock interview')
  })

  it('has a name on everything while the lists are still coming', () => {
    mount({ options: 'pending' })

    expect(auditScreen(document.body, { page: true })).toEqual([])
  })

  it('has a name on everything when the lists did not come', async () => {
    mount({ options: new Error('down') })
    await screen.findByRole('button', { name: /Try again/ })

    expect(auditScreen(document.body, { page: true })).toEqual([])
  })

  it('has a name on everything with the first messages showing', async () => {
    mount()
    await lists()
    fireEvent.click(startButton())

    expect(auditScreen(document.body, { page: true })).toEqual([])
  })
})

// What is said aloud while the interview is prepared (Phase 9, task 13, step 4).
describe('what a screen reader is told while the interview is prepared', () => {
  const spoken = () => screen.getByRole('main').querySelector('[role="status"]') as HTMLElement

  it('says "Preparing your interviewer…" while it starts, and nothing before', async () => {
    mount({ start: 'pending' })
    await lists()
    expect(spoken().textContent).toBe('')

    typeRole('Staff Nurse')
    fireEvent.click(startButton())

    await waitFor(() => expect(spoken().textContent).toBe('Preparing your interviewer…'))
  })

  it('says nothing again when the start is refused', async () => {
    mount({ start: () => Promise.reject(new Error('down')) })
    await lists()
    typeRole('Staff Nurse')

    fireEvent.click(startButton())

    await waitFor(() => expect(toast.error).toHaveBeenCalled())
    expect(spoken().textContent).toBe('')
  })
})