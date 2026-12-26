// @vitest-environment jsdom
import { afterEach, describe, expect, it } from 'vitest'
import { cleanup, render, screen } from '@testing-library/react'
import LiveStatus from './LiveStatus'

afterEach(cleanup)

describe('LiveStatus', () => {
  it('is on the page while it has nothing to say, so that the first words are heard', () => {
    render(<LiveStatus message="" />)
    const status = screen.getByRole('status')
    expect(status.textContent).toBe('')
  })

  it('says what it is given, and changes it in place', () => {
    const { rerender } = render(<LiveStatus message="" />)
    const status = screen.getByRole('status')
    rerender(<LiveStatus message="Signing in…" />)
    expect(screen.getByRole('status')).toBe(status)
    expect(status.textContent).toBe('Signing in…')
    rerender(<LiveStatus message="" />)
    expect(status.textContent).toBe('')
  })

  it('is read out and not drawn', () => {
    render(<LiveStatus message="Saving" />)
    expect(screen.getByRole('status').className).toContain('sr-only')
  })
})
