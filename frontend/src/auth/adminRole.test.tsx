// @vitest-environment jsdom
// The admin role on the client (Phase 9, task 15, step 4): the route guard lets an admin in to
// the admin page and sends everyone else to their own home, and sign-in takes an admin there.

import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import type { AxiosResponse } from 'axios'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { authAPI } from '../services/api'
import PrivateRoute from '../shared/PrivateRoute'
import Login from './Login'

vi.mock('react-hot-toast', () => ({
  default: Object.assign(vi.fn(), { error: vi.fn(), success: vi.fn() }),
}))

const ROUTER_FUTURE = { v7_startTransition: true, v7_relativeSplatPath: true }

function guarded(path: string) {
  return render(
    <MemoryRouter initialEntries={[path]} future={ROUTER_FUTURE}>
      <Routes>
        <Route path="/login" element={<p>login page</p>} />
        <Route path="/candidate" element={<p>candidate home</p>} />
        <Route path="/recruiter" element={<p>recruiter home</p>} />
        <Route
          path="/admin"
          element={
            <PrivateRoute role="admin">
              <p>admin page</p>
            </PrivateRoute>
          }
        />
        <Route
          path="/candidate-only"
          element={
            <PrivateRoute role="candidate">
              <p>candidate page</p>
            </PrivateRoute>
          }
        />
      </Routes>
    </MemoryRouter>,
  )
}

function signIn(role: string | undefined) {
  vi.spyOn(authAPI, 'login').mockResolvedValue({
    data: { access_token: 'a', refresh_token: 'r', role },
  } as AxiosResponse)
  render(
    <MemoryRouter initialEntries={['/login']} future={ROUTER_FUTURE}>
      <Routes>
        <Route path="/login" element={<Login />} />
        <Route path="/candidate" element={<p>candidate home</p>} />
        <Route path="/recruiter" element={<p>recruiter home</p>} />
        <Route path="/admin" element={<p>admin home</p>} />
      </Routes>
    </MemoryRouter>,
  )
  fireEvent.change(screen.getByLabelText('Email'), { target: { value: 'a@b.co' } })
  fireEvent.change(screen.getByLabelText('Password'), { target: { value: 'pw' } })
  fireEvent.submit(screen.getByRole('button', { name: 'Sign In' }).closest('form')!)
}

beforeEach(() => {
  localStorage.clear()
})

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
  localStorage.clear()
})

describe('the route guard and the admin role', () => {
  it('lets an admin into the admin page', () => {
    localStorage.setItem('access_token', 't')
    localStorage.setItem('user_role', 'admin')
    guarded('/admin')
    expect(screen.getByText('admin page')).toBeTruthy()
  })

  it('sends someone who is not signed in to the sign-in page', () => {
    localStorage.setItem('user_role', 'admin')
    guarded('/admin')
    expect(screen.getByText('login page')).toBeTruthy()
  })

  it('sends a candidate away from the admin page to their own home', () => {
    localStorage.setItem('access_token', 't')
    localStorage.setItem('user_role', 'candidate')
    guarded('/admin')
    expect(screen.getByText('candidate home')).toBeTruthy()
    expect(screen.queryByText('admin page')).toBeNull()
  })

  it('sends a recruiter away from the admin page to their own home', () => {
    localStorage.setItem('access_token', 't')
    localStorage.setItem('user_role', 'recruiter')
    guarded('/admin')
    expect(screen.getByText('recruiter home')).toBeTruthy()
  })

  it('sends an admin away from a page for candidates to the admin page', () => {
    localStorage.setItem('access_token', 't')
    localStorage.setItem('user_role', 'admin')
    guarded('/candidate-only')
    expect(screen.queryByText('candidate page')).toBeNull()
    expect(screen.getByText('admin page')).toBeTruthy()
  })

  it('asks for a new sign-in when the stored role is not known', () => {
    localStorage.setItem('access_token', 't')
    localStorage.setItem('user_role', 'superuser')
    guarded('/admin')
    expect(screen.getByText('login page')).toBeTruthy()
  })

  it('asks for a new sign-in when no role is stored', () => {
    localStorage.setItem('access_token', 't')
    guarded('/admin')
    expect(screen.getByText('login page')).toBeTruthy()
  })
})

describe('signing in as an admin', () => {
  it('goes to the admin page and remembers the role', async () => {
    signIn('admin')
    await waitFor(() => expect(screen.getByText('admin home')).toBeTruthy())
    expect(localStorage.getItem('user_role')).toBe('admin')
  })

  it('still sends a recruiter and a candidate to their own homes', async () => {
    signIn('recruiter')
    await waitFor(() => expect(screen.getByText('recruiter home')).toBeTruthy())
    cleanup()
    localStorage.clear()
    signIn('candidate')
    await waitFor(() => expect(screen.getByText('candidate home')).toBeTruthy())
  })

  it('treats a role it does not know as a candidate', async () => {
    signIn('wizard')
    await waitFor(() => expect(screen.getByText('candidate home')).toBeTruthy())
    expect(localStorage.getItem('user_role')).toBe('candidate')
  })

  it('uses the stored role when the server sends none', async () => {
    localStorage.setItem('user_role', 'admin')
    signIn(undefined)
    await waitFor(() => expect(screen.getByText('admin home')).toBeTruthy())
  })
})