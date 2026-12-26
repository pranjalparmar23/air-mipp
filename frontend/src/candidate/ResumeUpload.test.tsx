// @vitest-environment jsdom
// The resume upload and the "paste a job description" boxes (Phase 9, task 12, step 2: the
// text moved to the catalog, and this screen had no test of its own, so the English words
// are pinned here).

import { act, cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { AxiosError, type AxiosResponse } from 'axios'
import toast from 'react-hot-toast'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { candidateAPI } from '../services/api'
import { auditScreen } from '../shared/screenAuditFixture'
import ResumeUpload from './ResumeUpload'

vi.mock('react-hot-toast', () => ({
  default: Object.assign(vi.fn(), { error: vi.fn(), success: vi.fn() }),
}))

const ok = <T,>(data: T) => ({ data }) as AxiosResponse<T>

function refused(detail: unknown) {
  return new AxiosError('refused', 'ERR_BAD_REQUEST', undefined, undefined, {
    status: 400,
    data: { detail },
  } as AxiosResponse)
}

function pdf(bytes = 1536, name = 'cv.pdf', type = 'application/pdf') {
  const file = new File(['x'], name, { type })
  Object.defineProperty(file, 'size', { value: bytes })
  return file
}

function open(mode: 'resume' | 'jd') {
  const onClose = vi.fn()
  const onSuccess = vi.fn()
  const view = render(<ResumeUpload mode={mode} onClose={onClose} onSuccess={onSuccess} />)
  return { onClose, onSuccess, view }
}

const choose = (view: ReturnType<typeof render>, file: File) => {
  const input = view.container.querySelector('input[type="file"]') as HTMLInputElement
  fireEvent.change(input, { target: { files: [file] } })
}

beforeEach(() => {
  vi.mocked(toast).mockClear()
  vi.mocked(toast.success).mockClear()
  vi.mocked(toast.error).mockClear()
})

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
})

describe('the resume box', () => {
  it('says what to do and what is allowed', () => {
    const { view, onClose } = open('resume')

    expect(screen.getByText('Add resume')).toBeTruthy()
    expect(screen.getByRole('heading', { name: 'Upload a PDF' })).toBeTruthy()
    expect(view.container.textContent).toContain('Drop a PDF here, or browse')
    expect(screen.getByText('browse').tagName).toBe('SPAN')
    expect(screen.getByText('Max 5 MB · text-based PDFs only')).toBeTruthy()
    expect(
      screen.getByText("Scanned images won't parse. Export your resume as text-based PDF."),
    ).toBeTruthy()
    expect(screen.getByRole('button', { name: 'Add to workspace' }).matches(':disabled')).toBe(true)
    expect(screen.getByRole('button', { name: 'Clear' }).matches(':disabled')).toBe(true)

    fireEvent.click(screen.getByRole('button', { name: 'Close' }))
    expect(onClose).toHaveBeenCalledTimes(1)
  })

  it('refuses a file that is not a PDF', () => {
    const { view } = open('resume')
    choose(view, pdf(100, 'cv.docx', 'application/msword'))
    expect(toast.error).toHaveBeenCalledWith('Only PDF files are supported')
    expect(screen.queryByText('cv.docx')).toBeNull()
  })

  it('refuses a file over 5 MB', () => {
    const { view } = open('resume')
    choose(view, pdf(5 * 1024 * 1024 + 1))
    expect(toast.error).toHaveBeenCalledWith('File exceeds 5 MB limit')
    expect(screen.queryByText('cv.pdf')).toBeNull()
  })

  it.each([
    [500, '500 B'],
    [1024, '1.0 KB'],
    [1536, '1.5 KB'],
    [1048575, '1024.0 KB'],
    [1024 * 1024, '1.0 MB'],
    [3.25 * 1024 * 1024, '3.3 MB'],
  ])('shows a file of %i bytes as %s', (bytes, shown) => {
    const { view } = open('resume')
    choose(view, pdf(bytes))
    expect(screen.getByText('cv.pdf')).toBeTruthy()
    expect(screen.getByText(shown)).toBeTruthy()
  })

  it('takes the file out again with the remove button', () => {
    const { view } = open('resume')
    choose(view, pdf())
    fireEvent.click(screen.getByRole('button', { name: 'Remove file' }))
    expect(screen.queryByText('cv.pdf')).toBeNull()
    expect(view.container.textContent).toContain('Drop a PDF here, or browse')
  })

  it('uploads, says so, and tells the page', async () => {
    const upload = vi.spyOn(candidateAPI, 'uploadResume').mockResolvedValue(ok({ parse_error: null }) as never)
    const { view, onSuccess } = open('resume')
    choose(view, pdf())

    fireEvent.click(screen.getByRole('button', { name: 'Add to workspace' }))

    await waitFor(() => expect(onSuccess).toHaveBeenCalledTimes(1))
    expect(upload).toHaveBeenCalledTimes(1)
    expect(toast.success).toHaveBeenCalledWith('Resume added to your workspace')
  })

  it('shows "Uploading" while it waits', async () => {
    vi.spyOn(candidateAPI, 'uploadResume').mockReturnValue(new Promise(() => {}) as never)
    const { view } = open('resume')
    choose(view, pdf())
    fireEvent.click(screen.getByRole('button', { name: 'Add to workspace' }))
    expect(await screen.findByRole('button', { name: 'Uploading' })).toBeTruthy()
  })

  it('warns when some fields could not be read', async () => {
    vi.spyOn(candidateAPI, 'uploadResume').mockResolvedValue(ok({ parse_error: 'x' }) as never)
    const { view, onSuccess } = open('resume')
    choose(view, pdf())
    fireEvent.click(screen.getByRole('button', { name: 'Add to workspace' }))
    await waitFor(() => expect(onSuccess).toHaveBeenCalled())
    expect(toast).toHaveBeenCalledWith('Uploaded, but some fields need review.', { icon: '⚠️' })
    expect(toast.success).not.toHaveBeenCalled()
  })

  it.each([
    ['the server’s own words', refused('Scanned PDF'), 'Scanned PDF'],
    ['its own words when the server gives none', refused(undefined), 'Upload failed'],
    ['its own words for a list of errors', refused([{ msg: 'bad' }]), 'Upload failed'],
  ])('shows %s when the upload fails', async (_name, error, shown) => {
    vi.spyOn(candidateAPI, 'uploadResume').mockRejectedValue(error)
    const { view, onSuccess } = open('resume')
    choose(view, pdf())
    fireEvent.click(screen.getByRole('button', { name: 'Add to workspace' }))
    await waitFor(() => expect(toast.error).toHaveBeenCalledWith(shown))
    expect(onSuccess).not.toHaveBeenCalled()
  })
})

