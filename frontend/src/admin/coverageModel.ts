// What the knowledge-status screen shows for each cell of the coverage matrix (Phase 9, task 15,
// step 4). The words come from the catalog; this file only decides which words and which colour.

import { formatNumber, t } from '../i18n'
import type { CoverageCell, KnowledgeCoverage } from '../services/api'

/** The numbers of documents an admin can ask for. The server accepts 1 to 100. */
export const MINIMUM_CHOICES = [1, 2, 3, 5, 10] as const
/** What the server uses when no minimum is sent. */
export const DEFAULT_MINIMUM = 3
/** How many gaps are listed before "Show all". */
export const GAPS_SHOWN = 10

export type CellTone = 'ok' | 'thin' | 'gap' | 'muted'

export interface CellView {
  /** What the cell shows. Not by colour alone: a thin or missing cell says so in words. */
  text: string
  /** What a screen reader says for the cell. */
  label: string
  tone: CellTone
}

/** The cells by family and type, so the grid does not search the list for every cell. */
export function indexCells(coverage: KnowledgeCoverage): Map<string, CoverageCell> {
  return new Map(coverage.cells.map((cell) => [cellKey(cell.family, cell.type), cell]))
}

export function cellKey(family: string, type: string): string {
  return `${family}\u0000${type}`
}

function statusWord(cell: CoverageCell): string {
  if (cell.status === 'not_needed') return t('knowledge.statusNoContent')
  if (!cell.recommended) return t('knowledge.statusNotJudged')
  if (cell.status === 'ok') return t('knowledge.statusOk')
  if (cell.status === 'thin') return t('knowledge.statusThin')
  return t('knowledge.statusNone')
}

export function cellView(cell: CoverageCell): CellView {
  const label = t('knowledge.cellLabel', {
    count: cell.docs,
    family: cell.family,
    type: cell.type,
    status: statusWord(cell),
  })
  const docs = formatNumber(cell.docs, String(cell.docs))
  // i18n-ignore: a dash and a bracket are marks, not words
  if (cell.status === 'not_needed') return { text: '–', label, tone: 'muted' }
  if (!cell.recommended) return { text: `(${docs})`, label, tone: 'muted' }
  if (cell.status === 'thin') {
    return { text: `${docs} · ${t('knowledge.statusThin')}`, label, tone: 'thin' }
  }
  if (cell.status === 'gap') {
    return { text: `${docs} · ${t('knowledge.statusNone')}`, label, tone: 'gap' }
  }
  return { text: docs, label, tone: 'ok' }
}

/** The classes for a cell: a colour that helps, never the only sign. */
export const TONE_CLASSES: Record<CellTone, string> = {
  ok: 'bg-green-50 text-green-900',
  thin: 'bg-amber-50 text-amber-900',
  gap: 'bg-red-50 text-red-900',
  muted: 'text-slate-600',
}