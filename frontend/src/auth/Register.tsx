import { useId, useState } from 'react'
import { useNavigate, Link } from 'react-router-dom'
import { authAPI } from '../services/api'
import toast from 'react-hot-toast'
import { Loader2, UserPlus, Briefcase, GraduationCap } from 'lucide-react'
import axios from 'axios'
import { t as translate, useT } from '../i18n'
import LanguageSwitcher from '../i18n/LanguageSwitcher'
import { FOCUS_RING_LIGHT, SPIN, TAP_TARGET } from '../shared/a11y'
import LiveStatus from '../shared/LiveStatus'
import { useDocumentTitle } from '../shared/useDocumentTitle'

type Role = 'candidate' | 'recruiter'

export default function Register() {
  const t = useT()
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [role, setRole] = useState<Role>('candidate')
  const [loading, setLoading] = useState(false)
  // What went wrong, kept on the screen (a toast is gone in a few seconds), and whether it is about the password.
  const [error, setError] = useState<{ message: string; password: boolean } | null>(null)
  const navigate = useNavigate()
  const roleLabelId = useId()
  useDocumentTitle(t('pageTitle.register'))

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    setError(null)

    if (password.length < 8) {
      const message = translate('auth.passwordTooShort')
      setError({ message, password: true })
      toast.error(message)
      return
    }

    setLoading(true)
    try {
      await authAPI.register({ email, password, role })
      // Remember the role so Login can route correctly later
      localStorage.setItem('user_role', role)
      toast.success(translate('auth.accountCreated'))
      navigate('/login')
    } catch (err: unknown) {
      const detail = axios.isAxiosError(err) ? err.response?.data?.detail : undefined
      let message: string
      if (Array.isArray(detail)) {
        // Pydantic validation error array
        message = detail[0]?.msg || translate('auth.invalidInput')
      } else {
        message = typeof detail === 'string' ? detail : translate('auth.registerFailed')
      }
      setError({ message, password: false })
      toast.error(message)
    } finally {
      setLoading(false)
    }
  }

  return (
    <div className="relative min-h-screen bg-gradient-to-br from-slate-50 to-slate-100 flex items-center justify-center px-4 py-8">
      <div className="absolute top-4 right-4">
        <LanguageSwitcher tone="light" />
      </div>
      <main className="max-w-md w-full">
        <div className="text-center mb-8">
          <h1 className="text-3xl font-bold text-slate-900">{t('auth.createAccount')}</h1>
          <p className="text-slate-600 mt-2">{t('auth.tagline')}</p>
        </div>

        <div className="bg-white rounded-2xl shadow-sm border border-slate-200 p-8">
          <form onSubmit={handleSubmit} className="space-y-5">
            <div>
              <span id={roleLabelId} className="block text-sm font-medium text-slate-700 mb-2">
                {t('auth.iAmA')}
              </span>
              <div role="group" aria-labelledby={roleLabelId} className="grid grid-cols-[repeat(auto-fit,minmax(9rem,1fr))] gap-3">
                <RoleButton
                  active={role === 'candidate'}
                  icon={<GraduationCap className="w-5 h-5" aria-hidden="true" />}
                  label={t('auth.candidate')}
                  hint={t('auth.candidateHint')}
                  onClick={() => setRole('candidate')}
                />
                <RoleButton
                  active={role === 'recruiter'}
                  icon={<Briefcase className="w-5 h-5" aria-hidden="true" />}
                  label={t('auth.recruiter')}
                  hint={t('auth.recruiterHint')}
                  onClick={() => setRole('recruiter')}
                />
              </div>
            </div>

            <div>
              <label htmlFor="email" className="block text-sm font-medium text-slate-700 mb-1.5">
                {t('auth.email')}
              </label>
              <input
                id="email"
                type="email"
                autoComplete="email"
                required
                value={email}
                onChange={(e) => {
                  setEmail(e.target.value)
                  setError(null)
                }}
                placeholder={t('auth.emailPlaceholder')}
                className="w-full bg-white border border-slate-500 rounded-lg px-3.5 py-2.5 text-sm placeholder-slate-500 focus:outline-none focus:ring-2 focus:ring-blue-500 focus:border-blue-500 transition"
              />
            </div>

            <div>
              <label htmlFor="password" className="block text-sm font-medium text-slate-700 mb-1.5">
                {t('auth.password')}
              </label>
              <input
                id="password"
                type="password"
                autoComplete="new-password"
                required
                minLength={8}
                value={password}
                aria-invalid={error?.password === true}
                aria-describedby={error?.password ? 'password-help register-error' : 'password-help'}
                onChange={(e) => {
                  setPassword(e.target.value)
                  setError(null)
                }}
                placeholder={t('auth.passwordPlaceholder')}
                className="w-full bg-white border border-slate-500 rounded-lg px-3.5 py-2.5 text-sm placeholder-slate-500 focus:outline-none focus:ring-2 focus:ring-blue-500 focus:border-blue-500 transition"
              />
              <p id="password-help" className="text-xs text-slate-600 mt-1.5">
                {t('auth.passwordHelp')}
              </p>
            </div>

            {error !== null && (
              <p id="register-error" className="text-sm text-red-700">
                {error.message}
              </p>
            )}

            <LiveStatus message={loading ? t('auth.creatingAccount') : ''} />

            <button
              type="submit"
              disabled={loading}
              className={`w-full bg-blue-600 hover:bg-blue-700 text-white rounded-lg px-4 py-2.5 text-sm font-medium flex items-center justify-center gap-2 disabled:opacity-50 disabled:cursor-not-allowed transition-colors ${TAP_TARGET} ${FOCUS_RING_LIGHT}`}
            >
              {loading ? (
                <>
                  <Loader2 className={`w-4 h-4 ${SPIN}`} aria-hidden="true" />
                  {t('auth.creatingAccount')}
                </>
              ) : (
                <>
                  <UserPlus className="w-4 h-4" aria-hidden="true" />
                  {t('auth.createAccount')}
                </>
              )}
            </button>
          </form>

          <p className="text-center text-sm text-slate-600 mt-6">
            {t('auth.haveAccount')}{' '}
            <Link
              to="/login"
              className={`text-blue-600 hover:text-blue-700 font-medium rounded ${FOCUS_RING_LIGHT}`}
            >
              {t('auth.signInLink')}
            </Link>
          </p>
        </div>
      </main>
    </div>
  )
}

// ── Role selector tile ───────────────────────────────────────
interface RoleButtonProps {
  active: boolean
  icon: React.ReactNode
  label: string
  hint: string
  onClick: () => void
}

function RoleButton({ active, icon, label, hint, onClick }: RoleButtonProps) {
  return (
    <button
      type="button"
      aria-pressed={active}
      onClick={onClick}
      className={`flex flex-col items-start gap-1.5 p-3.5 rounded-lg border-2 text-left transition-colors ${TAP_TARGET} ${FOCUS_RING_LIGHT} ${
        active
          ? 'border-blue-600 bg-blue-50 text-blue-900'
          : 'border-slate-200 hover:border-slate-300 text-slate-600'
      }`}
    >
      <div className={active ? 'text-blue-600' : 'text-slate-600'}>{icon}</div>
      <div>
        <div className="text-sm font-semibold">{label}</div>
        <div className="text-xs text-slate-600">{hint}</div>
      </div>
    </button>
  )
}