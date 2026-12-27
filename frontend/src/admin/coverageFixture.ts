// A small coverage answer for the tests of the knowledge-status screen. It belongs to the tests.

import type {
  CoverageCell,
  CoverageGap,
  CoverageStatus,
  KnowledgeCoverage,
} from '../services/api'

export function cell(
  family: string,
  type: string,
  docs: number,
  status: CoverageStatus,
  extra: Partial<CoverageCell> = {},
): CoverageCell {
  return {
    family,
    type,
    content_types: ['interview_question'],
    recommended: true,
    docs,
    fallback_docs: 0,
    status,
    shares_with: [],
    ...extra,
  }
}

export function gap(family: string, extra: Partial<CoverageGap> = {}): CoverageGap {
  return {
    family,
    types: ['technical'],
    content_types: ['interview_question', 'concept_note'],
    docs: 0,
    fallback_docs: 0,
    status: 'gap',
    ...extra,
  }
}

/** Two families by three types, one cell of each kind. */
export function coverage(extra: Partial<KnowledgeCoverage> = {}): KnowledgeCoverage {
  return {
    summary: {
      minimum: 3,
      total_cells: 6,
      recommended_cells: 10,
      ok: 5,
      thin: 2,
      gap: 3,
      not_needed: 1,
      counted_docs: 1234,
      expired_docs: 2,
      ignored_rows: 5,
    },
    families: ['marketing', 'healthcare'],
    types: ['technical', 'behavioral', 'aptitude'],
    cells: [
      cell('marketing', 'technical', 4, 'ok'),
      cell('marketing', 'behavioral', 1, 'thin'),
      cell('marketing', 'aptitude', 0, 'not_needed', { content_types: [] }),
      cell('healthcare', 'technical', 0, 'gap'),
      cell('healthcare', 'behavioral', 2, 'ok', { recommended: false }),
      cell('healthcare', 'aptitude', 0, 'not_needed', { content_types: [] }),
    ],
    gaps: [
      gap('healthcare', { types: ['technical', 'case'] }),
      gap('marketing', {
        types: ['behavioral'],
        content_types: ['behavioral_question', 'experience'],
        docs: 1,
        fallback_docs: 2,
        status: 'thin',
      }),
    ],
    ...extra,
  }
}