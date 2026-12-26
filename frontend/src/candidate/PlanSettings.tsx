import { useState } from 'react'
import { useT } from '../i18n'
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
          className="block text-[10px] tracking-[0.2em] uppercase text-[#8996AD] mb-2"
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
          className="w-28 rounded border border-white/10 bg-transparent px-3 py-2 text-sm text-[#E7ECF3] placeholder:text-[#8996AD]/60 focus:border-[#7CFFC4]/60 focus:outline-none disabled:opacity-50"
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
          className={`relative h-5 w-9 shrink-0 rounded-full transition-colors disabled:opacity-50 ${
            freeOnly ? 'bg-[#7CFFC4]/70' : 'bg-white/15'
          }`}
        >
          <span
            aria-hidden="true"
            className={`absolute top-0.5 h-4 w-4 rounded-full bg-[#0B1220] transition-all ${
              freeOnly ? 'left-[1.125rem]' : 'left-0.5'
            }`}
          />
        </button>
        <span id="plan-free-label" className="text-sm text-[#E7ECF3]">
          {t('planSettings.freeOnlyLabel')}
        </span>
      </div>

      <div className="pb-6">
        <button
          type="submit"
          disabled={!canUpdate}
          className="rounded border border-[#7CFFC4]/40 px-4 py-2 text-sm text-[#7CFFC4] transition-colors hover:bg-[#7CFFC4]/10 disabled:cursor-not-allowed disabled:border-white/10 disabled:text-[#8996AD] disabled:hover:bg-transparent"
        >
          {busy ? t('planSettings.updating') : t('planSettings.update')}
        </button>
      </div>
    </form>
  )
}
