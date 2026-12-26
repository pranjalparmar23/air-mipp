import { useState } from 'react'
import { useT } from '../i18n'
import { FOCUS_RING, TAP_TARGET } from '../shared/a11y'
import {
  MAX_HOURS_PER_WEEK,
  MIN_HOURS_PER_WEEK,
  parseHoursInput,
  sameChoice,
  type PlanChoice,
} from './learningPlanModel'

/**
 * The two settings of a learning plan: the most hours a week, and free resources only.
 * Nothing is sent until "Update plan" is pressed, so the plan is not rebuilt (a model
 * call) at every keystroke. `applied` is what the plan on screen was made with.
 */
export default function PlanSettings({
  applied,
  busy,
  onApply,
}: {
  applied: PlanChoice
  busy: boolean
  onApply: (choice: PlanChoice) => void
}) {
  const t = useT()
  const [hoursText, setHoursText] = useState(applied.hours === null ? '' : String(applied.hours))
  const [freeOnly, setFreeOnly] = useState(applied.freeOnly)

  const parsed = parseHoursInput(hoursText)
  const choice: PlanChoice | null = parsed.ok ? { hours: parsed.value, freeOnly } : null
  const changed = choice !== null && !sameChoice(choice, applied)
  const canUpdate = changed && !busy

  function submit(event: React.FormEvent) {
    event.preventDefault()
    if (choice && canUpdate) onApply(choice)
  }

  return (
    <form
      aria-label={t('planSettings.formLabel')}
      onSubmit={submit}
      className="mb-10 flex flex-wrap items-end gap-x-8 gap-y-4 rounded-lg border border-white/[0.06] px-5 py-4"
    >
      <div>
        <label
          htmlFor="plan-hours"
          className="block text-[0.6875rem] tracking-[0.2em] uppercase text-[#8996AD] mb-2"
        >
          {t('planSettings.hoursLabel')}
        </label>
        <input
          id="plan-hours"
          type="text"
          inputMode="numeric"
          autoComplete="off"
          value={hoursText}
          placeholder={t('planSettings.hoursPlaceholder')}
          disabled={busy}
          aria-invalid={!parsed.ok}
          aria-describedby="plan-hours-hint"
          onChange={(e) => setHoursText(e.target.value)}
          className={`w-28 rounded border border-[#66728A] bg-transparent px-3 py-2 text-sm text-[#E7ECF3] placeholder:text-[#8996AD] focus:border-[#7CFFC4]/60 focus:outline-none disabled:opacity-50 ${FOCUS_RING}`}
        />
        <p
          id="plan-hours-hint"
          role={parsed.ok ? undefined : 'alert'}
          className={`mt-1.5 text-xs ${parsed.ok ? 'text-[#8996AD]' : 'text-[#FF6B6B]'}`}
        >
          {parsed.ok
            ? t('planSettings.hoursHint', { min: MIN_HOURS_PER_WEEK, max: MAX_HOURS_PER_WEEK })
            : t('planSettings.hoursError', { min: MIN_HOURS_PER_WEEK, max: MAX_HOURS_PER_WEEK })}
        </p>
      </div>

      <div className="flex items-center gap-3 pb-6">
        <button
          type="button"
          role="switch"
          aria-checked={freeOnly}
          aria-labelledby="plan-free-label"
          disabled={busy}
          onClick={() => setFreeOnly((on) => !on)}
          className={`flex shrink-0 items-center justify-center rounded-full disabled:opacity-50 ${TAP_TARGET} ${FOCUS_RING}`}
        >
          {/* The track has an edge the colour of a text box's, so it shows in both positions. */}
          <span
            aria-hidden="true"
            className={`relative block h-5 w-9 rounded-full border transition-colors ${
              freeOnly ? 'border-[#7CFFC4] bg-[#7CFFC4]' : 'border-[#66728A] bg-transparent'
            }`}
          >
            <span
              className={`absolute top-px h-4 w-4 rounded-full transition-all motion-reduce:transition-none ${
                freeOnly ? 'left-[1.0625rem] bg-[#0B1220]' : 'left-px bg-[#8996AD]'
              }`}
            />
          </span>
        </button>
        <span id="plan-free-label" className="text-sm text-[#E7ECF3]">
          {t('planSettings.freeOnlyLabel')}
        </span>
      </div>

      <div className="pb-6">
        <button
          type="submit"
          disabled={!canUpdate}
          className={`rounded border border-[#7CFFC4]/40 px-4 py-2 text-sm text-[#7CFFC4] transition-colors hover:bg-[#7CFFC4]/10 disabled:cursor-not-allowed disabled:border-white/10 disabled:text-[#8996AD] disabled:hover:bg-transparent ${TAP_TARGET} ${FOCUS_RING}`}
        >
          {busy ? t('planSettings.updating') : t('planSettings.update')}
        </button>
      </div>
    </form>
  )
}
