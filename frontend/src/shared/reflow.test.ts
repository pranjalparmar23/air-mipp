// A guard for the layout of the candidate flows (Phase 9, task 13, step 5).
//
// At 320 pixels wide, which is what a page is at 400 % zoom (WCAG 1.4.10), and with the text
// spaced out the way a person with low vision may set it (1.4.12), nothing may be cut off and
// nothing may need a sideways scroll. A browser test found two kinds of fault in the screens:
// a name cut short with "…" (truncate) where the whole name matters, and a row of buttons that
// did not wrap. This test reads the source of the sign-in, register, dashboard, resume, profile,
// analysis, plan, setup and picker screens and fails on both. What a browser measures (the page
// is no wider than the screen, nothing is clipped) is in docs/architecture/universal-interviews.md.

import { describe, expect, it } from 'vitest'
import { SCREEN_FILES, stringAround } from './screensFixture'

// ── The scan ──────────────────────────────────────────────────────────────────

/** Ways to cut text short, which lose what the person came to read. A long name wraps instead. */
const CUTS = /\b(truncate|text-ellipsis|line-clamp-\d+|whitespace-nowrap)\b/g

/** The classes of every place a row sits on the edge of the screen, for them to wrap. */
const EDGES = [
  { find: /fixed bottom-0/g, says: 'a bar fixed to the bottom of the screen' },
  { find: /<nav className="/g, says: 'a bar at the top of the screen' },
]

/** Everything in a file that is cut short, or that is a row at the edge that cannot wrap. */
export function findProblems(text: string): string[] {
  const problems: string[] = []
  for (const match of text.matchAll(CUTS)) problems.push(`"${match[0]}" cuts text short`)
  for (const { find, says } of EDGES) {
    for (const match of text.matchAll(find)) {
      const classes = stringAround(text, match.index! + match[0].length)
      if (!/\bflex-wrap\b/.test(classes)) problems.push(`${says} cannot wrap`)
    }
  }
  return problems
}

/** How many places of each kind a file has. */
function count(text: string, find: RegExp): number {
  return [...text.matchAll(find)].length
}

// ── The screens ───────────────────────────────────────────────────────────────

describe('the layout of the candidate screens', () => {
  it('are found', () => {
    expect(SCREEN_FILES).toHaveLength(10)
  })

  it.each(SCREEN_FILES)('cuts nothing short and lets the rows at the edge wrap: $name', ({ text }) => {
    expect(findProblems(text)).toEqual([])
  })

  it('has the bars the scan is meant to find: two fixed at the bottom and three at the top', () => {
    const all = SCREEN_FILES.map(({ text }) => text).join('\n')
    expect(count(all, /fixed bottom-0/g)).toBe(2)
    expect(count(all, /<nav className="/g)).toBe(3)
  })

  it('lets a dialog taller than the screen scroll, so the end of it can be reached', () => {
    for (const name of ['candidate/ResumeUpload.tsx', 'candidate/ProfileFormModal.tsx']) {
      const { text } = SCREEN_FILES.find((file) => file.name === name)!
      expect(text, name).toMatch(/max-h-\[92vh\] overflow-y-auto/)
    }
  })

  it('lets the two role buttons of the register page stack when there is no room side by side', () => {
    const { text } = SCREEN_FILES.find((file) => file.name === 'auth/Register.tsx')!
    expect(text).toContain('grid-cols-[repeat(auto-fit,minmax(9rem,1fr))]')
    expect(text).not.toContain('grid-cols-2')
  })

  it('lets the buttons beside the heading of a column of the dashboard wrap', () => {
    const { text } = SCREEN_FILES.find((file) => file.name === 'candidate/Dashboard.tsx')!
    expect(text).toContain('flex flex-wrap items-center gap-x-4 gap-y-1')
  })

  it('wraps the names of a resume, a role and a file, which can be long', () => {
    const named = (name: string, find: string) => SCREEN_FILES.find((file) => file.name === name)!.text.includes(find)
    expect(named('candidate/Dashboard.tsx', 'font-medium text-[#E7ECF3] break-words')).toBe(true)
    expect(named('candidate/ResumeUpload.tsx', 'text-[#E7ECF3] break-words')).toBe(true)
    expect(named('candidate/InterviewSetup.tsx', 'break-words text-sm')).toBe(true)
  })
})

// ── The scan itself ───────────────────────────────────────────────────────────

describe('the scan', () => {
  it('passes a name that wraps and a bar that wraps', () => {
    expect(findProblems('<p className="text-sm break-words">x</p>')).toEqual([])
    expect(findProblems('<div className="fixed bottom-0 inset-x-0 flex flex-wrap items-center" />')).toEqual([])
    expect(findProblems('<nav className="flex flex-wrap justify-between">')).toEqual([])
  })

  it('flags text that is cut short', () => {
    expect(findProblems('<p className="truncate">x</p>')).toEqual(['"truncate" cuts text short'])
    expect(findProblems('<p className="text-ellipsis whitespace-nowrap line-clamp-2">x</p>')).toHaveLength(3)
  })

  it('does not take a word that contains one of them for it', () => {
    expect(findProblems('<p className="untruncated">x</p>')).toEqual([])
  })

  it('flags a bar that cannot wrap, at the bottom and at the top', () => {
    expect(findProblems('<div className="fixed bottom-0 inset-x-0 flex items-center" />')).toEqual([
      'a bar fixed to the bottom of the screen cannot wrap',
    ])
    expect(findProblems('<nav className="flex items-center justify-between">')).toEqual([
      'a bar at the top of the screen cannot wrap',
    ])
  })

  it('looks for the wrap in the classes of the same element only', () => {
    expect(findProblems('<nav className="flex"><div className="flex-wrap">')).toHaveLength(1)
  })
})
