import { useId, useState } from 'react'
import { Search, X } from 'lucide-react'
import { FOCUS_RING, TAP_TARGET } from '../shared/a11y'
import { useT } from '../i18n'
import { filterItems, type PickerItem } from './pickerFilter'

export type { PickerItem } from './pickerFilter'

/**
 * A list of choices of which one is picked, with an optional search box (Phase 9, task 8).
 *
 * It is a group of native radio buttons, so the keyboard works as people expect (Tab to
 * the group, the arrow keys to move through it) and a screen reader reads each choice with
 * its position. The search box only narrows the list: it never changes the choice, and the
 * chosen item stays in view. The items come from the caller, so the lists are data and not
 * code.
 */
export interface SearchablePickerProps {
  /** Names the group of radio buttons, so two pickers on a page do not share a choice. */
  name: string
  /** What is being chosen: the heading of the group, read out by a screen reader. */
  legend: string
  items: readonly PickerItem[]
  /** The id of the chosen item, or null when nothing is chosen. */
  value: string | null
  onChange: (id: string | null) => void
  /** When set, the first choice is "no choice" with this name, and picking it gives null. */
  noneLabel?: string
  /** Show a search box. For a list long enough to need one. */
  searchable?: boolean
  /** The name of the search box. Needed when `searchable` is set. */
  searchLabel?: string
  disabled?: boolean
  /** A short note beside an item (for example "Suggested"), by id. It is part of the item's name. */
  notes?: Readonly<Record<string, string>>
  /** Chips side by side, or cards with the description under the label. */
  layout?: 'chips' | 'cards'
}

const ITEM =
  'block h-full rounded border text-left transition-colors cursor-pointer ' +
  'border-white/[0.08] text-[#8996AD] hover:border-white/[0.2] hover:text-[#E7ECF3] ' +
  'peer-checked:border-[#7CFFC4] peer-checked:bg-[#7CFFC4]/[0.06] peer-checked:text-[#7CFFC4] ' +
  'peer-focus-visible:outline peer-focus-visible:outline-2 peer-focus-visible:outline-offset-2 ' +
  'peer-focus-visible:outline-[#7CFFC4] peer-disabled:opacity-50 peer-disabled:cursor-not-allowed'

export default function SearchablePicker({
  name,
  legend,
  items,
  value,
  onChange,
  noneLabel,
  searchable = false,
  searchLabel,
  disabled = false,
  notes = {},
  layout = 'chips',
}: SearchablePickerProps) {
  const t = useT()
  const base = useId()
  const [query, setQuery] = useState('')
  const searching = searchable && query.trim() !== ''
  const shown = searching ? filterItems(items, query, value) : [...items]
  const matches = searching ? filterItems(items, query).length : items.length

  const cards = layout === 'cards'
  const itemClass = `${ITEM} ${cards ? 'p-4' : 'text-xs px-3 py-1.5'} ${TAP_TARGET} ${
    cards ? 'flex flex-col justify-center' : 'flex items-center'
  }`

  return (
    <fieldset className="min-w-0" disabled={disabled}>
      <legend className="block text-[0.6875rem] tracking-[0.2em] uppercase text-[#8996AD] mb-4">
        {legend}
      </legend>

      {searchable && (
        <div className="mb-4">
          <div className="relative">
            <Search
              size={14}
              aria-hidden="true"
              className="absolute left-0 top-1/2 -translate-y-1/2 text-[#8996AD]"
            />
            <input
              type="search"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === 'Escape' && query !== '') {
                  e.preventDefault()
                  setQuery('')
                }
              }}
              aria-label={searchLabel ?? t('picker.searchLabel', { legend: legend.toLowerCase() })}
              placeholder={t('picker.searchPlaceholder')}
              maxLength={60}
              autoComplete="off"
              className={`w-full bg-transparent border-b border-[#66728A] focus:border-[#7CFFC4] outline-none text-sm pl-6 pr-11 py-2 placeholder:text-[#8996AD] transition-colors ${TAP_TARGET} ${FOCUS_RING}`}
            />
            {query !== '' && (
              <button
                type="button"
                onClick={() => setQuery('')}
                aria-label={t('picker.clearSearch')}
                className={`absolute right-0 top-1/2 -translate-y-1/2 flex items-center justify-center rounded text-[#8996AD] hover:text-[#E7ECF3] ${TAP_TARGET} ${FOCUS_RING}`}
              >
                <X size={14} aria-hidden="true" />
              </button>
            )}
          </div>
          <p role="status" className="mt-2 text-xs text-[#8996AD] min-h-[1rem]">
            {!searching
              ? ''
              : matches === 0
                ? t('picker.noMatch', { query: query.trim() })
                : t('picker.shownOf', { matches, total: items.length })}
          </p>
        </div>
      )}

      <div
        className={
          cards
            ? 'grid grid-cols-1 sm:grid-cols-2 gap-3'
            : 'flex flex-wrap gap-2'
        }
      >
        {noneLabel !== undefined && (
          <Choice
            id={`${base}-none`}
            name={name}
            checked={value === null}
            onSelect={() => onChange(null)}
            className={itemClass}
          >
            <span>{noneLabel}</span>
          </Choice>
        )}
        {shown.map((item) => (
          <Choice
            key={item.id}
            id={`${base}-${item.id}`}
            name={name}
            checked={value === item.id}
            onSelect={() => onChange(item.id)}
            className={itemClass}
          >
            <span className={cards ? 'text-sm' : ''}>
              {item.label}
              {notes[item.id] && (
                <span className="ml-2 text-[0.6875rem] uppercase tracking-wider text-[#7CFFC4]">
                  {notes[item.id]}
                </span>
              )}
            </span>
            {cards && item.description && (
              <span className="mt-1 text-xs opacity-80">
                {item.description}
              </span>
            )}
          </Choice>
        ))}
      </div>

      {searching && matches === 0 && (
        <button
          type="button"
          onClick={() => setQuery('')}
          className={`${TAP_TARGET} mt-3 rounded px-2 text-xs text-[#7CFFC4] hover:underline ${FOCUS_RING}`}
        >
          {t('picker.showAll', { total: items.length })}
        </button>
      )}
    </fieldset>
  )
}

function Choice({
  id,
  name,
  checked,
  onSelect,
  className,
  children,
}: {
  id: string
  name: string
  checked: boolean
  onSelect: () => void
  className: string
  children: React.ReactNode
}) {
  return (
    <div className="relative">
      <input
        id={id}
        type="radio"
        name={name}
        checked={checked}
        onChange={onSelect}
        className="peer sr-only"
      />
      <label htmlFor={id} className={className}>
        {children}
      </label>
    </div>
  )
}
