// A guard for the size of text on the candidate flows (Phase 9, task 13, step 5).
//
// A person who makes their browser's text bigger (WCAG 1.4.4, up to 200 %) changes the root
// font size. Text sized in pixels stays where it was, and the smallest text in the app, the
// capital-letter labels, was the text most in need of the change. So text is sized in rem, and
// the smallest size is 0.6875 rem (11 pixels at the usual size). This test reads the source of
// the sign-in, register, dashboard, resume, profile, analysis, plan, setup and picker screens
// and fails on a size in pixels or points, and on one that is too small.

import { describe, expect, it } from 'vitest'
import { SCREEN_FILES } from './screensFixture'

const FILES = SCREEN_FILES

/** The smallest text the app shows, in rem. 0.6875 rem is 11 pixels at the usual size. */
export const SMALLEST_REM = 0.6875

// ── The scan ──────────────────────────────────────────────────────────────────

/** Every size of text in a file that does not follow the person's choice of text size, or is too small. */
export function findProblems(text: string): string[] {
  const problems: string[] = []
  for (const [size] of text.matchAll(/text-\[[\d.]+(px|pt)\]/g)) {
    problems.push(`${size} is a fixed size: it does not follow the text size the person chose`)
  }
  for (const [size, number] of text.matchAll(/text-\[([\d.]+)rem\]/g)) {
    if (Number(number) < SMALLEST_REM) problems.push(`${size} is smaller than ${SMALLEST_REM}rem`)
  }
  // In a style, a bare number is pixels.
  for (const [size] of text.matchAll(/fontSize:\s*(?:['"`][\d.]+(?:px|pt)['"`]|[\d.]+\s*[,}])/g)) {
    problems.push(`${size} is a fixed size: it does not follow the text size the person chose`)
  }
  return problems
}

// ── The screens ───────────────────────────────────────────────────────────────

describe('the size of text on the candidate screens', () => {
  it('are found', () => {
    expect(FILES).toHaveLength(10)
  })

  it.each(FILES)('follows the text size the person chose, and is not too small: $name', ({ text }) => {
    expect(findProblems(text)).toEqual([])
  })

  it('keeps the capital-letter labels, now in rem', () => {
    const labels = FILES.reduce((n, { text }) => n + (text.match(/text-\[0\.6875rem\]/g) ?? []).length, 0)
    expect(labels).toBeGreaterThan(20)
  })
})

// ── The scan itself ───────────────────────────────────────────────────────────

describe('the scan', () => {
  it('passes the sizes of the scale, and a size in rem that is big enough', () => {
    expect(findProblems('<p className="text-xs text-sm text-2xl text-[0.6875rem] text-[8rem]" />')).toEqual([])
  })

  it('does not take a colour for a size', () => {
    expect(findProblems('<p className="text-[#8996AD] text-[#7CFFC4]/50" />')).toEqual([])
  })

  it('flags a size in pixels or points', () => {
    expect(findProblems('<p className="text-[10px]" />')).toEqual([
      'text-[10px] is a fixed size: it does not follow the text size the person chose',
    ])
    expect(findProblems('<p className="text-[9px] text-[12pt]" />')).toHaveLength(2)
    expect(findProblems('<p className="text-[10.5px]" />')).toHaveLength(1)
  })

  it('flags a size in rem that is too small', () => {
    expect(findProblems('<p className="text-[0.625rem]" />')).toEqual(['text-[0.625rem] is smaller than 0.6875rem'])
    expect(findProblems('<p className="text-[0.6875rem]" />')).toEqual([])
  })

  it('flags a size set in a style', () => {
    expect(findProblems("<p style={{ fontSize: '10px' }} />")).toHaveLength(1)
    expect(findProblems('<p style={{ fontSize: 12 }} />')).toHaveLength(1)
    expect(findProblems('<p style={{ fontSize: "1.25rem" }} />')).toEqual([])
  })
})
