// @vitest-environment jsdom
// The sign-in and register screens (Phase 9, task 12, step 3). The first half pins the English
// text these screens have always shown; the second half checks they follow the language.

import { act, cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { AxiosError, AxiosHeaders, type AxiosResponse } from 'axios'
import toast from 'react-hot-toast'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { registerLanguage, setLanguage } from '../i18n'
import { auditScreen } from '../shared/screenAuditFixture'
import { authAPI } from '../services/api'
import Login from './Login'
import Register from './Register'

vi.mock('react-hot-toast', () => ({
  default: Object.assign(vi.fn(), { error: vi.fn(), success: vi.fn() }),
}))

const ROUTER_FUTURE = { v7_startTransition: true, v7_relativeSplatPath: true }

registerLanguage(
  { code: 'xx', name: 'Test language', dir: 'ltr' },
  {
    auth: {
      tagline: 'XX-tagline',
      signInTitle: 'XX-sign-in-title',
      email: 'XX-email',
      signIn: 'XX-sign-in',
      signingIn: 'XX-signing-in',
      fillBoth: 'XX-fill-both',
      welcomeBack: 'XX-welcome',
      loginFailed: 'XX-login-failed',
      createAccount: 'XX-create-account',
      candidateHint: 'XX-looking',
      passwordPlaceholder: 'XX-min-8',
      passwordTooShort: 'XX-too-short',
      accountCreated: 'XX-created',
      invalidInput: 'XX-invalid',
      registerFailed: 'XX-register-failed',
    },
    pageTitle: { signIn: 'XX-sign-in-page', register: 'XX-register-page' },
  },
)

function renderAt(path: string) {
  return render(
    <MemoryRouter initialEntries={[path]} future={ROUTER_FUTURE}>
      <Routes>
        <Route path="/login" element={<Login />} />
        <Route path="/register" element={<Register />} />
        <Route path="/candidate" element={<p>candidate home</p>} />
        <Route path="/recruiter" element={<p>recruiter home</p>} />
      </Routes>
    </MemoryRouter>,
  )
}

function httpError(status: number, data: unknown): AxiosError {
  const config = { headers: new AxiosHeaders() }
  const response = { status, statusText: '', headers: {}, config, data } as AxiosResponse
  return new AxiosError('failed', 'ERR_BAD_REQUEST', config, undefined, response)
}

const submit = (label: string) => fireEvent.submit(screen.getByRole('button', { name: label }).closest('form')!)

beforeEach(() => {
  localStorage.clear()
})

afterEach(async () => {
  cleanup()
  vi.restoreAllMocks()
  vi.clearAllMocks()
  await setLanguage('en')
})

describe('Login in English', () => {
  it('shows its words', () => {
    renderAt('/login')
    expect(
      screen.getByText('AI Recruitment and Multi-Agent Interview Preparation Platform'),
    ).toBeTruthy()
    expect(screen.getByText('Sign in to your account')).toBeTruthy()
    expect(screen.getByLabelText('Email')).toBeTruthy()
    expect(screen.getByLabelText('Password')).toBeTruthy()
    expect(screen.getByPlaceholderText('you@example.com')).toBeTruthy()
    expect(screen.getByRole('button', { name: 'Sign In' })).toBeTruthy()
    expect(screen.getByText(/Don't have an account\?/)).toBeTruthy()
    expect(screen.getByRole('link', { name: 'Create one' })).toBeTruthy()
  })

  it('asks for both fields', () => {
    renderAt('/login')
    submit('Sign In')
    expect(toast.error).toHaveBeenCalledWith('Please fill in both fields')
  })

  it('welcomes the user back and goes to their home', async () => {
    vi.spyOn(authAPI, 'login').mockResolvedValue({
      data: { access_token: 'a', refresh_token: 'r', role: 'recruiter' },
    } as AxiosResponse)
    renderAt('/login')
    fireEvent.change(screen.getByLabelText('Email'), { target: { value: 'a@b.co' } })
    fireEvent.change(screen.getByLabelText('Password'), { target: { value: 'pw' } })
    submit('Sign In')
    await waitFor(() => expect(screen.getByText('recruiter home')).toBeTruthy())
    expect(toast.success).toHaveBeenCalledWith('Welcome back!')
  })

  it('shows the busy label while signing in', async () => {
    vi.spyOn(authAPI, 'login').mockReturnValue(new Promise(() => {}))
    renderAt('/login')
    fireEvent.change(screen.getByLabelText('Email'), { target: { value: 'a@b.co' } })
    fireEvent.change(screen.getByLabelText('Password'), { target: { value: 'pw' } })
    submit('Sign In')
    await waitFor(() => expect(screen.getByRole('button', { name: 'Signing in…' })).toBeTruthy())
  })

  it("shows the server's sentence, else its own, when sign-in fails", async () => {
    const login = vi.spyOn(authAPI, 'login')
    login.mockRejectedValueOnce(httpError(401, { detail: 'Bad credentials' }))
    renderAt('/login')
    fireEvent.change(screen.getByLabelText('Email'), { target: { value: 'a@b.co' } })
    fireEvent.change(screen.getByLabelText('Password'), { target: { value: 'pw' } })
    submit('Sign In')
    await waitFor(() => expect(toast.error).toHaveBeenCalledWith('Bad credentials'))

    login.mockRejectedValueOnce(new Error('network'))
    submit('Sign In')
    await waitFor(() =>
      expect(toast.error).toHaveBeenCalledWith('Login failed. Check your email and password.'),
    )
  })
})

describe('Register in English', () => {
  it('shows its words', () => {
    renderAt('/register')
    expect(screen.getByRole('heading', { name: 'Create Account' })).toBeTruthy()
    expect(
      screen.getByText('AI Recruitment and Multi-Agent Interview Preparation Platform'),
    ).toBeTruthy()
    expect(screen.getByText('I am a')).toBeTruthy()
    expect(screen.getByText('Candidate')).toBeTruthy()
    expect(screen.getByText('Looking for jobs')).toBeTruthy()
    expect(screen.getByText('Recruiter')).toBeTruthy()
    expect(screen.getByText('Hiring talent')).toBeTruthy()
    expect(screen.getByPlaceholderText('Min. 8 characters')).toBeTruthy()
    expect(screen.getByText('At least 8 characters')).toBeTruthy()
    expect(screen.getByRole('button', { name: 'Create Account' })).toBeTruthy()
    expect(screen.getByText(/Already have an account\?/)).toBeTruthy()
    expect(screen.getByRole('link', { name: 'Sign in' })).toBeTruthy()
  })

  it('refuses a short password', () => {
    renderAt('/register')
    fireEvent.change(screen.getByLabelText('Email'), { target: { value: 'a@b.co' } })
    fireEvent.change(screen.getByLabelText('Password'), { target: { value: 'short' } })
    submit('Create Account')
    expect(toast.error).toHaveBeenCalledWith('Password must be at least 8 characters')
  })

  it('creates the account and sends the user to sign in', async () => {
    vi.spyOn(authAPI, 'register').mockResolvedValue({ data: {} } as AxiosResponse)
    renderAt('/register')
    fireEvent.change(screen.getByLabelText('Email'), { target: { value: 'a@b.co' } })
    fireEvent.change(screen.getByLabelText('Password'), { target: { value: 'long-enough' } })
    submit('Create Account')
    await waitFor(() => expect(toast.success).toHaveBeenCalledWith('Account created! Please sign in.'))
    await waitFor(() => expect(screen.getByText('Sign in to your account')).toBeTruthy())
  })

  it('shows the first problem the server found, or its own sentence', async () => {
    const register = vi.spyOn(authAPI, 'register')
    renderAt('/register')
    fireEvent.change(screen.getByLabelText('Email'), { target: { value: 'a@b.co' } })
    fireEvent.change(screen.getByLabelText('Password'), { target: { value: 'long-enough' } })

    register.mockRejectedValueOnce(httpError(422, { detail: [{ msg: 'value is not a valid email' }] }))
    submit('Create Account')
    await waitFor(() => expect(toast.error).toHaveBeenCalledWith('value is not a valid email'))

    register.mockRejectedValueOnce(httpError(422, { detail: [{}] }))
    submit('Create Account')
    await waitFor(() => expect(toast.error).toHaveBeenCalledWith('Invalid input'))

    register.mockRejectedValueOnce(new Error('network'))
    submit('Create Account')
    await waitFor(() => expect(toast.error).toHaveBeenCalledWith('Registration failed'))
  })

  it('shows the busy label while creating the account', async () => {
    vi.spyOn(authAPI, 'register').mockReturnValue(new Promise(() => {}))
    renderAt('/register')
    fireEvent.change(screen.getByLabelText('Email'), { target: { value: 'a@b.co' } })
    fireEvent.change(screen.getByLabelText('Password'), { target: { value: 'long-enough' } })
    submit('Create Account')
    await waitFor(() => expect(screen.getByRole('button', { name: 'Creating account…' })).toBeTruthy())
  })
})

describe('the sign-in screens follow the language', () => {
  it('draws Login again in the new language, and English for what is missing', async () => {
    renderAt('/login')
    await act(async () => {
      await setLanguage('xx')
    })
    expect(screen.getByText('XX-tagline')).toBeTruthy()
    expect(screen.getByText('XX-sign-in-title')).toBeTruthy()
    expect(screen.getByLabelText('XX-email')).toBeTruthy()
    expect(screen.getByRole('button', { name: 'XX-sign-in' })).toBeTruthy()
    // a key xx does not have
    expect(screen.getByLabelText('Password')).toBeTruthy()
    expect(screen.queryByText('Sign in to your account')).toBeNull()

    await act(async () => {
      await setLanguage('en')
    })
    expect(screen.getByText('Sign in to your account')).toBeTruthy()
  })

  it('words the Login toasts in the language active when they are made', async () => {
    renderAt('/login')
    await act(async () => {
      await setLanguage('xx')
    })
    submit('XX-sign-in')
    expect(toast.error).toHaveBeenCalledWith('XX-fill-both')

    vi.spyOn(authAPI, 'login').mockResolvedValue({
      data: { access_token: 'a', refresh_token: 'r', role: 'candidate' },
    } as AxiosResponse)
    fireEvent.change(screen.getByLabelText('XX-email'), { target: { value: 'a@b.co' } })
    fireEvent.change(screen.getByLabelText('Password'), { target: { value: 'pw' } })
    submit('XX-sign-in')
    await waitFor(() => expect(toast.success).toHaveBeenCalledWith('XX-welcome'))
  })

  it('words the Login failure in the language active when it happens', async () => {
    vi.spyOn(authAPI, 'login').mockRejectedValue(new Error('network'))
    renderAt('/login')
    await act(async () => {
      await setLanguage('xx')
    })
    fireEvent.change(screen.getByLabelText('XX-email'), { target: { value: 'a@b.co' } })
    fireEvent.change(screen.getByLabelText('Password'), { target: { value: 'pw' } })
    submit('XX-sign-in')
    await waitFor(() => expect(toast.error).toHaveBeenCalledWith('XX-login-failed'))
  })

  it('draws Register again in the new language and words its toasts', async () => {
    renderAt('/register')
    await act(async () => {
      await setLanguage('xx')
    })
    expect(screen.getByRole('heading', { name: 'XX-create-account' })).toBeTruthy()
    expect(screen.getByText('XX-looking')).toBeTruthy()
    expect(screen.getByPlaceholderText('XX-min-8')).toBeTruthy()
    expect(screen.getByText('Hiring talent')).toBeTruthy()

    fireEvent.change(screen.getByLabelText('XX-email'), { target: { value: 'a@b.co' } })
    fireEvent.change(screen.getByLabelText('Password'), { target: { value: 'short' } })
    submit('XX-create-account')
    expect(toast.error).toHaveBeenCalledWith('XX-too-short')

    const register = vi.spyOn(authAPI, 'register')
    fireEvent.change(screen.getByLabelText('Password'), { target: { value: 'long-enough' } })
    register.mockRejectedValueOnce(httpError(422, { detail: [{}] }))
    submit('XX-create-account')
    await waitFor(() => expect(toast.error).toHaveBeenCalledWith('XX-invalid'))
    register.mockRejectedValueOnce(new Error('network'))
    submit('XX-create-account')
    await waitFor(() => expect(toast.error).toHaveBeenCalledWith('XX-register-failed'))
    register.mockResolvedValueOnce({ data: {} } as AxiosResponse)
    submit('XX-create-account')
    await waitFor(() => expect(toast.success).toHaveBeenCalledWith('XX-created'))
  })
})

describe('what a screen reader finds (Phase 9, task 13)', () => {
  beforeEach(() => {
    document.title = 'The app'
  })

  it('on the sign-in page: one main, one h1, a name on everything, and a page title', () => {
    const { container } = renderAt('/login')

    expect(auditScreen(container, { page: true })).toEqual([])
    expect(screen.getByRole('heading', { level: 1 }).textContent).toBe('Sign in to your account')
    expect(screen.getByRole('main').contains(screen.getByLabelText('Email'))).toBe(true)
    expect(document.title).toBe('Sign in')
  })

  it('on the register page: the same, and the role is a labelled group of two toggle buttons', () => {
    const { container } = renderAt('/register')

    expect(auditScreen(container, { page: true })).toEqual([])
    expect(screen.getByRole('heading', { level: 1 }).textContent).toBe('Create Account')
    expect(document.title).toBe('Create an account')

    const group = screen.getByRole('group', { name: 'I am a' })
    const [candidate, recruiter] = Array.from(group.querySelectorAll('button'))
    expect([candidate!.getAttribute('aria-pressed'), recruiter!.getAttribute('aria-pressed')]).toEqual(['true', 'false'])

    fireEvent.click(recruiter!)

    expect([candidate!.getAttribute('aria-pressed'), recruiter!.getAttribute('aria-pressed')]).toEqual(['false', 'true'])
  })

  it('gives the title in the language of the screen, and takes it away with the screen', async () => {
    const { unmount } = renderAt('/login')

    await act(async () => {
      await setLanguage('xx')
    })
    expect(document.title).toBe('XX-sign-in-page')

    unmount()
    expect(document.title).toBe('The app')
  })
})

// What the person is told when something goes wrong or takes time (Phase 9, task 13, step 4).
// A toast is read out politely and is gone in a few seconds, so the sentence also stays on the
// screen, joined to the field it is about.
describe('what a screen reader is told when sign-in goes wrong or takes time (Phase 9, task 13, step 4)', () => {
  const said = (field: HTMLElement) =>
    (field.getAttribute('aria-describedby') ?? '')
      .split(/\s+/)
      .map((id) => document.getElementById(id)?.textContent ?? '')
      .join(' ')
      .trim()

  function fillLogin() {
    fireEvent.change(screen.getByLabelText('Email'), { target: { value: 'a@b.co' } })
    fireEvent.change(screen.getByLabelText('Password'), { target: { value: 'pw' } })
  }

  it('Login keeps the failure on the screen and ties it to both fields', async () => {
    vi.spyOn(authAPI, 'login').mockRejectedValueOnce(httpError(401, { detail: 'Bad credentials' }))
    const { container } = renderAt('/login')
    const email = screen.getByLabelText('Email')
    const password = screen.getByLabelText('Password')
    expect(email.getAttribute('aria-invalid')).toBe('false')
    expect(email.hasAttribute('aria-describedby')).toBe(false)

    fillLogin()
    submit('Sign In')

    await waitFor(() => expect(screen.getByText('Bad credentials')).toBeTruthy())
    for (const field of [email, password]) {
      expect(field.getAttribute('aria-invalid')).toBe('true')
      expect(said(field)).toBe('Bad credentials')
    }
    expect(auditScreen(container, { page: true })).toEqual([])
  })

  it('Login says what is missing in words that stay, and drops the words when typing starts', () => {
    renderAt('/login')
    submit('Sign In')
    expect(screen.getByText('Please fill in both fields')).toBeTruthy()
    expect(said(screen.getByLabelText('Email'))).toBe('Please fill in both fields')

    fireEvent.change(screen.getByLabelText('Email'), { target: { value: 'a' } })

    expect(screen.queryByText('Please fill in both fields')).toBeNull()
    expect(screen.getByLabelText('Email').getAttribute('aria-invalid')).toBe('false')
    expect(screen.getByLabelText('Password').getAttribute('aria-invalid')).toBe('false')

    submit('Sign In')
    expect(screen.getByText('Please fill in both fields')).toBeTruthy()
    fireEvent.change(screen.getByLabelText('Password'), { target: { value: 'b' } })
    expect(screen.queryByText('Please fill in both fields')).toBeNull()
  })

  it('Login takes the old failure off the screen when the next try starts', async () => {
    const login = vi.spyOn(authAPI, 'login').mockRejectedValueOnce(httpError(401, { detail: 'Bad credentials' }))
    renderAt('/login')
    fillLogin()
    submit('Sign In')
    await waitFor(() => expect(screen.getByText('Bad credentials')).toBeTruthy())
    login.mockReturnValue(new Promise(() => {}))

    submit('Sign In')

    await waitFor(() => expect(screen.getByRole('status').textContent).toBe('Signing in…'))
    expect(screen.queryByText('Bad credentials')).toBeNull()
    expect(screen.getByLabelText('Email').getAttribute('aria-invalid')).toBe('false')
  })

  it('Login speaks "Signing in…" while it waits, and nothing before or after', async () => {
    let fail: (reason: unknown) => void = () => {}
    vi.spyOn(authAPI, 'login').mockReturnValue(new Promise((_, reject) => (fail = reject)))
    renderAt('/login')
    const status = screen.getByRole('status')
    expect(status.textContent).toBe('')

    fillLogin()
    submit('Sign In')
    await waitFor(() => expect(status.textContent).toBe('Signing in…'))

    await act(async () => fail(new Error('network')))
    await waitFor(() => expect(status.textContent).toBe(''))
  })

  it('Register ties a short password to the password field, next to what the field asks for', () => {
    const { container } = renderAt('/register')
    const password = screen.getByLabelText('Password')
    expect(said(password)).toBe('At least 8 characters')

    fireEvent.change(screen.getByLabelText('Email'), { target: { value: 'a@b.co' } })
    fireEvent.change(password, { target: { value: 'short' } })
    submit('Create Account')

    expect(screen.getByText('Password must be at least 8 characters')).toBeTruthy()
    expect(password.getAttribute('aria-invalid')).toBe('true')
    expect(said(password)).toBe('At least 8 characters Password must be at least 8 characters')
    expect(screen.getByLabelText('Email').getAttribute('aria-invalid')).toBeNull()
    expect(auditScreen(container, { page: true })).toEqual([])

    fireEvent.change(password, { target: { value: 'longer than eight' } })

    expect(screen.queryByText('Password must be at least 8 characters')).toBeNull()
    expect(password.getAttribute('aria-invalid')).toBe('false')
    expect(said(password)).toBe('At least 8 characters')
  })

  it('Register takes a message off the screen when the email is changed too', () => {
    renderAt('/register')
    fireEvent.change(screen.getByLabelText('Password'), { target: { value: 'short' } })
    submit('Create Account')
    expect(screen.getByText('Password must be at least 8 characters')).toBeTruthy()

    fireEvent.change(screen.getByLabelText('Email'), { target: { value: 'a@b.co' } })

    expect(screen.queryByText('Password must be at least 8 characters')).toBeNull()
    expect(screen.getByLabelText('Password').getAttribute('aria-invalid')).toBe('false')
  })

  it('Register keeps what the server said on the screen, without blaming a field it cannot name', async () => {
    vi.spyOn(authAPI, 'register').mockRejectedValueOnce(httpError(422, { detail: [{ msg: 'value is not a valid email' }] }))
    const { container } = renderAt('/register')
    fireEvent.change(screen.getByLabelText('Email'), { target: { value: 'nope' } })
    fireEvent.change(screen.getByLabelText('Password'), { target: { value: 'long enough pw' } })
    submit('Create Account')

    await waitFor(() => expect(screen.getByText('value is not a valid email')).toBeTruthy())
    expect(screen.getByLabelText('Password').getAttribute('aria-invalid')).toBe('false')
    expect(screen.getByLabelText('Email').getAttribute('aria-invalid')).toBeNull()
    expect(auditScreen(container, { page: true })).toEqual([])
  })

  it('Register speaks "Creating account…" while it waits', async () => {
    vi.spyOn(authAPI, 'register').mockReturnValue(new Promise(() => {}))
    renderAt('/register')
    const status = screen.getByRole('status')
    expect(status.textContent).toBe('')

    fireEvent.change(screen.getByLabelText('Email'), { target: { value: 'a@b.co' } })
    fireEvent.change(screen.getByLabelText('Password'), { target: { value: 'long enough pw' } })
    submit('Create Account')

    await waitFor(() => expect(status.textContent).toBe('Creating account…'))
  })

  it('words what stays on the screen in the language of the screen', async () => {
    renderAt('/login')
    await act(async () => {
      await setLanguage('xx')
    })
    fireEvent.change(screen.getByLabelText('XX-email'), { target: { value: 'a' } })
    submit('XX-sign-in')

    expect(screen.getByText('XX-fill-both')).toBeTruthy()
  })
})
