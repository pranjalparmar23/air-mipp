// The English catalog (Phase 9, task 12). It is the source of truth: the type of every
// other language is `Catalog`, so a key that is missing or extra there is a type error,
// and `t('some.key')` is checked against it.
//
// Rules for the text in here:
//   - One sentence or label for each key, written as the screen shows it. No HTML.
//   - A value that changes (a count, a name) is a placeholder: "Up to {{max}} skills".
//   - Counts that change the wording use plural keys: `skills_one` and `skills_other`
//     (every language gives the forms its own rules need).
//   - Keys are grouped by screen or topic and written in camelCase.

export const en = {
  common: {
    cancel: 'Cancel',
    close: 'Close',
    tryAgain: 'Try again',
  },
}

export type Catalog = typeof en