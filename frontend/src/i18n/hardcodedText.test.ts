// A guard against new hard-coded text (Phase 9, task 12, step 5).
//
// Every word a screen shows must come from the catalog (see the note at the top of
// i18n/index.ts), or a person who picked Hindi meets English in the middle of a page. This test
// reads each source file of the app with the TypeScript parser and fails on text written
// straight into the code:
//
//   - words between JSX tags:            <p>Save</p>
//   - text props with a literal:         placeholder="Name", heading="Based on", label={'Go'}
//   - any other prop with a sentence:    data-note="Not shown"
//   - a toast with a literal:            toast.error('Failed')   (toast(t('x')) is fine)
//   - a sentence kept in a constant:     const HINT = 'Try again later'
//
// Text that goes through t(), translate() or useT() is never flagged: the scan does not look
// inside a call. To keep a literal on purpose (a name, a technical value), write
// `// i18n-ignore: <why>` on the same line or the line above. A whole file that stays English
// by decision goes in ENGLISH_ON_PURPOSE below, with the reason.

import ts from 'typescript'
import { describe, expect, it } from 'vitest'

// ── The scan ──────────────────────────────────────────────────────────────────

export interface Finding {
  line: number
  kind: string
  text: string
}

/** Props whose value is read by a person (or a screen reader). */
const TEXT_PROPS = new Set([
  'placeholder',
  'title',
  'alt',
  'label',
  'heading',
  'hint',
  'message',
  'description',
  'caption',
  'legend',
  'tooltip',
  'helperText',
  'emptyText',
  'text',
  'aria-label',
  'aria-description',
  'aria-placeholder',
  'aria-roledescription',
  'aria-valuetext',
])

/** Props that hold code, not words: a sentence in one of these is not shown to a person. */
const CODE_PROPS = new Set([
  'className',
  'style',
  'id',
  'key',
  'ref',
  'type',
  'to',
  'href',
  'src',
  'srcSet',
  'sizes',
  'media',
  'htmlFor',
  'name',
  'role',
  'value',
  'defaultValue',
  'accept',
  'autoComplete',
  'inputMode',
  'pattern',
  'method',
  'action',
  'target',
  'rel',
  'as',
  'fill',
  'stroke',
  'strokeLinecap',
  'strokeLinejoin',
  'viewBox',
  'd',
  'points',
  'transform',
  'xmlns',
  'tone',
  'variant',
  'kind',
  'mode',
  'status',
  'icon',
  'aria-live',
  'aria-atomic',
  'aria-relevant',
  'aria-haspopup',
  'aria-current',
  'aria-sort',
  'aria-orientation',
  'data-testid',
])

const HAS_WORD = /[A-Za-z]{2,}/

