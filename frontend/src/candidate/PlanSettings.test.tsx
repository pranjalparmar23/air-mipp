// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import PlanSettings from './PlanSettings'
import type { PlanChoice } from './learningPlanModel'

afterEach(cleanup)

const NONE: PlanChoice = { hours: null, freeOnly: true }

function setup(applied: PlanChoice = NONE, busy = false) {
  const onApply = vi.fn()
  render(<PlanSettings applied={applied} busy={busy} onApply={onApply} />)
  return { onApply }
}

const hours = () => screen.getByLabelText('Hours per week') as HTMLInputElement
const toggle = () => screen.getByRole('switch', { name: 'Free resources only' })
const update = () => screen.getByRole('button', { name: /^(Update plan|Updating…)$/ })
const disabled = (el: HTMLElement) => el.matches(':disabled')
const type = (text: string) => fireEvent.change(hours(), { target: { value: text } })

describe('what it shows', () => {
  it('starts from the settings of the plan on screen', () => {
    setup({ hours: 8, freeOnly: false })

    expect(hours().value).toBe('8')
    expect(toggle().getAttribute('aria-checked')).toBe('false')
  })

  it('shows no limit as an empty box and free only as on', () => {
    setup()

    expect(hours().value).toBe('')
    expect(hours().placeholder).toBe('No limit')
    expect(toggle().getAttribute('aria-checked')).toBe('true')
  })

  it('says which numbers are allowed', () => {
    setup()

    expect(screen.getByText('2 to 40, or leave empty')).toBeTruthy()
    expect(screen.queryByRole('alert')).toBeNull()
  })

  it('has a labelled form', () => {
    setup()

    expect(screen.getByRole('form', { name: 'Plan settings' })).toBeTruthy()
  })
})

describe('Update plan', () => {
  it('is off while nothing has changed', () => {
    setup({ hours: 8, freeOnly: true })

    expect(disabled(update())).toBe(true)
  })

  it('turns on when the hours change', () => {
    setup()
    type('10')

    expect(disabled(update())).toBe(false)
  })

  it('turns on when free only changes', () => {
    setup()
    fireEvent.click(toggle())

    expect(toggle().getAttribute('aria-checked')).toBe('false')
    expect(disabled(update())).toBe(false)
  })

  it('turns off again when the change is undone', () => {
    setup()
    fireEvent.click(toggle())
    fireEvent.click(toggle())

    expect(disabled(update())).toBe(true)
  })

  it('does not send anything while the settings are being changed', () => {
    const { onApply } = setup()
    type('1')
    type('10')
    fireEvent.click(toggle())

    expect(onApply).not.toHaveBeenCalled()
  })

  it('sends the hours and the switch when pressed', () => {
    const { onApply } = setup()
    type('10')
    fireEvent.click(toggle())
    fireEvent.click(update())

    expect(onApply).toHaveBeenCalledTimes(1)
    expect(onApply).toHaveBeenCalledWith({ hours: 10, freeOnly: false })
  })

  it('sends no limit when the box is emptied', () => {
    const { onApply } = setup({ hours: 8, freeOnly: true })
    type('')
    fireEvent.click(update())

    expect(onApply).toHaveBeenCalledWith({ hours: null, freeOnly: true })
  })

  it('trims the number', () => {
    const { onApply } = setup()
    type('  6 ')
    fireEvent.click(update())

    expect(onApply).toHaveBeenCalledWith({ hours: 6, freeOnly: true })
  })

  it('can be sent with Enter', () => {
    const { onApply } = setup()
    type('12')
    fireEvent.submit(screen.getByRole('form', { name: 'Plan settings' }))

    expect(onApply).toHaveBeenCalledWith({ hours: 12, freeOnly: true })
  })

  it('is not sent with Enter when nothing changed', () => {
    const { onApply } = setup()
    fireEvent.submit(screen.getByRole('form', { name: 'Plan settings' }))

    expect(onApply).not.toHaveBeenCalled()
  })
})

describe('a number that is not allowed', () => {
  it.each(['1', '41', '0', '7.5', 'many', '-4'])('%j shows a message and cannot be sent', (text) => {
    const { onApply } = setup()
    type(text)

    expect(screen.getByRole('alert').textContent).toBe(
      'Enter a whole number from 2 to 40, or leave it empty.',
    )
    expect(hours().getAttribute('aria-invalid')).toBe('true')
    expect(disabled(update())).toBe(true)

    fireEvent.submit(screen.getByRole('form', { name: 'Plan settings' }))
    expect(onApply).not.toHaveBeenCalled()
  })

  it('cannot be sent even when free only was changed too', () => {
    const { onApply } = setup()
    type('99')
    fireEvent.click(toggle())
    fireEvent.click(update())

    expect(onApply).not.toHaveBeenCalled()
  })

  it('clears the message when the number is fixed', () => {
    setup()
    type('99')
    type('9')

    expect(screen.queryByRole('alert')).toBeNull()
    expect(hours().getAttribute('aria-invalid')).toBe('false')
  })
})

describe('while a plan is being built', () => {
  it('locks the box, the switch and the button', () => {
    setup(NONE, true)

    expect(disabled(hours())).toBe(true)
    expect(disabled(toggle())).toBe(true)
    expect(disabled(update())).toBe(true)
    expect(update().textContent).toBe('Updating…')
  })

  it('does not send while busy', () => {
    const onApply = vi.fn()
    const { rerender } = render(<PlanSettings applied={NONE} busy={false} onApply={onApply} />)
    type('10')
    rerender(<PlanSettings applied={NONE} busy={true} onApply={onApply} />)
    fireEvent.submit(screen.getByRole('form', { name: 'Plan settings' }))

    expect(onApply).not.toHaveBeenCalled()
  })

  it('keeps what was typed when the plan comes back', () => {
    const onApply = vi.fn()
    const { rerender } = render(<PlanSettings applied={NONE} busy={false} onApply={onApply} />)
    type('10')
    rerender(<PlanSettings applied={NONE} busy={true} onApply={onApply} />)
    rerender(<PlanSettings applied={{ hours: 10, freeOnly: true }} busy={false} onApply={onApply} />)

    expect(hours().value).toBe('10')
    expect(disabled(update())).toBe(true) // it is what the plan was made with
  })
})