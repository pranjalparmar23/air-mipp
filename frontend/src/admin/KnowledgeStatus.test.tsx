// @vitest-environment jsdom
// The knowledge-status screen (Phase 9, task 15, step 4): what an admin sees of the coverage
// matrix, how the minimum and the gap list work, what happens when the request fails, and that
// the screen follows the language.

import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { AxiosError, AxiosHeaders, type AxiosResponse } from 'axios'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { afterEach, beforeEach, describe, expect, it, vi, type MockInstance } from 'vitest'
import { setLanguage } from '../i18n'
import { adminAPI, type KnowledgeCoverage } from '../services/api'
import { auditScreen } from '../shared/screenAuditFixture'
import { coverage, gap } from './coverageFixture'
import KnowledgeStatus from './KnowledgeStatus'

const ROUTER_FUTURE = { v7_startTransition: true, v7_relativeSplatPath: true }

function renderScreen() {
  return render(
    <MemoryRouter initialEntries={['/admin']} future={ROUTER_FUTURE}>
      <Routes>
        <Route path="/admin" element={<KnowledgeStatus />} />
        <Route path="/login" element={<p>login page</p>} />
      </Routes>
    </MemoryRouter>,
  )
}

function ok(data: KnowledgeCoverage) {
  return Promise.resolve({ data } as AxiosResponse<KnowledgeCoverage>)
}

function httpError(status: number, data: unknown): AxiosError {
  const config = { headers: new AxiosHeaders() }
  const response = { status, statusText: '', headers: {}, config, data } as AxiosResponse
  return new AxiosError('failed', 'ERR_BAD_GATEWAY', config, undefined, response)
}

let load: MockInstance<typeof adminAPI.getKnowledgeCoverage>

beforeEach(() => {
  load = vi.spyOn(adminAPI, 'getKnowledgeCoverage').mockImplementation(() => ok(coverage()))
})

afterEach(async () => {
  cleanup()
  vi.restoreAllMocks()
  localStorage.clear()
  document.title = ''
  await setLanguage('en')
})

describe('opening the screen', () => {
  it('asks for the coverage with the default minimum of 3', async () => {
    renderScreen()
    await screen.findByRole('heading', { level: 1, name: 'Knowledge coverage' })
    expect(load).toHaveBeenCalledTimes(1)
    expect(load).toHaveBeenCalledWith(3)
  })

  it('names the page and the tab', async () => {
    renderScreen()
    await screen.findByRole('heading', { level: 1, name: 'Knowledge coverage' })
    expect(document.title).toBe('Knowledge coverage')
    expect(screen.getByText('Admin')).toBeTruthy()
  })

  it('says it is loading before the answer comes', async () => {
    load.mockReturnValue(new Promise(() => {}))
    renderScreen()
    // The status line for screen readers and the spinner line that people see.
    expect(screen.getAllByText('Loading coverage…')).toHaveLength(2)
    expect(screen.queryByRole('table')).toBeNull()
  })

  it('shows the summary numbers', async () => {
    renderScreen()
    const summary = await screen.findByLabelText('Coverage summary')
    const tile = (name: string) => within(summary).getByText(name).parentElement!.textContent
    expect(tile('Enough')).toBe('Enough5')
    expect(tile('Thin')).toBe('Thin2')
    expect(tile('None')).toBe('None3')
    expect(tile('Documents counted')).toBe('Documents counted1,234')
    expect(summary.textContent).toContain('Cells judged: 10')
    expect(summary.textContent).toContain(
      'Left out: 2 expired documents and 5 chunks with no source.',
    )
  })
})

