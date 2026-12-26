// @vitest-environment jsdom
import { act, cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { AxiosError, type AxiosResponse } from 'axios'
import toast from 'react-hot-toast'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { candidateAPI, type ProfileCreateResponse } from '../services/api'
import { auditScreen } from '../shared/screenAuditFixture'
import ProfileFormModal from './ProfileFormModal'

vi.mock('react-hot-toast', () => ({
  default: Object.assign(vi.fn(), { error: vi.fn(), success: vi.fn() }),
}))

// ── Helpers ───────────────────────────────────────────────────────────────────

const saved: ProfileCreateResponse = { resume_id: 'r9', parsed_data: {}, source: 'declared' }

const ok = <T,>(data: T) => ({ data }) as AxiosResponse<T>

function refused(status: number, detail: unknown) {
  return new AxiosError('refused', 'ERR_BAD_REQUEST', undefined, undefined, {
    status,
    data: { detail },
  } as AxiosResponse)
}

function open() {
  const create = vi.spyOn(candidateAPI, 'createProfile').mockResolvedValue(ok(saved))
  const onClose = vi.fn()
  const onSuccess = vi.fn()
  render(<ProfileFormModal onClose={onClose} onSuccess={onSuccess} />)
  return { create, onClose, onSuccess }
}

const skills = () => screen.getByLabelText(/^Skills/) as HTMLTextAreaElement
const years = () => screen.getByLabelText('Years of relevant work') as HTMLInputElement
const name = () => screen.getByLabelText('Name') as HTMLInputElement
const certificates = () => screen.getByLabelText('Certificates and licences') as HTMLTextAreaElement
const save = () => screen.getByRole('button', { name: /^(Save profile|Saving)$/ })

const type = (el: HTMLElement, value: string) => fireEvent.change(el, { target: { value } })

const submit = () => fireEvent.click(save())

beforeEach(() => {
  vi.mocked(toast.success).mockClear()
  vi.mocked(toast.error).mockClear()
})

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
})

// ── What is on the screen ─────────────────────────────────────────────────────

describe('the form', () => {
  it('is a dialog with a title and the no-resume note', () => {
    open()

    const dialog = screen.getByRole('dialog', { name: 'Tell us what you know' })
    expect(dialog.getAttribute('aria-modal')).toBe('true')
    expect(screen.getByText(/the score rests on them and not on a resume/)).toBeTruthy()
  })

  it('has every part, with the optional ones marked', () => {
    open()

    expect(skills()).toBeTruthy()
    expect(years().placeholder).toBe('0')
    expect(screen.getByText('Leave empty if you are a fresher.')).toBeTruthy()
    expect(certificates()).toBeTruthy()
    expect(name()).toBeTruthy()
    expect(screen.getAllByText(/Optional/).length).toBeGreaterThanOrEqual(2)
  })

  it('starts empty, with no education lines and no message', () => {
    open()

    expect(skills().value).toBe('')
    expect(years().value).toBe('')
    expect(screen.queryByLabelText('School or college 1')).toBeNull()
    expect(screen.queryByRole('alert')).toBeNull()
  })

  it('counts the skills as they are typed, not the repeats', () => {
    open()
    expect(screen.getByText('0 / 40')).toBeTruthy()

    type(skills(), 'Excel, Word\nexcel, ,Tally')

    expect(screen.getByText('3 / 40')).toBeTruthy()
  })

  it('counts the certificates once there are some', () => {
    open()
    expect(screen.queryByText(/ \/ 20$/)).toBeNull()

    type(certificates(), 'BLS, ACLS')

    expect(screen.getByText('2 / 20')).toBeTruthy()
  })

  it('closes from the X and from Cancel, and saves nothing', () => {
    const { create, onClose } = open()

    fireEvent.click(screen.getByRole('button', { name: 'Close' }))
    fireEvent.click(screen.getByRole('button', { name: 'Cancel' }))

    expect(onClose).toHaveBeenCalledTimes(2)
    expect(create).not.toHaveBeenCalled()
  })
})

// ── Education lines ───────────────────────────────────────────────────────────

