// @vitest-environment jsdom
// The language menu (Phase 9, task 12, step 4), and where it is on the sign-in and register pages.
// (Its place in the candidate and recruiter navs is checked with those screens.)

import { act, cleanup, fireEvent, render, screen } from '@testing-library/react'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { afterEach, describe, expect, it, vi } from 'vitest'
import Login from '../auth/Login'
import Register from '../auth/Register'
import { getLanguage, setLanguage } from './index'
import LanguageSwitcher from './LanguageSwitcher'

const ROUTER_FUTURE = { v7_startTransition: true, v7_relativeSplatPath: true }
const menu = (name = 'Language') => screen.getByRole('combobox', { name }) as HTMLSelectElement

afterEach(async () => {
  cleanup()
  vi.restoreAllMocks()
  localStorage.clear()
  await setLanguage('en')
})

describe('the language menu', () => {
  it('lists each language by its own name, with the current one chosen', () => {
    render(<LanguageSwitcher />)
    expect(menu().value).toBe('en')
    const options = Array.from(menu().options)
    expect(options.map((o) => [o.value, o.textContent])).toEqual([
      ['en', 'English'],
      ['hi', 'हिन्दी'],
    ])
    // a screen reader says each name in its own language
    expect(options.map((o) => o.getAttribute('lang'))).toEqual(['en', 'hi'])
  })

  it('changes the language, words its own label in it, and remembers the choice', async () => {
    render(<LanguageSwitcher />)
    await act(async () => {
      fireEvent.change(menu(), { target: { value: 'hi' } })
    })
    expect(getLanguage()).toBe('hi')
    expect(menu('भाषा').value).toBe('hi')
    expect(document.documentElement.lang).toBe('hi')
    expect(localStorage.getItem('airmipp.language')).toBe('hi')

    await act(async () => {
      fireEvent.change(menu('भाषा'), { target: { value: 'en' } })
    })
    expect(getLanguage()).toBe('en')
    expect(menu().value).toBe('en')
    expect(localStorage.getItem('airmipp.language')).toBe('en')
  })

  it('follows a change made somewhere else', async () => {
    render(<LanguageSwitcher />)
    await act(async () => {
      await setLanguage('hi')
    })
    expect(menu('भाषा').value).toBe('hi')
  })

  it('still changes the language when the browser will not keep the choice', async () => {
    vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => {
      throw new Error('full')
    })
    render(<LanguageSwitcher />)
    await act(async () => {
      fireEvent.change(menu(), { target: { value: 'hi' } })
    })
    expect(getLanguage()).toBe('hi')
    expect(menu('भाषा').value).toBe('hi')
  })

  it('has a look for the dark nav and one for the light pages, and takes a class', () => {
    const { rerender } = render(<LanguageSwitcher />)
    expect(menu().className).toContain('text-[#8996AD]')
    rerender(<LanguageSwitcher tone="light" className="extra" />)
    expect(menu().className).toContain('bg-white')
    expect(menu().className).toContain('extra')
  })
})

describe('the sign-in and register pages', () => {
  function renderAt(path: string) {
    return render(
      <MemoryRouter initialEntries={[path]} future={ROUTER_FUTURE}>
        <Routes>
          <Route path="/login" element={<Login />} />
          <Route path="/register" element={<Register />} />
        </Routes>
      </MemoryRouter>,
    )
  }

  it.each([
    ['/login', 'साइन इन'],
    ['/register', 'खाता बनाएँ'],
  ])('%s has the menu, and Hindi from it words the page', async (path, heading) => {
    renderAt(path)
    expect(menu().value).toBe('en')
    await act(async () => {
      fireEvent.change(menu(), { target: { value: 'hi' } })
    })
    expect(screen.getAllByText(heading).length).toBeGreaterThan(0)
    expect(menu('भाषा')).toBeTruthy()
  })
})
