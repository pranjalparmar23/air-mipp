import type {
  InterviewOptions,
  InterviewStartChoices,
  InterviewTypeOption,
} from '../services/api'

/**
 * The rules of the interview set-up screen that need no screen (Phase 9, task 8).
 * Kept apart so they can be tried on their own.
 */

/** What the candidate has chosen. `null` means "not chosen": the server fills it in. */
export interface SetupChoices {
  familyId: string | null
  levelId: string | null
  typeId: string | null
  /** Set only when the candidate moved the slider; null means "the type's own number". */
  questions: number | null
  /** Set only when the server offers more than one language and one was picked. */
  language: string | null
  voice: boolean
}

export const NO_CHOICES: SetupChoices = {
  familyId: null,
  levelId: null,
  typeId: null,
  questions: null,
  language: null,
  voice: false,
}

/**
 * Whether a type is a good fit for what has been chosen so far. This is advice and
 * nothing else: every type can be chosen with every family and level. It is true only
 * when something has been chosen and everything that has been chosen is on the type's
 * lists.
 */
export function isRecommended(
  type: InterviewTypeOption,
  familyId: string | null,
  levelId: string | null,
): boolean {
  if (familyId === null && levelId === null) return false
  const familyFits = familyId === null || type.recommended_families.includes(familyId)
  const levelFits = levelId === null || type.recommended_levels.includes(levelId)
  return familyFits && levelFits
}

/** The number of questions to ask: the candidate's, kept inside the type's range. */
export function questionCount(type: InterviewTypeOption, chosen: number | null): number {
  const { minimum, default: usual, maximum } = type.questions
  if (chosen === null || !Number.isFinite(chosen)) return usual
  return Math.min(maximum, Math.max(minimum, Math.round(chosen)))
}

/**
 * About how long the interview takes, in minutes, to the nearest five and never under
 * five. A type's `minutes` is for its usual number of questions, so more or fewer
 * questions take proportionally more or less. With no type chosen it is the server's
 * figure for the default interview.
 */
export function estimateMinutes(
  type: InterviewTypeOption | null,
  count: number,
  defaultMinutes: number,
): number {
  const raw =
    type === null
      ? defaultMinutes
      : type.questions.default > 0
        ? (type.minutes * count) / type.questions.default
        : type.minutes
  return Math.max(5, Math.round(raw / 5) * 5)
}

/** The optional fields of the start request for these choices. Nothing chosen sends nothing. */
export function startChoices(
  options: InterviewOptions | null,
  chosen: SetupChoices,
): InterviewStartChoices {
  const type = options?.interview_types.find((t) => t.id === chosen.typeId) ?? null
  return {
    role_family: chosen.familyId,
    level: chosen.levelId,
    interview_type: type ? type.id : null,
    max_questions: type && chosen.questions !== null ? questionCount(type, chosen.questions) : null,
    language: chosen.language,
    voice: chosen.voice ? true : null,
  }
}