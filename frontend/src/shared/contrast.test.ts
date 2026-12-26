import { describe, expect, it } from 'vitest'
import { FOCUS_RING, FOCUS_RING_LIGHT } from './a11y'
import ts from 'typescript'
import {
  LIGHT_SURFACES,
  SURFACES,
  TEXT_MIN,
  UI_MIN,
  blend,
  contrastRatio,
  luminance,
  parseHex,
  tailwind,
} from './contrast'

// ── The arithmetic ────────────────────────────────────────────────────────────

describe('the smallest contrasts', () => {
  it('are the ones WCAG 2.2 AA asks for', () => {
    expect(TEXT_MIN).toBe(4.5)
    expect(UI_MIN).toBe(3)
  })
})

describe('parseHex', () => {
  it.each([
    ['#000000', [0, 0, 0]],
    ['#FFFFFF', [255, 255, 255]],
    ['#0b1220', [11, 18, 32]],
    ['7CFFC4', [124, 255, 196]],
    ['  #8996AD ', [137, 150, 173]],
  ])('reads %s', (hex, rgb) => {
    expect([...parseHex(hex)]).toEqual(rgb)
  })

  it.each(['', '#FFF', '#GGGGGG', '#12345', '#1234567', 'red'])('refuses "%s"', (bad) => {
    expect(() => parseHex(bad)).toThrow(/six-digit/)
  })
})

describe('luminance', () => {
  it('is 0 for black and 1 for white', () => {
    expect(luminance([0, 0, 0])).toBe(0)
    expect(luminance([255, 255, 255])).toBeCloseTo(1, 10)
  })

  it('weighs green more than red, and red more than blue', () => {
    expect(luminance([0, 255, 0])).toBeGreaterThan(luminance([255, 0, 0]))
    expect(luminance([255, 0, 0])).toBeGreaterThan(luminance([0, 0, 255]))
    expect(luminance([255, 0, 0])).toBeCloseTo(0.2126, 4)
    expect(luminance([0, 255, 0])).toBeCloseTo(0.7152, 4)
    expect(luminance([0, 0, 255])).toBeCloseTo(0.0722, 4)
  })

  it('uses the straight-line part of the curve for very dark channels', () => {
    expect(luminance([5, 0, 0])).toBeCloseTo((5 / 255 / 12.92) * 0.2126, 8)
  })
})

describe('contrastRatio', () => {
  it('is 21 for black on white, either way round', () => {
    expect(contrastRatio([0, 0, 0], [255, 255, 255])).toBeCloseTo(21, 5)
    expect(contrastRatio([255, 255, 255], [0, 0, 0])).toBeCloseTo(21, 5)
  })

  it('is 1 for the same colour', () => {
    expect(contrastRatio(parseHex('#8996AD'), parseHex('#8996AD'))).toBe(1)
  })

  it('matches published values', () => {
    // #767676 on white is the well-known smallest grey that passes 4.5 : 1.
    expect(contrastRatio(parseHex('#767676'), [255, 255, 255])).toBeCloseTo(4.54, 2)
    expect(contrastRatio(parseHex('#777777'), [255, 255, 255])).toBeCloseTo(4.48, 2)
  })
})

describe('blend', () => {
  it('is the foreground at full opacity and the background at none', () => {
    expect([...blend([200, 100, 0], [0, 50, 100], 1)]).toEqual([200, 100, 0])
    expect([...blend([200, 100, 0], [0, 50, 100], 0)]).toEqual([0, 50, 100])
  })

  it('mixes in between', () => {
    expect([...blend([200, 100, 0], [0, 50, 100], 0.5)]).toEqual([100, 75, 50])
  })

  it.each([-0.1, 1.1, NaN])('refuses an opacity of %s', (alpha) => {
    expect(() => blend([0, 0, 0], [0, 0, 0], alpha)).toThrow(/Opacity/)
  })
})

