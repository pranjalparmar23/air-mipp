import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { AlertCircle, Loader2, LogOut } from 'lucide-react'
import { adminAPI, type CoverageGap, type KnowledgeCoverage } from '../services/api'
import { errorMessage } from '../shared/errors'
import { FOCUS_RING_LIGHT, SPIN, TAP_TARGET } from '../shared/a11y'
import LiveStatus from '../shared/LiveStatus'
import { useDocumentTitle } from '../shared/useDocumentTitle'
import { formatNumber, t as translate, useT } from '../i18n'
import LanguageSwitcher from '../i18n/LanguageSwitcher'
import {
  DEFAULT_MINIMUM,
  GAPS_SHOWN,
  MINIMUM_CHOICES,
  TONE_CLASSES,
  cellKey,
  cellView,
  indexCells,
} from './coverageModel'

/**
 * The knowledge-status card (Phase 9, task 15, step 4): how many sourced documents the
 * knowledge layer holds for each role family and interview type, and what to ingest next.
 * Only an admin can open it; the server checks the role on every request.
 */
export default function KnowledgeStatus() {
  const t = useT()
  const navigate = useNavigate()
  useDocumentTitle(t('pageTitle.knowledge'))

  const [minimum, setMinimum] = useState<number>(DEFAULT_MINIMUM)
  const [coverage, setCoverage] = useState<KnowledgeCoverage | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [showAllGaps, setShowAllGaps] = useState(false)
  // Only the newest request may change the screen: an older answer that arrives late is ignored.
  const latest = useRef(0)

  const load = useCallback(async (wanted: number) => {
    const mine = ++latest.current
    setLoading(true)
    setError(null)
    try {
      const res = await adminAPI.getKnowledgeCoverage(wanted)
      if (mine !== latest.current) return
      setCoverage(res.data)
    } catch (err: unknown) {
      if (mine !== latest.current) return
      setError(errorMessage(err, translate('knowledge.loadFailed')))
    } finally {
      if (mine === latest.current) setLoading(false)
    }
  }, [])

  useEffect(() => {
    void load(minimum)
  }, [load, minimum])

  function handleLogout() {
    localStorage.removeItem('access_token')
    localStorage.removeItem('refresh_token')
    localStorage.removeItem('user_role')
    navigate('/login')
  }

  return (
    <div className="min-h-screen bg-slate-50 text-slate-900">
      <header className="bg-white border-b border-slate-200 px-6 py-3 flex items-center justify-between">
        <p className="flex items-center gap-2 text-sm font-medium">
          <span>{t('common.appName')}</span>
          <span className="text-xs uppercase tracking-wide text-slate-600">{t('knowledge.role')}</span>
        </p>
        <div className="flex items-center gap-4">
          <LanguageSwitcher tone="light" />
          <button
            type="button"
            onClick={handleLogout}
            className={`text-sm text-slate-600 hover:text-slate-900 flex items-center gap-1.5 rounded px-2 ${TAP_TARGET} ${FOCUS_RING_LIGHT}`}
          >
            <LogOut className="w-4 h-4" aria-hidden="true" />
            {t('common.signOut')}
          </button>
        </div>
      </header>

      <main className="max-w-6xl mx-auto px-6 py-8 space-y-8">
        <div>
          <h1 className="text-2xl font-semibold">{t('knowledge.title')}</h1>
          <p className="mt-2 text-sm text-slate-600 max-w-3xl">{t('knowledge.intro')}</p>
        </div>

        <div className="flex items-center gap-3">
          <label htmlFor="coverage-minimum" className="text-sm font-medium text-slate-700">
            {t('knowledge.minimumLabel')}
          </label>
          <select
            id="coverage-minimum"
            value={minimum}
            onChange={(e) => setMinimum(Number(e.target.value))}
            className={`bg-white border border-slate-500 rounded-lg px-3 py-2 text-sm ${TAP_TARGET} ${FOCUS_RING_LIGHT}`}
          >
            {MINIMUM_CHOICES.map((n) => (
              <option key={n} value={n}>
                {formatNumber(n, String(n))}
              </option>
            ))}
          </select>
        </div>

        <LiveStatus message={loading ? t('knowledge.loading') : ''} />

        {loading && coverage === null && (
          <p className="flex items-center gap-2 text-sm text-slate-600">
            <Loader2 className={`w-4 h-4 ${SPIN}`} aria-hidden="true" />
            {t('knowledge.loading')}
          </p>
        )}

        {error !== null && (
          <div
            role="alert"
            className="border border-red-300 bg-red-50 rounded-lg p-4 flex items-center justify-between gap-4"
          >
            <p className="flex items-center gap-2 text-sm text-red-900">
              <AlertCircle className="w-4 h-4 shrink-0" aria-hidden="true" />
              {error}
            </p>
            <button
              type="button"
              onClick={() => void load(minimum)}
              className={`text-sm bg-white border border-slate-500 rounded-lg px-3 py-1.5 ${TAP_TARGET} ${FOCUS_RING_LIGHT}`}
            >
              {t('common.tryAgain')}
            </button>
          </div>
        )}

        {coverage !== null && (
          <div className={loading ? 'opacity-60' : ''} aria-busy={loading}>
            <Summary coverage={coverage} />
            <Grid coverage={coverage} />
            <Gaps
              gaps={coverage.gaps}
              showAll={showAllGaps}
              onToggle={() => setShowAllGaps((v) => !v)}
            />
          </div>
        )}
      </main>
    </div>
  )
}