describe('the job description box', () => {
  const fields = (view: ReturnType<typeof render>) => ({
    title: view.container.querySelector('input[type="text"]') as HTMLInputElement,
    text: view.container.querySelector('textarea') as HTMLTextAreaElement,
  })

  it('says what to do', () => {
    const { view } = open('jd')
    const { title, text } = fields(view)

    expect(screen.getByText('Add target role')).toBeTruthy()
    expect(screen.getByRole('heading', { name: 'Paste a job description' })).toBeTruthy()
    expect(screen.getByText('Title')).toBeTruthy()
    expect(screen.getByText("Your reference — how you'll spot this role later.")).toBeTruthy()
    expect(screen.getByText('Job description')).toBeTruthy()
    expect(title.placeholder).toBe('Senior Backend @ Stripe')
    expect(text.placeholder).toBe(
      'Paste the full job description — responsibilities, requirements, nice-to-haves.',
    )
    expect(screen.getByText('0 / 20 chars minimum')).toBeTruthy()
    expect(screen.getByRole('button', { name: 'Add to workspace' }).matches(':disabled')).toBe(true)
  })

  it('counts the characters, and is ready at 20 with a title', () => {
    const { view } = open('jd')
    const { title, text } = fields(view)

    fireEvent.change(text, { target: { value: 'x'.repeat(19) } })
    expect(screen.getByText('19 / 20 chars minimum')).toBeTruthy()
    fireEvent.change(title, { target: { value: 'Nurse' } })
    expect(screen.getByRole('button', { name: 'Add to workspace' }).matches(':disabled')).toBe(true)

    fireEvent.change(text, { target: { value: 'x'.repeat(20) } })
    expect(screen.getByText('20 chars')).toBeTruthy()
    expect(screen.getByRole('button', { name: 'Add to workspace' }).matches(':disabled')).toBe(false)
  })

  it('clears both boxes', () => {
    const { view } = open('jd')
    const { title, text } = fields(view)
    fireEvent.change(title, { target: { value: 'Nurse' } })
    fireEvent.change(text, { target: { value: 'hello there' } })
    fireEvent.click(screen.getByRole('button', { name: 'Clear' }))
    expect(title.value).toBe('')
    expect(text.value).toBe('')
  })

  async function submit(view: ReturnType<typeof render>) {
    const { title, text } = fields(view)
    fireEvent.change(title, { target: { value: '  Staff Nurse ' } })
    fireEvent.change(text, { target: { value: ' Looking after patients on a ward. ' } })
    fireEvent.click(screen.getByRole('button', { name: 'Add to workspace' }))
  }

  it('sends the trimmed text, says so, and tells the page', async () => {
    const create = vi.spyOn(candidateAPI, 'createJD').mockResolvedValue(ok({ parse_error: null }) as never)
    const { view, onSuccess } = open('jd')
    await submit(view)
    await waitFor(() => expect(onSuccess).toHaveBeenCalledTimes(1))
    expect(create).toHaveBeenCalledWith({
      title: 'Staff Nurse',
      raw_text: 'Looking after patients on a ward.',
    })
    expect(toast.success).toHaveBeenCalledWith('Target role added')
  })

  it('shows "Analyzing" while it waits', async () => {
    vi.spyOn(candidateAPI, 'createJD').mockReturnValue(new Promise(() => {}) as never)
    const { view } = open('jd')
    await submit(view)
    expect(await screen.findByRole('button', { name: 'Analyzing' })).toBeTruthy()
  })

  it('warns when some fields could not be read', async () => {
    vi.spyOn(candidateAPI, 'createJD').mockResolvedValue(ok({ parse_error: 'x' }) as never)
    const { view, onSuccess } = open('jd')
    await submit(view)
    await waitFor(() => expect(onSuccess).toHaveBeenCalled())
    expect(toast).toHaveBeenCalledWith('Added, but some fields need review.', { icon: '⚠️' })
  })

  it.each([
    ['the server’s own words', refused('Too long'), 'Too long'],
    ['its own words when the server gives none', refused(undefined), "Couldn't save this role"],
  ])('shows %s when saving fails', async (_name, error, shown) => {
    vi.spyOn(candidateAPI, 'createJD').mockRejectedValue(error)
    const { view, onSuccess } = open('jd')
    await submit(view)
    await waitFor(() => expect(toast.error).toHaveBeenCalledWith(shown))
    expect(onSuccess).not.toHaveBeenCalled()
  })
})

