import { useMemo, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import toast from 'react-hot-toast'
import { ArrowLeft, ArrowRight, Loader2 } from 'lucide-react'
import { candidateAPI } from '../services/api'
import { errorMessage, fieldErrors } from '../shared/errors'
import { FOCUS_RING, SPIN, TAP_TARGET } from '../shared/a11y'
import { useVoiceSettings } from '../voice/useVoiceSettings'
import SearchablePicker, { type PickerItem } from './SearchablePicker'
import { useInterviewOptions, useRoleSuggestion } from './useInterviewOptions'
import {
  NO_CHOICES,
  estimateMinutes,
  isRecommended,
  questionCount,
  startChoices,
  type SetupChoices,
} from './interviewSetupModel'

const SERIF = { fontFamily: '"Instrument Serif", "Iowan Old Style", Georgia, serif' }
const EYEBROW = 'block text-[10px] tracking-[0.2em] uppercase text-[#8996AD] mb-4'
const TEXT_FIELD =
  'w-full bg-transparent border-b border-white/[0.12] focus:border-[#7CFFC4] outline-none ' +
  'text-2xl pb-2 placeholder:text-[#8996AD]/50 transition-colors disabled:opacity-50'

/** The fields of the start request that this screen shows a message for. */
const FIELDS = [
  'company',
  'role',
  'role_family',
  'level',
  'interview_type',
  'max_questions',
  'language',
  'voice',
] as const

export default function InterviewSetup() {
  const navigate = useNavigate()
  const [company, setCompany] = useState('')
  const [role, setRole] = useState('')
  const [chosen, setChosen] = useState<SetupChoices>(NO_CHOICES)
  const [starting, setStarting] = useState(false)
  const [errors, setErrors] = useState<Record<string, string>>({})

  const { options, loading, failed, retry } = useInterviewOptions()
  const suggestion = useRoleSuggestion(role)
  const voiceSettings = useVoiceSettings()

  const roleText = role.trim()
  const ready = roleText.length > 0 && !loading && !starting

  function change(patch: Partial<SetupChoices>, field?: string) {
    setChosen((now) => ({ ...now, ...patch }))
    if (field) clearError(field)
  }

  function clearError(field: string) {
    setErrors((now) => {
      if (!(field in now)) return now
      const rest = { ...now }
      delete rest[field]
      return rest
    })
  }

  // ── What the lists show ────────────────────────────────────────────────────

  const familyItems: PickerItem[] = useMemo(
    () =>
      (options?.families ?? []).map((f) => ({
        id: f.id,
        label: f.label,
        description: f.description,
        searchText: f.example_roles,
      })),
    [options],
  )
  const levelItems: PickerItem[] = useMemo(
    () => (options?.levels ?? []).map((l) => ({ id: l.id, label: l.label })),
    [options],
  )
  const typeItems: PickerItem[] = useMemo(
    () =>
      (options?.interview_types ?? []).map((t) => ({
        id: t.id,
        label: t.label,
        description: `${t.description} About ${t.minutes} minutes.`,
        searchText: t.focus,
      })),
    [options],
  )
  const languageItems: PickerItem[] = useMemo(
    () => (options?.languages ?? []).map((l) => ({ id: l.id, label: l.label })),
    [options],
  )

  const type = options?.interview_types.find((t) => t.id === chosen.typeId) ?? null
  const family = options?.families.find((f) => f.id === chosen.familyId) ?? null
  const level = options?.levels.find((l) => l.id === chosen.levelId) ?? null
  const count = type ? questionCount(type, chosen.questions) : (options?.defaults.max_questions ?? 6)
  const minutes = estimateMinutes(type, count, options?.defaults.minutes ?? 30)

  // The suggestion is only used where the server's own lists have the id.
  const suggestedFamily =
    options?.families.find((f) => f.id === suggestion?.role_family?.id) ?? null
  const suggestedLevel = options?.levels.find((l) => l.id === suggestion?.level?.id) ?? null
  const offerFamily = suggestedFamily !== null && suggestedFamily.id !== chosen.familyId
  const offerLevel = suggestedLevel !== null && suggestedLevel.id !== chosen.levelId
  const offered = [offerFamily ? suggestedFamily?.label : null, offerLevel ? suggestedLevel?.label : null]
    .filter((x): x is string => x !== null && x !== undefined)

  const typeNotes = useMemo(() => {
    const notes: Record<string, string> = {}
    for (const t of options?.interview_types ?? []) {
      if (isRecommended(t, chosen.familyId, chosen.levelId)) notes[t.id] = 'Recommended'
    }
    return notes
  }, [options, chosen.familyId, chosen.levelId])

  const manyLanguages = (options?.languages.length ?? 0) > 1

  // ── Starting ───────────────────────────────────────────────────────────────

  async function handleStart() {
    if (!ready) return
    setStarting(true)
    setErrors({})
    try {
      const { data } = await candidateAPI.startInterview(
        company,
        roleText,
        startChoices(options, chosen),
      )
      navigate(`/candidate/interview/${data.session_id}`)
    } catch (err: unknown) {
      const found = fieldErrors(err)
      if (Object.keys(found).length > 0) {
        setErrors(found)
      } else {
        toast.error(errorMessage(err, "Couldn't start the interview. Please try again."))
      }
      setStarting(false)
    }
  }

  const shown = new Set<string>([
    'company',
    'role',
    'role_family',
    'level',
    'interview_type',
    'max_questions',
    ...(manyLanguages ? ['language'] : []),
    ...(voiceSettings.enabled ? ['voice'] : []),
  ])
  const elsewhere = FIELDS.filter((f) => f in errors && !shown.has(f)).map((f) => errors[f])
  const unknown = Object.keys(errors)
    .filter((k) => !(FIELDS as readonly string[]).includes(k))
    .map((k) => errors[k])
  const apart = [...elsewhere, ...unknown]

  // Without the server's choices only the role is known, so only it is summed up.
  const summary = [
    company.trim() ? `${roleText} at ${company.trim()}` : roleText,
    family?.label,
    level?.label,
    options ? (type ? type.label : options.defaults.interview_type_label) : null,
    options ? `${count} questions` : null,
    options ? `about ${minutes} minutes` : null,
  ].filter((part): part is string => Boolean(part))

  return (
    <div className="min-h-screen bg-[#0B1220] text-[#E7ECF3] font-sans pb-28">
      <nav className="border-b border-white/[0.06] px-8 py-4 flex items-center justify-between">
        <button
          onClick={() => navigate('/candidate')}
          className={`text-xs text-[#8996AD] hover:text-[#E7ECF3] flex items-center gap-1.5 transition-colors rounded ${FOCUS_RING}`}
        >
          <ArrowLeft size={14} />
          Workspace
        </button>
        <div className="flex items-center gap-2 text-sm">
          <span className="text-[#7CFFC4]">◆</span>
          <span className="font-medium tracking-tight">AIR-MIPP</span>
        </div>
      </nav>

      <section className="px-8 py-16 border-b border-white/[0.06]">
        <p className="text-[10px] tracking-[0.2em] uppercase text-[#8996AD] mb-6">
          Mock interview
        </p>
        <h1 className="text-4xl md:text-5xl leading-tight tracking-tight" style={SERIF}>
          Pick the room you want to walk into.
        </h1>
        <p className="mt-4 text-sm text-[#8996AD] max-w-xl">
          Tell us the role you are preparing for, and choose how you want to be interviewed.
          Questions come one at a time and adapt to your answers. You get a scored report at
          the end.
        </p>
      </section>

      {apart.length > 0 && (
        <p role="alert" className="px-8 pt-6 text-sm text-[#FF8A8A]">
          {apart.join(' ')}
        </p>
      )}

      <div className="grid grid-cols-1 md:grid-cols-2 divide-y md:divide-y-0 md:divide-x divide-white/[0.06] border-b border-white/[0.06]">
        <div className="p-8">
          <label htmlFor="setup-role" className={EYEBROW}>
            Role
          </label>
          <input
            id="setup-role"
            value={role}
            onChange={(e) => {
              setRole(e.target.value)
              clearError('role')
            }}
            onKeyDown={(e) => {
              if (e.key === 'Enter') void handleStart()
            }}
            maxLength={100}
            disabled={starting}
            placeholder="e.g. Staff Nurse, Sales Manager, Backend Engineer"
            aria-describedby="setup-role-help"
            aria-invalid={'role' in errors}
            className={TEXT_FIELD}
            style={SERIF}
          />
          <p id="setup-role-help" className="mt-3 text-xs text-[#8996AD]">
            Any role, in your own words.
          </p>
          <FieldError message={errors.role} />

          <div aria-live="polite">
            {offered.length > 0 && (
              <p className="mt-4 text-sm text-[#8996AD] flex flex-wrap items-center gap-x-3 gap-y-1">
                <span>
                  This looks like{' '}
                  <span className="text-[#E7ECF3]">{offered.join(' · ')}</span>.
                </span>
                <button
                  type="button"
                  disabled={starting}
                  onClick={() =>
                    change({
                      familyId: offerFamily ? (suggestedFamily?.id ?? null) : chosen.familyId,
                      levelId: offerLevel ? (suggestedLevel?.id ?? null) : chosen.levelId,
                    })
                  }
                  className={`${TAP_TARGET} rounded px-2 text-[#7CFFC4] hover:underline ${FOCUS_RING}`}
                >
                  Use this
                </button>
              </p>
            )}
          </div>
        </div>

        <div className="p-8">
          <label htmlFor="setup-company" className={EYEBROW}>
            Company (optional)
          </label>
          <input
            id="setup-company"
            value={company}
            onChange={(e) => {
              setCompany(e.target.value)
              clearError('company')
            }}
            onKeyDown={(e) => {
              if (e.key === 'Enter') void handleStart()
            }}
            maxLength={100}
            disabled={starting}
            placeholder="e.g. Amazon, or leave blank"
            aria-describedby="setup-company-help"
            aria-invalid={'company' in errors}
            className={TEXT_FIELD}
            style={SERIF}
          />
          <p id="setup-company-help" className="mt-3 text-xs text-[#8996AD]">
            Leave it blank for a general interview.
          </p>
          <FieldError message={errors.company} />
        </div>
      </div>

      {loading && (
        <p role="status" className="px-8 py-10 text-sm text-[#8996AD] flex items-center gap-2">
          <Loader2 size={14} className={SPIN} aria-hidden="true" />
          Loading the interview choices…
        </p>
      )}

      {failed && !loading && (
        <div className="px-8 py-8 border-b border-white/[0.06]">
          <p role="alert" className="text-sm text-[#E7ECF3]">
            Couldn&apos;t load the interview choices. You can still start a general interview
            with the role above, or try again.
          </p>
          <button
            type="button"
            onClick={retry}
            className={`${TAP_TARGET} mt-3 rounded border border-white/[0.12] px-4 text-sm text-[#7CFFC4] hover:border-[#7CFFC4] ${FOCUS_RING}`}
          >
            Try again
          </button>
        </div>
      )}

      {options && (
        <>
          <div className="p-8 border-b border-white/[0.06]">
            <SearchablePicker
              name="role-family"
              legend="Field"
              layout="cards"
              searchable
              searchLabel="Search fields"
              items={familyItems}
              value={chosen.familyId}
              onChange={(id) => change({ familyId: id }, 'role_family')}
              noneLabel={`Not sure (${options.defaults.role_family_label})`}
              disabled={starting}
              notes={offerFamily && suggestedFamily ? { [suggestedFamily.id]: 'Suggested' } : {}}
            />
            <FieldError message={errors.role_family} />
          </div>

          <div className="p-8 border-b border-white/[0.06]">
            <SearchablePicker
              name="level"
              legend="Level"
              items={levelItems}
              value={chosen.levelId}
              onChange={(id) => change({ levelId: id }, 'level')}
              noneLabel={`Not sure (${options.defaults.level_label})`}
              disabled={starting}
              notes={offerLevel && suggestedLevel ? { [suggestedLevel.id]: 'Suggested' } : {}}
            />
            <FieldError message={errors.level} />
          </div>

          <div className="p-8 border-b border-white/[0.06]">
            <SearchablePicker
              name="interview-type"
              legend="Interview type"
              layout="cards"
              items={typeItems}
              value={chosen.typeId}
              onChange={(id) => change({ typeId: id, questions: null }, 'interview_type')}
              noneLabel={`No preference (${options.defaults.interview_type_label})`}
              disabled={starting}
              notes={typeNotes}
            />
            <p className="mt-3 text-xs text-[#8996AD]">
              A recommendation is only advice. Any type works with any field and level.
            </p>
            <FieldError message={errors.interview_type} />
          </div>

          <div className="p-8 border-b border-white/[0.06] grid grid-cols-1 md:grid-cols-2 gap-8">
            <div>
              <label htmlFor="setup-questions" className={EYEBROW}>
                Number of questions
              </label>
              {type ? (
                <>
                  <div className="flex items-center gap-4">
                    <input
                      id="setup-questions"
                      type="range"
                      min={type.questions.minimum}
                      max={type.questions.maximum}
                      step={1}
                      value={count}
                      disabled={starting}
                      aria-valuetext={`${count} questions`}
                      onChange={(e) =>
                        change({ questions: Number(e.target.value) }, 'max_questions')
                      }
                      className={`flex-1 accent-[#7CFFC4] ${TAP_TARGET} ${FOCUS_RING}`}
                    />
                    <span className="text-lg w-24" style={SERIF}>
                      {count} questions
                    </span>
                  </div>
                  <p className="mt-2 text-xs text-[#8996AD]">
                    {type.questions.minimum} to {type.questions.maximum} for this type.
                  </p>
                </>
              ) : (
                <p id="setup-questions" className="text-sm text-[#8996AD]">
                  {count} questions. Choose an interview type to change this.
                </p>
              )}
              <FieldError message={errors.max_questions} />
            </div>

            <div className="space-y-6">
              {manyLanguages ? (
                <div>
                  <SearchablePicker
                    name="language"
                    legend="Language"
                    items={languageItems}
                    value={chosen.language ?? options.defaults.language}
                    onChange={(id) => change({ language: id }, 'language')}
                    disabled={starting}
                  />
                  <FieldError message={errors.language} />
                </div>
              ) : (
                <div>
                  <p className={EYEBROW}>Language</p>
                  <p className="text-sm">
                    {options.languages[0]?.label ?? 'English'}
                  </p>
                </div>
              )}

              {voiceSettings.enabled && (
                <div>
                  <label
                    className={`flex items-start gap-3 text-sm cursor-pointer ${TAP_TARGET}`}
                  >
                    <input
                      type="checkbox"
                      checked={chosen.voice}
                      disabled={starting}
                      onChange={(e) => change({ voice: e.target.checked }, 'voice')}
                      aria-describedby="setup-voice-help"
                      className={`mt-1 accent-[#7CFFC4] ${FOCUS_RING}`}
                    />
                    <span>I plan to answer by voice</span>
                  </label>
                  <p id="setup-voice-help" className="mt-1 text-xs text-[#8996AD]">
                    You can switch voice on or off during the interview.
                  </p>
                  <FieldError message={errors.voice} />
                </div>
              )}
            </div>
          </div>
        </>
      )}

      <div className="fixed bottom-0 inset-x-0 border-t border-white/[0.06] bg-[#141B2D]/95 backdrop-blur px-8 py-4 flex items-center justify-between">
        <div className="text-sm text-[#8996AD] truncate pr-4">
          {roleText ? (
            <span className="text-[#E7ECF3]">{summary.join(' · ')}</span>
          ) : (
            'Type the role you are preparing for to begin'
          )}
        </div>
        <button
          onClick={handleStart}
          disabled={!ready}
          className={`bg-[#7CFFC4] text-[#0B1220] px-5 py-2 rounded font-medium text-sm flex items-center gap-2 hover:bg-[#5DE9A8] transition-colors disabled:opacity-40 disabled:cursor-not-allowed shrink-0 ${TAP_TARGET} ${FOCUS_RING}`}
        >
          {starting ? (
            <>
              <Loader2 size={16} className={SPIN} />
              Preparing your interviewer…
            </>
          ) : (
            <>
              Start interview
              <ArrowRight size={16} />
            </>
          )}
        </button>
      </div>
    </div>
  )
}

function FieldError({ message }: { message: string | undefined }) {
  if (!message) return null
  return (
    <p role="alert" className="mt-3 text-xs text-[#FF8A8A]">
      {message}
    </p>
  )
}