describe('the education lines', () => {
  const add = () => fireEvent.click(screen.getByRole('button', { name: /Add education/ }))

  it('adds a line with three boxes', () => {
    open()

    add()

    expect(screen.getByLabelText('School or college 1')).toBeTruthy()
    expect(screen.getByLabelText('Degree or course 1')).toBeTruthy()
    expect(screen.getByLabelText('Subject 1')).toBeTruthy()
  })

  it('stops at five lines', () => {
    open()

    for (let i = 0; i < 7; i++) {
      const button = screen.queryByRole('button', { name: /Add education/ })
      if (button) fireEvent.click(button)
    }

    expect(screen.getByLabelText('School or college 5')).toBeTruthy()
    expect(screen.queryByLabelText('School or college 6')).toBeNull()
    expect(screen.queryByRole('button', { name: /Add education/ })).toBeNull()
  })

  it('removes the line that was asked for and keeps the others', () => {
    open()
    add()
    add()
    type(screen.getByLabelText('Degree or course 1'), 'BSc')
    type(screen.getByLabelText('Degree or course 2'), 'MBA')

    fireEvent.click(screen.getByRole('button', { name: 'Remove education line 1' }))

    expect((screen.getByLabelText('Degree or course 1') as HTMLInputElement).value).toBe('MBA')
    expect(screen.queryByLabelText('Degree or course 2')).toBeNull()
  })

  it('brings the add button back after a line is removed', () => {
    open()
    for (let i = 0; i < 5; i++) add()
    expect(screen.queryByRole('button', { name: /Add education/ })).toBeNull()

    fireEvent.click(screen.getByRole('button', { name: 'Remove education line 5' }))

    expect(screen.getByRole('button', { name: /Add education/ })).toBeTruthy()
  })

  it('keeps what is typed in one line when another one is edited', () => {
    open()
    add()
    add()
    type(screen.getByLabelText('School or college 1'), 'AIIMS')
    type(screen.getByLabelText('School or college 2'), 'IIM')
    type(screen.getByLabelText('Subject 2'), 'Finance')

    expect((screen.getByLabelText('School or college 1') as HTMLInputElement).value).toBe('AIIMS')
    expect((screen.getByLabelText('Subject 1') as HTMLInputElement).value).toBe('')
  })
})

// ── Saving ────────────────────────────────────────────────────────────────────

describe('saving', () => {
  it('sends a fresher with only a skill, and says so', async () => {
    const { create, onSuccess } = open()
    type(skills(), 'Excel')

    submit()

    await waitFor(() => expect(onSuccess).toHaveBeenCalledTimes(1))
    expect(create).toHaveBeenCalledTimes(1)
    expect(create).toHaveBeenCalledWith({ skills: ['Excel'], experience_years: 0 })
    expect(toast.success).toHaveBeenCalledWith('Profile added to your workspace')
  })

  it('sends everything that was filled in', async () => {
    const { create, onSuccess } = open()
    type(skills(), 'Triage, BLS')
    type(years(), '1.5')
    type(name(), ' Asha Rao ')
    type(certificates(), 'BLS')
    fireEvent.click(screen.getByRole('button', { name: /Add education/ }))
    type(screen.getByLabelText('School or college 1'), 'AIIMS')
    type(screen.getByLabelText('Degree or course 1'), 'BSc Nursing')

    submit()

    await waitFor(() => expect(onSuccess).toHaveBeenCalled())
    expect(create).toHaveBeenCalledWith({
      skills: ['Triage', 'BLS'],
      name: 'Asha Rao',
      experience_years: 1.5,
      education: [{ institution: 'AIIMS', degree: 'BSc Nursing' }],
      certifications: ['BLS'],
    })
  })

  it('does not send a blank education line', async () => {
    const { create, onSuccess } = open()
    type(skills(), 'Excel')
    fireEvent.click(screen.getByRole('button', { name: /Add education/ }))

    submit()

    await waitFor(() => expect(onSuccess).toHaveBeenCalled())
    expect(create.mock.calls[0]![0]).not.toHaveProperty('education')
  })

  it('stops the browser from reloading the page on submit', () => {
    open()
    type(skills(), 'Excel')

    // fireEvent returns false when the event's default action was cancelled
    expect(fireEvent.submit(skills().closest('form')!)).toBe(false)
  })

  it('submits from the keyboard too (the form is a form)', async () => {
    const { create, onSuccess } = open()
    type(skills(), 'Excel')

    fireEvent.submit(skills().closest('form')!)

    await waitFor(() => expect(onSuccess).toHaveBeenCalled())
    expect(create).toHaveBeenCalledTimes(1)
  })

  it('shows Saving, disables the button and sends once however often it is pressed', async () => {
    const { create, onSuccess } = open()
    let finish: (value: AxiosResponse<ProfileCreateResponse>) => void = () => {}
    create.mockReturnValue(new Promise((resolve) => (finish = resolve)))
    type(skills(), 'Excel')

    submit()
    fireEvent.submit(skills().closest('form')!)
    submit()

    expect(save().textContent).toContain('Saving')
    expect(save().matches(':disabled')).toBe(true)
    expect(screen.getByRole('button', { name: 'Cancel' }).matches(':disabled')).toBe(true)
    expect(create).toHaveBeenCalledTimes(1)

    await act(async () => finish(ok(saved)))
    expect(onSuccess).toHaveBeenCalledTimes(1)
  })
})

