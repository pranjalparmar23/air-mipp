// The rules of the learning plan screen (Phase 9, task 9, step 5), kept out of the
// components so they can be tested without rendering: what a week's kind and a
// resource's type are called, what the hours box accepts, how many hours to show, and
// whether the settings differ from the plan on screen.
//
// The backend checks `kind` and `type` against fixed lists (see roadmap_agent.py), so an
// unknown value only arrives from an older server; it is shown as the plainest label.

import type { LearningPlanResponse } from '../services/api'
import { t } from '../i18n'

/** The hours-per-week range the backend accepts (a number outside it is a 422). */
export const MIN_HOURS_PER_WEEK = 2
export const MAX_HOURS_PER_WEEK = 40

// The labels are getters, so each is read in the language in use when it is asked for.
export const WEEK_KIND_LABELS: Readonly<Record<string, string>> = {
  get skill() {
    return t('plan.kinds.skill')
  },
  get tool() {
    return t('plan.kinds.tool')
  },
  get soft_skill() {
    return t('plan.kinds.softSkill')
  },
  get certification() {
    return t('plan.kinds.certification')
  },
  get domain_knowledge() {
    return t('plan.kinds.domainKnowledge')
  },
}

/** `resource` (the backend's catch-all) has no entry: it says nothing, so nothing is shown. */
export const RESOURCE_TYPE_LABELS: Readonly<Record<string, string>> = {
  get roadmap() {
    return t('plan.resourceTypes.roadmap')
  },
  get tutorial() {
    return t('plan.resourceTypes.tutorial')
  },
  get book() {
    return t('plan.resourceTypes.book')
  },
  get documentation() {
    return t('plan.resourceTypes.documentation')
  },
  get video() {
    return t('plan.resourceTypes.video')
  },
  get course() {
    return t('plan.resourceTypes.course')
  },
  get article() {
    return t('plan.resourceTypes.article')
  },
  get practice() {
    return t('plan.resourceTypes.practice')
  },
  get 'exam-guide'() {
    return t('plan.resourceTypes.examGuide')
  },
  get community() {
    return t('plan.resourceTypes.community')
  },
}

const has = (table: Readonly<Record<string, string>>, key: string) =>
  Object.prototype.hasOwnProperty.call(table, key)

/** The name of a week's kind. A missing or unknown kind is a plain "Skill". */
export function kindLabel(kind: string | null | undefined): string {
  const key = (kind ?? '').trim().toLowerCase()
  return has(WEEK_KIND_LABELS, key) ? WEEK_KIND_LABELS[key]! : WEEK_KIND_LABELS.skill!
}

/** The name of a resource's type, or "" when there is nothing useful to say. */
export function resourceTypeLabel(type: string | null | undefined): string {
  const key = (type ?? '').trim().toLowerCase()
  return has(RESOURCE_TYPE_LABELS, key) ? RESOURCE_TYPE_LABELS[key]! : ''
}

export type HoursInput = { ok: true; value: number | null } | { ok: false }

/**
 * What the hours box holds. Empty means no limit. Otherwise it must be a whole number from
 * 2 to 40, the same rule as the backend, so a request that would be refused is never sent.
 */
export function parseHoursInput(text: string): HoursInput {
  const trimmed = text.trim()
  if (trimmed === '') return { ok: true, value: null }
  if (!/^\d{1,3}$/.test(trimmed)) return { ok: false }
  const value = Number(trimmed)
  if (value < MIN_HOURS_PER_WEEK || value > MAX_HOURS_PER_WEEK) return { ok: false }
  return { ok: true, value }
}

/** The settings of a plan: the hours limit (null for none) and whether it is free only. */
export interface PlanChoice {
  hours: number | null
  freeOnly: boolean
}

/** What the plan on screen was made with, as the server reports it. */
export function appliedChoice(plan: LearningPlanResponse): PlanChoice {
  const hours = plan.hours_per_week
  return {
    hours: typeof hours === 'number' && Number.isFinite(hours) ? hours : null,
    freeOnly: plan.free_only !== false,
  }
}

export function sameChoice(a: PlanChoice, b: PlanChoice): boolean {
  return a.hours === b.hours && a.freeOnly === b.freeOnly
}

/**
 * The hours to show for the whole plan. The server adds them up after cutting weeks to
 * the budget, so its number is used; the model's own summary may name another total.
 * Without it (an older server) the weeks are added up here.
 */
export function planTotalHours(plan: LearningPlanResponse): number {
  const total = plan.total_hours
  if (typeof total === 'number' && Number.isFinite(total) && total >= 0) return total
  return plan.weeks.reduce((sum, w) => sum + (w.estimated_hours || 0), 0)
}

/** "Up to 8 hours a week · Free resources only", from what the server says it used. */
export function planSettingsLine(plan: LearningPlanResponse): string {
  const parts: string[] = []
  const { hours } = appliedChoice(plan)
  if (hours !== null) parts.push(t('plan.upToHours', { hours }))
  if (plan.free_only === true) parts.push(t('plan.freeOnly'))
  if (plan.free_only === false) parts.push(t('plan.paidAllowed'))
  const [first = '', second = ''] = parts
  return parts.length === 2 ? t('plan.settingsJoin', { first, second }) : first
}
