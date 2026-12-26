import { useEffect, useId, useRef, useState, type KeyboardEvent } from 'react'
import { useNavigate, useSearchParams } from 'react-router-dom'
import toast from 'react-hot-toast'
import {
  ArrowLeft,
  Check,
  Loader2,
  Target,
  Layers,
  Map,
  AlertCircle,
} from 'lucide-react'
import {
  candidateAPI,
  type ATSScoreResponse,
  type SkillGapResponse,
  type LearningPlanResponse,
} from '../services/api'
import axios from 'axios'
import { Notice, PageLink, SourceList } from '../shared/Sources'
import { safeHref } from '../shared/sourceHelpers'
import PlanSettings from './PlanSettings'
import { atsBasisNote } from './profileModel'
import { t as translate, useT } from '../i18n'
import { FOCUS_RING, PULSE, SPIN, TAP_TARGET } from '../shared/a11y'
import LiveStatus from '../shared/LiveStatus'
import { useDocumentTitle } from '../shared/useDocumentTitle'
import {
  appliedChoice,
  kindLabel,
  planSettingsLine,
  planTotalHours,
  resourceTypeLabel,
  type PlanChoice,
} from './learningPlanModel'

type Section = 'ats' | 'gap' | 'plan'

/** The tabs from left to right, for the arrow keys. */
const SECTIONS: Section[] = ['ats', 'gap', 'plan']