// ── What the form refuses before sending ──────────────────────────────────────

describe('a form that is not right', () => {
  it('says what is missing beside the skills and sends nothing', () => {
    const { create, onSuccess } = open()

    submit()

    expect(screen.getByRole('alert').textContent).toBe('Add at least one skill.')
    expect(create).not.toHaveBeenCalled()
    expect(onSuccess).not.toHaveBeenCalled()
    expect(skills().getAttribute('aria-invalid')).toBe('true')
  })

  it('says every wrong part at once', () => {
    const { create } = open()
    type(years(), 'many')
    type(name(), 'n'.repeat(101))

    submit()

    const alerts = screen.getAllByRole('alert').map((a) => a.textContent)
    expect(alerts).toEqual([
      'Add at least one skill.',
      'A number from 0 to 60, such as 2 or 1.5.',
      'Up to 100 characters.',
    ])
    expect(create).not.toHaveBeenCalled()
  })

  it('takes away the message of a part once that part is edited, and only that one', () => {
    open()
    type(years(), 'many')
    submit()
    expect(screen.getAllByRole('alert')).toHaveLength(2)

    type(skills(), 'Excel')

    const alerts = screen.getAllByRole('alert').map((a) => a.textContent)
    expect(alerts).toEqual(['A number from 0 to 60, such as 2 or 1.5.'])
    expect(skills().getAttribute('aria-invalid')).toBe('false')
  })

  it('lets the form be sent once it is put right', async () => {
    const { create, onSuccess } = open()
    submit()
    type(skills(), 'Excel')

    submit()

    await waitFor(() => expect(onSuccess).toHaveBeenCalled())
    expect(create).toHaveBeenCalledTimes(1)
  })

  it('names a skill that is too long, cut short', () => {
    open()
    type(skills(), `Excel, ${'y'.repeat(61)}`)

    submit()

    expect(screen.getByRole('alert').textContent).toBe(
      `"${'y'.repeat(24)}…" is longer than 60 characters.`,
    )
  })
})

// ── What the server refuses ───────────────────────────────────────────────────

