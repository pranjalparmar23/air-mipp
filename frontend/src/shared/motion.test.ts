// A guard for motion on the candidate flows (Phase 9, task 13, step 5).
//
// Something that moves on its own, or when it is pressed, can make a person with a vestibular
// disorder ill (WCAG 2.3.3), and a person can ask their system for less of it. A spinner uses
// SPIN, a placeholder that pulses uses PULSE (shared/a11y.ts), and a thing that slides or grows
// carries `motion-reduce:transition-none`. This test reads the source of the sign-in, register,
// dashboard, resume, profile, analysis, plan, setup and picker screens and fails on one that
// does not.
//
// A change of colour on hover or focus is not movement and needs nothing.

import { describe, expect, it } from 'vitest'
import { SCREEN_FILES, stringAround } from './screensFixture'

const FILES = SCREEN_FILES

// ── The scan ──────────────────────────────────────────────────────────────────

/** An animation that runs without being asked, and what the reduced-motion version of it is. */
const RULES = [
  { moves: /animate-(spin|pulse|ping|bounce)/g, stills: 'motion-reduce:animate-none', says: 'animates' },
  { moves: /transition-(all|transform)/g, stills: 'motion-reduce:transition-none', says: 'slides or grows' },
]

/** Everything in a file that moves and does not stand still when less motion was asked for. */
export function findProblems(text: string): string[] {
  const problems: string[] = []
  for (const { moves, stills, says } of RULES) {
    for (const match of text.matchAll(moves)) {
      if (!stringAround(text, match.index!).includes(stills)) {
        problems.push(`"${match[0]}" ${says} but has no ${stills}`)
      }
    }
  }
  return problems
}

// ── The screens ───────────────────────────────────────────────────────────────

describe('the motion of the candidate screens', () => {
  it('are found', () => {
    expect(FILES).toHaveLength(10)
  })

  it.each(FILES)('stands still when less motion was asked for: $name', ({ text }) => {
    expect(findProblems(text)).toEqual([])
  })

  it('uses the shared spinner, which stands still, wherever a screen shows one', () => {
    const spinners = FILES.filter(({ text }) => text.includes('<Loader2')).map(({ name }) => name)
    expect(spinners.length).toBeGreaterThan(5)
    for (const { name, text } of FILES.filter(({ name }) => spinners.includes(name))) {
      for (const tag of text.match(/<Loader2[^>]*>/g) ?? []) {
        expect(tag, `${name}: ${tag}`).toContain('SPIN')
      }
    }
  })
})

// ── The scan itself ───────────────────────────────────────────────────────────

describe('the scan', () => {
  it('passes an animation that stands still, and one made by the shared constants', () => {
    expect(findProblems('<p className="animate-spin motion-reduce:animate-none" />')).toEqual([])
    expect(findProblems('<Loader2 className={SPIN} />')).toEqual([])
    expect(findProblems('<i className={`h-4 ${PULSE}`} />')).toEqual([])
  })

  it('flags a spinner, a pulse, a ping and a bounce that do not stand still', () => {
    for (const name of ['spin', 'pulse', 'ping', 'bounce']) {
      expect(findProblems(`<i className="h-4 animate-${name}" />`)).toEqual([
        `"animate-${name}" animates but has no motion-reduce:animate-none`,
      ])
    }
  })

  it('flags a slide that does not stand still, and takes the fix from the same list of classes only', () => {
    expect(findProblems('<i className="transition-all" />')).toEqual([
      '"transition-all" slides or grows but has no motion-reduce:transition-none',
    ])
    expect(findProblems('<i className="transition-transform duration-200" />')).toHaveLength(1)
    expect(findProblems('<i className="transition-all motion-reduce:transition-none" />')).toEqual([])
    // The fix in the next element does not count for this one.
    expect(findProblems('<a className="animate-spin" /><b className="motion-reduce:animate-none" />')).toHaveLength(1)
  })

  it('does not ask for a change of colour to stand still', () => {
    expect(findProblems('<a className="transition-colors hover:text-white transition" />')).toEqual([])
  })

  it('reads a template string with a fix beside the animation', () => {
    expect(findProblems('<i className={`absolute transition-all motion-reduce:transition-none ${on ? "a" : "b"}`} />')).toEqual([])
  })
})
