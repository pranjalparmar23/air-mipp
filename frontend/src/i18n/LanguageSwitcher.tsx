// The language menu: one <select> of the supported languages, each in its own script
// ("English", "हिन्दी"). The choice is saved in this browser (setLanguage). It is not shown
// during an interview, where the language of the screen is not what the person is working on.

import { FOCUS_RING, FOCUS_RING_LIGHT, TAP_TARGET } from '../shared/a11y'
import { listLanguages, setLanguage, useLanguage, useT } from './index'

const TONES = {
  // for the dark navigation bars
  dark:
    'bg-transparent text-xs text-[#8996AD] hover:text-[#E7ECF3] border border-[#66728A] rounded-md px-2 py-1 transition-colors ' +
    `${TAP_TARGET} ${FOCUS_RING}`,
  // for the light sign-in and register pages
  light:
    'bg-white text-xs text-slate-600 hover:text-slate-900 border border-slate-500 rounded-md px-2 py-1 transition-colors ' +
    `${TAP_TARGET} ${FOCUS_RING_LIGHT}`,
} as const

export interface LanguageSwitcherProps {
  tone?: keyof typeof TONES
  className?: string
}

export default function LanguageSwitcher({ tone = 'dark', className = '' }: LanguageSwitcherProps) {
  const t = useT()
  const current = useLanguage()
  const languages = listLanguages()
  // With one language there is nothing to choose.
  if (languages.length < 2) return null

  return (
    <select
      value={current}
      aria-label={t('language.label')}
      onChange={(e) => {
        void setLanguage(e.target.value)
      }}
      className={`${TONES[tone]} ${className}`.trim()}
    >
      {languages.map((def) => (
        // `lang` lets a screen reader say each name in its own language
        <option key={def.code} value={def.code} lang={def.code} className="text-slate-900">
          {def.name}
        </option>
      ))}
    </select>
  )
}
