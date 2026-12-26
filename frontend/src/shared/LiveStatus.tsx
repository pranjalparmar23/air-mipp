// A line that screen readers hear and nobody sees (Phase 9, task 13, step 4: WCAG 4.1.3).
// A change on the screen that is not a move of focus, such as "Signing in…", reaches a screen
// reader only if it is said into a live region that was already on the page. So this is drawn
// all the time, empty when there is nothing to say, and the words are put into it as they come.

interface Props {
  /** What to say now. Empty says nothing. */
  message: string
}

export default function LiveStatus({ message }: Props) {
  return (
    <p role="status" className="sr-only">
      {message}
    </p>
  )
}
