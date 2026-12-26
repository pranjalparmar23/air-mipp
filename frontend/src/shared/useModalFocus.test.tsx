// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { useState } from 'react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { useModalFocus } from './useModalFocus'

afterEach(() => {
  cleanup()
  document.body.style.overflow = ''
})

function Dialog({ onEscape, locked = false }: { onEscape: () => void; locked?: boolean }) {
  const modal = useModalFocus({ onEscape, locked })
  return (
    <div role="dialog" aria-label="Test dialog" {...modal}>
      <button>First</button>
      <button disabled>Skipped</button>
      <input aria-label="Middle" />
      <button>Last</button>
    </div>
  )
}

function Page({ onEscape = () => {} }: { onEscape?: () => void }) {
  const [open, setOpen] = useState(false)
  return (
    <div>
      <button onClick={() => setOpen(true)}>Open</button>
      <button>Behind</button>
      {open && (
        <Dialog
          onEscape={() => {
            onEscape()
            setOpen(false)
          }}
        />
      )}
    </div>
  )
}

function openDialog() {
  const opener = screen.getByRole('button', { name: 'Open' })
  opener.focus()
  fireEvent.click(opener)
  return { opener, dialog: screen.getByRole('dialog') }
}

describe('useModalFocus', () => {
  it('moves focus into the dialog when it opens', () => {
    render(<Page />)
    const { dialog } = openDialog()

    expect(document.activeElement).toBe(dialog)
  })

  it('stops the page behind from scrolling, and lets it scroll again afterwards', () => {
    render(<Page />)
    document.body.style.overflow = 'auto'

    openDialog()
    expect(document.body.style.overflow).toBe('hidden')

    fireEvent.keyDown(document.activeElement!, { key: 'Escape' })
    expect(document.body.style.overflow).toBe('auto')
  })

  it('takes Tab from the last control round to the first, and skips disabled ones', () => {
    render(<Page />)
    openDialog()
    const last = screen.getByRole('button', { name: 'Last' })
    last.focus()

    const notPrevented = fireEvent.keyDown(last, { key: 'Tab' })

    expect(notPrevented).toBe(false)
    expect(document.activeElement).toBe(screen.getByRole('button', { name: 'First' }))
  })

  it('takes Shift+Tab from the first control, or from the dialog itself, round to the last', () => {
    render(<Page />)
    const { dialog } = openDialog()
    const first = screen.getByRole('button', { name: 'First' })
    const last = screen.getByRole('button', { name: 'Last' })

    first.focus()
    fireEvent.keyDown(first, { key: 'Tab', shiftKey: true })
    expect(document.activeElement).toBe(last)

    dialog.focus()
    fireEvent.keyDown(dialog, { key: 'Tab', shiftKey: true })
    expect(document.activeElement).toBe(last)
  })

  it('leaves Tab alone between the controls', () => {
    render(<Page />)
    openDialog()
    const first = screen.getByRole('button', { name: 'First' })
    first.focus()

    const notPrevented = fireEvent.keyDown(first, { key: 'Tab' })

    expect(notPrevented).toBe(true)
  })

  it('pulls back focus that strays outside', () => {
    render(<Page />)
    const { dialog } = openDialog()

    screen.getByRole('button', { name: 'Behind' }).focus()

    expect(document.activeElement).toBe(dialog)
  })

  it('closes on Escape and gives focus back to what opened it', () => {
    const onEscape = vi.fn()
    render(<Page onEscape={onEscape} />)
    const { opener } = openDialog()

    fireEvent.keyDown(document.activeElement!, { key: 'Escape' })

    expect(onEscape).toHaveBeenCalledTimes(1)
    expect(screen.queryByRole('dialog')).toBeNull()
    expect(document.activeElement).toBe(opener)
  })

  it('ignores other keys', () => {
    const onEscape = vi.fn()
    render(<Dialog onEscape={onEscape} />)

    fireEvent.keyDown(document.activeElement!, { key: 'Enter' })
    fireEvent.keyDown(document.activeElement!, { key: 'a' })

    expect(onEscape).not.toHaveBeenCalled()
  })

  it('ignores Escape while a request is waiting', () => {
    const onEscape = vi.fn()
    render(<Dialog onEscape={onEscape} locked />)

    fireEvent.keyDown(document.activeElement!, { key: 'Escape' })

    expect(onEscape).not.toHaveBeenCalled()
  })

  it('ignores an Escape that something inside already used', () => {
    const onEscape = vi.fn()
    render(<Dialog onEscape={onEscape} />)
    const input = screen.getByLabelText('Middle')
    input.addEventListener('keydown', (e) => e.preventDefault())

    fireEvent.keyDown(input, { key: 'Escape' })

    expect(onEscape).not.toHaveBeenCalled()
  })

  it('stops pulling focus back once it has gone', () => {
    render(<Page />)
    openDialog()
    fireEvent.keyDown(document.activeElement!, { key: 'Escape' })

    const behind = screen.getByRole('button', { name: 'Behind' })
    behind.focus()

    expect(document.activeElement).toBe(behind)
  })

  it('takes away its own listeners when it goes', () => {
    const add = vi.spyOn(document, 'addEventListener')
    const remove = vi.spyOn(document, 'removeEventListener')
    const { unmount } = render(<Dialog onEscape={() => {}} />)
    const added = add.mock.calls.map((c) => c[0]).sort()

    unmount()

    expect(added).toEqual(['focusin', 'keydown'])
    expect(remove.mock.calls.map((c) => c[0]).sort()).toEqual(added)
    vi.restoreAllMocks()
  })

  it('keeps Tab inside when nothing in the dialog can be focused', () => {
    function Empty() {
      const modal = useModalFocus({ onEscape: () => {} })
      return (
        <div role="dialog" aria-label="Empty" {...modal}>
          <button disabled>Nothing</button>
        </div>
      )
    }
    render(<Empty />)

    const notPrevented = fireEvent.keyDown(screen.getByRole('dialog'), { key: 'Tab' })

    expect(notPrevented).toBe(false)
  })
})
