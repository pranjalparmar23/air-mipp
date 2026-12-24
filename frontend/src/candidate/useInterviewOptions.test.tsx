// @vitest-environment jsdom
import { StrictMode, type ReactNode } from 'react'
import { act, renderHook } from '@testing-library/react'
import type { AxiosResponse } from 'axios'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { candidateAPI, type InterviewSuggestion } from '../services/api'
import { interviewOptions } from './interviewOptionsFixture'
import {
  SUGGEST_DELAY_MS,
  SUGGEST_MIN_LENGTH,
  readOptions,
  readSuggestion,
  useInterviewOptions,
  useRoleSuggestion,
} from './useInterviewOptions'

const ok = <T,>(data: T) => ({ data }) as AxiosResponse<T>

afterEach(() => {
  vi.useRealTimers()
  vi.restoreAllMocks()
})

// ── readOptions ───────────────────────────────────────────────────────────────

describe('readOptions', () => {
  it('accepts a full answer, and gives it back as it is', () => {
    const data = interviewOptions()

    expect(readOptions(data)).toBe(data)
  })

  it.each([
    ['null', null],
    ['undefined', undefined],
    ['a string', 'options'],
    ['a number', 7],
    ['a list', []],
    ['an empty object', {}],
  ])('refuses %s', (_name, data) => {
    expect(readOptions(data)).toBeNull()
  })

  it.each(['families', 'levels', 'interview_types', 'languages', 'defaults'] as const)(
    'refuses an answer with no %s',
    (key) => {
      const data: Record<string, unknown> = { ...interviewOptions() }
      delete data[key]

      expect(readOptions(data)).toBeNull()
    },
  )

  it.each(['families', 'levels', 'interview_types', 'languages'] as const)(
    'refuses %s that is not a list',
    (key) => {
      expect(readOptions({ ...interviewOptions(), [key]: { id: 'a', label: 'A' } })).toBeNull()
    },
  )

  it.each(['families', 'levels', 'interview_types'] as const)(
    'refuses an answer with nothing to choose in %s',
    (key) => {
      expect(readOptions({ ...interviewOptions(), [key]: [] })).toBeNull()
    },
  )

  it('accepts a language list that is empty', () => {
    expect(readOptions(interviewOptions({ languages: [] }))).not.toBeNull()
  })

  it.each([
    ['not an object', 'finance'],
    ['without an id', { label: 'Finance' }],
    ['with a blank id', { id: '', label: 'Finance' }],
    ['with an id that is not text', { id: 3, label: 'Finance' }],
    ['without a label', { id: 'finance' }],
    ['null', null],
  ])('refuses a family that is %s', (_name, family) => {
    const data = interviewOptions()
    const families = [...data.families, family] as unknown as typeof data.families

    expect(readOptions({ ...data, families })).toBeNull()
  })

  it('refuses a type that has no sizes', () => {
    const data = interviewOptions()
    const broken = { ...data.interview_types[0]!, questions: undefined }

    expect(readOptions({ ...data, interview_types: [broken] })).toBeNull()
  })

  it.each(['minimum', 'default', 'maximum'] as const)('refuses a type whose %s is not a number', (key) => {
    const data = interviewOptions()
    const type = data.interview_types[0]!
    const broken = { ...type, questions: { ...type.questions, [key]: '6' } }

    expect(readOptions({ ...data, interview_types: [broken] })).toBeNull()
  })

  it('refuses a type with no minutes', () => {
    const data = interviewOptions()
    const broken = { ...data.interview_types[0]!, minutes: '30' }

    expect(readOptions({ ...data, interview_types: [broken] })).toBeNull()
  })

  it('refuses defaults that are not an object', () => {
    expect(readOptions({ ...interviewOptions(), defaults: 'mid' })).toBeNull()
    expect(readOptions({ ...interviewOptions(), defaults: null })).toBeNull()
  })
})

// ── useInterviewOptions ───────────────────────────────────────────────────────

