import { useState } from 'react'
import axios from 'axios'
import toast from 'react-hot-toast'
import { Loader2, Plus, X } from 'lucide-react'
import { candidateAPI } from '../services/api'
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
  'w-full bg-[#0B1220] border border-white/[0.08] rounded px-3 py-2 text-sm text-[#E7ECF3] placeholder-[#8996AD]/50 focus:outline-none focus:border-[#7CFFC4]/50 transition-colors'

export default function ProfileFormModal({ onClose, onSuccess }: Props) {
  const [form, setForm] = useState<ProfileForm>(emptyForm)
  const [errors, setErrors] = useState<ProfileErrors>({})
  const [general, setGeneral] = useState<string | null>(null)
  const [saving, setSaving] = useState(false)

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
      toast.success('Profile added to your workspace')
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
        className="w-full max-w-lg max-h-[92vh] overflow-y-auto bg-[#141B2D] border border-white/[0.08] rounded-lg shadow-2xl"
      >
        <div className="flex items-start justify-between p-6 border-b border-white/[0.06]">
          <div>
            <div className="text-[10px] tracking-[0.2em] uppercase text-[#8996AD] mb-1">
              No resume yet
            </div>
            <h2
              id="profile-title"
              className="text-2xl text-[#E7ECF3] leading-tight"
              style={{ fontFamily: '"Instrument Serif", Georgia, serif' }}
            >
              Tell us what you know
            </h2>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="text-[#8996AD] hover:text-[#E7ECF3] transition-colors -mt-1 -mr-1 p-1"
            aria-label="Close"
          >
            <X size={18} />
          </button>
        </div>

        <form onSubmit={handleSubmit} noValidate className="p-6">
          <p className="text-xs text-[#8996AD] mb-5 leading-relaxed">
            You can use everything here without a resume. We compare the skills you type with
            the role you pick, so the score rests on them and not on a resume.
          </p>

          <div className="space-y-4">
            <Field
              id="profile-skills"
              label="Skills"
              hint={`${skillCount} / ${MAX_SKILLS}`}
              error={errors.skills}
              help="Separate with commas or new lines."
            >
              <textarea
                id="profile-skills"
                value={form.skills}
                onChange={(e) => change('skills', e.target.value)}
                rows={4}
                placeholder="Customer service, Excel, Data entry"
                aria-invalid={errors.skills !== undefined}
                aria-describedby="profile-skills-note"
                className={`${INPUT} resize-none`}
              />
            </Field>

            <Field
              id="profile-years"
              label="Years of relevant work"
              error={errors.years}
              help="Leave empty if you are a fresher."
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

            <Field id="profile-education-0" label="Education" error={errors.education} group>
              <div className="space-y-2">
                {form.education.map((row, i) => (
                  <div key={i} className="flex items-start gap-2">
                    <div className="grid grid-cols-1 sm:grid-cols-3 gap-2 flex-1">
                      <input
                        type="text"
                        value={row.institution}
                        onChange={(e) => changeRow(i, 'institution', e.target.value)}
                        placeholder="School or college"
                        aria-label={`School or college ${i + 1}`}
                        className={INPUT}
                      />
                      <input
                        type="text"
                        value={row.degree}
                        onChange={(e) => changeRow(i, 'degree', e.target.value)}
                        placeholder="Degree or course"
                        aria-label={`Degree or course ${i + 1}`}
                        className={INPUT}
                      />
                      <input
                        type="text"
                        value={row.field}
                        onChange={(e) => changeRow(i, 'field', e.target.value)}
                        placeholder="Subject"
                        aria-label={`Subject ${i + 1}`}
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
                      className="text-[#8996AD] hover:text-[#E7ECF3] p-2 transition-colors"
                      aria-label={`Remove education line ${i + 1}`}
                    >
                      <X size={14} />
                    </button>
                  </div>
                ))}
                {form.education.length < MAX_EDUCATION && (
                  <button
                    type="button"
                    onClick={() =>
                      change('education', [...form.education, { ...EMPTY_EDUCATION_ROW }])
                    }
                    className="text-xs text-[#8996AD] hover:text-[#7CFFC4] flex items-center gap-1.5 transition-colors"
                  >
                    <Plus size={12} />
                    Add education
                  </button>
                )}
              </div>
            </Field>

            <Field
              id="profile-certifications"
              label="Certificates and licences"
              hint={certificateCount > 0 ? `${certificateCount} / ${MAX_CERTIFICATIONS}` : undefined}
              error={errors.certifications}
              help="Optional. Separate with commas or new lines."
            >
              <textarea
                id="profile-certifications"
                value={form.certifications}
                onChange={(e) => change('certifications', e.target.value)}
                rows={2}
                placeholder="Tally, Basic life support"
                aria-invalid={errors.certifications !== undefined}
                aria-describedby="profile-certifications-note"
                className={`${INPUT} resize-none`}
              />
            </Field>

            <Field id="profile-name" label="Name" error={errors.name} help="Optional.">
              <input
                id="profile-name"
                type="text"
                value={form.name}
                onChange={(e) => change('name', e.target.value)}
                placeholder="How this profile is listed"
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

          <div className="mt-6 flex justify-end gap-2">
            <button
              type="button"
              onClick={onClose}
              disabled={saving}
              className="text-xs text-[#8996AD] hover:text-[#E7ECF3] px-3 py-2 disabled:opacity-40 disabled:cursor-not-allowed transition-colors"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={saving}
              className="bg-[#7CFFC4] text-[#0B1220] px-4 py-2 rounded text-sm font-medium hover:bg-[#5DE9A8] disabled:opacity-40 disabled:cursor-not-allowed transition-colors flex items-center gap-2"
            >
              {saving ? (
                <>
                  <Loader2 size={14} className="animate-spin" />
                  Saving
                </>
              ) : (
                'Save profile'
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
          <span className="text-[10px] tracking-[0.2em] uppercase text-[#8996AD]">{label}</span>
        ) : (
          <label htmlFor={id} className="text-[10px] tracking-[0.2em] uppercase text-[#8996AD]">
            {label}
          </label>
        )}
        {hint && <span className="text-[10px] text-[#8996AD]/70">{hint}</span>}
      </div>
      {children}
      <p id={noteId} role={error ? 'alert' : undefined} className="mt-1.5 text-xs">
        {error ? (
          <span className="text-[#FF6B6B]">{error}</span>
        ) : help ? (
          <span className="text-[#8996AD]/70">{help}</span>
        ) : null}
      </p>
    </div>
  )
}