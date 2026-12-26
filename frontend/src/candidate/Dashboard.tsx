import { useEffect, useId, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import toast from 'react-hot-toast'
import { LogOut, Plus, FileText, Briefcase, ArrowRight, Loader2, Mic } from 'lucide-react'
import {
  candidateAPI,
  type ResumeSummary,
  type JDSummary,
} from '../services/api'
import ResumeUpload from '../candidate/ResumeUpload'
import ProfileFormModal from '../candidate/ProfileFormModal'
import { resumeCardCaption } from '../candidate/profileModel'
import { formatShortDate, t as translate, useT } from '../i18n'
import LanguageSwitcher from '../i18n/LanguageSwitcher'
import { FOCUS_RING, PULSE, SPIN, TAP_TARGET } from '../shared/a11y'
import LiveStatus from '../shared/LiveStatus'
import { useDocumentTitle } from '../shared/useDocumentTitle'

type SelectionState = {
  resumeId: string | null
  jdId: string | null
}

export default function CandidateDashboard() {
  const t = useT()
  const navigate = useNavigate()
  const [resumes, setResumes] = useState<ResumeSummary[]>([])
  const [jds, setJds] = useState<JDSummary[]>([])
  const [loading, setLoading] = useState(true)
  const [selection, setSelection] = useState<SelectionState>({ resumeId: null, jdId: null })
  const [showUpload, setShowUpload] = useState<'resume' | 'jd' | null>(null)
  const [showProfile, setShowProfile] = useState(false)

  useEffect(() => {
    void refresh()
  }, [])

  async function refresh() {
    try {
      const [resumesRes, jdsRes] = await Promise.all([
        candidateAPI.listResumes(),
        candidateAPI.listJDs(),
      ])
      setResumes(resumesRes.data)
      setJds(jdsRes.data)
    } catch {
      // Said when the request fails, in the language then in use (and so not a dependency of the effect).
      toast.error(translate('workspace.loadFailed'))
    } finally {
      setLoading(false)
    }
  }

  function handleLogout() {
    localStorage.removeItem('access_token')
    localStorage.removeItem('refresh_token')
    navigate('/login')
  }

  function handleAnalyze() {
    if (!selection.resumeId || !selection.jdId) return
    navigate(
      `/candidate/analysis?resume=${selection.resumeId}&jd=${selection.jdId}`,
    )
  }

  // Not memoised: it is cheap, and the words must follow the language.
  const statusSentence = buildStatus(resumes, jds)
  const canAnalyze = selection.resumeId && selection.jdId
  useDocumentTitle(t('pageTitle.workspace'))

  return (
    // The bar with the Analyze button is fixed to the bottom: room under the content keeps it
    // from covering the last cards (and what has the focus).
    <div className={`min-h-screen bg-[#0B1220] text-[#E7ECF3] font-sans ${canAnalyze ? 'pb-24' : ''}`}>
      {/* ── Nav ─────────────────────────────────────────────── */}
      <nav className="border-b border-white/[0.06] px-8 py-4 flex flex-wrap items-center justify-between gap-x-6 gap-y-2">
        <div className="flex items-center gap-2 text-sm">
          <span className="text-[#7CFFC4]">◆</span>
          <span className="font-medium tracking-tight">{t('common.appName')}</span>
        </div>
        <div className="flex flex-wrap items-center gap-x-6 gap-y-1">
          <LanguageSwitcher />
          <button
            onClick={() => navigate('/candidate/interview')}
            className={`text-xs text-[#8996AD] hover:text-[#7CFFC4] flex items-center gap-1.5 rounded transition-colors ${TAP_TARGET} ${FOCUS_RING}`}
          >
            <Mic size={14} aria-hidden="true" />
            {t('common.mockInterview')}
          </button>
          <button
            onClick={handleLogout}
            className={`text-xs text-[#8996AD] hover:text-[#E7ECF3] flex items-center gap-1.5 rounded transition-colors ${TAP_TARGET} ${FOCUS_RING}`}
          >
            <LogOut size={14} aria-hidden="true" />
            {t('common.signOut')}
          </button>
        </div>
      </nav>

      <main aria-busy={loading}>
        {/* The headline is also said aloud when it appears and when it changes (a resume was added). */}
        <LiveStatus message={loading ? t('workspace.loading') : statusSentence.headline} />
        {/* ── Status hero ─────────────────────────────────────── */}
        <section className="px-8 py-16 border-b border-white/[0.06]">
          <p className="text-[0.6875rem] tracking-[0.2em] uppercase text-[#8996AD] mb-6">
            {t('common.workspace')}
          </p>
          <h1
            className="text-4xl md:text-5xl leading-tight tracking-tight text-[#E7ECF3]"
            style={{ fontFamily: '"Instrument Serif", "Iowan Old Style", Georgia, serif' }}
          >
            {loading ? <SkeletonHero /> : statusSentence.headline}
          </h1>
          {!loading && statusSentence.action && (
            <p className="mt-4 text-sm text-[#8996AD]">
              <span className="text-[#7CFFC4]">→</span> {statusSentence.action}
            </p>
          )}
        </section>

        {/* ── Two-column workspace ────────────────────────────── */}
        <div className="grid grid-cols-1 md:grid-cols-2 divide-y md:divide-y-0 md:divide-x divide-white/[0.06]">
          {/* Resumes column */}
          <Column
            eyebrow={t('workspace.resumesEyebrow')}
            count={resumes.length}
            onAdd={() => setShowUpload('resume')}
            addLabel={t('workspace.uploadPdf')}
            extra={{ label: t('workspace.noResumeYet'), onClick: () => setShowProfile(true) }}
          >
            {loading ? (
              <ColumnSkeleton />
            ) : resumes.length === 0 ? (
              <EmptyState
                icon={<FileText size={20} aria-hidden="true" />}
                title={t('workspace.noResumesTitle')}
                hint={t('workspace.noResumesHint')}
                cta={t('workspace.uploadPdf')}
                onClick={() => setShowUpload('resume')}
                secondary={{
                  label: t('workspace.noResumeLink'),
                  onClick: () => setShowProfile(true),
                }}
              />
            ) : (
              <div className="space-y-3">
                {resumes.map((r) => (
                  <ResumeCard
                    key={r.resume_id}
                    resume={r}
                    selected={selection.resumeId === r.resume_id}
                    onSelect={() =>
                      setSelection((s) => ({ ...s, resumeId: r.resume_id }))
                    }
                  />
                ))}
              </div>
            )}
          </Column>

          {/* JDs column */}
          <Column
            eyebrow={t('workspace.rolesEyebrow')}
            count={jds.length}
            onAdd={() => setShowUpload('jd')}
            addLabel={t('workspace.addJd')}
          >
            {loading ? (
              <ColumnSkeleton />
            ) : jds.length === 0 ? (
              <EmptyState
                icon={<Briefcase size={20} aria-hidden="true" />}
                title={t('workspace.noRolesTitle')}
                hint={t('workspace.noRolesHint')}
                cta={t('workspace.addJd')}
                onClick={() => setShowUpload('jd')}
              />
            ) : (
              <div className="space-y-3">
                {jds.map((j) => (
                  <JDCard
                    key={j.jd_id}
                    jd={j}
                    selected={selection.jdId === j.jd_id}
                    onSelect={() =>
                      setSelection((s) => ({ ...s, jdId: j.jd_id }))
                    }
                  />
                ))}
              </div>
            )}
          </Column>
        </div>
      </main>

      {/* ── Analyze bar (fixed bottom when both selected) ──── */}
      {canAnalyze && (
        <div className="fixed bottom-0 inset-x-0 border-t border-white/[0.06] bg-[#141B2D]/95 backdrop-blur px-8 py-4 flex flex-wrap items-center justify-between gap-x-4 gap-y-2">
          <div className="text-sm text-[#8996AD]">
            {t('workspace.readyToAnalyze')}
          </div>
          <button
            onClick={handleAnalyze}
            className={`bg-[#7CFFC4] text-[#0B1220] px-5 py-2 rounded font-medium text-sm flex items-center gap-2 hover:bg-[#5DE9A8] transition-colors ${TAP_TARGET} ${FOCUS_RING}`}
          >
            {t('workspace.analyze')}
            <ArrowRight size={16} aria-hidden="true" />
          </button>
        </div>
      )}

      {/* ── Profile form (no resume yet) ────────────────────── */}
      {showProfile && (
        <ProfileFormModal
          onClose={() => setShowProfile(false)}
          onSuccess={() => {
            setShowProfile(false)
            void refresh()
          }}
        />
      )}

      {/* ── Upload modal ────────────────────────────────────── */}
      {showUpload && (
        <ResumeUpload
          mode={showUpload}
          onClose={() => setShowUpload(null)}
          onSuccess={() => {
            setShowUpload(null)
            void refresh()
          }}
        />
      )}
    </div>
  )
}

// ═════════════════════════════════════════════════════════════
// Sub-components
// ═════════════════════════════════════════════════════════════

function Column({
  eyebrow,
  count,
  onAdd,
  addLabel,
  extra,
  children,
}: {
  eyebrow: string
  count: number
  onAdd: () => void
  addLabel: string
  /** A second, quieter action next to the first one. */
  extra?: { label: string; onClick: () => void }
  children: React.ReactNode
}) {
  const titleId = useId()
  return (
    <section aria-labelledby={titleId} className="p-8 min-h-[400px]">
      <div className="flex items-center justify-between mb-6">
        <div className="flex items-baseline gap-3">
          <h2 id={titleId} className="text-[0.6875rem] font-normal tracking-[0.2em] uppercase text-[#8996AD]">
            {eyebrow}
          </h2>
          <span
            className="text-lg text-[#E7ECF3]"
            style={{ fontFamily: '"Instrument Serif", Georgia, serif' }}
          >
            {count}
          </span>
        </div>
        <div className="flex flex-wrap items-center gap-x-4 gap-y-1">
          {extra && (
            <button
              onClick={extra.onClick}
              className={`text-xs text-[#8996AD] hover:text-[#7CFFC4] underline-offset-2 hover:underline rounded transition-colors ${TAP_TARGET} ${FOCUS_RING}`}
            >
              {extra.label}
            </button>
          )}
          <button
            onClick={onAdd}
            className={`text-xs text-[#8996AD] hover:text-[#7CFFC4] flex items-center gap-1.5 rounded transition-colors ${TAP_TARGET} ${FOCUS_RING}`}
          >
            <Plus size={14} aria-hidden="true" />
            {addLabel}
          </button>
        </div>
      </div>
      {children}
    </section>
  )
}

function ResumeCard({
  resume,
  selected,
  onSelect,
}: {
  resume: ResumeSummary
  selected: boolean
  onSelect: () => void
}) {
  const t = useT()
  return (
    <button
      aria-pressed={selected}
      onClick={onSelect}
      className={`w-full text-left p-4 rounded border transition-all motion-reduce:transition-none scroll-mb-24 ${TAP_TARGET} ${FOCUS_RING} ${selected
          ? 'border-[#7CFFC4] bg-[#7CFFC4]/[0.04]'
          : 'border-white/[0.06] hover:border-white/[0.12]'
        }`}
    >
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <div className="text-[0.6875rem] tracking-[0.15em] uppercase text-[#8996AD] mb-1">
            {resumeCardCaption(resume, formatDate(resume.created_at))}
          </div>
          <div className="text-sm font-medium text-[#E7ECF3] break-words">
            {resume.name}
          </div>
        </div>
        {resume.ats_score !== null && (
          <div className="text-right shrink-0">
            <div
              className="text-2xl leading-none text-[#7CFFC4]"
              style={{ fontFamily: '"Instrument Serif", Georgia, serif' }}
            >
              {resume.ats_score}
            </div>
            <div className="text-[0.6875rem] tracking-[0.15em] uppercase text-[#8996AD] mt-0.5">
              {t('workspace.ats')}
            </div>
          </div>
        )}
      </div>
    </button>
  )
}

function JDCard({
  jd,
  selected,
  onSelect,
}: {
  jd: JDSummary
  selected: boolean
  onSelect: () => void
}) {
  const t = useT()
  return (
    <button
      aria-pressed={selected}
      onClick={onSelect}
      className={`w-full text-left p-4 rounded border transition-all motion-reduce:transition-none scroll-mb-24 ${TAP_TARGET} ${FOCUS_RING} ${selected
          ? 'border-[#7CFFC4] bg-[#7CFFC4]/[0.04]'
          : 'border-white/[0.06] hover:border-white/[0.12]'
        }`}
    >
      <div className="text-[0.6875rem] tracking-[0.15em] uppercase text-[#8996AD] mb-1">
        {t('workspace.addedWhen', { when: formatDate(jd.created_at) })}
      </div>
      <div className="text-sm font-medium text-[#E7ECF3] break-words">
        {jd.title}
      </div>
    </button>
  )
}

function EmptyState({
  icon,
  title,
  hint,
  cta,
  onClick,
  secondary,
}: {
  icon: React.ReactNode
  title: string
  hint: string
  cta: string
  onClick: () => void
  /** A quieter second choice under the main button. */
  secondary?: { label: string; onClick: () => void }
}) {
  return (
    <div className="border border-dashed border-white/[0.08] rounded p-8 text-center">
      <div className="text-[#8996AD] flex justify-center mb-3">{icon}</div>
      <div className="text-sm font-medium text-[#E7ECF3] mb-1">{title}</div>
      <div className="text-xs text-[#8996AD] mb-4">{hint}</div>
      <button
        onClick={onClick}
        className={`text-xs bg-white/[0.04] hover:bg-white/[0.08] text-[#E7ECF3] px-3 py-1.5 rounded border border-white/[0.08] transition-colors ${TAP_TARGET} ${FOCUS_RING}`}
      >
        {cta}
      </button>
      {secondary && (
        <div className="mt-3">
          <button
            onClick={secondary.onClick}
            className={`text-xs text-[#8996AD] hover:text-[#7CFFC4] underline-offset-2 hover:underline rounded transition-colors ${TAP_TARGET} ${FOCUS_RING}`}
          >
            {secondary.label}
          </button>
        </div>
      )}
    </div>
  )
}

function SkeletonHero() {
  const t = useT()
  return (
    <div className="flex items-center gap-3">
      <Loader2 size={24} className={`${SPIN} text-[#8996AD]`} aria-hidden="true" />
      <span className="text-[#8996AD]">{t('workspace.loading')}</span>
    </div>
  )
}

function ColumnSkeleton() {
  return (
    <div className="space-y-3">
      {[1, 2].map((i) => (
        <div key={i} className={`p-4 rounded border border-white/[0.06] ${PULSE}`}>
          <div className="h-3 w-20 bg-white/[0.06] rounded mb-2" />
          <div className="h-4 w-32 bg-white/[0.06] rounded" />
        </div>
      ))}
    </div>
  )
}

// ═════════════════════════════════════════════════════════════
// Helpers
// ═════════════════════════════════════════════════════════════

function formatDate(iso: string): string {
  const d = new Date(iso)
  const now = new Date()
  const diffMs = now.getTime() - d.getTime()
  const diffDays = Math.floor(diffMs / (1000 * 60 * 60 * 24))
  if (diffDays === 0) return translate('workspace.today')
  if (diffDays === 1) return translate('workspace.yesterday')
  if (diffDays < 7) return translate('workspace.daysAgo', { n: diffDays })
  return formatShortDate(d)
}

function buildStatus(
  resumes: ResumeSummary[],
  jds: JDSummary[],
): { headline: string; action: string | null } {
  const rCount = resumes.length
  const jCount = jds.length

  if (rCount === 0 && jCount === 0) {
    return { headline: translate('workspace.setUpHeadline'), action: translate('workspace.setUpAction') }
  }

  if (rCount === 0) {
    return {
      headline: translate('workspace.rolesNoResume', { roles: translate('workspace.roleCount', { count: jCount }) }),
      action: translate('workspace.rolesNoResumeAction'),
    }
  }

  if (jCount === 0) {
    return {
      headline: translate('workspace.resumesNoRoles', {
        resumes: translate('workspace.resumeCount', { count: rCount }),
      }),
      action: translate('workspace.resumesNoRolesAction'),
    }
  }

  return {
    headline: translate('workspace.resumesAndRoles', {
      resumes: translate('workspace.resumeCount', { count: rCount }),
      roles: translate('workspace.roleCount', { count: jCount }),
    }),
    action: translate('workspace.pairingAction'),
  }
}