describe('useInterviewOptions', () => {
  it('is loading until the choices come, and then has them', async () => {
    const data = interviewOptions()
    vi.spyOn(candidateAPI, 'getInterviewOptions').mockResolvedValue(ok(data))

    const { result } = renderHook(() => useInterviewOptions())

    expect(result.current).toMatchObject({ options: null, loading: true, failed: false })
    await act(async () => {})
    expect(result.current.options).toBe(data)
    expect(result.current.loading).toBe(false)
    expect(result.current.failed).toBe(false)
  })

  it('asks once when the screen opens', async () => {
    const get = vi.spyOn(candidateAPI, 'getInterviewOptions').mockResolvedValue(ok(interviewOptions()))

    renderHook(() => useInterviewOptions())
    await act(async () => {})

    expect(get).toHaveBeenCalledTimes(1)
  })

  it('has failed, with no choices, when the call fails', async () => {
    vi.spyOn(candidateAPI, 'getInterviewOptions').mockRejectedValue(new Error('down'))

    const { result } = renderHook(() => useInterviewOptions())
    await act(async () => {})

    expect(result.current).toMatchObject({ options: null, loading: false, failed: true })
  })

  it('has no choices left when a retry fails after an earlier success', async () => {
    vi.spyOn(candidateAPI, 'getInterviewOptions')
      .mockResolvedValueOnce(ok(interviewOptions()))
      .mockRejectedValue(new Error('down'))
    const { result } = renderHook(() => useInterviewOptions())
    await act(async () => {})
    expect(result.current.options).not.toBeNull()

    act(() => result.current.retry())
    await act(async () => {})

    expect(result.current).toMatchObject({ options: null, loading: false, failed: true })
  })

  it('has failed when the answer cannot be used', async () => {
    vi.spyOn(candidateAPI, 'getInterviewOptions').mockResolvedValue(ok({ families: [] }) as never)

    const { result } = renderHook(() => useInterviewOptions())
    await act(async () => {})

    expect(result.current).toMatchObject({ options: null, loading: false, failed: true })
  })

  it('asks again on retry, and recovers', async () => {
    const data = interviewOptions()
    const get = vi
      .spyOn(candidateAPI, 'getInterviewOptions')
      .mockRejectedValueOnce(new Error('down'))
      .mockResolvedValue(ok(data))
    const { result } = renderHook(() => useInterviewOptions())
    await act(async () => {})
    expect(result.current.failed).toBe(true)

    act(() => result.current.retry())
    expect(result.current.loading).toBe(true)
    expect(result.current.failed).toBe(false)
    await act(async () => {})

    expect(get).toHaveBeenCalledTimes(2)
    expect(result.current).toMatchObject({ options: data, loading: false, failed: false })
  })

  it('keeps a retry that is still going from being overtaken by an older answer', async () => {
    let first!: (value: AxiosResponse) => void
    const late = interviewOptions({ languages: [{ id: 'xx', label: 'Late' }] })
    const fresh = interviewOptions()
    vi.spyOn(candidateAPI, 'getInterviewOptions')
      .mockReturnValueOnce(new Promise((resolve) => (first = resolve)))
      .mockResolvedValue(ok(fresh))
    const { result } = renderHook(() => useInterviewOptions())

    act(() => result.current.retry())
    await act(async () => {})
    await act(async () => first(ok(late)))

    expect(result.current.options).toBe(fresh)
  })

  it('does not set state after the screen has gone', async () => {
    let answer!: (value: AxiosResponse) => void
    vi.spyOn(candidateAPI, 'getInterviewOptions').mockReturnValue(
      new Promise((resolve) => (answer = resolve)),
    )
    const error = vi.spyOn(console, 'error').mockImplementation(() => {})
    const { unmount } = renderHook(() => useInterviewOptions())

    unmount()
    await act(async () => answer(ok(interviewOptions())))

    expect(error).not.toHaveBeenCalled()
  })

  it('works when React runs each effect twice', async () => {
    const get = vi.spyOn(candidateAPI, 'getInterviewOptions').mockResolvedValue(ok(interviewOptions()))
    const wrapper = ({ children }: { children: ReactNode }) => <StrictMode>{children}</StrictMode>

    const { result } = renderHook(() => useInterviewOptions(), { wrapper })
    await act(async () => {})

    expect(result.current.options).not.toBeNull()
    expect(get.mock.calls.length).toBeLessThanOrEqual(2)
  })
})

// ── readSuggestion ────────────────────────────────────────────────────────────

describe('readSuggestion', () => {
  it('reads both parts', () => {
    expect(
      readSuggestion({
        role_family: { id: 'sales', label: 'Sales' },
        level: { id: 'senior', label: 'Senior' },
      }),
    ).toEqual({
      role_family: { id: 'sales', label: 'Sales' },
      level: { id: 'senior', label: 'Senior' },
    })
  })

  it('reads one part when the other is null or missing', () => {
    expect(readSuggestion({ role_family: { id: 'sales', label: 'Sales' }, level: null })).toEqual({
      role_family: { id: 'sales', label: 'Sales' },
      level: null,
    })
    expect(readSuggestion({ level: { id: 'senior', label: 'Senior' } })).toEqual({
      role_family: null,
      level: { id: 'senior', label: 'Senior' },
    })
  })

  it.each([null, undefined, 'sales', 4, [], {}, { role_family: 'sales', level: 3 }])(
    'gives no suggestion for %j',
    (data) => {
      expect(readSuggestion(data)).toEqual({ role_family: null, level: null })
    },
  )

  it.each([
    [{ id: '', label: 'Sales' }],
    [{ id: 'sales' }],
    [{ id: 4, label: 'Sales' }],
    [{ label: 'Sales' }],
  ])('leaves out a part that is not a choice: %j', (part) => {
    expect(readSuggestion({ role_family: part, level: part }).role_family).toBeNull()
  })

  it('keeps only the id and the label', () => {
    const got = readSuggestion({ role_family: { id: 'a', label: 'A', extra: 1 }, level: null })

    expect(got.role_family).toEqual({ id: 'a', label: 'A' })
  })
})