describe('the keyboard', () => {
  it.each(['resume', 'jd'] as const)('is a modal dialog named by its heading (%s)', (mode) => {
    open(mode)

    const dialog = screen.getByRole('dialog')
    const title = document.getElementById(dialog.getAttribute('aria-labelledby')!)

    expect(dialog.getAttribute('aria-modal')).toBe('true')
    expect(title?.tagName).toBe('H2')
    expect(title?.textContent).toBeTruthy()
  })

  it('moves focus into the dialog, and Escape closes it', () => {
    const { onClose } = open('resume')

    expect(document.activeElement).toBe(screen.getByRole('dialog'))

    fireEvent.keyDown(document.activeElement!, { key: 'Escape' })

    expect(onClose).toHaveBeenCalledTimes(1)
  })

  it('keeps Tab inside: from the last button it goes to the first', () => {
    open('jd')
    const buttons = screen.getAllByRole('button').filter((b) => !(b as HTMLButtonElement).disabled)
    const last = buttons[buttons.length - 1]!
    last.focus()

    fireEvent.keyDown(last, { key: 'Tab' })

    expect(document.activeElement).toBe(screen.getByRole('button', { name: 'Close' }))
  })

  it('lets the PDF box be reached with the keyboard, and shows where the focus is', () => {
    const { view } = open('resume')
    const input = view.container.querySelector('input[type="file"]') as HTMLInputElement

    // display:none (the "hidden" class) takes an input out of the tab order for good.
    expect(input.className.split(/\s+/)).not.toContain('hidden')
    expect(input.className.split(/\s+/)).toContain('sr-only')
    const label = input.closest('label')!.className.split(/\s+/)
    for (const c of ['outline', 'outline-2', 'outline-offset-2', 'outline-[#7CFFC4]']) {
      expect(label, c).toContain(`has-[:focus-visible]:${c}`)
    }

    input.focus()
    expect(document.activeElement).toBe(input)
  })
})

describe('what a screen reader finds', () => {
  it.each(['resume', 'jd'] as const)('has a name on everything, in the %s box', (mode) => {
    const { view } = open(mode)

    expect(auditScreen(view.container)).toEqual([])
  })

  it('has a name on everything once a file is chosen', () => {
    const { view } = open('resume')
    choose(view, pdf())

    expect(screen.getByRole('button', { name: 'Remove file' })).toBeTruthy()
    expect(auditScreen(view.container)).toEqual([])
  })

  it('names the two text boxes of the job description box by their labels, and describes them by their hints', () => {
    open('jd')
    const title = screen.getByRole('textbox', { name: /^Title/ })
    const text = screen.getByRole('textbox', { name: /^Job description/ })

    const described = (el: HTMLElement) => document.getElementById(el.getAttribute('aria-describedby')!)?.textContent
    expect(described(title)).toBe('Your reference — how you\'ll spot this role later.')
    expect(described(text)).toMatch(/minimum|characters|chars/i)
  })

  it('has a name on everything while a file is being sent and while a role is being analysed', async () => {
    vi.spyOn(candidateAPI, 'uploadResume').mockReturnValue(new Promise(() => {}) as never)
    vi.spyOn(candidateAPI, 'createJD').mockReturnValue(new Promise(() => {}) as never)
    const sending = open('resume')
    choose(sending.view, pdf())
    fireEvent.click(screen.getByRole('button', { name: 'Add to workspace' }))
    await screen.findByRole('button', { name: 'Uploading' })
    expect(auditScreen(sending.view.container)).toEqual([])
    cleanup()

    const analysing = open('jd')
    fireEvent.change(screen.getByRole('textbox', { name: /^Title/ }), { target: { value: 'Nurse' } })
    fireEvent.change(screen.getByRole('textbox', { name: /^Job description/ }), {
      target: { value: 'Looking after patients on a busy ward.' },
    })
    fireEvent.click(screen.getByRole('button', { name: 'Add to workspace' }))
    await screen.findByRole('button', { name: 'Analyzing' })
    expect(auditScreen(analysing.view.container)).toEqual([])
  })
})