describe('a refusal from the server', () => {
  async function refuse(detail: unknown, status = 422) {
    const { create, onSuccess, onClose } = open()
    create.mockRejectedValue(refused(status, detail))
    type(skills(), 'Excel')
    submit()
    await waitFor(() => expect(save().matches(':disabled')).toBe(false))
    return { create, onSuccess, onClose }
  }

  it('shows the message beside the field it names and keeps the form open', async () => {
    const { onSuccess, onClose } = await refuse([
      { type: 'value_error', loc: ['body', 'skills'], msg: 'Add at least one skill.' },
    ])

    expect(screen.getByRole('alert').textContent).toBe('Add at least one skill.')
    expect(skills().getAttribute('aria-invalid')).toBe('true')
    expect(skills().value).toBe('Excel') // what was typed is still there
    expect(onSuccess).not.toHaveBeenCalled()
    expect(onClose).not.toHaveBeenCalled()
    expect(toast.success).not.toHaveBeenCalled()
  })

  it('maps experience_years to the years box', async () => {
    await refuse([{ loc: ['body', 'experience_years'], msg: 'Input should be a valid number' }])

    expect(years().getAttribute('aria-invalid')).toBe('true')
    expect(screen.getByRole('alert').textContent).toBe('Input should be a valid number')
  })

  it('shows a text answer, such as a rate limit, as a message for the whole form', async () => {
    await refuse('Rate limit exceeded', 429)

    expect(screen.getByRole('alert').textContent).toBe('Rate limit exceeded')
  })

  it('shows a plain message when the answer says nothing useful', async () => {
    await refuse(undefined, 500)

    expect(screen.getByRole('alert').textContent).toBe("Couldn't save this profile")
  })

  it('shows a plain message when the network is down', async () => {
    const { create } = open()
    create.mockRejectedValue(new Error('Network Error'))
    type(skills(), 'Excel')

    submit()

    expect((await screen.findByRole('alert')).textContent).toBe("Couldn't save this profile")
    expect(save().matches(':disabled')).toBe(false)
  })

  it('drops an old field message when the next attempt is refused for another reason', async () => {
    const { create } = open()
    create.mockRejectedValueOnce(
      refused(422, [{ loc: ['body', 'skills'], msg: 'Add at least one skill.' }]),
    )
    create.mockRejectedValueOnce(refused(429, 'Rate limit exceeded'))
    type(skills(), 'Excel')

    submit()
    await screen.findByText('Add at least one skill.')
    submit()

    await screen.findByText('Rate limit exceeded')
    expect(screen.queryByText('Add at least one skill.')).toBeNull()
    expect(skills().getAttribute('aria-invalid')).toBe('false')
  })

  it('can be sent again, and the old message goes', async () => {
    const { create, onSuccess } = await refuse('Rate limit exceeded', 429)
    create.mockResolvedValue(ok(saved))

    submit()

    await waitFor(() => expect(onSuccess).toHaveBeenCalled())
    expect(screen.queryByText('Rate limit exceeded')).toBeNull()
  })
})

// ── The keyboard ──────────────────────────────────────────────────────────────

describe('the keyboard', () => {
  it('moves focus into the dialog, and Escape closes it', () => {
    const { onClose } = open()

    expect(document.activeElement).toBe(screen.getByRole('dialog'))

    fireEvent.keyDown(document.activeElement!, { key: 'Escape' })

    expect(onClose).toHaveBeenCalledTimes(1)
  })

  it('ignores Escape while the profile is being saved', async () => {
    const { create, onClose, onSuccess } = open()
    let finish: (value: AxiosResponse<ProfileCreateResponse>) => void = () => {}
    create.mockReturnValue(new Promise((resolve) => (finish = resolve)))
    type(skills(), 'Excel')
    submit()

    fireEvent.keyDown(document.activeElement ?? document.body, { key: 'Escape' })
    expect(onClose).not.toHaveBeenCalled()

    await act(async () => finish(ok(saved)))
    expect(onSuccess).toHaveBeenCalledTimes(1)
  })

  it('keeps Tab inside: from the last button it goes round to the first', () => {
    open()
    const dialog = screen.getByRole('dialog')
    const save = screen.getByRole('button', { name: 'Save profile' })
    save.focus()

    fireEvent.keyDown(save, { key: 'Tab' })

    expect(document.activeElement).toBe(screen.getByRole('button', { name: 'Close' }))
    expect(dialog.contains(document.activeElement)).toBe(true)
  })
})

// ── What a screen reader finds ────────────────────────────────────────────────

describe('what a screen reader finds', () => {
  it('has a name on everything, and its headings sit under the page behind', () => {
    open()

    expect(auditScreen(document.body)).toEqual([])
  })

  it('has a name on everything while it is being saved', () => {
    const { create } = open()
    create.mockReturnValue(new Promise(() => {}))
    type(skills(), 'Excel')
    submit()

    expect(save().textContent).toContain('Saving')
    expect(auditScreen(document.body)).toEqual([])
  })

  it('has a name on everything after a refusal, with the messages tied to their boxes', () => {
    open()
    submit()

    expect(auditScreen(document.body)).toEqual([])
  })

  it('speaks "Saving" while the profile is sent, and nothing before or after', async () => {
    const { create } = open()
    let finish: (r: unknown) => void = () => {}
    create.mockReturnValue(new Promise((resolve) => (finish = resolve)) as never)
    const status = screen.getByRole('status')
    expect(status.textContent).toBe('')

    type(skills(), 'Excel')
    submit()
    await waitFor(() => expect(status.textContent).toBe('Saving'))

    await act(async () => finish(ok(saved)))
    await waitFor(() => expect(status.textContent).toBe(''))
  })
})