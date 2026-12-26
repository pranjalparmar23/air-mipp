import { useCallback, useEffect, useRef, useState } from 'react'
import { useNavigate, useParams } from 'react-router-dom'
import toast from 'react-hot-toast'
import { ArrowLeft, Check, Loader2, RotateCcw, TrendingUp } from 'lucide-react'
import { candidateAPI, type InterviewFeedback as Feedback } from '../services/api'
import { FOCUS_RING, SPIN, TAP_TARGET } from '../shared/a11y'
import { errorMessage } from '../shared/errors'
import { useDocumentTitle } from '../shared/useDocumentTitle'
import DeliveryCard from './DeliveryCard'
import { dimensionsOf } from './feedbackDimensions'
import { roleAtCompany, setupLine } from './interviewSetupLine'
import { formatDecimal, t as translate, useT } from '../i18n'

const SERIF = { fontFamily: '"Instrument Serif", "Iowan Old Style", Georgia, serif' }

export default function InterviewFeedback() {
  const t = useT()
  const { sessionId } = useParams<{ sessionId: string }>()
  const navigate = useNavigate()
  const [feedback, setFeedback] = useState<Feedback | null>(null)
  const [loading, setLoading] = useState(true)
  const [failed, setFailed] = useState(false)
  // The page that comes after "Reviewing your interview…" replaces it, so a keyboard or
  // screen reader user would be left on nothing. Its heading takes the focus instead.
  const headingRef = useRef<HTMLHeadingElement>(null)

  const load = useCallback(async () => {
    if (!sessionId) return
    setLoading(true)
    setFailed(false)
    try {
      const { data } = await candidateAPI.getInterviewFeedback(sessionId)
      if (data.parse_error) {
        setFailed(true)
      } else {
        setFeedback(data)
      }
    } catch (err: unknown) {
      toast.error(errorMessage(err, translate('feedback.generateFailed')))
      setFailed(true)
    } finally {
      setLoading(false)
    }
  }, [sessionId])

  useEffect(() => {
    void load()
  }, [load])

  // What the interview was: the role and how it was set up. The feedback does not carry it,
  // so it is read from the interview itself. It is only a line of context: if it does not
  // come, the page is as it was, with no message about it.
  const [about, setAbout] = useState('')
  useEffect(() => {
    if (!sessionId) return
    let current = true
    candidateAPI
      .getInterviewSession(sessionId)
      .then(({ data }) => {
        if (!current) return
        const place = roleAtCompany(data.role, data.company)
        setAbout([place, setupLine(data.config)].filter((part) => part !== '').join(' · '))
      })
      .catch(() => {})
    return () => {
      current = false
    }
  }, [sessionId])

  useEffect(() => {
    if (!loading) headingRef.current?.focus()
  }, [loading, failed])

  useDocumentTitle(
    loading
      ? t('feedback.reviewing')
      : failed || !feedback
        ? t('feedback.scoreFailedTitle')
        : t('feedback.yourFeedback'),
  )

  if (loading) {
    return (
      <div
        role="status"
        className="min-h-screen bg-[#0B1220] text-[#8996AD] flex flex-col items-center justify-center gap-4"
      >
        <Loader2 size={24} className={`${SPIN} text-[#7CFFC4]`} />
        <p className="text-sm">{t('feedback.reviewing')}</p>
        <p className="text-xs text-[#8996AD]">{t('feedback.reviewingWait')}</p>
      </div>
    )
  }

  if (failed || !feedback) {
    return (
      <div className="min-h-screen bg-[#0B1220] text-[#E7ECF3] flex flex-col items-center justify-center gap-5 px-8 text-center">
        <h1
          ref={headingRef}
          tabIndex={-1}
          className="text-3xl outline-none"
          style={SERIF}
        >
          {t('feedback.failedHeading')}
        </h1>
        <p className="text-sm text-[#8996AD] max-w-md">
          {t('feedback.failedBody')}
        </p>
        <div className="flex gap-3">
          <button
            onClick={() => void load()}
            className={`${TAP_TARGET} bg-[#7CFFC4] text-[#0B1220] px-5 py-2 rounded font-medium text-sm flex items-center gap-2 hover:bg-[#5DE9A8] transition-colors ${FOCUS_RING}`}
          >
            <RotateCcw size={14} />
            {t('common.tryAgain')}
          </button>
          <button
            onClick={() => navigate(`/candidate/interview/${sessionId}`)}
            className={`${TAP_TARGET} rounded text-sm text-[#8996AD] hover:text-[#E7ECF3] px-3 transition-colors ${FOCUS_RING}`}
          >
            {t('feedback.backToInterview')}
          </button>
        </div>
      </div>
    )
  }

  // What the interview was scored on comes with the feedback (its rubric), so a technical
  // interview and a board interview each show their own axes. Feedback with no rubric shows
  // the four it always had.
  const dimensions = dimensionsOf(feedback)
  const values = dimensions.map((d) => feedback.scores[d.key] ?? 0)

  return (
    <div className="min-h-screen bg-[#0B1220] text-[#E7ECF3] font-sans pb-16">
      <nav className="border-b border-white/[0.06] px-8 py-4 flex items-center justify-between">
        <button
          onClick={() => navigate('/candidate')}
          className={`${TAP_TARGET} rounded px-2 text-xs text-[#8996AD] hover:text-[#E7ECF3] flex items-center gap-1.5 transition-colors ${FOCUS_RING}`}
        >
          <ArrowLeft size={14} />
          {t('common.workspace')}
        </button>
        <button
          onClick={() => navigate('/candidate/interview')}
          className={`${TAP_TARGET} rounded px-2 text-xs text-[#8996AD] hover:text-[#7CFFC4] flex items-center gap-1.5 transition-colors ${FOCUS_RING}`}
        >
          <RotateCcw size={14} />
          {t('feedback.practiseAgain')}
        </button>
      </nav>

      <main>
        <h1 ref={headingRef} tabIndex={-1} className="sr-only">
          {t('feedback.yourFeedback')}
        </h1>

        {about !== '' && (
          <p className="px-8 pt-8 text-xs tracking-wide text-[#8996AD]">{about}</p>
        )}

        {/* ── Overall ───────────────────────────────────────── */}
        <section className="px-8 py-16 border-b border-white/[0.06] grid grid-cols-1 md:grid-cols-[auto_1fr] gap-10 items-center">
          <div>
            <h2 className="text-[10px] font-normal tracking-[0.2em] uppercase text-[#8996AD] mb-4">
              {t('feedback.overallScore')}
            </h2>
            <div className="flex items-baseline gap-2">
              <span
                className="text-8xl leading-none"
                style={{ ...SERIF, color: scoreColor(feedback.overall_score) }}
              >
                {formatDecimal(feedback.overall_score, 1)}
              </span>
              <span className="text-2xl text-[#8996AD]" style={SERIF}>
                {t('feedback.outOfTen')}
              </span>
            </div>
            <p className="mt-3 text-xs" style={{ color: scoreColor(feedback.overall_score) }}>
              {verdict(feedback.overall_score)}
            </p>
          </div>
          {feedback.summary && (
            <p className="text-xl md:text-2xl leading-snug text-[#E7ECF3]/90 max-w-2xl" style={SERIF}>
              {feedback.summary}
            </p>
          )}
        </section>

        {/* ── Radar + score cards ───────────────────────────── */}
        <section className="grid grid-cols-1 md:grid-cols-2 divide-y md:divide-y-0 md:divide-x divide-white/[0.06] border-b border-white/[0.06]">
          <div className="p-8 flex items-center justify-center">
            <Radar
              labels={dimensions.map((d) => d.short)}
              names={dimensions.map((d) => d.label)}
              values={values}
            />
          </div>
          <div className="p-8 space-y-5">
            <h2 className="text-[10px] font-normal tracking-[0.2em] uppercase text-[#8996AD]">
              {t('feedback.breakdown')}
            </h2>
            {dimensions.map((d, i) => (
              <ScoreRow key={d.key} label={d.label} value={values[i]} />
            ))}
          </div>
        </section>

        {/* ── How the spoken answers sounded (only when something was spoken) ── */}
        <DeliveryCard delivery={feedback.delivery} />

        {/* ── Strengths / improvements ──────────────────────── */}
        <section className="grid grid-cols-1 md:grid-cols-2 divide-y md:divide-y-0 md:divide-x divide-white/[0.06]">
          <ListColumn
            eyebrow={t('feedback.whatWorked')}
            icon={<Check size={14} className="text-[#7CFFC4]" />}
            items={feedback.strengths}
            empty={t('feedback.noStrengths')}
          />
          <ListColumn
            eyebrow={t('feedback.workOnNext')}
            icon={<TrendingUp size={14} className="text-[#FFC857]" />}
            items={feedback.improvements}
            empty={t('feedback.noImprovements')}
          />
        </section>
      </main>
    </div>
  )
}