function Summary({ coverage }: { coverage: KnowledgeCoverage }) {
  const t = useT()
  const s = coverage.summary
  const tiles = [
    { key: 'ok', label: t('knowledge.enough'), value: s.ok, tone: TONE_CLASSES.ok },
    { key: 'thin', label: t('knowledge.thin'), value: s.thin, tone: TONE_CLASSES.thin },
    { key: 'gap', label: t('knowledge.none'), value: s.gap, tone: TONE_CLASSES.gap },
    { key: 'docs', label: t('knowledge.counted'), value: s.counted_docs, tone: 'bg-white text-slate-900' },
  ]
  return (
    <section aria-label={t('knowledge.summaryLabel')} className="mb-8">
      <dl className="grid grid-cols-2 md:grid-cols-4 gap-3">
        {tiles.map((tile) => (
          <div key={tile.key} className={`rounded-lg border border-slate-200 p-4 ${tile.tone}`}>
            <dt className="text-sm">{tile.label}</dt>
            <dd className="text-2xl font-semibold">{formatNumber(tile.value, String(tile.value))}</dd>
          </div>
        ))}
      </dl>
      <p className="mt-3 text-sm text-slate-600">
        {t('knowledge.ofCells', { total: formatNumber(s.recommended_cells, String(s.recommended_cells)) })}
        {' · '}
        {t('knowledge.leftOut', {
          expired: formatNumber(s.expired_docs, String(s.expired_docs)),
          ignored: formatNumber(s.ignored_rows, String(s.ignored_rows)),
        })}
      </p>
    </section>
  )
}

function Grid({ coverage }: { coverage: KnowledgeCoverage }) {
  const t = useT()
  const cells = useMemo(() => indexCells(coverage), [coverage])
  return (
    <section className="mb-8">
      <h2 className="text-lg font-semibold mb-2">{t('knowledge.gridTitle')}</h2>
      <p className="text-sm text-slate-600 mb-3 max-w-3xl">{t('knowledge.legend')}</p>
      <div
        role="region"
        tabIndex={0}
        aria-label={t('knowledge.gridTitle')}
        className={`overflow-x-auto rounded-lg border border-slate-200 bg-white ${FOCUS_RING_LIGHT}`}
      >
        <table className="w-full text-sm border-collapse">
          <caption className="sr-only">{t('knowledge.gridCaption')}</caption>
          <thead>
            <tr>
              <th scope="col" className="text-left p-3 font-medium text-slate-700">
                {t('knowledge.family')}
              </th>
              {coverage.types.map((type) => (
                <th key={type} scope="col" className="text-right p-3 font-medium text-slate-700">
                  {type}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {coverage.families.map((family) => (
              <tr key={family} className="border-t border-slate-200">
                <th scope="row" className="text-left p-3 font-medium text-slate-900">
                  {family}
                </th>
                {coverage.types.map((type) => {
                  const cell = cells.get(cellKey(family, type))
                  if (!cell) return <td key={type} />
                  const view = cellView(cell)
                  return (
                    <td
                      key={type}
                      aria-label={view.label}
                      className={`p-3 text-right whitespace-nowrap ${TONE_CLASSES[view.tone]}`}
                    >
                      {view.text}
                    </td>
                  )
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  )
}

function Gaps({
  gaps,
  showAll,
  onToggle,
}: {
  gaps: CoverageGap[]
  showAll: boolean
  onToggle: () => void
}) {
  const t = useT()
  const shown = showAll ? gaps : gaps.slice(0, GAPS_SHOWN)
  return (
    <section>
      <h2 className="text-lg font-semibold mb-3">{t('knowledge.gapsTitle')}</h2>
      {gaps.length === 0 ? (
        <p className="text-sm text-slate-600">{t('knowledge.gapsNone')}</p>
      ) : (
        <>
          <ol className="space-y-3">
            {shown.map((gap) => (
              <li
                key={`${gap.family}|${gap.content_types.join(',')}`}
                className="bg-white border border-slate-200 rounded-lg p-4"
              >
                <p className="text-sm">
                  <span
                    className={`inline-block rounded px-2 py-0.5 text-xs font-medium mr-2 ${
                      gap.status === 'gap' ? TONE_CLASSES.gap : TONE_CLASSES.thin
                    }`}
                  >
                    {gap.status === 'gap' ? t('knowledge.gapNone') : t('knowledge.gapThin')}
                  </span>
                  <strong>{gap.family}</strong> {t('knowledge.gapFor', { types: gap.types.join(', ') })}
                </p>
                <p className="mt-1 text-sm text-slate-600">
                  {t('knowledge.gapNeeds', { content: gap.content_types.join(', ') })}
                </p>
                <p className="mt-1 text-sm text-slate-600">
                  {t('knowledge.gapCounts', { count: gap.docs, general: gap.fallback_docs })}
                </p>
              </li>
            ))}
          </ol>
          {gaps.length > GAPS_SHOWN && (
            <button
              type="button"
              onClick={onToggle}
              aria-expanded={showAll}
              className={`mt-3 text-sm text-blue-700 hover:text-blue-900 underline rounded px-1 ${TAP_TARGET} ${FOCUS_RING_LIGHT}`}
            >
              {showAll ? t('knowledge.showFewer') : t('knowledge.showAll', { count: gaps.length })}
            </button>
          )}
        </>
      )}
    </section>
  )
}