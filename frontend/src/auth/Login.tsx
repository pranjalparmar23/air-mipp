import { useState } from 'react'
import { useNavigate, Link } from 'react-router-dom'
import axios from 'axios'
import { authAPI } from '../services/api'
import toast from 'react-hot-toast'
import { Loader2, LogIn } from 'lucide-react'
import { t as translate, useT } from '../i18n'
import LanguageSwitcher from '../i18n/LanguageSwitcher'
import { FOCUS_RING_LIGHT, SPIN, TAP_TARGET } from '../shared/a11y'
import LiveStatus from '../shared/LiveStatus'
import { useDocumentTitle } from '../shared/useDocumentTitle'

type Role = 'candidate' | 'recruiter' | 'admin'

const HOME: Record<Role, string> = {
  candidate: '/candidate',
  recruiter: '/recruiter',
  admin: '/admin',
}

function resolveRole(fromServer?: string | null): Role {
  const candidates = [fromServer, localStorage.getItem('user_role')]
  for (const r of candidates) {
    if (r === 'candidate' || r === 'recruiter' || r === 'admin') return r
  }
  return 'candidate'
}

export default function Login() {
  const t = useT()
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [loading, setLoading] = useState(false)
  // What went wrong, kept on the screen: a toast is gone in a few seconds.
  const [error, setError] = useState<string | null>(null)
  const navigate = useNavigate()
  useDocumentTitle(t('pageTitle.signIn'))

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    setError(null)
    if (!email || !password) {
      const message = translate('auth.fillBoth')
      setError(message)
      toast.error(message)
      return
    }

    setLoading(true)
    try {
      const res = await authAPI.login(email, password)
      const { access_token, refresh_token, role: serverRole } = res.data

      localStorage.setItem('access_token', access_token)
      localStorage.setItem('refresh_token', refresh_token)

      // The backend returns the account's role on login; it is the source of truth.
      // (Older backends omit it — fall back to what Register stored.)
      const role = resolveRole(serverRole)
      localStorage.setItem('user_role', role)

      toast.success(translate('auth.welcomeBack'))
      navigate(HOME[role])
    } catch (err: unknown) {
      const detail = axios.isAxiosError(err) ? err.response?.data?.detail : undefined
      const message = typeof detail === 'string' ? detail : translate('auth.loginFailed')
      setError(message)
      toast.error(message)
    } finally {
      setLoading(false)
    }
  }

  return (
    <div className="relative min-h-screen bg-gradient-to-br from-slate-50 to-slate-100 flex items-center justify-center px-4">
      <div className="absolute top-4 right-4">
        <LanguageSwitcher tone="light" />
      </div>
      <main className="max-w-md w-full">
        <div className="text-center mb-8">
          <p className="text-2xl font-bold text-slate-900">{t('auth.tagline')}</p>
          <h1 className="text-slate-600 mt-2">{t('auth.signInTitle')}</h1>
        </div>

        <div className="bg-white rounded-2xl shadow-sm border border-slate-200 p-8">
          <form onSubmit={handleSubmit} className="space-y-5">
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
                aria-invalid={error !== null}
                aria-describedby={error !== null ? 'login-error' : undefined}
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
                autoComplete="current-password"
                required
                value={password}
                aria-invalid={error !== null}
                aria-describedby={error !== null ? 'login-error' : undefined}
                onChange={(e) => {
                  setPassword(e.target.value)
                  setError(null)
                }}
                placeholder="••••••••"
                className="w-full bg-white border border-slate-500 rounded-lg px-3.5 py-2.5 text-sm placeholder-slate-500 focus:outline-none focus:ring-2 focus:ring-blue-500 focus:border-blue-500 transition"
              />
            </div>

            {error !== null && (
              <p id="login-error" className="text-sm text-red-700">
                {error}
              </p>
            )}

            <LiveStatus message={loading ? t('auth.signingIn') : ''} />

            <button
              type="submit"
              disabled={loading}
              className={`w-full bg-blue-600 hover:bg-blue-700 text-white rounded-lg px-4 py-2.5 text-sm font-medium flex items-center justify-center gap-2 disabled:opacity-50 disabled:cursor-not-allowed transition-colors ${TAP_TARGET} ${FOCUS_RING_LIGHT}`}
            >
              {loading ? (
                <>
                  <Loader2 className={`w-4 h-4 ${SPIN}`} aria-hidden="true" />
                  {t('auth.signingIn')}
                </>
              ) : (
                <>
                  <LogIn className="w-4 h-4" aria-hidden="true" />
                  {t('auth.signIn')}
                </>
              )}
            </button>
          </form>

          <p className="text-center text-sm text-slate-600 mt-6">
            {t('auth.noAccount')}{' '}
            <Link
              to="/register"
              className={`text-blue-600 hover:text-blue-700 font-medium rounded ${FOCUS_RING_LIGHT}`}
            >
              {t('auth.createOne')}
            </Link>
          </p>
        </div>
      </main>
    </div>
  )
}