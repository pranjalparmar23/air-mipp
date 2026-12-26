// A guard for the keyboard on the candidate flows (Phase 9, task 13, step 2).
//
// Everything a person can press must show where the keyboard focus is (WCAG 2.4.7) and be big
// enough to press (2.5.8; the app asks for 44 pixels, shared/a11y.ts). This test reads the
// source of the sign-in, register, dashboard, resume, profile, analysis, plan, setup and picker
// screens with the TypeScript parser and fails on a control that has no focus ring or no
// 44-pixel target, on a hidden input (display:none takes it out of the tab order), and on
// something clickable that is not a button.
//
// The two dialogs and the analysis tabs are tested by behaviour in their own test files.

import ts from 'typescript'
import { describe, expect, it } from 'vitest'

const sources = import.meta.glob(
  [
    '../auth/Login.tsx',
    '../auth/Register.tsx',
    '../candidate/Dashboard.tsx',
    '../candidate/ResumeUpload.tsx',
    '../candidate/ProfileFormModal.tsx',
    '../candidate/AnalysisView.tsx',
    '../candidate/PlanSettings.tsx',
    '../candidate/InterviewSetup.tsx',
    '../candidate/SearchablePicker.tsx',
    '../i18n/LanguageSwitcher.tsx',
  ],
  { query: '?raw', import: 'default', eager: true },
) as Record<string, string>

