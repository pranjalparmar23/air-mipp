// The source of the candidate screens, for the guard tests of Phase 9, task 13, steps 5 and after.
// A guard reads the text of the sign-in, register, dashboard, resume, profile, analysis, plan,
// setup and picker screens and fails on a class of problem a browser test would find (motion,
// text size, layout). It belongs to the tests.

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

export const SCREEN_FILES = Object.entries(sources).map(([path, text]) => ({
  name: path.replace(/^\.\.\//, ''),
  text,
}))

/** The quoted text (or template text) around a place in the source: usually one list of class names. */
export function stringAround(text: string, at: number): string {
  let start = at
  while (start > 0 && !'"\'`'.includes(text[start - 1]!)) start--
  const quote = text[start - 1] ?? '"'
  let end = at
  while (end < text.length && text[end] !== quote) end++
  return text.slice(start, end)
}
