// @vitest-environment jsdom
import { cleanup, render, screen } from '@testing-library/react'
import type { AxiosResponse } from 'axios'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { candidateAPI, type ATSScoreResponse } from '../services/api'
import AnalysisView from './AnalysisView'

vi.mock('react-hot-toast', () => ({ default: Object.assign(vi.fn(), { error: vi.fn() }) }))

// The note under the ATS score when it rests on a typed profile (Phase 9, task 10, step 4).

const ROUTER_FUTURE = { v7_startTransition: true, v7_relativeSplatPath: true }

const NOTE =
  'Scored on the skills you typed, not on a resume. Formatting and job titles are not part of this score.'

const ok = <T,>(data: T) => ({ data }) as AxiosResponse<T>

const ats = (change: Partial<ATSScoreResponse> = {}): ATSScoreResponse => ({
  resume_id: 'r1',
  jd_id: 'j1',
  ats_score: 64,
  matching_keywords: ['Customer service'],
  missing_keywords: ['Zendesk'],
  formatting_issues: [],
  recommendations: ['Learn Zendesk'],
  summary: 'A fair match, based on the skills you typed.',
  ...change,
})

async function open(data: ATSScoreResponse) {
  vi.spyOn(candidateAPI, 'getATSScore').mockResolvedValue(ok(data))
  render(
    <MemoryRouter initialEntries={['/analysis?resume=r1&jd=j1']} future={ROUTER_FUTURE}>
      <Routes>
        <Route path="/analysis" element={<AnalysisView />} />
        <Route path="/candidate" element={<p>Workspace page</p>} />
      </Routes>
    </MemoryRouter>,
  )
  await screen.findByText(String(data.ats_score))
}

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
})

describe('the ATS score of a typed profile', () => {
  it('has the note under the summary', async () => {
    await open(ats({ basis: 'declared' }))

    expect(screen.getByText(NOTE)).toBeTruthy()
    expect(screen.getByText('A fair match, based on the skills you typed.')).toBeTruthy()
  })

  it('has the note even when the model gave no summary', async () => {
    await open(ats({ basis: 'declared', summary: null }))

    expect(screen.getByText(NOTE)).toBeTruthy()
  })

  it('shows no formatting notes, because there is nothing to flag', async () => {
    await open(ats({ basis: 'declared' }))

    expect(screen.queryByText('Formatting notes')).toBeNull()
  })

  it('still shows the rest of the result', async () => {
    await open(ats({ basis: 'declared' }))

    expect(screen.getByText('64')).toBeTruthy()
    expect(screen.getByText('Customer service')).toBeTruthy()
    expect(screen.getByText('Zendesk')).toBeTruthy()
    expect(screen.getByText('Learn Zendesk')).toBeTruthy()
  })
})

describe('the ATS score of a resume', () => {
  it.each([
    ['says resume', { basis: 'resume' }],
    ['says nothing (an older server)', {}],
    ['is null', { basis: null as unknown as string }],
  ])('has no note when the basis %s', async (_, change) => {
    await open(ats(change))

    expect(screen.queryByText(NOTE)).toBeNull()
    expect(screen.queryByText(/Scored on the skills you typed/)).toBeNull()
  })

  it('leaves nothing under the summary', async () => {
    await open(ats({ basis: 'resume' }))

    const summary = screen.getByText('A fair match, based on the skills you typed.')
    expect(summary.parentElement!.children).toHaveLength(1)
  })

  it('keeps its formatting notes', async () => {
    await open(ats({ basis: 'resume', formatting_issues: ['No dates on the experience'] }))

    expect(screen.getByText('Formatting notes')).toBeTruthy()
    expect(screen.getByText('No dates on the experience')).toBeTruthy()
  })
})