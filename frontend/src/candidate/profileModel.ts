// The rules of the "no resume yet" profile form (Phase 9, task 10, step 3), kept out of
// the components so they can be tested without rendering: how typed text becomes a list,
// the limits the server enforces (checked here first, so a request that would be refused
// is never sent), how a server refusal maps back to the field it names, and how the
// screen words the two ways a typed profile differs from a resume.
//
// The limits are the backend's (ProfileCreateRequest in schemas.py); the server cleans
// the text again, so this file only has to be as strict as the server, never stricter.

import type { ProfileCreateRequest } from '../services/api'
import { t } from '../i18n'

export const MAX_SKILLS = 40
export const MAX_SKILL_CHARS = 60
export const MAX_CERTIFICATIONS = 20
export const MAX_CERTIFICATION_CHARS = 100
export const MAX_EDUCATION = 5
export const MAX_TEXT_CHARS = 100 // a name, an institution, a degree, a field of study
export const MAX_EXPERIENCE_YEARS = 60

export interface EducationRow {
  institution: string
  degree: string
  field: string
}

/** What the form holds. Everything is text, as typed; `checkProfile` makes it a request. */
export interface ProfileForm {
  /** Skills, separated by commas or new lines. */
  skills: string
  name: string
  /** Years of work that count towards the role. Empty means 0. */
  years: string
  education: EducationRow[]
  /** Certificates and licences, separated by commas or new lines. */
  certifications: string
}

export const EMPTY_EDUCATION_ROW: Readonly<EducationRow> = {
  institution: '',
  degree: '',
  field: '',
}

export function emptyForm(): ProfileForm {
  return { skills: '', name: '', years: '', education: [], certifications: '' }
}

/** The parts of the form a message can be shown beside. */
export type ProfileField = 'skills' | 'name' | 'years' | 'education' | 'certifications'

export type ProfileErrors = Partial<Record<ProfileField, string>>

/**
 * Typed text as a list. Items are split at commas and new lines, trimmed, and empty ones
 * are dropped. A repeat (in any case) is dropped too and the first one stays, as on the
 * server, so the counts here are the counts the server will see.
 */
export function splitList(text: string): string[] {
  const seen = new Set<string>()
  const items: string[] = []
  for (const part of text.split(/[,\n\r]/)) {
    const item = part.replace(/\s+/g, ' ').trim()
    if (item === '') continue
    const key = item.toLowerCase()
    if (seen.has(key)) continue
    seen.add(key)
    items.push(item)
  }
  return items
}

export type YearsInput = { ok: true; value: number } | { ok: false }

/**
 * What the years box holds. Empty means 0 (a fresher). Otherwise a plain number from 0 to
 * 60 with up to two decimals ("2", "2.5"), the same range as the backend.
 */
export function parseYears(text: string): YearsInput {
  const trimmed = text.trim()
  if (trimmed === '') return { ok: true, value: 0 }
  if (!/^\d{1,2}(\.\d{1,2})?$/.test(trimmed)) return { ok: false }
  const value = Number(trimmed)
  if (value > MAX_EXPERIENCE_YEARS) return { ok: false }
  return { ok: true, value }
}

const clip = (text: string, size = 24) =>
  text.length > size ? `${text.slice(0, size)}…` : text

function tooLong(items: string[], limit: number): string | null {
  const item = items.find((entry) => entry.length > limit)
  return item === undefined ? null : t('profile.errors.tooLong', { text: clip(item), max: limit })
}

function cleanRow(row: EducationRow): EducationRow {
  return {
    institution: row.institution.trim(),
    degree: row.degree.trim(),
    field: row.field.trim(),
  }
}

const rowIsEmpty = (row: EducationRow) =>
  row.institution === '' && row.degree === '' && row.field === ''

/** The education rows that hold something, trimmed. Blank rows are not sent. */
export function usedEducation(rows: EducationRow[]): EducationRow[] {
  return rows.map(cleanRow).filter((row) => !rowIsEmpty(row))
}

export type ProfileCheck =
  | { ok: true; request: ProfileCreateRequest }
  | { ok: false; errors: ProfileErrors }

/**
 * Checks the form against the server's limits. On success the request holds only what
 * was filled in: `name`, `education` and `certifications` are left out when empty, and
 * `experience_years` is always sent as a number (0 for a fresher).
 */
