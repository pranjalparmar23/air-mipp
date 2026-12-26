// A check of what a screen reader would find on a rendered screen (Phase 9, task 13, step 3).
// It belongs to the tests: render the screen, then `expect(auditScreen(container)).toEqual([])`.
// Every finding is one sentence naming the thing at fault. See shared/screenAudit.test.ts.

export interface AuditOptions {
  /** A whole page: it needs one main landmark and one level-1 heading. A dialog or a part of a page does not. */
  page?: boolean
}

const CONTROLS =
  'input:not([type="hidden"]), textarea, select, button, a[href], ' +
  '[role="button"], [role="tab"], [role="switch"], [role="checkbox"], [role="radio"], [role="slider"]'

function textOf(el: Element | null): string {
  return (el?.textContent ?? '').replace(/\s+/g, ' ').trim()
}

/** The name a screen reader would read for a control, or '' when it has none. */
export function nameOf(el: Element): string {
  const by = el.getAttribute('aria-labelledby')
  if (by) {
    const text = by
      .split(/\s+/)
      .map((id) => textOf(el.ownerDocument.getElementById(id)))
      .join(' ')
      .trim()
    if (text) return text
  }
  const label = el.getAttribute('aria-label')?.trim()
  if (label) return label
  const labels = (el as HTMLInputElement).labels
  if (labels && labels.length > 0) {
    const text = Array.from(labels).map(textOf).join(' ').trim()
    if (text) return text
  }
  if (el instanceof HTMLInputElement && ['submit', 'button', 'reset'].includes(el.type)) return el.value
  if (el.matches('input, textarea, select')) return ''
  return textOf(el) || (el.getAttribute('title')?.trim() ?? '')
}

function describe(el: Element): string {
  const tag = el.tagName.toLowerCase()
  const type = el.getAttribute('type')
  const role = el.getAttribute('role')
  const hint = textOf(el).slice(0, 30)
  return `<${tag}${type ? ` type="${type}"` : ''}${role ? ` role="${role}"` : ''}>${hint ? ` "${hint}"` : ''}`
}

export function auditScreen(root: HTMLElement, { page = false }: AuditOptions = {}): string[] {
  const problems: string[] = []
  const scope = root.ownerDocument

  if (page) {
    const mains = root.querySelectorAll('main, [role="main"]').length
    if (mains !== 1) problems.push(`expected one main landmark, found ${mains}`)
    const h1s = root.querySelectorAll('h1').length
    if (h1s !== 1) problems.push(`expected one level-1 heading, found ${h1s}`)
  }

  // A heading does not jump down more than one level (h1 then h4), and a dialog sits under
  // the h1 of the page behind it.
  let previous = page ? 0 : 1
  for (const heading of root.querySelectorAll('h1, h2, h3, h4, h5, h6')) {
    const level = Number(heading.tagName.slice(1))
    if (level > previous + 1) problems.push(`heading "${textOf(heading)}" jumps from level ${previous} to ${level}`)
    previous = level
  }

  for (const control of root.querySelectorAll(CONTROLS)) {
    if (nameOf(control) === '') problems.push(`${describe(control)} has no name`)
  }

  for (const label of root.querySelectorAll('label')) {
    if (!(label as HTMLLabelElement).control) problems.push(`label "${textOf(label)}" is not connected to a field`)
  }

  // An icon that carries no meaning is hidden; one that does has a name.
  for (const svg of root.querySelectorAll('svg')) {
    const named = svg.getAttribute('aria-label') || svg.getAttribute('role') === 'img' || svg.querySelector('title')
    if (svg.getAttribute('aria-hidden') !== 'true' && !named) problems.push('an icon is not hidden from screen readers')
  }

  // A field marked as wrong says what is wrong, or a screen reader only hears "invalid entry".
  for (const field of root.querySelectorAll('[aria-invalid="true"]')) {
    const said = (field.getAttribute('aria-describedby') ?? '')
      .split(/\s+/)
      .map((id) => textOf(scope.getElementById(id)))
      .join('')
    if (said === '') problems.push(`${describe(field)} is marked as wrong, but nothing says what is wrong`)
  }

  const seen = new Set<string>()
  for (const el of root.querySelectorAll('[id]')) {
    if (seen.has(el.id)) problems.push(`the id "${el.id}" is used twice`)
    seen.add(el.id)
  }

  for (const attribute of ['aria-labelledby', 'aria-describedby', 'aria-controls']) {
    for (const el of root.querySelectorAll(`[${attribute}]`)) {
      // A closed tab or section may point at a panel that is not on the page.
      const closed = el.getAttribute('aria-selected') === 'false' || el.getAttribute('aria-expanded') === 'false'
      if (attribute === 'aria-controls' && closed) continue
      for (const id of el.getAttribute(attribute)!.split(/\s+/)) {
        if (!scope.getElementById(id)) problems.push(`${describe(el)} has ${attribute}="${id}", which is not on the page`)
      }
    }
  }

  return problems
}