// What the person is told when a file is turned away or the box is busy (Phase 9, task 13, step 4).
// The toast is read out politely and is gone in a few seconds, so the reason also stays on the
// screen, joined to the file box.
describe('what is said when a file is turned away or the box is busy', () => {
  const said = (el: HTMLElement) =>
    (el.getAttribute('aria-describedby') ?? '')
      .split(/\s+/)
      .map((id) => document.getElementById(id)?.textContent ?? '')
      .join(' ')
      .trim()

  const fileBox = (view: ReturnType<typeof render>) =>
    view.container.querySelector('input[type="file"]') as HTMLInputElement

  it('keeps the reason for a file that is not a PDF on the screen, tied to the file box', () => {
    const { view } = open('resume')
    expect(fileBox(view).getAttribute('aria-invalid')).toBe('false')
    expect(fileBox(view).hasAttribute('aria-describedby')).toBe(false)

    choose(view, pdf(100, 'cv.docx', 'application/msword'))

    expect(screen.getByText('Only PDF files are supported')).toBeTruthy()
    expect(fileBox(view).getAttribute('aria-invalid')).toBe('true')
    expect(said(fileBox(view))).toBe('Only PDF files are supported')
    expect(auditScreen(view.container)).toEqual([])
  })

  it('keeps the reason for a file over 5 MB, and replaces it when the next file is refused for another reason', () => {
    const { view } = open('resume')
    choose(view, pdf(5 * 1024 * 1024 + 1))
    expect(said(fileBox(view))).toBe('File exceeds 5 MB limit')

    choose(view, pdf(100, 'cv.docx', 'application/msword'))

    expect(screen.queryByText('File exceeds 5 MB limit')).toBeNull()
    expect(said(fileBox(view))).toBe('Only PDF files are supported')
  })

  it('takes the reason away once a good file is chosen, and does not bring it back with the file box', () => {
    const { view } = open('resume')
    choose(view, pdf(100, 'cv.docx', 'application/msword'))

    choose(view, pdf())

    expect(screen.queryByText('Only PDF files are supported')).toBeNull()
    fireEvent.click(screen.getByRole('button', { name: 'Remove file' }))
    expect(screen.queryByText('Only PDF files are supported')).toBeNull()
    expect(fileBox(view).getAttribute('aria-invalid')).toBe('false')
  })

  it('speaks "Uploading" while a resume is sent, and nothing before or after', async () => {
    let finish: (r: unknown) => void = () => {}
    vi.spyOn(candidateAPI, 'uploadResume').mockReturnValue(new Promise((resolve) => (finish = resolve)) as never)
    const { view } = open('resume')
    const status = screen.getByRole('status')
    expect(status.textContent).toBe('')

    choose(view, pdf())
    fireEvent.click(screen.getByRole('button', { name: 'Add to workspace' }))
    await waitFor(() => expect(status.textContent).toBe('Uploading'))

    await act(async () => finish(ok({ parse_error: null })))
    await waitFor(() => expect(status.textContent).toBe(''))
  })

  it('speaks "Analyzing" while a job description is sent, and nothing before or after', async () => {
    let finish: (r: unknown) => void = () => {}
    vi.spyOn(candidateAPI, 'createJD').mockReturnValue(new Promise((resolve) => (finish = resolve)) as never)
    open('jd')
    const status = screen.getByRole('status')
    expect(status.textContent).toBe('')

    fireEvent.change(screen.getByRole('textbox', { name: /^Title/ }), { target: { value: 'Nurse' } })
    fireEvent.change(screen.getByRole('textbox', { name: /^Job description/ }), {
      target: { value: 'Looking after patients on a busy ward.' },
    })
    fireEvent.click(screen.getByRole('button', { name: 'Add to workspace' }))
    await waitFor(() => expect(status.textContent).toBe('Analyzing'))

    await act(async () => finish(ok({ parse_error: null })))
    await waitFor(() => expect(status.textContent).toBe(''))
  })
})
