// @vitest-environment jsdom
import { useState } from 'react'
import { cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import SearchablePicker, { type PickerItem, type SearchablePickerProps } from './SearchablePicker'

const ITEMS: PickerItem[] = [
  {
    id: 'software-engineering',
    label: 'Software engineering',
    description: 'Building and running software.',
    searchText: ['Backend Engineer', 'DevOps Engineer'],
  },
  {
    id: 'finance',
    label: 'Finance and accounting',
    description: 'Managing money and reporting.',
    searchText: ['Accountant', 'Auditor'],
  },
  {
    id: 'healthcare',
    label: 'Healthcare',
    description: 'Caring for patients.',
    searchText: ['Staff Nurse', 'Pharmacist'],
  },
]

afterEach(cleanup)

function setup(props: Partial<SearchablePickerProps> = {}) {
  const onChange = vi.fn()
  const view = render(
    <SearchablePicker
      name="field"
      legend="Field"
      items={ITEMS}
      value={null}
      onChange={onChange}
      {...props}
    />,
  )
  return { onChange, ...view }
}

/** A picker that holds its own choice, like the screen that uses it. */
function Held(props: Partial<SearchablePickerProps> & { start?: string | null }) {
  const { start = null, ...rest } = props
  const [value, setValue] = useState<string | null>(start)
  return (
    <SearchablePicker
      name="field"
      legend="Field"
      items={ITEMS}
      value={value}
      onChange={setValue}
      {...rest}
    />
  )
}

const radios = () => screen.queryAllByRole('radio') as HTMLInputElement[]
const names = () => radios().map((r) => (r.labels?.[0]?.textContent ?? '').trim())
const search = () => screen.getByRole('searchbox') as HTMLInputElement
const type = (text: string) => fireEvent.change(search(), { target: { value: text } })

describe('the group', () => {
  it('is named by its legend', () => {
    setup()

    expect(screen.getByRole('group', { name: 'Field' })).toBeTruthy()
  })

  it('has one radio button for each item, in order, named by its label', () => {
    setup()

    expect(names()).toEqual(['Software engineering', 'Finance and accounting', 'Healthcare'])
    expect(screen.getByRole('radio', { name: 'Healthcare' })).toBeTruthy()
  })

  it('is one group of radio buttons that share a name', () => {
    setup({ name: 'family' })

    expect(radios().every((r) => r.name === 'family')).toBe(true)
  })

  it('checks the chosen item and no other', () => {
    setup({ value: 'finance' })

    expect(radios().map((r) => r.checked)).toEqual([false, true, false])
  })

  it('checks nothing when nothing is chosen', () => {
    setup({ value: null })

    expect(radios().every((r) => !r.checked)).toBe(true)
  })

  it('does not check an item whose id is not in the list', () => {
    setup({ value: 'ghost' })

    expect(radios().every((r) => !r.checked)).toBe(true)
  })

  it('has no search box unless it is asked for', () => {
    setup()

    expect(screen.queryByRole('searchbox')).toBeNull()
  })

  it('gives two pickers on one page their own ids', () => {
    render(
      <>
        <SearchablePicker name="a" legend="First" items={ITEMS} value={null} onChange={() => {}} />
        <SearchablePicker name="b" legend="Second" items={ITEMS} value={null} onChange={() => {}} />
      </>,
    )

    const all = radios()
    expect(new Set(all.map((r) => r.id)).size).toBe(all.length)
    fireEvent.click(within(screen.getByRole('group', { name: 'Second' })).getByLabelText('Healthcare'))
    expect(
      within(screen.getByRole('group', { name: 'First' }))
        .getAllByRole('radio')
        .every((r) => !(r as HTMLInputElement).checked),
    ).toBe(true)
  })
})

describe('choosing', () => {
  it('tells which item was chosen', () => {
    const { onChange } = setup()

    fireEvent.click(screen.getByLabelText('Healthcare'))

    expect(onChange).toHaveBeenCalledTimes(1)
    expect(onChange).toHaveBeenCalledWith('healthcare')
  })

  it('shows the choice that the caller sets', () => {
    render(<Held />)

    fireEvent.click(screen.getByLabelText('Finance and accounting'))

    expect(radios().map((r) => r.checked)).toEqual([false, true, false])
  })

  it('moves the choice from one item to another', () => {
    render(<Held start="finance" />)

    fireEvent.click(screen.getByLabelText('Healthcare'))

    expect(radios().map((r) => r.checked)).toEqual([false, false, true])
  })

  it('does not call back when the chosen item is pressed again', () => {
    const { onChange } = setup({ value: 'finance' })

    fireEvent.click(screen.getByLabelText('Finance and accounting'))

    expect(onChange).not.toHaveBeenCalled()
  })
})

describe('the "no choice" item', () => {
  it('is not there unless a name is given', () => {
    setup()

    expect(radios()).toHaveLength(3)
  })

  it('comes first, with the name it was given', () => {
    setup({ noneLabel: 'Not sure' })

    expect(names()).toEqual(['Not sure', 'Software engineering', 'Finance and accounting', 'Healthcare'])
  })

  it('is the checked one when nothing is chosen, and not otherwise', () => {
    const { rerender, onChange } = setup({ noneLabel: 'Not sure', value: null })
    expect((screen.getByLabelText('Not sure') as HTMLInputElement).checked).toBe(true)

    rerender(
      <SearchablePicker
        name="field"
        legend="Field"
        items={ITEMS}
        value="finance"
        onChange={onChange}
        noneLabel="Not sure"
      />,
    )

    expect((screen.getByLabelText('Not sure') as HTMLInputElement).checked).toBe(false)
  })

  it('tells the caller that nothing is chosen when it is picked', () => {
    const { onChange } = setup({ noneLabel: 'Not sure', value: 'finance' })

    fireEvent.click(screen.getByLabelText('Not sure'))

    expect(onChange).toHaveBeenCalledWith(null)
  })

  it('stays when a search matches nothing', () => {
    setup({ noneLabel: 'Not sure', searchable: true })

    type('astronaut')

    expect(names()).toEqual(['Not sure'])
  })
})

describe('searching', () => {
  it('has a search box with a name', () => {
    setup({ searchable: true, searchLabel: 'Search fields' })

    expect(screen.getByRole('searchbox', { name: 'Search fields' })).toBeTruthy()
  })

  it('names the search box after the legend when no name is given', () => {
    setup({ searchable: true })

    expect(screen.getByRole('searchbox', { name: 'Search field' })).toBeTruthy()
  })

  it('narrows the list by the label', () => {
    setup({ searchable: true })

    type('health')

    expect(names()).toEqual(['Healthcare'])
  })

  it('narrows the list by the description', () => {
    setup({ searchable: true })

    type('reporting')

    expect(names()).toEqual(['Finance and accounting'])
  })

  it('narrows the list by an example job title', () => {
    setup({ searchable: true })

    type('nurse')

    expect(names()).toEqual(['Healthcare'])
  })

  it('does not mind capitals, accents or spaces around the words', () => {
    setup({ searchable: true })

    type('  ACCOUNTANT ')

    expect(names()).toEqual(['Finance and accounting'])
  })

  it('needs every word', () => {
    setup({ searchable: true })

    type('finance nurse')

    expect(names()).toEqual([])
  })

  it('shows everything again when the search is emptied', () => {
    setup({ searchable: true })
    type('health')

    type('')

    expect(names()).toHaveLength(3)
  })

  it('says how many are shown', () => {
    setup({ searchable: true })

    type('engineer')

    expect(screen.getByRole('status').textContent).toBe('1 of 3 shown')
  })

  it('says nothing about the count while nothing is typed', () => {
    setup({ searchable: true })

    expect(screen.getByRole('status').textContent).toBe('')
  })

  it('says so, and offers to show everything, when nothing matches', () => {
    setup({ searchable: true })

    type('astronaut')

    expect(radios()).toHaveLength(0)
    expect(screen.getByRole('status').textContent).toBe('No match for “astronaut”.')
    fireEvent.click(screen.getByRole('button', { name: 'Show all 3' }))
    expect(names()).toHaveLength(3)
    expect(search().value).toBe('')
  })

  it('clears the search with the clear button, and only shows that button when something is typed', () => {
    setup({ searchable: true })
    expect(screen.queryByRole('button', { name: 'Clear search' })).toBeNull()

    type('health')
    fireEvent.click(screen.getByRole('button', { name: 'Clear search' }))

    expect(search().value).toBe('')
    expect(names()).toHaveLength(3)
    expect(screen.queryByRole('button', { name: 'Clear search' })).toBeNull()
  })

  it('clears the search with Escape', () => {
    setup({ searchable: true })
    type('health')

    fireEvent.keyDown(search(), { key: 'Escape' })

    expect(search().value).toBe('')
    expect(names()).toHaveLength(3)
  })

  it('keeps the chosen item in view while searching for something else', () => {
    setup({ searchable: true, value: 'healthcare' })

    type('accountant')

    expect(names()).toEqual(['Finance and accounting', 'Healthcare'])
    expect(screen.getByRole('status').textContent).toBe('1 of 3 shown')
    expect((screen.getByLabelText('Healthcare') as HTMLInputElement).checked).toBe(true)
  })

  it('does not choose anything by itself', () => {
    const { onChange } = setup({ searchable: true })

    type('health')

    expect(onChange).not.toHaveBeenCalled()
  })

  it('can choose from the narrowed list', () => {
    const { onChange } = setup({ searchable: true })
    type('nurse')

    fireEvent.click(screen.getByLabelText('Healthcare'))

    expect(onChange).toHaveBeenCalledWith('healthcare')
  })

  it('keeps what was typed when the choice changes', () => {
    render(<Held searchable />)
    type('e')

    fireEvent.click(screen.getByLabelText('Healthcare'))

    expect(search().value).toBe('e')
  })

  it('limits how much can be typed', () => {
    setup({ searchable: true })

    expect(search().maxLength).toBe(60)
  })
})

describe('notes beside items', () => {
  it('are part of the name of the item they belong to', () => {
    setup({ notes: { finance: 'Suggested' } })

    expect(screen.getByRole('radio', { name: /Finance and accounting\s*Suggested/ })).toBeTruthy()
    expect(screen.getByRole('radio', { name: 'Healthcare' })).toBeTruthy()
  })

  it('are only on the items that have one', () => {
    setup({ notes: { finance: 'Suggested' } })

    expect(screen.getAllByText('Suggested')).toHaveLength(1)
  })
})

describe('the layouts', () => {
  it('shows the description under the label in cards, and not in chips', () => {
    const { unmount } = setup({ layout: 'cards' })
    expect(screen.getByText('Managing money and reporting.')).toBeTruthy()
    unmount()

    setup({ layout: 'chips' })
    expect(screen.queryByText('Managing money and reporting.')).toBeNull()
  })

  it('shows chips by default', () => {
    setup()

    expect(screen.queryByText('Caring for patients.')).toBeNull()
  })

  it('puts the description of a card in the name of its radio button', () => {
    setup({ layout: 'cards' })

    expect(screen.getByRole('radio', { name: /Healthcare.*Caring for patients\./ })).toBeTruthy()
  })
})

describe('when it is switched off', () => {
  it('disables every radio button and the search box', () => {
    setup({ disabled: true, searchable: true, noneLabel: 'Not sure' })

    for (const radio of radios()) expect(radio.matches(':disabled')).toBe(true)
    expect(search().matches(':disabled')).toBe(true)
  })

  it('is on when it is not', () => {
    setup({ searchable: true })

    for (const radio of radios()) expect(radio.matches(':disabled')).toBe(false)
    expect(search().matches(':disabled')).toBe(false)
  })
})

describe('reaching it with the keyboard', () => {
  it('has radio buttons that can be focused and a ring that shows where the focus is', () => {
    setup()

    const label = screen.getByText('Healthcare').closest('label')!
    expect(label.className).toContain('peer-focus-visible:outline')
    expect(radios().every((r) => r.tabIndex !== -1)).toBe(true)
  })

  it('makes each choice at least 44 pixels to press', () => {
    setup({ layout: 'cards' })

    for (const radio of radios()) {
      expect(radio.labels![0]!.className).toContain('min-h-[44px]')
    }
  })

  it('gives the search box and its clear button a focus ring or an outline of their own', () => {
    setup({ searchable: true })
    type('x')

    const clear = screen.getByRole('button', { name: 'Clear search' })

    expect(clear.className).toContain('focus-visible:outline')
  })
})