describe('the grid', () => {
  it('has a column for every type and a row for every family', async () => {
    renderScreen()
    const table = await screen.findByRole('table')
    const headers = within(table).getAllByRole('columnheader').map((h) => h.textContent)
    expect(headers).toEqual(['Role family', 'technical', 'behavioral', 'aptitude'])
    const rows = within(table).getAllByRole('rowheader').map((h) => h.textContent)
    expect(rows).toEqual(['marketing', 'healthcare'])
  })

  it('shows each kind of cell', async () => {
    renderScreen()
    const table = await screen.findByRole('table')
    const row = (name: string) =>
      within(within(table).getByRole('rowheader', { name })
        .parentElement!).getAllByRole('cell').map((c) => c.textContent)
    expect(row('marketing')).toEqual(['4', '1 · thin', '–'])
    expect(row('healthcare')).toEqual(['0 · none', '(2)', '–'])
  })

  it('gives every cell a name that says what it holds', async () => {
    renderScreen()
    await screen.findByRole('table')
    const cells = screen.getAllByRole('cell')
    expect(cells.map((c) => c.getAttribute('aria-label'))).toEqual([
      'marketing, technical: 4 documents, enough',
      'marketing, behavioral: 1 document, thin',
      'marketing, aptitude: 0 documents, needs no content',
      'healthcare, technical: 0 documents, none',
      'healthcare, behavioral: 2 documents, not judged',
      'healthcare, aptitude: 0 documents, needs no content',
    ])
  })

  it('explains the marks and the table', async () => {
    renderScreen()
    await screen.findByRole('table')
    expect(screen.getByText(/A plain number is enough/)).toBeTruthy()
    expect(
      screen.getByRole('table', {
        name: 'Rows are role families and columns are interview types. Each cell is the number of distinct documents.',
      }),
    ).toBeTruthy()
  })

  it('can be scrolled with the keyboard when it is wider than the screen', async () => {
    renderScreen()
    const region = await screen.findByRole('region', {
      name: 'Documents per family and interview type',
    })
    expect(region.getAttribute('tabindex')).toBe('0')
    expect(within(region).getByRole('table')).toBeTruthy()
  })

  it('leaves a cell empty when the answer has none for it', async () => {
    const data = coverage()
    data.cells = data.cells.slice(1)
    load.mockImplementation(() => ok(data))
    renderScreen()
    const table = await screen.findByRole('table')
    expect(within(table).getAllByRole('cell')).toHaveLength(6)
    expect(within(table).getAllByRole('cell')[0]!.textContent).toBe('')
  })
})

describe('the minimum', () => {
  it('offers the choices, with 3 chosen', async () => {
    renderScreen()
    const select = (await screen.findByLabelText('Documents a cell needs')) as HTMLSelectElement
    expect(Array.from(select.options).map((o) => o.value)).toEqual(['1', '2', '3', '5', '10'])
    expect(select.value).toBe('3')
  })

  it('asks again with the new minimum', async () => {
    renderScreen()
    const select = await screen.findByLabelText('Documents a cell needs')
    fireEvent.change(select, { target: { value: '5' } })
    await waitFor(() => expect(load).toHaveBeenCalledTimes(2))
    expect(load).toHaveBeenLastCalledWith(5)
  })

  it('keeps the old numbers on the screen, dimmed and marked busy, while it asks', async () => {
    renderScreen()
    const select = await screen.findByLabelText('Documents a cell needs')
    load.mockReturnValue(new Promise(() => {}))
    fireEvent.change(select, { target: { value: '2' } })
    const grid = (await screen.findByRole('table')).closest('[aria-busy]')!
    expect(grid.getAttribute('aria-busy')).toBe('true')
    expect(grid.className).toContain('opacity-60')
    expect(screen.getByRole('status').textContent).toBe('Loading coverage…')
    // No second line with a spinner while there is something to look at.
    expect(screen.getAllByText('Loading coverage…')).toHaveLength(1)
  })

  it('shows the numbers at full strength once they have arrived', async () => {
    renderScreen()
    const grid = (await screen.findByRole('table')).closest('[aria-busy]')!
    expect(grid.getAttribute('aria-busy')).toBe('false')
    expect(grid.className).not.toContain('opacity-60')
  })

  it('ignores an old failure that arrives after a newer answer', async () => {
    let first!: (reason: unknown) => void
    load.mockReturnValueOnce(new Promise((_, reject) => (first = reject)))
    renderScreen()
    const select = await screen.findByLabelText('Documents a cell needs')
    fireEvent.change(select, { target: { value: '10' } })
    await screen.findByRole('table')

    await act(async () => {
      first(new Error('too late'))
    })

    expect(screen.queryByRole('alert')).toBeNull()
    expect(screen.getByRole('table')).toBeTruthy()
  })

  it('keeps saying it is loading while the newest request is still running', async () => {
    let first!: (value: AxiosResponse<KnowledgeCoverage>) => void
    load.mockReturnValueOnce(new Promise((resolve) => (first = resolve)))
    renderScreen()
    const select = await screen.findByLabelText('Documents a cell needs')
    load.mockReturnValue(new Promise(() => {}))
    fireEvent.change(select, { target: { value: '10' } })

    await act(async () => {
      first({ data: coverage() } as AxiosResponse<KnowledgeCoverage>)
    })

    expect(screen.getByRole('status').textContent).toBe('Loading coverage…')
  })

  it('ignores an old answer that arrives after a newer one', async () => {
    let first!: (value: AxiosResponse<KnowledgeCoverage>) => void
    load.mockReturnValueOnce(new Promise((resolve) => (first = resolve)))
    renderScreen()
    const select = await screen.findByLabelText('Documents a cell needs')
    const newer = coverage()
    newer.summary = { ...newer.summary, counted_docs: 77 }
    load.mockImplementationOnce(() => ok(newer))
    fireEvent.change(select, { target: { value: '10' } })
    await screen.findByText('77')

    await act(async () => {
      first({ data: coverage() } as AxiosResponse<KnowledgeCoverage>)
    })

    expect(screen.getByText('77')).toBeTruthy()
    expect(screen.queryByText('1,234')).toBeNull()
  })
})

