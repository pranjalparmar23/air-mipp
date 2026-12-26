import { useState } from 'react'
import axios from 'axios'
import toast from 'react-hot-toast'
import { Loader2, Plus, X } from 'lucide-react'
import { candidateAPI } from '../services/api'
import { useT } from '../i18n'
import { FOCUS_RING, SPIN, TAP_TARGET } from '../shared/a11y'
import LiveStatus from '../shared/LiveStatus'
import { useModalFocus } from '../shared/useModalFocus'
import {
  EMPTY_EDUCATION_ROW,
  MAX_CERTIFICATIONS,
  MAX_EDUCATION,
  MAX_SKILLS,
  checkProfile,
  emptyForm,
  serverErrors,
  splitList,
  type EducationRow,
  type ProfileErrors,
  type ProfileField,
  type ProfileForm,
} from './profileModel'

// The form for a candidate who has no resume yet (Phase 9, task 10, step 4). The rules
// (limits, splitting, what is sent, how a server refusal maps to a field) are in
// profileModel.ts; this file only holds what is typed and shows the messages.

interface Props {
  onClose: () => void
  onSuccess: () => void
}

const INPUT =
  'w-full bg-[#0B1220] border border-[#66728A] rounded px-3 py-2 text-sm text-[#E7ECF3] placeholder-[#8996AD] focus:outline-none focus:border-[#7CFFC4]/50 transition-colors ' +
  FOCUS_RING

