import type { InterviewFeedback } from '../services/api'

/** One thing an interview was scored on, as the feedback screen shows it. */
export interface FeedbackDimension {
  key: string
  /** For a list. */
  label: string
  /** For the axis of the chart. */
  short: string
}

/**
 * The four things every interview was scored on before rubrics (Phase 9, task 6). They
 * are what the feedback screen shows when the feedback says nothing else: feedback saved
 * before rubrics, and an interview from before set-ups.
 */
export const LEGACY_DIMENSIONS: readonly FeedbackDimension[] = [
  { key: 'communication', label: 'Communication', short: 'Comm.' },
  { key: 'technical_knowledge', label: 'Technical knowledge', short: 'Technical' },
  { key: 'problem_solving', label: 'Problem solving', short: 'Problem solving' },
  { key: 'confidence', label: 'Confidence', short: 'Confidence' },
]

/** The four fixed dimensions as new objects, so nothing that changes one can change them for the next page. */
function legacy(): FeedbackDimension[] {
  return LEGACY_DIMENSIONS.map((d) => ({ ...d }))
}

function text(value: unknown): string {
  return typeof value === 'string' ? value.trim() : ''
}

/**
 * What to show scores for: the dimensions of the rubric the interview was scored by, in
 * the server's order, or the four fixed ones when the feedback has no rubric (or one that
 * cannot be read). Never fewer than that: a screen with no axes is worse than the old one.
 *
 * A missing label falls back to the key, a missing short name to the label, and a key
 * that is repeated is shown once.
 */
export function dimensionsOf(feedback: Pick<InterviewFeedback, 'rubric'>): FeedbackDimension[] {
  const listed: unknown = feedback.rubric?.dimensions
  if (!Array.isArray(listed)) return legacy()

  const found: FeedbackDimension[] = []
  const seen = new Set<string>()
  for (const item of listed as Array<Record<string, unknown> | null>) {
    const key = text(item?.key)
    if (key === '' || seen.has(key)) continue
    seen.add(key)
    const label = text(item?.label) || key
    found.push({ key, label, short: text(item?.short) || label })
  }
  return found.length > 0 ? found : legacy()
}