describe('the surfaces', () => {
  it('are the colours the screens draw', () => {
    expect([...SURFACES.page!]).toEqual([11, 18, 32])
    expect([...SURFACES.panel!]).toEqual([20, 27, 45])
    expect([...SURFACES.footer!]).toEqual([20, 27, 44]) // the panel at 95% over the page
    expect([...SURFACES.bubble!]).toEqual([21, 27, 41]) // white at 4% over the page
    expect([...SURFACES.notice!]).toEqual([25, 29, 37]) // amber at 6% over the page
  })
})

// ── The screens ───────────────────────────────────────────────────────────────

// The files of the screens, read as text by Vite: the interview, its consent dialog and the
// feedback page (Phase 8, task 13), then the rest of the candidate flows (Phase 9, task 13).
const sources = import.meta.glob(
  [
    '../candidate/InterviewChat.tsx',
    '../candidate/InterviewFeedback.tsx',
    '../candidate/DeliveryCard.tsx',
    '../shared/Sources.tsx',
    '../voice/VoiceControls.tsx',
    '../voice/ConsentDialog.tsx',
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

const FILES = Object.entries(sources).map(([path, text]) => ({ name: path.replace('../', ''), text }))

/** Every string and template in a file: where Tailwind classes are written. */
const LITERALS = /`(?:[^`\\]|\\.)*`|'(?:[^'\\\n]|\\.)*'|"(?:[^"\\\n]|\\.)*"/g
// A colour is written as a hex in the dark screens (`text-[#8996AD]`) and as a Tailwind name in
// the light ones (`text-slate-500`). Both forms, and the older `placeholder-...` spelling.
const COLOUR = String.raw`(?:\[(#[0-9a-f]{6})\]|(white|(?:slate|blue)-\d{2,3}))`
const TEXT = new RegExp(
  String.raw`(?<![\w:-])((?:hover:|focus:|placeholder:)?)text-${COLOUR}(?:\/(\d+))?(?![\w-])`,
  'gi',
)
const PLACEHOLDER = new RegExp(
  String.raw`(?<![\w:-])(placeholder)-${COLOUR}(?:\/(\d+))?(?![\w-])`,
  'gi',
)
const BG = new RegExp(String.raw`(?<![\w:-])(?:hover:)?bg-${COLOUR}(?![\w/-])`, 'gi')

/** A colour match as one hex string: the hex as written, or the Tailwind name's value. */
function hexOf(hex: string | undefined, name: string | undefined): string {
  if (hex) return hex
  const [r, g, b] = tailwind(name!.toLowerCase())
  return '#' + [r, g, b].map((v) => v.toString(16).padStart(2, '0')).join('')
}

/** The light pages (sign-in, register, the light menu) write Tailwind names; the rest are dark. */
function themeOf(file: string, literal: string): 'light' | 'dark' {
  return file.startsWith('auth/') || /(?:slate|blue)-\d{2,3}/.test(literal) ? 'light' : 'dark'
}

interface TextUse {
  file: string
  color: string
  alpha: number
  /** The solid backgrounds written in the same class string, if any. */
  backgrounds: string[]
  theme: 'light' | 'dark'
  where: string
  /** The whole class string. */
  literal: string
}

function textUses(): TextUse[] {
  const found: TextUse[] = []
  for (const { name, text } of FILES) {
    for (const literal of text.match(LITERALS) ?? []) {
      const backgrounds = [...literal.matchAll(BG)].map((m) => hexOf(m[1], m[2]))
      const theme = themeOf(name, literal)
      for (const m of literal.matchAll(TEXT)) {
        found.push({
          file: name,
          color: hexOf(m[2], m[3]),
          alpha: m[4] === undefined ? 1 : Number(m[4]) / 100,
          backgrounds,
          theme,
          where: literal.replace(/\s+/g, ' ').slice(0, 90),
          literal,
        })
      }
      for (const m of literal.matchAll(PLACEHOLDER)) {
        found.push({
          file: name,
          color: hexOf(m[2], m[3]),
          alpha: m[4] === undefined ? 1 : Number(m[4]) / 100,
          backgrounds,
          theme,
          where: literal.replace(/\s+/g, ' ').slice(0, 90),
          literal,
        })
      }
    }
  }
  return found
}

describe('the text colours of the screens', () => {
  const uses = textUses()

  it('are found (this fails if the scan stops seeing the classes)', () => {
    expect(uses.length).toBeGreaterThan(150)
    for (const file of FILES) {
      expect(uses.some((u) => u.file === file.name), file.name).toBe(true)
    }
    // both spellings of a colour are read, in both themes
    expect(uses.some((u) => u.theme === 'light' && u.literal.includes('text-slate-'))).toBe(true)
    expect(uses.some((u) => u.literal.includes('placeholder-slate-') || u.literal.includes('placeholder-['))).toBe(true)
  })

  it('include the hover, focus and placeholder colours, and the hover backgrounds', () => {
    expect(uses.some((u) => u.literal.includes('hover:text-['))).toBe(true)
    expect(uses.some((u) => u.literal.includes('placeholder:text-['))).toBe(true)
    // Dark text on a button is measured against the colour of the button when pointed at, too.
    expect(uses.some((u) => u.backgrounds.includes('#5DE9A8'))).toBe(true)
    expect(uses.some((u) => u.backgrounds.includes('#FF8A8A'))).toBe(true)
  })

  it('reach 4.5 : 1 against what they sit on', () => {
    const faint: string[] = []
    for (const u of uses) {
      // Text on a button of its own colour is measured against that colour; any other text
      // against every surface a screen has.
      const behind =
        u.backgrounds.length > 0
          ? u.backgrounds.map((b) => ['bg ' + b, parseHex(b)] as const)
          : Object.entries(u.theme === 'light' ? LIGHT_SURFACES : SURFACES)
      for (const [surface, rgb] of behind) {
        const shown = blend(parseHex(u.color), rgb, u.alpha)
        const ratio = contrastRatio(shown, rgb)
        if (ratio < TEXT_MIN) {
          faint.push(`${ratio.toFixed(2)} : 1  ${u.color}/${u.alpha} on ${surface}  (${u.file}: ${u.where})`)
        }
      }
    }
    expect(faint).toEqual([])
  })

  it('give dark text only on a solid colour of its own', () => {
    const dark = uses.filter(
      (u) => u.theme === 'dark' && contrastRatio(parseHex(u.color), SURFACES.page!) < UI_MIN,
    )
    expect(dark.length).toBeGreaterThan(0)
    for (const u of dark) expect(u.backgrounds.length, `${u.file}: ${u.where}`).toBeGreaterThan(0)
  })
})

// ── Text boxes ────────────────────────────────────────────────────────────────

// WCAG 1.4.11: the edge of a text box is what shows where to type, so it needs 3 : 1 against what
// it sits on. The edge is read from the class string of each <input>, <textarea> and <select>
// (a class kept in a constant of the same file is followed).

const BORDER = new RegExp(
  String.raw`(?<![\w:-])border-${COLOUR}(?:\/(?:(\d+)|\[([\d.]+)\]))?(?![\w-])`,
  'gi',
)
/** An input that is not a box to type in: it has no edge to measure. */
const NOT_A_BOX = new Set(['checkbox', 'radio', 'range', 'file', 'hidden', 'submit', 'button'])

interface Box {
  file: string
  tag: string
  /** Every class the element has, as one string. */
  classes: string
  /** The edge colour, with its opacity, or `undefined` when the element has none. */
  edge?: { color: string; alpha: number }
  theme: 'light' | 'dark'
  line: number
}

/**
 * Every class string an expression can make, as a list: a condition gives both branches, a
 * template is the product of its parts, a name kept in a constant of the same file is followed
 * (`TONES[tone]` is every value of TONES). Anything it cannot read is left out.
 */
function variants(node: ts.Node, consts: Map<string, string[]>): string[] {
  if (ts.isStringLiteral(node) || ts.isNoSubstitutionTemplateLiteral(node)) return [node.text]
  if (ts.isParenthesizedExpression(node) || ts.isAsExpression(node) || ts.isJsxExpression(node)) {
    return node.expression ? variants(node.expression, consts) : ['']
  }
  if (ts.isConditionalExpression(node)) {
    return [...variants(node.whenTrue, consts), ...variants(node.whenFalse, consts)]
  }
  if (ts.isTemplateExpression(node)) {
    let acc = [node.head.text]
    for (const span of node.templateSpans) {
      const inner = variants(span.expression, consts)
      acc = acc.flatMap((a) => inner.map((b) => a + b + span.literal.text))
    }
    return acc
  }
  if (ts.isBinaryExpression(node) && node.operatorToken.kind === ts.SyntaxKind.PlusToken) {
    const right = variants(node.right, consts)
    return variants(node.left, consts).flatMap((a) => right.map((b) => a + b))
  }
  if (ts.isCallExpression(node) && ts.isPropertyAccessExpression(node.expression) && node.expression.name.text === 'trim') {
    return variants(node.expression.expression, consts)
  }
  if (ts.isIdentifier(node)) return consts.get(node.text) ?? ['']
  if (ts.isElementAccessExpression(node) && ts.isIdentifier(node.expression)) {
    return consts.get(node.expression.text) ?? ['']
  }
  if (ts.isObjectLiteralExpression(node)) {
    return node.properties.flatMap((p) => (ts.isPropertyAssignment(p) ? variants(p.initializer, consts) : []))
  }
  return ['']
}

function textBoxes(): Box[] {
  const boxes: Box[] = []
  for (const { name, text } of FILES) {
    const sf = ts.createSourceFile(name, text, ts.ScriptTarget.ES2020, true, ts.ScriptKind.TSX)
    // `const INPUT = '...'` at the top of a file
    const consts = new Map<string, string[]>()
    for (const st of sf.statements) {
      if (!ts.isVariableStatement(st)) continue
      for (const d of st.declarationList.declarations) {
        if (ts.isIdentifier(d.name) && d.initializer) consts.set(d.name.text, variants(d.initializer, consts))
      }
    }
    const visit = (n: ts.Node) => {
      if (ts.isJsxOpeningElement(n) || ts.isJsxSelfClosingElement(n)) {
        const tag = n.tagName.getText(sf)
        if (tag === 'input' || tag === 'textarea' || tag === 'select') {
          let type = ''
          let classVariants = ['']
          for (const a of n.attributes.properties) {
            if (!ts.isJsxAttribute(a) || !a.initializer) continue
            const attr = a.name.getText(sf)
            if (attr === 'type' && ts.isStringLiteral(a.initializer)) type = a.initializer.text
            if (attr === 'className') classVariants = variants(a.initializer, consts)
          }
          const seen = new Set<string>()
          for (const raw of classVariants) {
            const classes = raw.replace(/\s+/g, ' ').trim()
            if (seen.has(classes)) continue
            seen.add(classes)
            if (NOT_A_BOX.has(type) || /(?<![\w:-])(?:sr-only|hidden)(?![\w-])/.test(classes)) continue
            const edges = [...classes.matchAll(BORDER)]
            const last = edges[edges.length - 1]
            boxes.push({
              file: name,
              tag,
              classes,
              theme: themeOf(name, classes),
              line: sf.getLineAndCharacterOfPosition(n.getStart(sf)).line + 1,
              edge: last
                ? {
                    color: hexOf(last[1], last[2]),
                    alpha: last[3] !== undefined ? Number(last[3]) / 100 : last[4] !== undefined ? Number(last[4]) : 1,
                  }
                : undefined,
            })
          }
        }
      }
      ts.forEachChild(n, visit)
    }
    visit(sf)
  }
  return boxes
}

describe('the class reader', () => {
  /** The class strings of `className={expr}`, with `consts` as the top-level constants. */
  function read(expr: string, consts: Record<string, string[]> = {}): string[] {
    const sf = ts.createSourceFile('x.tsx', `const x = ${expr}`, ts.ScriptTarget.ES2020, true, ts.ScriptKind.TSX)
    const decl = (sf.statements[0] as ts.VariableStatement).declarationList.declarations[0]!
    return variants(decl.initializer!, new Map(Object.entries(consts)))
  }

  it('reads a plain string and a template with no parts', () => {
    expect(read("'a b'")).toEqual(['a b'])
    expect(read('`a b`')).toEqual(['a b'])
  })

  it('gives both branches of a condition', () => {
    expect(read("on ? 'a' : 'b'")).toEqual(['a', 'b'])
  })

  it('makes every combination of the parts of a template', () => {
    expect(read("`x ${on ? 'a' : 'b'} y ${z ? 'c' : 'd'}`")).toEqual(['x a y c', 'x a y d', 'x b y c', 'x b y d'])
  })

  it('follows a constant, a lookup in an object of constants, and a plus', () => {
    expect(read('BASE', { BASE: ['p q'] })).toEqual(['p q'])
    expect(read('TONES[tone]', { TONES: ['dark', 'light'] })).toEqual(['dark', 'light'])
    expect(read("BASE + ' r'", { BASE: ['p'] })).toEqual(['p r'])
    expect(read("`${BASE} r`.trim()", { BASE: ['p'] })).toEqual(['p r'])
  })

  it('reads every value of an object, and leaves out what it cannot read', () => {
    expect(read("{ a: 'one', b: 'two' } as const")).toEqual(['one', 'two'])
    expect(read('props.className')).toEqual([''])
    expect(read('cn(a, b)')).toEqual([''])
  })
})

describe('the text boxes of the screens', () => {
  const boxes = textBoxes()

  it('are found, in both themes (this fails if the scan stops seeing them)', () => {
    expect(boxes.length).toBeGreaterThanOrEqual(15)
    for (const file of [
      'auth/Login.tsx',
      'auth/Register.tsx',
      'candidate/ProfileFormModal.tsx',
      'candidate/ResumeUpload.tsx',
      'candidate/PlanSettings.tsx',
      'candidate/InterviewSetup.tsx',
      'candidate/SearchablePicker.tsx',
      'candidate/InterviewChat.tsx',
    ]) {
      expect(boxes.some((b) => b.file === file), file).toBe(true)
    }
    expect(boxes.some((b) => b.theme === 'light')).toBe(true)
    expect(boxes.some((b) => b.theme === 'dark')).toBe(true)
    // a class kept in a constant is followed: the profile form writes its edge once, in INPUT
    expect(boxes.filter((b) => b.file === 'candidate/ProfileFormModal.tsx').every((b) => b.edge)).toBe(true)
  })

  it('have an edge you can see: 3 : 1 against what they sit on', () => {
    const faint: string[] = []
    for (const b of boxes) {
      if (!b.edge) {
        faint.push(`no edge colour  (${b.file}:${b.line} <${b.tag}> ${b.classes.slice(0, 80)})`)
        continue
      }
      for (const [surface, rgb] of Object.entries(b.theme === 'light' ? LIGHT_SURFACES : SURFACES)) {
        const shown = blend(parseHex(b.edge.color), rgb, b.edge.alpha)
        const ratio = contrastRatio(shown, rgb)
        if (ratio < UI_MIN) {
          faint.push(
            `${ratio.toFixed(2)} : 1  ${b.edge.color}/${b.edge.alpha} on ${surface}  (${b.file}:${b.line} <${b.tag}>)`,
          )
        }
      }
    }
    expect(faint).toEqual([])
  })
})

describe('the focus ring of the light pages', () => {
  it('shows against the card and the page', () => {
    const rings = new Set<string>()
    for (const { name, text } of FILES) {
      if (!name.startsWith('auth/')) continue
      for (const m of text.matchAll(/(?<![\w-])focus:ring-((?:slate|blue)-\d{2,3})/g)) rings.add(m[1]!)
    }
    expect(rings.size).toBeGreaterThan(0)
    for (const ring of rings) {
      for (const [name, rgb] of Object.entries(LIGHT_SURFACES)) {
        expect(contrastRatio(tailwind(ring), rgb), `${ring} on ${name}`).toBeGreaterThanOrEqual(UI_MIN)
      }
    }
  })
  it('shows the keyboard ring (FOCUS_RING_LIGHT) against the card, the page and the notice', () => {
    const ring = /focus-visible:outline-((?:slate|blue)-\d{2,3})(?![\w-])/.exec(FOCUS_RING_LIGHT)?.[1]

    expect(ring, 'the ring of the light pages is a Tailwind colour').toBeDefined()
    for (const [name, rgb] of Object.entries(LIGHT_SURFACES)) {
      expect(contrastRatio(tailwind(ring!), rgb), `${ring} on ${name}`).toBeGreaterThanOrEqual(UI_MIN)
    }
  })
})

describe('the colours that are not text', () => {
  const ring = /focus-visible:outline-\[(#[0-9a-f]{6})\]/i.exec(FOCUS_RING)![1]!

  it('show the focus ring against every surface', () => {
    for (const [name, rgb] of Object.entries(SURFACES)) {
      expect(contrastRatio(parseHex(ring), rgb), name).toBeGreaterThanOrEqual(UI_MIN)
    }
  })

  it('show the switch of the plan settings, off and on, and its knob in both places', () => {
    const plan = FILES.find((f) => f.name === 'candidate/PlanSettings.tsx')!.text
    const hex = (re: RegExp, what: string) => {
      const found = re.exec(plan)?.[1]
      expect(found, what).toBeDefined()
      return parseHex(found!)
    }
    const page = SURFACES.page!
    const offEdge = hex(/'(?:[^']*\s)?border-\[(#[0-9a-f]{6})\] bg-transparent'/i, 'the edge of the switch when it is off')
    const onTrack = hex(/'border-\[#[0-9a-f]{6}\] bg-\[(#[0-9a-f]{6})\]'/i, 'the colour of the switch when it is on')
    const knobOff = hex(/left-px bg-\[(#[0-9a-f]{6})\]/i, 'the knob when it is off')
    const knobOn = hex(/left-\[[^\]]+\] bg-\[(#[0-9a-f]{6})\]/i, 'the knob when it is on')

    expect(contrastRatio(offEdge, page), 'off: edge on the page').toBeGreaterThanOrEqual(UI_MIN)
    expect(contrastRatio(knobOff, page), 'off: knob on the page').toBeGreaterThanOrEqual(UI_MIN)
    expect(contrastRatio(onTrack, page), 'on: track on the page').toBeGreaterThanOrEqual(UI_MIN)
    expect(contrastRatio(knobOn, onTrack), 'on: knob on the track').toBeGreaterThanOrEqual(UI_MIN)
  })

  it('show the edge of the answer box against the strip it sits in', () => {
    const chat = FILES.find((f) => f.name === 'candidate/InterviewChat.tsx')!.text
    const box = (chat.match(LITERALS) ?? []).find((l) => l.includes('resize-none'))!
    const edge = /(?<![\w:-])border-\[(#[0-9a-f]{6})\]/i.exec(box)

    expect(edge, 'the answer box has a solid border colour').not.toBeNull()
    expect(contrastRatio(parseHex(edge![1]!), SURFACES.footer!)).toBeGreaterThanOrEqual(UI_MIN)
    expect(contrastRatio(parseHex(edge![1]!), SURFACES.page!)).toBeGreaterThanOrEqual(UI_MIN)
  })

  it('show the colours the feedback page draws in script, as text, on every surface', () => {
    const page = FILES.find((f) => f.name === 'candidate/InterviewFeedback.tsx')!.text
    const colours = [...new Set([...page.matchAll(/["'](#[0-9a-f]{6})["']/gi)].map((m) => m[1]!))]

    expect(colours.length).toBeGreaterThanOrEqual(4) // the three score colours and the chart label
    for (const colour of colours) {
      for (const [name, rgb] of Object.entries(SURFACES)) {
        expect(contrastRatio(parseHex(colour), rgb), `${colour} on ${name}`).toBeGreaterThanOrEqual(TEXT_MIN)
      }
    }
  })
})