describe('what to ingest', () => {
  it('lists each gap with its types, content and counts', async () => {
    renderScreen()
    const heading = await screen.findByRole('heading', {
      level: 2,
      name: 'What to ingest, most urgent first',
    })
    const items = within(heading.parentElement!).getAllByRole('listitem')
    expect(items).toHaveLength(2)
    expect(items[0]!.textContent).toBe(
      'No documentshealthcare for technical, caseNeeds: interview_question, concept_note0 documents here, 0 in the general set',
    )
    expect(items[1]!.textContent).toBe(
      'Few documentsmarketing for behavioralNeeds: behavioral_question, experience1 document here, 2 in the general set',
    )
  })

  it('says so when there is nothing to ingest', async () => {
    load.mockImplementation(() => ok(coverage({ gaps: [] })))
    renderScreen()
    expect(await screen.findByText('Nothing to ingest: every judged cell has enough.')).toBeTruthy()
    expect(screen.queryByRole('list')).toBeNull()
  })

  it('shows ten gaps, then all of them when asked', async () => {
    const many = Array.from({ length: 12 }, (_, i) => gap(`family-${i}`))
    load.mockImplementation(() => ok(coverage({ gaps: many })))
    renderScreen()
    await screen.findByRole('table')
    expect(screen.getAllByRole('listitem')).toHaveLength(10)

    const button = screen.getByRole('button', { name: 'Show all 12' })
    expect(button.getAttribute('aria-expanded')).toBe('false')
    fireEvent.click(button)

    expect(screen.getAllByRole('listitem')).toHaveLength(12)
    const fewer = screen.getByRole('button', { name: 'Show fewer' })
    expect(fewer.getAttribute('aria-expanded')).toBe('true')
    fireEvent.click(fewer)
    expect(screen.getAllByRole('listitem')).toHaveLength(10)
  })

  it('has no button when everything fits', async () => {
    const ten = Array.from({ length: 10 }, (_, i) => gap(`family-${i}`))
    load.mockImplementation(() => ok(coverage({ gaps: ten })))
    renderScreen()
    await screen.findByRole('table')
    expect(screen.getAllByRole('listitem')).toHaveLength(10)
    expect(screen.queryByRole('button', { name: /Show/ })).toBeNull()
  })
})

