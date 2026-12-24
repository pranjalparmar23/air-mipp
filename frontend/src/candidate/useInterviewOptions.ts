import { useCallback, useEffect, useRef, useState } from 'react'
import {
  candidateAPI,
  type InterviewOptions,
  type InterviewSuggestion,
  type SuggestedChoice,
} from '../services/api'

/**
 * The choices of the interview set-up and the suggestion for a typed role (Phase 9, task 8).
 * The screen holds no list of roles, levels or interview types of its own: it shows what
 * the server says it will accept.
 */

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
}

function hasIdAndLabel(item: unknown): boolean {
  return (
    isRecord(item) &&
    typeof item.id === 'string' &&
    item.id !== '' &&
    typeof item.label === 'string'
  )
}

function listOf(value: unknown): value is unknown[] {
  return Array.isArray(value) && value.every(hasIdAndLabel)
}

/**
 * The options as the screen can rely on them, or null when the answer is not usable (not
 * an object, a list missing or holding something that has no id and label, or nothing to
 * choose from). A screen built on a half answer would break in ways that are hard to see.
 */
export function readOptions(data: unknown): InterviewOptions | null {
  if (!isRecord(data)) return null
  const { families, levels, interview_types: types, languages, defaults } = data
  if (!listOf(families) || !listOf(levels) || !listOf(types) || !listOf(languages)) {
    return null
  }
  if (families.length === 0 || levels.length === 0 || types.length === 0) return null
  if (!isRecord(defaults)) return null
  const usableType = (item: unknown) =>
    isRecord(item) &&
    isRecord(item.questions) &&
    typeof item.questions.minimum === 'number' &&
    typeof item.questions.default === 'number' &&
    typeof item.questions.maximum === 'number' &&
    typeof item.minutes === 'number'
  if (!types.every(usableType)) return null
  return data as unknown as InterviewOptions
}

export interface UseInterviewOptions {
  options: InterviewOptions | null
  loading: boolean
  /** The call failed or the answer was not usable. `retry` asks again. */
  failed: boolean
  retry: () => void
}

/** Asks for the choices once when the screen opens, and again on `retry`. */
export function useInterviewOptions(): UseInterviewOptions {
  const [options, setOptions] = useState<InterviewOptions | null>(null)
  const [loading, setLoading] = useState(true)
  const [failed, setFailed] = useState(false)
  const [attempt, setAttempt] = useState(0)

  useEffect(() => {
    let current = true
    setLoading(true)
    setFailed(false)
    candidateAPI
      .getInterviewOptions()
      .then(({ data }) => {
        if (!current) return
        const read = readOptions(data)
        setOptions(read)
        setFailed(read === null)
      })
      .catch(() => {
        if (!current) return
        setOptions(null)
        setFailed(true)
      })
      .finally(() => {
        if (current) setLoading(false)
      })
    return () => {
      current = false
    }
  }, [attempt])

  const retry = useCallback(() => setAttempt((n) => n + 1), [])
  return { options, loading, failed, retry }
}

// ── The suggestion for a typed role ─────────────────────────────────────────

/** How long to wait after the last keystroke before asking. */
export const SUGGEST_DELAY_MS = 600
/** The shortest text worth asking about. */
export const SUGGEST_MIN_LENGTH = 3
/** How many answers to remember, so the same text is never asked twice. */
const REMEMBERED = 30

function usableChoice(value: unknown): SuggestedChoice | null {
  return isRecord(value) &&
    typeof value.id === 'string' &&
    value.id !== '' &&
    typeof value.label === 'string'
    ? { id: value.id, label: value.label }
    : null
}

/** A suggestion as the screen can rely on it: each part a choice with an id, or null. */
export function readSuggestion(data: unknown): InterviewSuggestion {
  const body = isRecord(data) ? data : {}
  return { role_family: usableChoice(body.role_family), level: usableChoice(body.level) }
}

/**
 * What the server thinks a typed role means, or null while there is nothing to show: the
 * text is too short, the person is still typing, the call is on its way, it failed, or the
 * server could not tell. It never shows an answer for text that is no longer in the box.
 *
 * The call is made after `delayMs` with no typing, once for each text (an answer is
 * remembered), and a call that is no longer wanted is cancelled. A failure is silent: the
 * suggestion is only advice, so the screen just does not offer one.
 */
export function useRoleSuggestion(
  role: string,
  options: { delayMs?: number; minLength?: number } = {},
): InterviewSuggestion | null {
  const { delayMs = SUGGEST_DELAY_MS, minLength = SUGGEST_MIN_LENGTH } = options
  const text = role.trim()
  const key = text.toLowerCase()
  const [, setAnswered] = useState(0)
  const remembered = useRef(new Map<string, InterviewSuggestion>())

  useEffect(() => {
    if (key.length < minLength || remembered.current.has(key)) return
    const controller = new AbortController()
    const timer = setTimeout(() => {
      candidateAPI
        .suggestInterview(text, controller.signal)
        .then(({ data }) => {
          if (controller.signal.aborted) return
          const value = readSuggestion(data)
          const memory = remembered.current
          if (memory.size >= REMEMBERED) memory.delete(memory.keys().next().value as string)
          memory.set(key, value)
          setAnswered((n) => n + 1)
        })
        .catch(() => {
          // Only advice: no suggestion is not an error worth showing.
        })
    }, delayMs)
    return () => {
      clearTimeout(timer)
      controller.abort()
    }
  }, [key, text, delayMs, minLength])

  return key.length < minLength ? null : (remembered.current.get(key) ?? null)
}