// Gives `t()` the shape of the English catalog, so a misspelt key is a compile error.
import type { Catalog } from './locales/en'

declare module 'i18next' {
  interface CustomTypeOptions {
    defaultNS: 'translation'
    returnNull: false
    resources: {
      translation: Catalog
    }
  }
}