// ═════════════════════════════════════════════════════════════
// Sub-components
// ═════════════════════════════════════════════════════════════

function ScoreRow({ label, value }: { label: string; value: number }) {
  return (
    <div>
      <div className="flex items-baseline justify-between mb-2">
        <span className="text-sm text-[#E7ECF3]">{label}</span>
        <span className="text-lg leading-none" style={{ ...SERIF, color: scoreColor(value) }}>
          {formatDecimal(value, 1)}
        </span>
      </div>
      <div className="h-1 bg-white/[0.06] rounded overflow-hidden">
        <div
          className="h-1 rounded transition-all duration-700 motion-reduce:transition-none"
          style={{ width: `${(value / 10) * 100}%`, background: scoreColor(value) }}
        />
      </div>
    </div>
  )
}

function ListColumn({
  eyebrow,
  icon,
  items,
  empty,
}: {
  eyebrow: string
  icon: React.ReactNode
  items: string[]
  empty: string
}) {
  return (
    <div className="p-8">
      <h2 className="text-[10px] font-normal tracking-[0.2em] uppercase text-[#8996AD] mb-5">{eyebrow}</h2>
      {items.length === 0 ? (
        <p className="text-sm text-[#8996AD]">{empty}</p>
      ) : (
        <ul className="space-y-4">
          {items.map((item, i) => (
            <li key={i} className="flex gap-3 text-sm leading-relaxed text-[#E7ECF3]/90">
              <span className="mt-1 shrink-0">{icon}</span>
              <span>{item}</span>
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}

/** Dependency-free SVG radar chart. Values are 0–10, one axis per label. */
function Radar({
  labels,
  names,
  values,
}: {
  /** Short, drawn beside each corner. */
  labels: string[]
  /** Full, for a screen reader. */
  names: string[]
  values: number[]
}) {
  // Wide enough for the longest axis name of a five-axis rubric ("Strengths & gaps") beside
  // a corner at the side, which a 400-wide chart cut off.
  const t = useT()
  const width = 480
  const height = 320
  const cx = width / 2
  const cy = height / 2
  const radius = 100
  const n = labels.length

  const point = (i: number, v: number): [number, number] => {
    const angle = (Math.PI * 2 * i) / n - Math.PI / 2
    const r = (Math.max(0, Math.min(10, v)) / 10) * radius
    return [cx + r * Math.cos(angle), cy + r * Math.sin(angle)]
  }
  const polygon = (v: number) =>
    labels.map((_, i) => point(i, v).join(',')).join(' ')
  const shape = values.map((v, i) => point(i, v).join(',')).join(' ')

  return (
    <svg
      viewBox={`0 0 ${width} ${height}`}
      className="w-full max-w-[480px]"
      role="img"
      aria-label={t('feedback.radarLabel', {
        scores: names
          .map((name, i) => t('feedback.scoreOfName', { name, value: values[i] }))
          .join(', '),
      })}
    >
      {[2.5, 5, 7.5, 10].map((ring) => (
        <polygon
          key={ring}
          points={polygon(ring)}
          fill="none"
          stroke="rgba(255,255,255,0.08)"
          strokeWidth={1}
        />
      ))}
      {labels.map((_, i) => {
        const [x, y] = point(i, 10)
        return <line key={i} x1={cx} y1={cy} x2={x} y2={y} stroke="rgba(255,255,255,0.08)" />
      })}
      <polygon
        points={shape}
        fill="rgba(124,255,196,0.14)"
        stroke="#7CFFC4"
        strokeWidth={1.5}
        strokeLinejoin="round"
      />
      {values.map((v, i) => {
        const [x, y] = point(i, v)
        return <circle key={i} cx={x} cy={y} r={3} fill="#7CFFC4" />
      })}
      {labels.map((label, i) => {
        const [x, y] = point(i, 12.4)
        const anchor = Math.abs(x - cx) < 4 ? 'middle' : x > cx ? 'start' : 'end'
        return (
          <text
            key={`${i}:${label}`}
            x={x}
            y={y}
            textAnchor={anchor}
            dominantBaseline="middle"
            fontSize={11}
            fill="#8996AD"
          >
            {label}
          </text>
        )
      })}
    </svg>
  )
}

// ═════════════════════════════════════════════════════════════
// Helpers
// ═════════════════════════════════════════════════════════════

function scoreColor(score: number): string {
  if (score >= 7.5) return '#7CFFC4'
  if (score >= 5) return '#FFC857'
  return '#FF7A7A'
}

function verdict(score: number): string {
  if (score >= 8.5) return translate('feedback.verdictTop')
  if (score >= 7) return translate('feedback.verdictStrong')
  if (score >= 5) return translate('feedback.verdictPromising')
  return translate('feedback.verdictLow')
}