// ── useRoleSuggestion ─────────────────────────────────────────────────────────

const SALES: InterviewSuggestion = {
  role_family: { id: 'sales', label: 'Sales and business development' },
  level: { id: 'senior', label: 'Senior' },
}
const NURSE: InterviewSuggestion = {
  role_family: { id: 'healthcare', label: 'Healthcare' },
  level: null,
}

function suggestions(answers: Record<string, InterviewSuggestion | Error>) {
  return vi.spyOn(candidateAPI, 'suggestInterview').mockImplementation(async (role) => {
    const answer = answers[role]
    if (answer instanceof Error) throw answer
    return ok(answer ?? { role_family: null, level: null })
  })
}

async function pause(ms: number) {
  await act(async () => {
    await vi.advanceTimersByTimeAsync(ms)
  })
}

describe('useRoleSuggestion', () => {
  beforeEach(() => {
    vi.useFakeTimers()
  })

  it('waits 600 ms and wants 3 characters', () => {
    expect(SUGGEST_DELAY_MS).toBe(600)
    expect(SUGGEST_MIN_LENGTH).toBe(3)
  })

  it('asks for nothing while the text is short', async () => {
    const ask = suggestions({})

    const { result } = renderHook(({ role }) => useRoleSuggestion(role), { initialProps: { role: 'ab' } })
    await pause(5000)

    expect(ask).not.toHaveBeenCalled()
    expect(result.current).toBeNull()
  })

  it('asks for nothing while the text is only spaces', async () => {
    const ask = suggestions({})

    renderHook(() => useRoleSuggestion('       '))
    await pause(5000)

    expect(ask).not.toHaveBeenCalled()
  })

  it('does not ask until the typing has paused', async () => {
    const ask = suggestions({ 'Staff Nurse': NURSE })
    renderHook(() => useRoleSuggestion('Staff Nurse'))

    await pause(SUGGEST_DELAY_MS - 1)
    expect(ask).not.toHaveBeenCalled()
    await pause(1)

    expect(ask).toHaveBeenCalledTimes(1)
    expect(ask.mock.calls[0]![0]).toBe('Staff Nurse')
  })

  it('gives the suggestion when it comes', async () => {
    suggestions({ 'Sr Sales Manager': SALES })
    const { result } = renderHook(() => useRoleSuggestion('Sr Sales Manager'))
    expect(result.current).toBeNull()

    await pause(SUGGEST_DELAY_MS)

    expect(result.current).toEqual(SALES)
  })

  it('asks about the text without the space around it', async () => {
    const ask = suggestions({ 'Staff Nurse': NURSE })
    const { result } = renderHook(() => useRoleSuggestion('   Staff Nurse  '))

    await pause(SUGGEST_DELAY_MS)

    expect(ask.mock.calls[0]![0]).toBe('Staff Nurse')
    expect(result.current).toEqual(NURSE)
  })

  it('asks once for text that keeps changing, about the last text', async () => {
    const ask = suggestions({ 'Sr Sales Manager': SALES })
    const { result, rerender } = renderHook(({ role }) => useRoleSuggestion(role), {
      initialProps: { role: 'Sr' },
    })

    for (const role of ['Sr S', 'Sr Sal', 'Sr Sales', 'Sr Sales Manager']) {
      await pause(200)
      rerender({ role })
    }
    await pause(SUGGEST_DELAY_MS)

    expect(ask).toHaveBeenCalledTimes(1)
    expect(ask.mock.calls[0]![0]).toBe('Sr Sales Manager')
    expect(result.current).toEqual(SALES)
  })

  it('never shows the answer for text that is no longer in the box', async () => {
    suggestions({ 'Sr Sales Manager': SALES })
    const { result, rerender } = renderHook(({ role }) => useRoleSuggestion(role), {
      initialProps: { role: 'Sr Sales Manager' },
    })
    await pause(SUGGEST_DELAY_MS)
    expect(result.current).toEqual(SALES)

    rerender({ role: 'Sr Sales Manager of' })

    expect(result.current).toBeNull()
  })

  it('goes back to nothing when the text becomes too short', async () => {
    suggestions({ 'Sr Sales Manager': SALES })
    const { result, rerender } = renderHook(({ role }) => useRoleSuggestion(role), {
      initialProps: { role: 'Sr Sales Manager' },
    })
    await pause(SUGGEST_DELAY_MS)

    rerender({ role: 'Sr' })

    expect(result.current).toBeNull()
  })

  it('cancels a call that is no longer wanted', async () => {
    const signals: AbortSignal[] = []
    vi.spyOn(candidateAPI, 'suggestInterview').mockImplementation((_role, signal) => {
      signals.push(signal!)
      return new Promise(() => {})
    })
    const { rerender } = renderHook(({ role }) => useRoleSuggestion(role), {
      initialProps: { role: 'Staff Nurse' },
    })
    await pause(SUGGEST_DELAY_MS)
    expect(signals).toHaveLength(1)
    expect(signals[0]!.aborted).toBe(false)

    rerender({ role: 'Staff Nurse Manager' })

    expect(signals[0]!.aborted).toBe(true)
  })

  it('ignores an old answer that comes after the text has changed', async () => {
    let old!: (value: AxiosResponse) => void
    vi.spyOn(candidateAPI, 'suggestInterview').mockImplementation((role) =>
      role === 'Staff Nurse'
        ? new Promise((resolve) => (old = resolve))
        : Promise.resolve(ok(SALES)),
    )
    const { result, rerender } = renderHook(({ role }) => useRoleSuggestion(role), {
      initialProps: { role: 'Staff Nurse' },
    })
    await pause(SUGGEST_DELAY_MS)

    rerender({ role: 'Sr Sales Manager' })
    await pause(SUGGEST_DELAY_MS)
    await act(async () => old(ok(NURSE)))

    expect(result.current).toEqual(SALES)
  })

  it('does not ask again for text it has already asked about', async () => {
    const ask = suggestions({ 'Staff Nurse': NURSE, 'Sr Sales Manager': SALES })
    const { result, rerender } = renderHook(({ role }) => useRoleSuggestion(role), {
      initialProps: { role: 'Staff Nurse' },
    })
    await pause(SUGGEST_DELAY_MS)
    rerender({ role: 'Sr Sales Manager' })
    await pause(SUGGEST_DELAY_MS)
    expect(ask).toHaveBeenCalledTimes(2)

    rerender({ role: 'Staff Nurse' })
    expect(result.current).toEqual(NURSE)
    await pause(SUGGEST_DELAY_MS * 3)

    expect(ask).toHaveBeenCalledTimes(2)
  })

  it('counts text as the same whatever its capitals', async () => {
    const ask = suggestions({ 'Staff Nurse': NURSE })
    const { result, rerender } = renderHook(({ role }) => useRoleSuggestion(role), {
      initialProps: { role: 'Staff Nurse' },
    })
    await pause(SUGGEST_DELAY_MS)

    rerender({ role: 'staff nurse' })
    await pause(SUGGEST_DELAY_MS * 2)

    expect(ask).toHaveBeenCalledTimes(1)
    expect(result.current).toEqual(NURSE)
  })

  it('is silent when the call fails, and has no suggestion', async () => {
    suggestions({ 'Staff Nurse': new Error('429') })
    const { result } = renderHook(() => useRoleSuggestion('Staff Nurse'))

    await pause(SUGGEST_DELAY_MS)

    expect(result.current).toBeNull()
  })

  it('has no suggestion, and no error, when the answer is not a suggestion', async () => {
    vi.spyOn(candidateAPI, 'suggestInterview').mockResolvedValue(ok('nonsense') as never)
    const { result } = renderHook(() => useRoleSuggestion('Staff Nurse'))

    await pause(SUGGEST_DELAY_MS)

    expect(result.current).toEqual({ role_family: null, level: null })
  })

  it('can be told to wait longer, and to ask about shorter text', async () => {
    const ask = suggestions({ HR: { role_family: { id: 'hr', label: 'HR' }, level: null } })
    renderHook(() => useRoleSuggestion('HR', { delayMs: 50, minLength: 2 }))

    await pause(49)
    expect(ask).not.toHaveBeenCalled()
    await pause(1)

    expect(ask).toHaveBeenCalledTimes(1)
  })

  it('forgets the oldest answers rather than keeping every one', async () => {
    const ask = suggestions({})
    const { rerender } = renderHook(({ role }) => useRoleSuggestion(role), {
      initialProps: { role: 'role 000' },
    })
    for (let i = 0; i < 40; i += 1) {
      rerender({ role: `role ${String(i).padStart(3, '0')}` })
      await pause(SUGGEST_DELAY_MS)
    }
    const asked = ask.mock.calls.length

    rerender({ role: 'role 000' })
    await pause(SUGGEST_DELAY_MS)

    expect(ask.mock.calls.length).toBe(asked + 1)
  })
})