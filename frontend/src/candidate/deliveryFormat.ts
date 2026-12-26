/**
 * What the feedback screen says about how spoken answers were delivered (Phase 8,
 * task 11). Pure functions: the report from `/feedback` goes in, sentences come out, so
 * every line can be tested without a browser.
 *
 * - `readReport` checks the report first. It comes from the network, so nothing about
 *   it is trusted: a report that cannot be used gives null (the card is not shown), and
 *   a single bad answer inside it is left out.
 * - `describePace`, `describeFillers` and `describePauses` give the headline of each
 *   number and, where there is one, a line under it.
 * - `describeScope` says which answers the numbers are from, `describeAnswer` gives the
 *   one-line summary of one answer.
 *
 * The words are neutral on purpose: no "good", "too fast" or colour. The limits for
 * those are calibrated on real recordings in Task 16, and until then a number is a
 * number. Filler counts are "at least" because speech recognition often leaves out
 * "um" and "uh". See docs/architecture/voice.md ("Delivery metrics").
 */

import type { DeliveryAnswer, DeliveryNumbers, DeliveryReport } from '../services/api'
import { t } from '../i18n'

// ── Fixed sentences ───────────────────────────────────────────────────────────
// Functions, not constants: the sentence is read each time, in the language in use.

export const notScored = () => t('delivery.notScored')

/** A rough guide, not a limit. Said once under the pace. */
export const paceHint = () => t('delivery.paceHint')

export const paceTooShort = () => t('delivery.paceTooShort')
export const paceTooShortWhy = () => t('delivery.paceTooShortWhy')

/** Must stay in step with LONG_PAUSE_SECONDS in backend delivery_metrics.py. */
export const pauseRule = () => t('delivery.pauseRule')

export const fillersLowerBound = () => t('delivery.fillersLowerBound')

export const methodNote = () => t('delivery.methodNote')

// ── Checking the report ───────────────────────────────────────────────────────

/** The most filler names kept for one answer, and the longest name shown. */
const MAX_FILLER_NAMES = 12
const MAX_FILLER_NAME_LENGTH = 30

const isRecord = (value: unknown): value is Record<string, unknown> =>
  typeof value === 'object' && value !== null && !Array.isArray(value)

const isCount = (value: unknown): value is number =>
  typeof value === 'number' && Number.isInteger(value) && value >= 0

const isSeconds = (value: unknown): value is number =>
  typeof value === 'number' && Number.isFinite(value) && value >= 0

function readFillers(value: unknown): Record<string, number> | null {
  if (!isRecord(value)) return null
  const fillers: Record<string, number> = {}
  for (const [name, count] of Object.entries(value)) {
    if (!isCount(count)) return null
    if (count === 0 || name.trim() === '' || name.length > MAX_FILLER_NAME_LENGTH) continue
    if (Object.keys(fillers).length >= MAX_FILLER_NAMES) break
    fillers[name] = count
  }
  return fillers
}

/** The numbers of one answer or of all of them, or null if they cannot be used. */
function readNumbers(value: unknown): DeliveryNumbers | null {
  if (!isRecord(value)) return null
  const { words, speaking_seconds, pace_wpm, filler_count, filler_per_100 } = value
  const { long_pauses, longest_pause_seconds } = value
  const fillers = readFillers(value.fillers)
  if (!isCount(words) || !isSeconds(speaking_seconds) || fillers === null) return null
  if (!isCount(filler_count) || !isCount(long_pauses)) return null
  if (pace_wpm !== null && !(isSeconds(pace_wpm) && pace_wpm > 0)) return null
  if (filler_per_100 !== null && !isSeconds(filler_per_100)) return null
  if (longest_pause_seconds !== null && !isSeconds(longest_pause_seconds)) return null
  return {
    words,
    speaking_seconds,
    pace_wpm,
    fillers,
    filler_count,
    filler_per_100,
    long_pauses,
    longest_pause_seconds,
  }
}

/**
 * The report from `/feedback`, checked, or null when there is nothing to show: no
 * report, a report that is not in the shape the screen knows, no spoken answer, or no
 * words in the spoken answers. An answer inside it that cannot be read is left out, and
 * the rest are kept in order, one for each answer number.
 */
