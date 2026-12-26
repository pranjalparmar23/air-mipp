import { useEffect, useRef, type KeyboardEvent, type RefObject } from 'react'

/**
 * The keyboard behaviour of a modal dialog (Phase 9, task 13), the same as the consent
 * dialog's (voice/ConsentDialog.tsx):
 *
 *   const modal = useModalFocus({ onEscape: onClose, locked: saving })
 *   <div role="dialog" aria-modal="true" aria-labelledby={titleId} {...modal}>
 *
 * - Focus moves into the dialog when it opens and goes back to where it was when it goes.
 * - Tab and Shift+Tab go round inside it; focus that strays outside is pulled back in.
 * - Escape calls `onEscape`, unless `locked` (a request is waiting) or something else
 *   already used the key.
 * - The page behind stops scrolling while it is open.
 *
 * Mount the dialog only while it is open: the handling starts when it appears and ends
 * when it goes.
 */

const FOCUSABLE = 'button, [href], input, select, textarea, [tabindex]:not([tabindex="-1"])'

export interface ModalFocusOptions {
  /** Called when Escape is pressed. */
  onEscape: () => void
  /** True while a request is waiting: Escape then does nothing. */
  locked?: boolean
}

export interface ModalFocusProps {
  ref: RefObject<HTMLDivElement>
  tabIndex: -1
  onKeyDown: (event: KeyboardEvent<HTMLDivElement>) => void
}

function focusableIn(root: HTMLElement | null): HTMLElement[] {
  if (!root) return []
  return Array.from(root.querySelectorAll<HTMLElement>(FOCUSABLE)).filter(
    (el) => !(el as HTMLButtonElement).disabled,
  )
}

export function useModalFocus({ onEscape, locked = false }: ModalFocusOptions): ModalFocusProps {
  const ref = useRef<HTMLDivElement>(null)

  // Come in: remember where focus was, move it into the dialog, keep it there and stop the
  // page behind from scrolling. Go out: undo all of it, stopping the pull-back first, or it
  // would take the focus that is being given back to the page.
  useEffect(() => {
    const opener = document.activeElement instanceof HTMLElement ? document.activeElement : null
    const overflow = document.body.style.overflow
    document.body.style.overflow = 'hidden'

    const pullBack = (event: FocusEvent) => {
      const dialog = ref.current
      if (dialog && event.target instanceof Node && !dialog.contains(event.target)) dialog.focus()
    }
    document.addEventListener('focusin', pullBack)
    ref.current?.focus()

    return () => {
      document.removeEventListener('focusin', pullBack)
      document.body.style.overflow = overflow
      if (opener && opener !== document.body && document.contains(opener)) opener.focus()
    }
  }, [])

  useEffect(() => {
    const onKey = (event: globalThis.KeyboardEvent) => {
      if (event.key !== 'Escape' || event.defaultPrevented || locked) return
      onEscape()
    }
    document.addEventListener('keydown', onKey)
    return () => document.removeEventListener('keydown', onKey)
  }, [locked, onEscape])

  // Tab goes round inside the dialog instead of out to the page.
  const onKeyDown = (event: KeyboardEvent<HTMLDivElement>) => {
    if (event.key !== 'Tab') return
    const items = focusableIn(ref.current)
    if (items.length === 0) {
      event.preventDefault()
      return
    }
    const first = items[0]!
    const last = items[items.length - 1]!
    const active = document.activeElement
    if (event.shiftKey && (active === first || active === ref.current)) {
      event.preventDefault()
      last.focus()
    } else if (!event.shiftKey && active === last) {
      event.preventDefault()
      first.focus()
    }
  }

  return { ref, tabIndex: -1, onKeyDown }
}
