/**
 * What a searchable list shows for the words the person typed (Phase 9, task 8).
 *
 * Pure functions, so the rule is the same on every list and can be tested alone.
 */

export interface PickerItem {
  id: string
  label: string
  /** A line under the label. It is searched too. */
  description?: string
  /** More words to find the item by (for a family, its example job titles). */
  searchText?: readonly string[]
}

/** Lower case, with accents and surrounding space taken off: "Café " and "cafe" match. */
export function normaliseQuery(text: string): string {
  return text
    .normalize('NFD')
    .replace(/[\u0300-\u036f]/g, '')
    .toLowerCase()
    .trim()
}

/**
 * Whether an item answers a search. Every word typed must be found somewhere in the label,
 * the description or the extra words, in any order, so "nurse health" finds Healthcare. A
 * search with no words matches everything.
 */
export function matchesQuery(item: PickerItem, query: string): boolean {
  const words = normaliseQuery(query).split(/\s+/).filter(Boolean)
  if (words.length === 0) return true
  const haystack = normaliseQuery(
    [item.label, item.description ?? '', ...(item.searchText ?? [])].join(' '),
  )
  return words.every((word) => haystack.includes(word))
}

/**
 * The items to show, in their own order. An item that answers the search is shown, and so
 * is the one that is chosen even when it does not, so the person never loses sight of
 * their choice while searching.
 */
export function filterItems<T extends PickerItem>(
  items: readonly T[],
  query: string,
  chosenId: string | null = null,
): T[] {
  return items.filter((item) => item.id === chosenId || matchesQuery(item, query))
}