export function readReport(raw: unknown): DeliveryReport | null {
  if (!isRecord(raw)) return null
  const { answers_spoken, answers_total, per_answer } = raw
  if (!isCount(answers_spoken) || answers_spoken < 1) return null
  if (!isCount(answers_total)) return null
  const overall = readNumbers(raw.overall)
  if (overall === null || overall.words < 1) return null

  const seen = new Set<number>()
  const answers: DeliveryAnswer[] = []
  for (const item of Array.isArray(per_answer) ? per_answer : []) {
    const numbers = readNumbers(item)
    const answer = isRecord(item) ? item.answer : undefined
    if (numbers === null || !isCount(answer) || answer < 1 || seen.has(answer)) continue
    seen.add(answer)
    answers.push({ ...numbers, answer })
  }
  answers.sort((a, b) => a.answer - b.answer)

  return {
    answers_spoken,
    // The total can never be smaller than the answers that were spoken.
    answers_total: Math.max(answers_total, answers_spoken),
    overall,
    per_answer: answers,
  }
}

// ── Words for the numbers ─────────────────────────────────────────────────────

export type Described = {
  /** The main line of a tile. */
  headline: string
  /** A line under it, when there is something to add. */
  detail: string | null
}

/** 3.2 -> "3.2", 2 -> "2", 14.6 -> "15": a number of seconds or a rate, short to read. */
function shortNumber(value: number): string {
  if (value >= 10) return String(Math.round(value))
  return String(Math.round(value * 10) / 10)
}

export function formatSeconds(seconds: number): string {
  const text = shortNumber(seconds)
  return t('delivery.seconds', { count: Number(text), text })
}

export function describePace(numbers: DeliveryNumbers): Described {
  if (numbers.pace_wpm === null) {
    return { headline: paceTooShort(), detail: paceTooShortWhy() }
  }
  return { headline: t('delivery.wordsAMinute', { pace: numbers.pace_wpm }), detail: paceHint() }
}

/** The filler names with their counts, most often said first: "um ×4, you know ×2". */
export function fillerList(fillers: Record<string, number>, limit = 3): string | null {
  const ordered = Object.entries(fillers)
    .filter(([, count]) => count > 0)
    .sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0]))
  if (ordered.length === 0) return null
  const shown = ordered.slice(0, limit).map(([name, count]) => `${name} ×${count}`)
  const more = ordered.length - shown.length
  return more > 0 ? t('delivery.fillerListMore', { list: shown.join(', '), count: more }) : shown.join(', ')
}

export function describeFillers(numbers: DeliveryNumbers): Described {
  if (numbers.filler_count === 0) return { headline: t('delivery.noneHeard'), detail: null }
  const rate =
    numbers.filler_per_100 !== null
      ? t('delivery.per100Words', { value: shortNumber(numbers.filler_per_100) })
      : null
  const list = fillerList(numbers.fillers)
  let detail: string | null = null
  if (rate !== null && list !== null) detail = t('delivery.fillerDetail', { rate, list })
  else detail = rate ?? list
  return { headline: t('delivery.atLeast', { count: numbers.filler_count }), detail }
}

export function describePauses(numbers: DeliveryNumbers): Described {
  const count = numbers.long_pauses
  if (count === 0) return { headline: t('delivery.noLongPauses'), detail: null }
  const longest = numbers.longest_pause_seconds
  return {
    headline: t('delivery.longPauses', { count }),
    detail:
      longest === null
        ? null
        : t(count === 1 ? 'delivery.longestOne' : 'delivery.longestMany', {
            time: formatSeconds(longest),
          }),
  }
}

/** Which answers the numbers are from. */
export function describeScope(report: DeliveryReport): string {
  const { answers_spoken: spoken, answers_total: total } = report
  if (total === 1) return t('delivery.scopeOne')
  if (spoken === total) return t('delivery.scopeAll', { total })
  return t('delivery.scopeSome', { spoken, total })
}

export function answerLabel(answer: DeliveryAnswer): string {
  return t('delivery.answerNumber', { number: answer.answer })
}

/** One answer in one line: "142 words a minute · at least 3 fillers · 1 long pause". */
export function describeAnswer(numbers: DeliveryNumbers): string {
  const pace =
    numbers.pace_wpm === null
      ? t('delivery.paceTooShortShort')
      : t('delivery.wordsAMinute', { pace: numbers.pace_wpm })
  const fillers =
    numbers.filler_count === 0
      ? t('delivery.noFillersHeard')
      : t('delivery.fillersAtLeast', { count: numbers.filler_count })
  const pauses =
    numbers.long_pauses === 0
      ? t('delivery.noLongPausesShort')
      : t('delivery.longPauses', { count: numbers.long_pauses })
  return t('delivery.answerLine', { pace, fillers, pauses })
}