/** Words in a piece of JSX text, with entities such as &nbsp; and &amp; taken out. */
function hasWords(text: string): boolean {
  return HAS_WORD.test(text.replace(/&#?\w+;/g, ' '))
}

/**
 * The literals an expression can show as they are, found without going into any call (a call is
 * `t('key')`, `format(x)` and so on: what it returns is not written here). Walks `||`, `??`, `&&`,
 * `+`, `? :`, parentheses, `as` and templates.
 */
function literalsOf(expr: ts.Expression): Array<{ node: ts.Node; text: string }> {
  if (ts.isStringLiteral(expr) || ts.isNoSubstitutionTemplateLiteral(expr)) {
    return [{ node: expr, text: expr.text }]
  }
  if (ts.isTemplateExpression(expr)) {
    const found: Array<{ node: ts.Node; text: string }> = []
    const pieces = [expr.head.text, ...expr.templateSpans.map((s) => s.literal.text)]
    const joined = pieces.join(' ')
    if (HAS_WORD.test(joined)) found.push({ node: expr, text: joined.replace(/\s+/g, ' ').trim() })
    for (const span of expr.templateSpans) found.push(...literalsOf(span.expression))
    return found
  }
  if (ts.isParenthesizedExpression(expr) || ts.isAsExpression(expr) || ts.isNonNullExpression(expr)) {
    return literalsOf(expr.expression)
  }
  if (ts.isConditionalExpression(expr)) {
    return [...literalsOf(expr.whenTrue), ...literalsOf(expr.whenFalse)]
  }
  if (ts.isBinaryExpression(expr)) {
    const op = expr.operatorToken.kind
    if (
      op === ts.SyntaxKind.BarBarToken ||
      op === ts.SyntaxKind.QuestionQuestionToken ||
      op === ts.SyntaxKind.AmpersandAmpersandToken ||
      op === ts.SyntaxKind.PlusToken
    ) {
      return [...literalsOf(expr.left), ...literalsOf(expr.right)]
    }
  }
  return []
}

/** `toast(...)`, `toast.error(...)`, `toast.success(...)` and the like. */
function isToastCall(node: ts.CallExpression): boolean {
  return /^toast(\.\w+)?$/.test(node.expression.getText())
}

/** A call whose message is for developers (a log line, an Error), not for the person. */
function isDeveloperCall(node: ts.Node): boolean {
  for (let p: ts.Node | undefined = node.parent; p; p = p.parent) {
    if (ts.isCallExpression(p) || ts.isNewExpression(p)) {
      const callee = p.expression.getText()
      if (/^(console\.\w+|Error|TypeError|RangeError)$/.test(callee)) return true
    }
    if (ts.isSourceFile(p)) break
  }
  return false
}

/** A literal that reads like a sentence or a label made of words: "Try again later". */
function looksLikeSentence(text: string): boolean {
  return (
    text.length >= 8 &&
    /^[A-Z]/.test(text) &&
    /\s/.test(text) &&
    /[a-z]{3,} [A-Za-z]{2,}/.test(text) &&
    !/^(https?:|\/|\.)/.test(text)
  )
}

/** Finds the text a source file writes straight into the code. */
export function findHardcodedText(fileName: string, source: string): Finding[] {
  const kind = fileName.endsWith('x') ? ts.ScriptKind.TSX : ts.ScriptKind.TS
  const sf = ts.createSourceFile(fileName, source, ts.ScriptTarget.ES2020, true, kind)
  const lines = source.split('\n')
  const found: Finding[] = []
  const seen = new Set<string>()

  const add = (node: ts.Node, what: string, text: string) => {
    const line = sf.getLineAndCharacterOfPosition(node.getStart(sf)).line + 1
    // `// i18n-ignore: why` on the same line or the line above keeps a literal on purpose
    const near = `${lines[line - 1] ?? ''}\n${lines[line - 2] ?? ''}`
    if (/i18n-ignore/.test(near)) return
    const clean = text.replace(/\s+/g, ' ').trim().slice(0, 80)
    const key = `${line}|${clean}`
    if (seen.has(key)) return
    seen.add(key)
    found.push({ line, kind: what, text: clean })
  }

  const visit = (node: ts.Node) => {
    if (ts.isJsxText(node)) {
      if (hasWords(node.getText(sf))) add(node, 'jsx text', node.getText(sf))
    } else if (ts.isJsxExpression(node) && node.expression) {
      const parent = node.parent
      if (ts.isJsxElement(parent) || ts.isJsxFragment(parent)) {
        for (const lit of literalsOf(node.expression)) {
          if (hasWords(lit.text)) add(lit.node, 'jsx literal', lit.text)
        }
      }
    } else if (ts.isJsxAttribute(node)) {
      const name = node.name.getText(sf)
      const init = node.initializer
      if (init && TEXT_PROPS.has(name)) {
        if (ts.isStringLiteral(init)) {
          if (hasWords(init.text)) add(init, `prop ${name}`, init.text)
        } else if (ts.isJsxExpression(init) && init.expression) {
          for (const lit of literalsOf(init.expression)) {
            if (hasWords(lit.text)) add(lit.node, `prop ${name}`, lit.text)
          }
        }
      } else if (init && !CODE_PROPS.has(name)) {
        const text = ts.isStringLiteral(init)
          ? init.text
          : ts.isJsxExpression(init) && init.expression && ts.isStringLiteral(init.expression)
            ? init.expression.text
            : ''
        if (/[A-Za-z]{3,}/.test(text) && /\s/.test(text)) add(init, `prop ${name}`, text)
      }
    } else if (ts.isCallExpression(node) && isToastCall(node) && node.arguments[0]) {
      for (const lit of literalsOf(node.arguments[0])) {
        if (hasWords(lit.text)) add(lit.node, 'toast', lit.text)
      }
    } else if (ts.isStringLiteral(node) || ts.isNoSubstitutionTemplateLiteral(node)) {
      const p = node.parent
      const skip =
        ts.isImportDeclaration(p) ||
        ts.isExportDeclaration(p) ||
        ts.isLiteralTypeNode(p) ||
        ts.isJsxAttribute(p) ||
        ts.isJsxExpression(p) ||
        // an argument of a call: t('key'), format(x), and the toast handled above
        ts.isCallExpression(p) ||
        ts.isNewExpression(p) ||
        isDeveloperCall(node)
      if (!skip && looksLikeSentence(node.text)) add(node, 'sentence', node.text)
    }
    ts.forEachChild(node, visit)
  }
  visit(sf)
  return found.sort((a, b) => a.line - b.line)
}

// ── The scanner itself ────────────────────────────────────────────────────────

describe('the scanner', () => {
  const scan = (code: string, file = 'Sample.tsx') => findHardcodedText(file, code)
  const kinds = (code: string, file?: string) => scan(code, file).map((f) => f.kind)

  it('finds words between JSX tags', () => {
    expect(scan('const A = () => <p>Save changes</p>')).toEqual([
      { line: 1, kind: 'jsx text', text: 'Save changes' },
    ])
    expect(kinds('const A = () => <button>OK</button>')).toEqual(['jsx text'])
  })

  it('finds a literal in braces between tags, and one in a condition', () => {
    expect(kinds("const A = () => <p>{'Loading'}</p>")).toEqual(['jsx literal'])
    expect(kinds("const A = () => <p>{busy ? 'Saving' : t('x')}</p>")).toEqual(['jsx literal'])
    expect(kinds("const A = () => <p>{name || 'Unnamed'}</p>")).toEqual(['jsx literal'])
    expect(kinds('const A = () => <p>{`Page ${n}`}</p>')).toEqual(['jsx literal'])
  })

  it.each(['placeholder', 'title', 'alt', 'label', 'heading', 'hint', 'message', 'aria-label'])(
    'finds a literal in the %s prop',
    (prop) => {
      expect(kinds(`const A = () => <X ${prop}="Based on" />`)).toEqual([`prop ${prop}`])
      expect(kinds(`const A = () => <X ${prop}={'Based on'} />`)).toEqual([`prop ${prop}`])
      expect(kinds(`const A = () => <X ${prop}={ok ? 'Yes' : t('no')} />`)).toEqual([`prop ${prop}`])
    },
  )

  it('finds a sentence in a prop it does not know, but not a code-like value', () => {
    expect(kinds('const A = () => <X note="Not shown here" />')).toEqual(['prop note'])
    expect(kinds('const A = () => <X className="flex items-center gap-2 text-xs" />')).toEqual([])
    expect(kinds('const A = () => <path d="M0 0 L10 10 Z" />')).toEqual([])
    expect(kinds('const A = () => <X variant="primary" size="lg" />')).toEqual([])
  })

  it('finds a toast with a literal, in any form', () => {
    expect(kinds("toast.error('Upload failed')")).toEqual(['toast'])
    expect(kinds("toast('Saved')")).toEqual(['toast'])
    expect(kinds("toast.success(msg || 'Done')")).toEqual(['toast'])
    expect(kinds('toast.error(`Could not load ${name}`)')).toEqual(['toast'])
  })

  it('finds a sentence kept in a constant or a return value', () => {
    expect(kinds("const HINT = 'Try again later'", 'model.ts')).toEqual(['sentence'])
    expect(kinds("export function f() { return 'Something went wrong here' }", 'model.ts')).toEqual([
      'sentence',
    ])
    expect(kinds("const x = { label: 'Not enough data' }", 'model.ts')).toEqual(['sentence'])
  })

  it('leaves alone what goes through the catalog', () => {
    const code = `
      const A = () => {
        const t = useT()
        return (
          <div className="flex gap-2" id="main">
            <p title={t('a.b')}>{t('c.d', { n: 3 })}</p>
            <input placeholder={t('e.f')} aria-label={translate('g.h')} />
            <span>{formatShortDate(d)}</span>
            <span>{count}</span>
            <span>{' '}</span>
            <span>·</span>
            <span>&nbsp;&amp;</span>
            <span>{label}</span>
            <span>{ok ? t('x.y') : t('x.z')}</span>
          </div>
        )
      }
      toast.error(translate('errors.cancelled'))
      toast(t('a.b', { name }))
    `
    expect(scan(code)).toEqual([])
  })

  it('leaves alone code-like strings, imports, types and developer messages', () => {
    const code = `
      import x from 'Some Package Name'
      type Tone = 'Very Long Label Here'
      const key = 'common.close'
      const url = 'https://example.com/a path'
      const path = '/candidate/interview'
      const id = 'HIRE'
      console.warn('Something odd happened here')
      throw new Error('Unexpected state in the reducer')
    `
    expect(scan(code, 'model.ts')).toEqual([])
  })

  it('keeps a literal that is marked i18n-ignore, on the same line or the line above', () => {
    expect(scan('const A = () => <p>AIR-MIPP <b>v2</b></p> // i18n-ignore: product name')).toEqual([])
    expect(
      scan(['const A = () => (', '  // i18n-ignore: a product name', '  <p>Groq Cloud</p>', ')'].join('\n')),
    ).toEqual([])
    // two lines away does not count
    expect(
      scan(['// i18n-ignore: far away', '', 'const A = () => <p>Groq Cloud</p>'].join('\n')),
    ).toHaveLength(1)
  })

  it('reports the line and what it found', () => {
    const found = scan(['const A = () => (', '  <div>', '    <p>First</p>', '    <p title="Second">x</p>', '  </div>', ')'].join('\n'))
    expect(found.map((f) => [f.line, f.kind, f.text])).toEqual([
      [3, 'jsx text', 'First'],
      [4, 'prop title', 'Second'],
    ])
  })
})

// ── The app ───────────────────────────────────────────────────────────────────

// Files that stay English on purpose. Each line says why; the test below fails if one no
// longer needs to be here, so the list cannot go stale.
const ENGLISH_ON_PURPOSE: Record<string, string> = {
  'voice/consentText.ts':
    'versioned consent wording: a translation needs its own consent version (open item, Decision 12)',
  'voice/speechSupport.ts': 'names of the voices the browser itself provides',
}

// Tests, type files, the catalogs themselves (i18n/) and the fixtures (what a server would send,
// such as interview options, which stay English by decision) are not screens.
const sources = import.meta.glob(
  [
    '../**/*.{ts,tsx}',
    '!../**/*.test.{ts,tsx}',
    '!../**/*.d.ts',
    '!../**/*Fixture.ts',
    '!../i18n/**',
  ],
  { query: '?raw', import: 'default', eager: true },
) as Record<string, string>

const FILES = Object.entries(sources)
  .map(([path, text]) => ({ name: path.replace('../', ''), text }))
  .sort((a, b) => a.name.localeCompare(b.name))

describe('the app has no hard-coded text', () => {
  it('reads the source files', () => {
    // a guard that reads nothing would pass for the wrong reason
    expect(FILES.length).toBeGreaterThan(30)
    for (const name of ['auth/Login.tsx', 'candidate/InterviewChat.tsx', 'recruiter/Dashboard.tsx']) {
      expect(FILES.map((f) => f.name)).toContain(name)
    }
  })

  it.each(FILES.filter((f) => !(f.name in ENGLISH_ON_PURPOSE)).map((f) => [f.name, f.text]))(
    '%s writes its words through the catalog',
    (name, text) => {
      expect(findHardcodedText(name!, text!)).toEqual([])
    },
  )

  it.each(Object.entries(ENGLISH_ON_PURPOSE))('%s stays English: %s', (name) => {
    const file = FILES.find((f) => f.name === name)
    expect(file, `${name} is listed but does not exist`).toBeDefined()
    // when this stops finding text, the file is translated and the entry should go
    expect(findHardcodedText(name, file!.text).length).toBeGreaterThan(0)
  })
})