const FILES = Object.entries(sources).map(([path, text]) => ({
  name: path.replace(/^\.\.\//, ''),
  text,
}))

/**
 * Links inside a sentence ("No account? Create one"). WCAG 2.5.8 leaves them out of the size
 * rule because their size is set by the text around them; they still need the focus ring.
 */
const INLINE_LINKS = new Set(['auth/Login.tsx', 'auth/Register.tsx'])

/** Things that may have a click handler without being a button, and why. */
const CLICKABLE_NOT_A_BUTTON = new Set([
  // Stops a click inside the box from reaching the page behind; nothing here is pressed.
  'candidate/ResumeUpload.tsx:div',
])

// ── The scan ──────────────────────────────────────────────────────────────────

/** What a control's class names add up to: the text, and the text of the constants it names. */
function resolve(text: string, constants: Map<string, string>, depth = 3): string {
  let out = text
  if (depth === 0) return out
  for (const word of new Set(text.match(/[A-Za-z_]\w*/g) ?? [])) {
    const value = constants.get(word)
    if (value !== undefined && value !== text) out += ' ' + resolve(value, constants, depth - 1)
  }
  return out
}

const RING = /(?<![\w])FOCUS_RING(?![\w])/
const RING_LIGHT = /(?<![\w])FOCUS_RING_LIGHT(?![\w])/
const TARGET = /(?<![\w])TAP_TARGET(?![\w])/

const TEXT_LIKE = new Set(['text', 'email', 'password', 'search', 'number', 'tel', 'url'])
const PRESSED_BY_KEYBOARD = new Set(['button', 'select', 'a', 'Link'])

export function findProblems(name: string, text: string): string[] {
  const sf = ts.createSourceFile(name, text, ts.ScriptTarget.Latest, true, ts.ScriptKind.TSX)
  const problems: string[] = []
  const light = name.startsWith('auth/')

  const constants = new Map<string, string>()
  sf.forEachChild((node) => {
    if (!ts.isVariableStatement(node)) return
    for (const d of node.declarationList.declarations) {
      if (ts.isIdentifier(d.name) && d.initializer) constants.set(d.name.text, d.initializer.getText())
    }
  })

  const ringed = (classes: string) => (light ? RING_LIGHT.test(classes) : RING.test(classes) || RING_LIGHT.test(classes))

  const visit = (node: ts.Node) => {
    if (ts.isJsxOpeningElement(node) || ts.isJsxSelfClosingElement(node)) {
      const tag = node.tagName.getText()
      const attrs = new Map<string, string>()
      for (const p of node.attributes.properties) {
        if (ts.isJsxAttribute(p)) attrs.set(p.name.getText(), p.initializer?.getText() ?? 'true')
      }
      const line = sf.getLineAndCharacterOfPosition(node.getStart()).line + 1
      const where = `${name}:${line} <${tag}>`
      const classes = resolve(attrs.get('className') ?? '', constants)
      const type = (attrs.get('type') ?? '').replace(/['"]/g, '')

      if (PRESSED_BY_KEYBOARD.has(tag)) {
        if (!ringed(classes)) problems.push(`${where} has no focus ring`)
        if (!TARGET.test(classes) && !(tag === 'Link' && INLINE_LINKS.has(name))) {
          problems.push(`${where} is not 44 pixels to press`)
        }
      }

      if (tag === 'input' || tag === 'textarea') {
        if (/(^|[\s'"`])hidden([\s'"`]|$)/.test(classes)) {
          problems.push(`${where} is hidden with display:none, so the keyboard cannot reach it`)
        }
        const seen = /sr-only/.test(classes) // a radio or a file box that its label shows
        const own = tag === 'textarea' || type === '' || TEXT_LIKE.has(type) || type === 'range' || type === 'checkbox'
        // The pages with a white card draw their own ring on the box (focus:ring-*).
        const drawn = light && /(?<![\w-])focus:ring-/.test(classes)
        if (own && !seen && !drawn && !ringed(classes)) problems.push(`${where} has no focus ring`)
      }

      if ((attrs.has('onClick') || attrs.has('onKeyDown')) && /^[a-z]/.test(tag) && !PRESSED_BY_KEYBOARD.has(tag)) {
        const clickable = tag !== 'input' && tag !== 'textarea' && tag !== 'label'
        if (clickable && attrs.has('onClick') && !CLICKABLE_NOT_A_BUTTON.has(`${name}:${tag}`)) {
          problems.push(`${where} is clickable but is not a button`)
        }
      }
    }
    ts.forEachChild(node, visit)
  }
  visit(sf)
  return problems
}

// ── The screens ───────────────────────────────────────────────────────────────

describe('the controls of the candidate screens', () => {
  it('are found', () => {
    expect(FILES.map((f) => f.name).sort()).toEqual([
      'auth/Login.tsx',
      'auth/Register.tsx',
      'candidate/AnalysisView.tsx',
      'candidate/Dashboard.tsx',
      'candidate/InterviewSetup.tsx',
      'candidate/PlanSettings.tsx',
      'candidate/ProfileFormModal.tsx',
      'candidate/ResumeUpload.tsx',
      'candidate/SearchablePicker.tsx',
      'i18n/LanguageSwitcher.tsx',
    ])
  })

  it.each(FILES.map((f) => [f.name, f.text] as const))(
    '%s: every control shows the focus, is big enough and is a real button',
    (name, text) => {
      expect(findProblems(name, text)).toEqual([])
    },
  )

  it('include the language menu, with the ring and the target in both of its tones', () => {
    const menu = FILES.find((f) => f.name === 'i18n/LanguageSwitcher.tsx')!.text
    const tones = menu.slice(menu.indexOf('const TONES'), menu.indexOf('} as const'))
    const dark = tones.slice(tones.indexOf('dark:'), tones.indexOf('light:'))
    const light = tones.slice(tones.indexOf('light:'))

    expect(dark).toMatch(RING)
    expect(dark).toMatch(TARGET)
    expect(light).toMatch(RING_LIGHT)
    expect(light).toMatch(TARGET)
  })

  it('include the dialogs, which move the focus in, keep it in and give it back', () => {
    for (const name of ['candidate/ResumeUpload.tsx', 'candidate/ProfileFormModal.tsx']) {
      const text = FILES.find((f) => f.name === name)!.text
      expect(text, name).toContain('useModalFocus(')
      expect(text, name).toContain('role="dialog"')
      expect(text, name).toContain('aria-modal="true"')
    }
  })
})

// ── The scan itself ───────────────────────────────────────────────────────────

describe('the scan', () => {
  const dark = (body: string) =>
    `import { FOCUS_RING, TAP_TARGET } from '../shared/a11y'\nexport default function A() { return (<div>${body}</div>) }`

  it('passes a control with a ring and a target', () => {
    expect(
      findProblems('candidate/A.tsx', dark('<button className={`x ${TAP_TARGET} ${FOCUS_RING}`}>Go</button>')),
    ).toEqual([])
  })

  it('finds the ring and the target through a constant', () => {
    const src = `const BTN = 'x ' + TAP_TARGET + ' ' + FOCUS_RING\nexport default function A() { return <button className={BTN}>Go</button> }`
    expect(findProblems('candidate/A.tsx', src)).toEqual([])
  })

  it('flags a button with no ring, and one that is too small', () => {
    expect(findProblems('candidate/A.tsx', dark('<button className="x">Go</button>'))).toEqual([
      'candidate/A.tsx:2 <button> has no focus ring',
      'candidate/A.tsx:2 <button> is not 44 pixels to press',
    ])
    expect(findProblems('candidate/A.tsx', dark('<button className={`${FOCUS_RING}`}>Go</button>'))).toEqual([
      'candidate/A.tsx:2 <button> is not 44 pixels to press',
    ])
  })

  it('does not take FOCUS_RING_LIGHT for the ring of a dark page, nor the reverse', () => {
    const lightRing = dark('<button className={`${TAP_TARGET} ${FOCUS_RING_LIGHT}`}>Go</button>')
    expect(findProblems('candidate/A.tsx', lightRing)).toEqual([])
    expect(findProblems('auth/A.tsx', dark('<button className={`${TAP_TARGET} ${FOCUS_RING}`}>Go</button>'))).toEqual([
      'auth/A.tsx:2 <button> has no focus ring',
    ])
  })

  it('lets a link inside a sentence on the sign-in pages be smaller, but not without a ring', () => {
    const link = (cls: string) => dark(`<Link to="/x" className={\`${cls}\`}>Go</Link>`)
    expect(findProblems('auth/Login.tsx', link('${FOCUS_RING_LIGHT}'))).toEqual([])
    expect(findProblems('auth/Login.tsx', link('x'))).toEqual(['auth/Login.tsx:2 <Link> has no focus ring'])
    expect(findProblems('candidate/Dashboard.tsx', link('${FOCUS_RING}'))).toEqual([
      'candidate/Dashboard.tsx:2 <Link> is not 44 pixels to press',
    ])
  })

  it('flags a text box with no ring, a hidden input, and something clickable that is not a button', () => {
    expect(findProblems('candidate/A.tsx', dark('<input type="text" className="x" />'))).toEqual([
      'candidate/A.tsx:2 <input> has no focus ring',
    ])
    expect(findProblems('candidate/A.tsx', dark('<input type="file" className="hidden" />'))).toEqual([
      'candidate/A.tsx:2 <input> is hidden with display:none, so the keyboard cannot reach it',
    ])
    expect(findProblems('candidate/A.tsx', dark('<div onClick={() => {}}>Go</div>'))).toEqual([
      'candidate/A.tsx:2 <div> is clickable but is not a button',
    ])
  })

  it('leaves a screen-reader-only radio or file box to its label, and a drawn ring on a light page', () => {
    expect(findProblems('candidate/A.tsx', dark('<input type="radio" className="peer sr-only" />'))).toEqual([])
    expect(findProblems('candidate/A.tsx', dark('<input type="file" className="sr-only" />'))).toEqual([])
    expect(findProblems('auth/A.tsx', dark('<input type="email" className="x focus:ring-2" />'))).toEqual([])
    expect(findProblems('candidate/A.tsx', dark('<input type="email" className="x focus:ring-2" />'))).toEqual([
      'candidate/A.tsx:2 <input> has no focus ring',
    ])
  })
})
