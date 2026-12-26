// @vitest-environment jsdom
import { afterEach, describe, expect, it } from 'vitest'
import { auditScreen, nameOf } from './screenAuditFixture'

function html(body: string): HTMLElement {
  const root = document.createElement('div')
  root.innerHTML = body
  document.body.appendChild(root)
  return root
}

afterEach(() => {
  document.body.innerHTML = ''
})

const GOOD_PAGE = `
  <nav><a href="/x">Home</a></nav>
  <main>
    <h1>Title</h1>
    <h2>Part</h2>
    <label for="a">Name</label><input id="a" />
    <button><svg aria-hidden="true"></svg>Save</button>
  </main>`

describe('nameOf', () => {
  it('reads aria-labelledby, then aria-label, then a label, then the text', () => {
    const root = html(`
      <span id="n">Named by</span>
      <input id="i1" aria-labelledby="n" aria-label="ignored" />
      <input id="i2" aria-label="Own label" />
      <label for="i3">Label text</label><input id="i3" />
      <button id="b1">  Press   me </button>
      <button id="b2" title="Tip"></button>
      <input id="i4" type="submit" value="Send" />
      <input id="i5" placeholder="Not a name" />`)

    const name = (id: string) => nameOf(root.querySelector(`#${id}`)!)

    expect(name('i1')).toBe('Named by')
    expect(name('i2')).toBe('Own label')
    expect(name('i3')).toBe('Label text')
    expect(name('b1')).toBe('Press me')
    expect(name('b2')).toBe('Tip')
    expect(name('i4')).toBe('Send')
    expect(name('i5')).toBe('')
  })

  it('has no name for an empty text box inside a label with no words', () => {
    const root = html('<label><input id="x" /></label>')

    expect(nameOf(root.querySelector('#x')!)).toBe('')
  })
})

describe('auditScreen', () => {
  it('passes a page with a main, one h1, named controls and hidden icons', () => {
    expect(auditScreen(html(GOOD_PAGE), { page: true })).toEqual([])
  })

  it('wants one main and one h1 of a page, but not of a part of one', () => {
    expect(auditScreen(html('<div><h2>Part</h2></div>'), { page: true })).toEqual([
      'expected one main landmark, found 0',
      'expected one level-1 heading, found 0',
      'heading "Part" jumps from level 0 to 2',
    ])
    expect(auditScreen(html('<main></main><main></main><h1>a</h1><h1>b</h1>'), { page: true })).toEqual([
      'expected one main landmark, found 2',
      'expected one level-1 heading, found 2',
    ])
    expect(auditScreen(html('<div role="dialog"><h2>Dialog</h2></div>'))).toEqual([])
  })

  it('flags a heading that jumps down more than one level', () => {
    expect(auditScreen(html('<main><h1>A</h1><h4>B</h4></main>'), { page: true })).toEqual([
      'heading "B" jumps from level 1 to 4',
    ])
    expect(auditScreen(html('<h4>B</h4>'))).toEqual(['heading "B" jumps from level 1 to 4'])
  })

  it('flags controls with no name', () => {
    expect(auditScreen(html('<input type="text" placeholder="Name" /><button><svg aria-hidden="true"></svg></button>'))).toEqual([
      '<input type="text"> has no name',
      '<button> has no name',
    ])
  })

  it('flags a label that is not connected to a field, and one that is', () => {
    expect(auditScreen(html('<label>Lonely</label>'))).toEqual(['label "Lonely" is not connected to a field'])
    expect(auditScreen(html('<label>Wrapped <input /></label>'))).toEqual([])
  })

  it('flags an icon that is neither hidden nor named', () => {
    expect(auditScreen(html('<svg></svg>'))).toEqual(['an icon is not hidden from screen readers'])
    expect(auditScreen(html('<svg role="img" aria-label="Score"></svg><svg aria-hidden="true"></svg>'))).toEqual([])
  })

  it('flags an id used twice', () => {
    expect(auditScreen(html('<p id="x"></p><p id="x"></p>'))).toEqual(['the id "x" is used twice'])
  })

  it('flags a reference to an id that is not there, except from a closed tab', () => {
    expect(auditScreen(html('<p id="a" aria-describedby="gone">x</p>'))).toEqual([
      '<p> "x" has aria-describedby="gone", which is not on the page',
    ])
    expect(auditScreen(html('<button role="tab" aria-selected="false" aria-controls="gone">T</button>'))).toEqual([])
    expect(auditScreen(html('<button role="tab" aria-selected="true" aria-controls="gone">T</button>'))).toEqual([
      '<button role="tab"> "T" has aria-controls="gone", which is not on the page',
    ])
  })

  it('flags a field marked as wrong that does not say what is wrong', () => {
    const bare = '<label for="a">Email</label><input id="a" aria-invalid="true" />'
    expect(auditScreen(html(bare))).toEqual(['<input> is marked as wrong, but nothing says what is wrong'])
    const empty = '<label for="b">Email</label><input id="b" aria-invalid="true" aria-describedby="m" /><p id="m"></p>'
    expect(auditScreen(html(empty))).toEqual(['<input> is marked as wrong, but nothing says what is wrong'])
  })

  it('passes a field marked as wrong that says what is wrong, even through a second note', () => {
    const said =
      '<label for="a">Email</label><input id="a" aria-invalid="true" aria-describedby="n m" />' +
      '<p id="n"></p><p id="m">Enter an email</p>'
    expect(auditScreen(html(said))).toEqual([])
  })

  it('does not ask a field that is not wrong to say anything', () => {
    expect(auditScreen(html('<label for="a">Email</label><input id="a" aria-invalid="false" />'))).toEqual([])
  })
})