export default function AnalysisView() {
  const t = useT()
  const navigate = useNavigate()
  const [params] = useSearchParams()
  const resumeId = params.get('resume')
  const jdId = params.get('jd')

  const [active, setActive] = useState<Section>('ats')
  const tabsId = useId()
  useDocumentTitle(t('pageTitle.analysis'))
  const tabButtons = useRef<Partial<Record<Section, HTMLButtonElement | null>>>({})
  const [ats, setAts] = useState<ATSScoreResponse | null>(null)
  const [gap, setGap] = useState<SkillGapResponse | null>(null)
  const [plan, setPlan] = useState<LearningPlanResponse | null>(null)
  const [loading, setLoading] = useState<Record<Section, boolean>>({
    ats: false,
    gap: false,
    plan: false,
  })
  // Said aloud about the part on show: it is being worked on, or it is there. A part that failed
  // says nothing here, because the toast has said so.
  const shown = { ats, gap, plan }[active]
  const statusMessage = loading[active] ? t('analysis.analyzing') : shown !== null ? t('analysis.ready') : ''

  useEffect(() => {
    if (!resumeId || !jdId) {
      navigate('/candidate')
      return
    }
    // Kick off ATS first since it's the "hero" number
    void loadSection('ats')
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [resumeId, jdId])

  async function loadSection(section: Section) {
    if (!resumeId || !jdId) return
    setLoading((s) => ({ ...s, [section]: true }))
    try {
      if (section === 'ats' && !ats) {
        const res = await candidateAPI.getATSScore(resumeId, jdId)
        setAts(res.data)
      } else if (section === 'gap' && !gap) {
        const res = await candidateAPI.getSkillGap(resumeId, jdId)
        setGap(res.data)
      } else if (section === 'plan' && !plan) {
        const res = await candidateAPI.getLearningPlan(resumeId, jdId)
        setPlan(res.data)
      }
    } catch (err: unknown) {
      showAnalysisError(err)
    } finally {
      setLoading((s) => ({ ...s, [section]: false }))
    }
  }

  // Builds the plan again with other settings. The plan on screen stays if this fails.
  async function updatePlan(choice: PlanChoice) {
    if (!resumeId || !jdId) return
    setLoading((s) => ({ ...s, plan: true }))
    try {
      const res = await candidateAPI.getLearningPlan(resumeId, jdId, {
        hoursPerWeek: choice.hours,
        freeOnly: choice.freeOnly,
      })
      setPlan(res.data)
    } catch (err: unknown) {
      showAnalysisError(err)
    } finally {
      setLoading((s) => ({ ...s, plan: false }))
    }
  }

  function handleTabClick(section: Section) {
    setActive(section)
    void loadSection(section)
  }

  // The arrow keys, Home and End move the focus between the tabs; Enter or Space opens the
  // one that has it. (Opening one asks the server for its numbers, so the arrow keys do not.)
  function handleTabKey(event: KeyboardEvent<HTMLButtonElement>, section: Section) {
    const at = SECTIONS.indexOf(section)
    const last = SECTIONS.length - 1
    const target =
      event.key === 'ArrowRight'
        ? (at + 1) % SECTIONS.length
        : event.key === 'ArrowLeft'
          ? (at + last) % SECTIONS.length
          : event.key === 'Home'
            ? 0
            : event.key === 'End'
              ? last
              : null
    if (target === null) return
    event.preventDefault()
    tabButtons.current[SECTIONS[target]!]?.focus()
  }

  return (
    <div className="min-h-screen bg-[#0B1220] text-[#E7ECF3]">
      {/* ── Nav ─────────────────────────────────────────────── */}
      <nav className="border-b border-white/[0.06] px-8 py-4 flex flex-wrap items-center gap-x-4 gap-y-2">
        <button
          onClick={() => navigate('/candidate')}
          className={`text-[#8996AD] hover:text-[#E7ECF3] flex items-center gap-1.5 text-sm rounded transition-colors ${TAP_TARGET} ${FOCUS_RING}`}
        >
          <ArrowLeft size={14} aria-hidden="true" />
          {t('common.workspace')}
        </button>
      </nav>

      <main>
        <LiveStatus message={statusMessage} />
        {/* ── Header ──────────────────────────────────────────── */}
        <section className="px-8 pt-12 pb-6 border-b border-white/[0.06]">
          <p className="text-[0.6875rem] tracking-[0.2em] uppercase text-[#8996AD] mb-4">
            {t('analysis.eyebrow')}
          </p>
          <h1
            className="text-4xl md:text-5xl leading-tight tracking-tight"
            style={{ fontFamily: '"Instrument Serif", Georgia, serif' }}
          >
            {t('analysis.title')}
          </h1>
        </section>

        {/* ── Section tabs ────────────────────────────────────── */}
        <div role="tablist" aria-label={t('analysis.tabsLabel')} className="px-8 border-b border-white/[0.06] flex gap-6">
          {(
            [
              ['ats', t('analysis.tabAts'), <Target key="ats" size={14} aria-hidden="true" />],
              ['gap', t('analysis.tabGap'), <Layers key="gap" size={14} aria-hidden="true" />],
              ['plan', t('analysis.tabPlan'), <Map key="plan" size={14} aria-hidden="true" />],
            ] as const
          ).map(([section, label, icon]) => (
            <Tab
              key={section}
              id={`${tabsId}-tab-${section}`}
              panelId={`${tabsId}-panel-${section}`}
              label={label}
              icon={icon}
              active={active === section}
              onClick={() => handleTabClick(section)}
              onKeyDown={(event) => handleTabKey(event, section)}
              buttonRef={(el) => {
                tabButtons.current[section] = el
              }}
            />
          ))}
        </div>

        {/* ── Section content ─────────────────────────────────── */}
        <div
          role="tabpanel"
          id={`${tabsId}-panel-${active}`}
          aria-labelledby={`${tabsId}-tab-${active}`}
          aria-busy={loading[active]}
          className="px-8 py-10"
        >
          {active === 'ats' && (
            <ATSPanel data={ats} loading={loading.ats} />
          )}
          {active === 'gap' && (
            <GapPanel data={gap} loading={loading.gap} />
          )}
          {active === 'plan' && (
            <PlanPanel data={plan} loading={loading.plan} onUpdate={updatePlan} />
          )}
        </div>
      </main>
    </div>
  )
}

// ═════════════════════════════════════════════════════════════
// Tab
// ═════════════════════════════════════════════════════════════

function Tab({
  id,
  panelId,
  label,
  icon,
  active,
  onClick,
  onKeyDown,
  buttonRef,
}: {
  id: string
  panelId: string
  label: string
  icon: React.ReactNode
  active: boolean
  onClick: () => void
  onKeyDown: (event: KeyboardEvent<HTMLButtonElement>) => void
  buttonRef: (el: HTMLButtonElement | null) => void
}) {
  // Only the open tab is in the Tab order; the arrow keys move between the tabs.
  return (
    <button
      ref={buttonRef}
      id={id}
      role="tab"
      aria-selected={active}
      aria-controls={panelId}
      tabIndex={active ? 0 : -1}
      onClick={onClick}
      onKeyDown={onKeyDown}
      className={`py-4 flex items-center gap-2 text-sm border-b-2 transition-colors ${TAP_TARGET} ${FOCUS_RING} ${
        active
          ? 'border-[#7CFFC4] text-[#E7ECF3]'
          : 'border-transparent text-[#8996AD] hover:text-[#E7ECF3]'
      }`}
    >
      {icon}
      {label}
    </button>
  )
}

// ═════════════════════════════════════════════════════════════
// ATS panel
// ═════════════════════════════════════════════════════════════

function ATSPanel({
  data,
  loading,
}: {
  data: ATSScoreResponse | null
  loading: boolean
}) {
  const t = useT()
  if (loading) return <PanelSkeleton lines={5} />
  if (!data) return <EmptyPanel message={t('analysis.loadingAnalysis')} />

  const scoreColor = scoreToneColor(data.ats_score)
  // Set when the score rests on a typed profile and not on a resume
  const basisNote = atsBasisNote(data)

  return (
    <div className="max-w-4xl">
      {/* Score hero */}
      <div className="grid grid-cols-1 md:grid-cols-[auto_1fr] gap-8 items-baseline mb-12">
        <div>
          <div
            className="text-[8rem] leading-none"
            style={{
              fontFamily: '"Instrument Serif", Georgia, serif',
              color: scoreColor,
            }}
          >
            {data.ats_score}
          </div>
          <div className="text-[0.6875rem] tracking-[0.2em] uppercase text-[#8996AD] mt-2">
            {t('analysis.outOf100')}
          </div>
        </div>
        <div className="max-w-xl">
          {data.summary && (
            <p className="text-lg text-[#E7ECF3] leading-relaxed">{data.summary}</p>
          )}
          {basisNote && (
            <p className="mt-3 text-xs text-[#8996AD] leading-relaxed">{basisNote}</p>
          )}
        </div>
      </div>

      {/* Keyword breakdown */}
      <div className="grid grid-cols-1 md:grid-cols-2 gap-8 mb-10">
        <KeywordList
          eyebrow={t('analysis.matched')}
          items={data.matching_keywords}
          tone="positive"
        />
        <KeywordList
          eyebrow={t('analysis.missing')}
          items={data.missing_keywords}
          tone="warning"
        />
      </div>

      {/* Recommendations */}
      {data.recommendations.length > 0 && (
        <div>
          <h2 className="text-[0.6875rem] tracking-[0.2em] uppercase text-[#8996AD] mb-4">
            {t('analysis.recommendations')}
          </h2>
          <ul className="space-y-3">
            {data.recommendations.map((r, i) => (
              <li key={i} className="flex gap-3 text-sm text-[#E7ECF3] leading-relaxed">
                <span className="text-[#7CFFC4] shrink-0 mt-0.5">·</span>
                {r}
              </li>
            ))}
          </ul>
        </div>
      )}

      {/* Formatting issues */}
      {data.formatting_issues.length > 0 && (
        <div className="mt-10 pt-6 border-t border-white/[0.06]">
          <h2 className="text-[0.6875rem] tracking-[0.2em] uppercase text-[#8996AD] mb-4">
            {t('analysis.formattingNotes')}
          </h2>
          <ul className="space-y-2">
            {data.formatting_issues.map((f, i) => (
              <li key={i} className="flex gap-3 text-sm text-[#8996AD]">
                <AlertCircle size={14} className="shrink-0 mt-0.5" aria-hidden="true" />
                {f}
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  )
}

function KeywordList({
  eyebrow,
  items,
  tone,
}: {
  eyebrow: string
  items: string[]
  tone: 'positive' | 'warning'
}) {
  const t = useT()
  const colors =
    tone === 'positive'
      ? { border: 'border-[#7CFFC4]/20', text: 'text-[#7CFFC4]' }
      : { border: 'border-[#FF6B6B]/20', text: 'text-[#FF6B6B]' }

  return (
    <div>
      <h2 className="text-[0.6875rem] tracking-[0.2em] uppercase text-[#8996AD] mb-3">
        {t('analysis.labelCount', { label: eyebrow, n: items.length })}
      </h2>
      {items.length === 0 ? (
        <p className="text-sm text-[#8996AD]">{t('analysis.none')}</p>
      ) : (
        <div className="flex flex-wrap gap-2">
          {items.map((k, i) => (
            <span
              key={i}
              className={`text-xs px-2.5 py-1 rounded border ${colors.border} ${colors.text}`}
            >
              {k}
            </span>
          ))}
        </div>
      )}
    </div>
  )
}

// ═════════════════════════════════════════════════════════════
// Skill Gap panel
// ═════════════════════════════════════════════════════════════

function GapPanel({
  data,
  loading,
}: {
  data: SkillGapResponse | null
  loading: boolean
}) {
  const t = useT()
  if (loading) return <PanelSkeleton lines={4} />
  if (!data) return <EmptyPanel message={t('analysis.loadingSkills')} />

  const total = data.matching_skills.length + data.missing_skills.length
  const matchPct =
    total === 0 ? 0 : Math.round((data.matching_skills.length / total) * 100)

  return (
    <div className="max-w-4xl">
      {/* Gap hero */}
      <div className="grid grid-cols-1 md:grid-cols-[auto_1fr] gap-8 items-baseline mb-12">
        <div>
          <div
            className="text-[8rem] leading-none text-[#E7ECF3]"
            style={{ fontFamily: '"Instrument Serif", Georgia, serif' }}
          >
            {matchPct}
            <span className="text-[#8996AD] text-4xl">%</span>
          </div>
          <div className="text-[0.6875rem] tracking-[0.2em] uppercase text-[#8996AD] mt-2">
            {t('analysis.skillsMatched')}
          </div>
        </div>
        <div className="max-w-xl">
          <p className="text-lg text-[#E7ECF3] leading-relaxed">
            {t('analysis.skillsHave', { matched: data.matching_skills.length, total })}
          </p>
          <p className="text-sm text-[#8996AD] mt-2">
            {t('analysis.gapLine', { pct: data.gap_percentage })}
          </p>
        </div>
      </div>

      {/* Visual bar */}
      <div className="mb-10">
        <div className="h-2 rounded-full bg-white/[0.06] overflow-hidden flex">
          <div
            className="bg-[#7CFFC4]"
            style={{ width: `${matchPct}%` }}
          />
          <div
            className="bg-[#FF6B6B]/50"
            style={{ width: `${100 - matchPct}%` }}
          />
        </div>
        <div className="flex justify-between mt-2 text-[0.6875rem] tracking-[0.15em] uppercase text-[#8996AD]">
          <span>{t('analysis.matchedCount', { n: data.matching_skills.length })}</span>
          <span>{t('analysis.toLearnCount', { n: data.missing_skills.length })}</span>
        </div>
      </div>

      {/* Skill lists */}
      <div className="grid grid-cols-1 md:grid-cols-2 gap-8">
        <SkillList
          eyebrow={t('analysis.youHave')}
          items={data.matching_skills}
          tone="positive"
        />
        <SkillList
          eyebrow={t('analysis.youNeed')}
          items={data.missing_skills}
          tone="warning"
        />
      </div>
    </div>
  )
}

function SkillList({
  eyebrow,
  items,
  tone,
}: {
  eyebrow: string
  items: string[]
  tone: 'positive' | 'warning'
}) {
  const t = useT()
  return (
    <div>
      <h2 className="text-[0.6875rem] tracking-[0.2em] uppercase text-[#8996AD] mb-4">
        {t('analysis.labelCount', { label: eyebrow, n: items.length })}
      </h2>
      {items.length === 0 ? (
        <p className="text-sm text-[#8996AD]">{t('analysis.none')}</p>
      ) : (
        <ul className="space-y-2">
          {items.map((s, i) => (
            <li key={i} className="flex items-center gap-2 text-sm text-[#E7ECF3]">
              {tone === 'positive' ? (
                <Check size={14} className="text-[#7CFFC4] shrink-0" aria-hidden="true" />
              ) : (
                <span className="w-3.5 h-3.5 rounded-full border border-[#FF6B6B]/50 shrink-0" />
              )}
              {s}
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}

// ═════════════════════════════════════════════════════════════
// Learning Plan panel
// ═════════════════════════════════════════════════════════════

function PlanPanel({
  data,
  loading,
  onUpdate,
}: {
  data: LearningPlanResponse | null
  loading: boolean
  onUpdate: (choice: PlanChoice) => void
}) {
  const t = useT()
  if (!data) {
    return loading ? (
      <PanelSkeleton lines={6} />
    ) : (
      <EmptyPanel message={t('analysis.buildingPlan')} />
    )
  }

  // The settings stay on screen while a new plan is built, and also when there is no
  // plan to show, so the candidate can change them and try again.
  const settings = (
    <PlanSettings applied={appliedChoice(data)} busy={loading} onApply={onUpdate} />
  )

  if (loading) {
    return (
      <div className="max-w-4xl">
        {settings}
        <PanelSkeleton lines={6} />
      </div>
    )
  }

  if (data.weeks.length === 0) {
    return (
      <div className="max-w-4xl">
        {settings}
        <p className="max-w-2xl text-lg text-[#E7ECF3]">
          {data.summary || t('analysis.noPlan')}
        </p>
      </div>
    )
  }

  const settingsLine = planSettingsLine(data)

  return (
    <div className="max-w-4xl">
      {settings}

      {/* Plan hero */}
      <div className="mb-12">
        <p className="text-[0.6875rem] tracking-[0.2em] uppercase text-[#8996AD] mb-3">
          {data.target_role || t('analysis.tabPlan')}
        </p>
        <h2
          className="text-3xl leading-tight tracking-tight"
          style={{ fontFamily: '"Instrument Serif", Georgia, serif' }}
        >
          <span>{data.weeks.length}</span>
          <span className="text-[#8996AD] mx-2">{t('analysis.weeksWord')}</span>
          <span>{planTotalHours(data)}</span>
          <span className="text-[#8996AD] mx-2 text-2xl">{t('analysis.hoursTotalWord')}</span>
        </h2>
        {settingsLine && (
          <p className="mt-3 text-xs text-[#8996AD]">{settingsLine}</p>
        )}
        {data.summary && (
          <p className="mt-4 text-sm text-[#8996AD] leading-relaxed max-w-2xl">
            {data.summary}
          </p>
        )}
        <Notice text={data.notice} className="mt-5 max-w-2xl" />
      </div>

      {/* Weeks timeline */}
      <div className="space-y-6">
        {data.weeks.map((week) => (
          <WeekCard key={week.week} week={week} />
        ))}
      </div>

      <SourceList sources={data.sources} className="mt-10 pt-6 border-t border-white/[0.06]" />
    </div>
  )
}

function WeekCard({ week }: { week: LearningPlanResponse['weeks'][number] }) {
  const t = useT()
  return (
    <div className="grid grid-cols-[auto_1fr] gap-6 pb-6 border-b border-white/[0.06] last:border-b-0">
      {/* Week number gutter */}
      <div className="pt-1">
        <div
          className="text-3xl text-[#7CFFC4] leading-none"
          style={{ fontFamily: '"Instrument Serif", Georgia, serif' }}
        >
          {String(week.week).padStart(2, '0')}
        </div>
        <div className="text-[0.6875rem] tracking-[0.2em] uppercase text-[#8996AD] mt-1">
          {t('analysis.week')}
        </div>
      </div>

      {/* Content */}
      <div className="min-w-0">
        <p className="text-[0.6875rem] tracking-[0.2em] uppercase text-[#7CFFC4]/80 mb-1">
          {kindLabel(week.kind)}
        </p>
        <div className="flex items-baseline justify-between gap-4 mb-2">
          <h3 className="text-lg font-medium text-[#E7ECF3]">{week.topic}</h3>
          {week.estimated_hours && (
            <span className="text-xs text-[#8996AD] shrink-0">
              {t('analysis.hoursShort', { n: week.estimated_hours })}
            </span>
          )}
        </div>

        {week.goal && (
          <p className="text-sm text-[#8996AD] mb-4 leading-relaxed">
            {week.goal}
          </p>
        )}

        {week.tasks.length > 0 && (
          <ul className="space-y-1.5 mb-4">
            {week.tasks.map((task, i) => (
              <li
                key={i}
                className="flex gap-2 text-sm text-[#E7ECF3] leading-relaxed"
              >
                <span className="text-[#8996AD] shrink-0">·</span>
                {task}
              </li>
            ))}
          </ul>
        )}

        {week.resources.length > 0 && (
          <div className="mt-3 flex flex-wrap gap-2">
            {week.resources.map((r, i) => {
              const chip =
                'text-[0.6875rem] tracking-[0.1em] uppercase text-[#8996AD] px-2 py-1 rounded border border-white/[0.06]'
              const typeName = resourceTypeLabel(r.type)
              const label = (
                <>
                  {typeName && (
                    <span className="text-[#7CFFC4]/80 mr-1.5">{typeName}</span>
                  )}
                  {r.title}
                </>
              )
              return safeHref(r.url) ? (
                <PageLink
                  key={i}
                  url={r.url}
                  className={`${chip} hover:text-[#E7ECF3] hover:border-[#7CFFC4]/40 transition-colors`}
                >
                  {label}
                </PageLink>
              ) : (
                <span key={i} className={chip}>
                  {label}
                </span>
              )
            })}
          </div>
        )}
      </div>
    </div>
  )
}

// ═════════════════════════════════════════════════════════════
// Shared UI
// ═════════════════════════════════════════════════════════════

function PanelSkeleton({ lines }: { lines: number }) {
  const t = useT()
  return (
    <div className="max-w-4xl space-y-6">
      <div className="flex items-center gap-3 text-[#8996AD]">
        <Loader2 size={16} className={SPIN} aria-hidden="true" />
        <span className="text-sm">{t('analysis.analyzing')}</span>
      </div>
      <div className="space-y-3">
        {Array.from({ length: lines }).map((_, i) => (
          <div
            key={i}
            className={`h-4 bg-white/[0.04] rounded ${PULSE}`}
            style={{ width: `${60 + Math.random() * 30}%` }}
          />
        ))}
      </div>
    </div>
  )
}

function EmptyPanel({ message }: { message: string }) {
  return (
    <div className="text-sm text-[#8996AD] flex items-center gap-2">
      <Loader2 size={14} className={SPIN} aria-hidden="true" />
      {message}
    </div>
  )
}

// ═════════════════════════════════════════════════════════════
// Helpers
// ═════════════════════════════════════════════════════════════

function showAnalysisError(err: unknown) {
  const detail = axios.isAxiosError(err) ? err.response?.data?.detail : undefined
  toast.error(typeof detail === 'string' ? detail : translate('analysis.failed'))
}

function scoreToneColor(score: number): string {
  if (score >= 75) return '#7CFFC4'  // signal green
  if (score >= 50) return '#E7ECF3'  // neutral
  return '#FF6B6B'                    // warning coral
}