export default function ProfileFormModal({ onClose, onSuccess }: Props) {
  const t = useT()
  const [form, setForm] = useState<ProfileForm>(emptyForm)
  const [errors, setErrors] = useState<ProfileErrors>({})
  const [general, setGeneral] = useState<string | null>(null)
  const [saving, setSaving] = useState(false)
  const modal = useModalFocus({ onEscape: onClose, locked: saving })

  // Typing in a part takes away the message beside it: it was about the old text.
  function change<K extends ProfileField>(field: K, value: ProfileForm[K]) {
    setForm((f) => ({ ...f, [field]: value }))
    setErrors((e) => {
      if (e[field] === undefined) return e
      const next = { ...e }
      delete next[field]
      return next
    })
  }

  function changeRow(index: number, part: keyof EducationRow, value: string) {
    change(
      'education',
      form.education.map((row, i) => (i === index ? { ...row, [part]: value } : row)),
    )
  }

  async function handleSubmit(event: React.FormEvent) {
    event.preventDefault()
    if (saving) return
    const check = checkProfile(form)
    if (!check.ok) {
      setErrors(check.errors)
      setGeneral(null)
      return
    }
    setErrors({})
    setGeneral(null)
    setSaving(true)
    try {
      await candidateAPI.createProfile(check.request)
      toast.success(t('profileForm.added'))
      onSuccess()
    } catch (err: unknown) {
      const detail = axios.isAxiosError(err) ? err.response?.data?.detail : undefined
      const refused = serverErrors(detail)
      setErrors(refused.fields)
      setGeneral(refused.general)
    } finally {
      setSaving(false)
    }
  }

  const skillCount = splitList(form.skills).length
  const certificateCount = splitList(form.certifications).length

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/60 backdrop-blur-sm">
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby="profile-title"
        {...modal}
        className="w-full max-w-lg max-h-[92vh] overflow-y-auto bg-[#141B2D] border border-white/[0.08] rounded-lg shadow-2xl outline-none"
      >
        <div className="flex items-start justify-between p-6 border-b border-white/[0.06]">
          <div>
            <div className="text-[0.6875rem] tracking-[0.2em] uppercase text-[#8996AD] mb-1">
              {t('profileForm.eyebrow')}
            </div>
            <h2
              id="profile-title"
              className="text-2xl text-[#E7ECF3] leading-tight"
              style={{ fontFamily: '"Instrument Serif", Georgia, serif' }}
            >
              {t('profileForm.title')}
            </h2>
          </div>
          <button
            type="button"
            onClick={onClose}
            className={`text-[#8996AD] hover:text-[#E7ECF3] transition-colors -mt-3 -mr-3 flex items-center justify-center rounded ${TAP_TARGET} ${FOCUS_RING}`}
            aria-label={t('common.close')}
          >
            <X size={18} aria-hidden="true" />
          </button>
        </div>

        <form onSubmit={handleSubmit} noValidate className="p-6">
          <p className="text-xs text-[#8996AD] mb-5 leading-relaxed">
            {t('profileForm.intro')}
          </p>

          <div className="space-y-4">
            <Field
              id="profile-skills"
              label={t('profileForm.skills')}
              hint={t('profileForm.countOf', { n: skillCount, max: MAX_SKILLS })}
              error={errors.skills}
              help={t('profileForm.separateHelp')}
            >
              <textarea
                id="profile-skills"
                value={form.skills}
                onChange={(e) => change('skills', e.target.value)}
                rows={4}
                placeholder={t('profileForm.skillsPlaceholder')}
                aria-invalid={errors.skills !== undefined}
                aria-describedby="profile-skills-note"
                className={`${INPUT} resize-none`}
              />
            </Field>

            <Field
              id="profile-years"
              label={t('profileForm.years')}
              error={errors.years}
              help={t('profileForm.yearsHelp')}
            >
              <input
                id="profile-years"
                type="text"
                inputMode="decimal"
                value={form.years}
                onChange={(e) => change('years', e.target.value)}
                placeholder="0"
                aria-invalid={errors.years !== undefined}
                aria-describedby="profile-years-note"
                className={INPUT}
              />
            </Field>

            <Field id="profile-education-0" label={t('profileForm.education')} error={errors.education} group>
              <div className="space-y-2">
                {form.education.map((row, i) => (
                  <div key={i} className="flex items-start gap-2">
                    <div className="grid grid-cols-1 sm:grid-cols-3 gap-2 flex-1">
                      <input
                        type="text"
                        value={row.institution}
                        onChange={(e) => changeRow(i, 'institution', e.target.value)}
                        placeholder={t('profileForm.institutionPlaceholder')}
                        aria-label={t('profileForm.institutionLabel', { n: i + 1 })}
                        className={INPUT}
                      />
                      <input
                        type="text"
                        value={row.degree}
                        onChange={(e) => changeRow(i, 'degree', e.target.value)}
                        placeholder={t('profileForm.degreePlaceholder')}
                        aria-label={t('profileForm.degreeLabel', { n: i + 1 })}
                        className={INPUT}
                      />
                      <input
                        type="text"
                        value={row.field}
                        onChange={(e) => changeRow(i, 'field', e.target.value)}
                        placeholder={t('profileForm.subjectPlaceholder')}
                        aria-label={t('profileForm.subjectLabel', { n: i + 1 })}
                        className={INPUT}
                      />
                    </div>
                    <button
                      type="button"
                      onClick={() =>
                        change(
                          'education',
                          form.education.filter((_, at) => at !== i),
                        )
                      }
                      className={`text-[#8996AD] hover:text-[#E7ECF3] flex items-center justify-center rounded transition-colors ${TAP_TARGET} ${FOCUS_RING}`}
                      aria-label={t('profileForm.removeEducation', { n: i + 1 })}
                    >
                      <X size={14} aria-hidden="true" />
                    </button>
                  </div>
                ))}
                {form.education.length < MAX_EDUCATION && (
                  <button
                    type="button"
                    onClick={() =>
                      change('education', [...form.education, { ...EMPTY_EDUCATION_ROW }])
                    }
                    className={`text-xs text-[#8996AD] hover:text-[#7CFFC4] flex items-center gap-1.5 rounded transition-colors ${TAP_TARGET} ${FOCUS_RING}`}
                  >
                    <Plus size={12} aria-hidden="true" />
                    {t('profileForm.addEducation')}
                  </button>
                )}
              </div>
            </Field>

            <Field
              id="profile-certifications"
              label={t('profileForm.certifications')}
              hint={
                certificateCount > 0
                  ? t('profileForm.countOf', { n: certificateCount, max: MAX_CERTIFICATIONS })
                  : undefined
              }
              error={errors.certifications}
              help={t('profileForm.certificationsHelp')}
            >
              <textarea
                id="profile-certifications"
                value={form.certifications}
                onChange={(e) => change('certifications', e.target.value)}
                rows={2}
                placeholder={t('profileForm.certificationsPlaceholder')}
                aria-invalid={errors.certifications !== undefined}
                aria-describedby="profile-certifications-note"
                className={`${INPUT} resize-none`}
              />
            </Field>

            <Field
              id="profile-name"
              label={t('profileForm.name')}
              error={errors.name}
              help={t('profileForm.nameHelp')}
            >
              <input
                id="profile-name"
                type="text"
                value={form.name}
                onChange={(e) => change('name', e.target.value)}
                placeholder={t('profileForm.namePlaceholder')}
                aria-invalid={errors.name !== undefined}
                aria-describedby="profile-name-note"
                className={INPUT}
              />
            </Field>
          </div>

          {general && (
            <p role="alert" className="mt-5 text-sm text-[#FF6B6B]">
              {general}
            </p>
          )}

          <LiveStatus message={saving ? t('profileForm.saving') : ''} />

          <div className="mt-6 flex justify-end gap-2">
            <button
              type="button"
              onClick={onClose}
              disabled={saving}
              className={`text-xs text-[#8996AD] hover:text-[#E7ECF3] px-3 py-2 rounded disabled:opacity-40 disabled:cursor-not-allowed transition-colors ${TAP_TARGET} ${FOCUS_RING}`}
            >
              {t('common.cancel')}
            </button>
            <button
              type="submit"
              disabled={saving}
              className={`bg-[#7CFFC4] text-[#0B1220] px-4 py-2 rounded text-sm font-medium hover:bg-[#5DE9A8] disabled:opacity-40 disabled:cursor-not-allowed transition-colors flex items-center gap-2 ${TAP_TARGET} ${FOCUS_RING}`}
            >
              {saving ? (
                <>
                  <Loader2 size={14} className={SPIN} aria-hidden="true" />
                  {t('profileForm.saving')}
                </>
              ) : (
                t('profileForm.save')
              )}
            </button>
          </div>
        </form>
      </div>
    </div>
  )
}

function Field({
  id,
  label,
  hint,
  help,
  error,
  group = false,
  children,
}: {
  id: string
  label: string
  hint?: string
  help?: string
  error?: string
  /** True when the field holds several inputs: the label then names a group, not an input. */
  group?: boolean
  children: React.ReactNode
}) {
  const noteId = `${id.replace(/-0$/, '')}-note`
  return (
    <div role={group ? 'group' : undefined} aria-label={group ? label : undefined}>
      <div className="flex items-baseline justify-between mb-1.5">
        {group ? (
          <span className="text-[0.6875rem] tracking-[0.2em] uppercase text-[#8996AD]">{label}</span>
        ) : (
          <label htmlFor={id} className="text-[0.6875rem] tracking-[0.2em] uppercase text-[#8996AD]">
            {label}
          </label>
        )}
        {hint && <span className="text-[0.6875rem] text-[#8996AD]">{hint}</span>}
      </div>
      {children}
      <p id={noteId} role={error ? 'alert' : undefined} className="mt-1.5 text-xs">
        {error ? (
          <span className="text-[#FF6B6B]">{error}</span>
        ) : help ? (
          <span className="text-[#8996AD]">{help}</span>
        ) : null}
      </p>
    </div>
  )
}