export function checkProfile(form: ProfileForm): ProfileCheck {
  const errors: ProfileErrors = {}

  const skills = splitList(form.skills)
  if (skills.length === 0) {
    errors.skills = t('profile.errors.skillsRequired')
  } else if (skills.length > MAX_SKILLS) {
    errors.skills = t('profile.errors.skillsMax', { max: MAX_SKILLS })
  } else {
    const long = tooLong(skills, MAX_SKILL_CHARS)
    if (long) errors.skills = long
  }

  const name = form.name.trim()
  if (name.length > MAX_TEXT_CHARS) {
    errors.name = t('profile.errors.nameMax', { max: MAX_TEXT_CHARS })
  }

  const years = parseYears(form.years)
  if (!years.ok) {
    errors.years = t('profile.errors.years', { max: MAX_EXPERIENCE_YEARS })
  }

  const education = usedEducation(form.education)
  if (education.length > MAX_EDUCATION) {
    errors.education = t('profile.errors.educationMax', { max: MAX_EDUCATION })
  } else {
    const long = tooLong(
      education.flatMap((row) => [row.institution, row.degree, row.field]),
      MAX_TEXT_CHARS,
    )
    if (long) errors.education = long
  }

  const certifications = splitList(form.certifications)
  if (certifications.length > MAX_CERTIFICATIONS) {
    errors.certifications = t('profile.errors.certificationsMax', { max: MAX_CERTIFICATIONS })
  } else {
    const long = tooLong(certifications, MAX_CERTIFICATION_CHARS)
    if (long) errors.certifications = long
  }

  if (Object.keys(errors).length > 0 || !years.ok) return { ok: false, errors }

  const request: ProfileCreateRequest = { skills, experience_years: years.value }
  if (name !== '') request.name = name
  if (education.length > 0) {
    request.education = education.map((row) => ({
      ...(row.institution !== '' && { institution: row.institution }),
      ...(row.degree !== '' && { degree: row.degree }),
      ...(row.field !== '' && { field: row.field }),
    }))
  }
  if (certifications.length > 0) request.certifications = certifications
  return { ok: true, request }
}

/** What the server said, split into messages for fields and one for the whole form. */
export interface ServerErrors {
  fields: ProfileErrors
  /** Set when a message names no field of the form, or the answer was not a list. */
  general: string | null
}

const FIELD_OF_LOC: Readonly<Record<string, ProfileField>> = {
  skills: 'skills',
  name: 'name',
  experience_years: 'years',
  education: 'education',
  certifications: 'certifications',
}

const fallbackMessage = () => t('profile.errors.saveFailed')

/**
 * Reads the `detail` of a refused request. FastAPI answers a bad body with a list of
 * `{ loc: ["body", field, ...], msg }`; the first message for each field is kept. A text
 * `detail` or anything else is a general message, and the form is never left silent.
 */
export function serverErrors(detail: unknown): ServerErrors {
  if (typeof detail === 'string' && detail.trim() !== '') {
    return { fields: {}, general: detail }
  }
  const result: ServerErrors = { fields: {}, general: null }
  if (!Array.isArray(detail)) return { ...result, general: fallbackMessage() }

  for (const item of detail) {
    const entry = item as { loc?: unknown; msg?: unknown } | null
    const message =
      typeof entry?.msg === 'string' && entry.msg.trim() !== '' ? entry.msg : null
    const loc = Array.isArray(entry?.loc) ? entry.loc : []
    const name = loc[1]
    // Own keys only: a `loc` of "constructor" or "__proto__" must not name a field
    const field =
      typeof name === 'string' && Object.prototype.hasOwnProperty.call(FIELD_OF_LOC, name)
        ? FIELD_OF_LOC[name]
        : undefined
    if (message === null) continue
    if (field !== undefined) {
      if (result.fields[field] === undefined) result.fields[field] = message
    } else if (result.general === null) {
      result.general = message
    }
  }
  const named = Object.keys(result.fields).length > 0
  if (!named && result.general === null) result.general = fallbackMessage()
  return result
}

/** True for a typed profile ("declared"). A missing source is a resume (an older server). */
export function isDeclared(item: { source?: string | null } | null | undefined): boolean {
  return item?.source === 'declared'
}

/** What a card in the resume column says under its name: when it was added, and how. */
export function resumeCardCaption(
  item: { source?: string | null },
  when: string,
): string {
  return isDeclared(item)
    ? t('profile.typedCaption', { when })
    : t('profile.uploadedCaption', { when })
}

/**
 * The note for the ATS score when it did not rest on a resume, or null. The server says
 * so in `basis`; the words are here because the screen is the one that speaks to the
 * candidate.
 */
export function atsBasisNote(ats: { basis?: string | null } | null | undefined): string | null {
  return ats?.basis === 'declared' ? t('profile.atsDeclaredNote') : null
}