describe('when the request fails', () => {
  it('shows what the server said, and offers to try again', async () => {
    load.mockRejectedValueOnce(
      httpError(503, { detail: 'The knowledge store could not be read.' }),
    )
    renderScreen()
    const alert = await screen.findByRole('alert')
    expect(alert.textContent).toContain('The knowledge store could not be read.')
    expect(screen.queryByRole('table')).toBeNull()

    fireEvent.click(within(alert).getByRole('button', { name: 'Try again' }))

    await screen.findByRole('table')
    expect(screen.queryByRole('alert')).toBeNull()
    expect(load).toHaveBeenCalledTimes(2)
  })

  it('uses its own words when the server gave none', async () => {
    load.mockRejectedValueOnce(new Error('network down'))
    renderScreen()
    const alert = await screen.findByRole('alert')
    expect(alert.textContent).toContain('Could not load the coverage.')
  })

  it('tries again with the minimum that was chosen', async () => {
    renderScreen()
    const select = await screen.findByLabelText('Documents a cell needs')
    load.mockRejectedValueOnce(new Error('x'))
    fireEvent.change(select, { target: { value: '10' } })
    const alert = await screen.findByRole('alert')
    fireEvent.click(within(alert).getByRole('button', { name: 'Try again' }))
    await waitFor(() => expect(load).toHaveBeenCalledTimes(3))
    expect(load).toHaveBeenLastCalledWith(10)
  })

  it('keeps the numbers it already had, with the error above them', async () => {
    renderScreen()
    const select = await screen.findByLabelText('Documents a cell needs')
    load.mockRejectedValueOnce(new Error('x'))
    fireEvent.change(select, { target: { value: '2' } })
    await screen.findByRole('alert')
    expect(screen.getByRole('table')).toBeTruthy()
  })
})

describe('signing out', () => {
  it('forgets the sign-in and goes to the sign-in page', async () => {
    localStorage.setItem('access_token', 'a')
    localStorage.setItem('refresh_token', 'r')
    localStorage.setItem('user_role', 'admin')
    renderScreen()
    await screen.findByRole('table')

    fireEvent.click(screen.getByRole('button', { name: 'Sign out' }))

    expect(screen.getByText('login page')).toBeTruthy()
    expect(localStorage.getItem('access_token')).toBeNull()
    expect(localStorage.getItem('refresh_token')).toBeNull()
    expect(localStorage.getItem('user_role')).toBeNull()
  })
})

describe('what a screen reader finds', () => {
  it('passes the page audit with the data shown', async () => {
    const { container } = renderScreen()
    await screen.findByRole('table')
    expect(auditScreen(container, { page: true })).toEqual([])
  })

  it('passes the page audit with an error shown', async () => {
    load.mockRejectedValueOnce(new Error('x'))
    const { container } = renderScreen()
    await screen.findByRole('alert')
    expect(auditScreen(container, { page: true })).toEqual([])
  })

  it('passes the page audit while loading', () => {
    load.mockReturnValue(new Promise(() => {}))
    const { container } = renderScreen()
    expect(auditScreen(container, { page: true })).toEqual([])
  })

  it('has one status line that stays on the page', async () => {
    renderScreen()
    await screen.findByRole('table')
    expect(screen.getAllByRole('status')).toHaveLength(1)
  })
})

describe('the language', () => {
  it('shows the screen in Hindi', async () => {
    await setLanguage('hi')
    renderScreen()
    expect(await screen.findByRole('heading', { level: 1, name: 'ज्ञान-आधार का कवरेज' })).toBeTruthy()
    const table = screen.getByRole('table')
    expect(within(table).getAllByRole('columnheader')[0]!.textContent).toBe('रोल फ़ैमिली')
    expect(within(table).getAllByRole('cell')[1]!.textContent).toBe('1 · कम')
    expect(screen.getByLabelText('कवरेज का सार').textContent).toContain('जाँचे गए खाने: 10')
    expect(screen.getByLabelText('हर खाने के लिए ज़रूरी दस्तावेज़')).toBeTruthy()
    expect(document.title).toBe('ज्ञान-आधार का कवरेज')
  })

  it('shows the text made inside the request in the language of the moment', async () => {
    await setLanguage('hi')
    load.mockRejectedValueOnce(new Error('x'))
    renderScreen()
    const alert = await screen.findByRole('alert')
    expect(alert.textContent).toContain('कवरेज लोड नहीं हो सका।')
  })
})