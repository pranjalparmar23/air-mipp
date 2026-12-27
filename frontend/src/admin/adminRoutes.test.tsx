// @vitest-environment jsdom
// The admin page in the app's routes (Phase 9, task 15, step 4).

import { cleanup, render, screen } from '@testing-library/react'
import type { AxiosResponse } from 'axios'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import App from '../App'
import { adminAPI, type KnowledgeCoverage } from '../services/api'
import { coverage } from './coverageFixture'

// The recruiter's own home is not what is tested here, and it would call the server.
vi.mock('../recruiter/Dashboard', () => ({ default: () => <p>recruiter dashboard</p> }))

const ROUTER_FUTURE = { v7_startTransition: true, v7_relativeSplatPath: true }

function open(path: string) {
  return render(
    <MemoryRouter initialEntries={[path]} future={ROUTER_FUTURE}>
      <App />
    </MemoryRouter>,
  )
}

beforeEach(() => {
  localStorage.clear()
  vi.spyOn(adminAPI, 'getKnowledgeCoverage').mockResolvedValue({
    data: coverage(),
  } as AxiosResponse<KnowledgeCoverage>)
})

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
  localStorage.clear()
})

describe('the admin page in the app', () => {
  it('opens at /admin for an admin', async () => {
    localStorage.setItem('access_token', 't')
    localStorage.setItem('user_role', 'admin')
    open('/admin')
    expect(await screen.findByRole('heading', { level: 1, name: 'Knowledge coverage' })).toBeTruthy()
  })

  it('sends an unknown address under /admin back to the admin page', async () => {
    localStorage.setItem('access_token', 't')
    localStorage.setItem('user_role', 'admin')
    open('/admin/nothing-here')
    expect(await screen.findByRole('heading', { level: 1, name: 'Knowledge coverage' })).toBeTruthy()
  })

  it('asks someone who is not signed in to sign in', () => {
    open('/admin')
    expect(screen.queryByRole('heading', { name: 'Knowledge coverage' })).toBeNull()
    expect(screen.getByRole('button', { name: 'Sign In' })).toBeTruthy()
  })

  it('does not show it to a recruiter', () => {
    localStorage.setItem('access_token', 't')
    localStorage.setItem('user_role', 'recruiter')
    open('/admin')
    expect(screen.getByText('recruiter dashboard')).toBeTruthy()
    expect(screen.queryByRole('heading', { name: 'Knowledge coverage' })).toBeNull()
    expect(adminAPI.getKnowledgeCoverage).not.toHaveBeenCalled()
  })
})