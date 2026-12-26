import type { InterviewConfig } from '../services/api'
import { t } from '../i18n'

/**
 * How an interview that is under way or finished says what it was set up as (Phase 9,
 * task 8). Plain functions, so the chat screen and the feedback screen say it alike.
 */

/**
 * The parts of the set-up worth showing: the interview type, the level and, when one was
 * chosen, the field. Nothing for an interview with no set-up. The "general" field is the
 * server's way of saying "not chosen", so it is left out rather than shown as a field.
 */
export function setupParts(config: InterviewConfig | null | undefined): string[] {
  if (!config) return []
  const parts = [config.interview_type_label, config.level_label]
  if (config.role_family !== 'general') parts.push(config.role_family_label)
  return parts
    .filter((part): part is string => typeof part === 'string')
    .map((part) => part.trim())
    .filter((part) => part !== '')
}

/** The set-up as one line: "Panel interview · Senior · Healthcare". Empty when there is none. */
export function setupLine(config: InterviewConfig | null | undefined): string {
  return setupParts(config).join(' · ')
}

/**
 * The role and, when there was one, the company, joined by `joiner`. An interview with no
 * company has an empty one, which must not leave "Staff Nurse · " or "Staff Nurse at ".
 */
export function roleAndCompany(
  role: string | null | undefined,
  company: string | null | undefined,
  joiner: string,
): string {
  const name = (role ?? '').trim()
  const place = (company ?? '').trim()
  if (name === '') return place
  return place === '' ? name : `${name}${joiner}${place}`
}

/** "Staff Nurse at Acme": the role and the company in the order the language uses. */
export function roleAtCompany(
  role: string | null | undefined,
  company: string | null | undefined,
): string {
  const name = (role ?? '').trim()
  const place = (company ?? '').trim()
  if (name === '' || place === '') return roleAndCompany(name, place, '')
  return t('setup.roleAtCompany', { role: name, company: place })
}
