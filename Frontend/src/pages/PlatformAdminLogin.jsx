import { useState } from 'react'
import { ArrowRight, ShieldCheck } from 'lucide-react'
import { Link, Navigate, useNavigate } from 'react-router-dom'
import ThemeToggle from '../components/ThemeToggle'
import api, { getErrorMessage } from '../services/api'

export default function PlatformAdminLogin() {
  const navigate = useNavigate()
  const [form, setForm] = useState({ email: '', password: '' })
  const [error, setError] = useState('')
  const [submitting, setSubmitting] = useState(false)

  if (localStorage.getItem('receptionai_platform_admin_token')) {
    return <Navigate to="/platform-admin" replace />
  }

  async function submit(event) {
    event.preventDefault()
    setError('')
    setSubmitting(true)
    try {
      const body = new URLSearchParams({
        username: form.email,
        password: form.password,
      })
      const { data } = await api.post('/platform-admin/auth/login', body, {
        headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
      })
      localStorage.setItem('receptionai_platform_admin_token', data.access_token)
      navigate('/platform-admin', { replace: true })
    } catch (requestError) {
      setError(getErrorMessage(requestError))
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <main className="platform-admin-login">
      <ThemeToggle className="platform-login-theme-toggle" />
      <form className="platform-admin-login-card" onSubmit={submit}>
        <div className="platform-admin-mark"><ShieldCheck size={22} /></div>
        <span className="eyebrow">RECEPTIONAI · PLATFORM</span>
        <h1>Administrator sign in</h1>
        <p>Sign in with a platform administrator account.</p>
        <label>Email address
          <input
            type="email"
            autoComplete="username"
            required
            value={form.email}
            onChange={(event) => setForm({ ...form, email: event.target.value })}
          />
        </label>
        <label>Password
          <input
            type="password"
            autoComplete="current-password"
            required
            value={form.password}
            onChange={(event) => setForm({ ...form, password: event.target.value })}
          />
        </label>
        {error && <div className="page-alert" role="alert">{error}</div>}
        <button className="button button-primary" disabled={submitting}>
          {submitting ? 'Signing in…' : 'Sign in'} {!submitting && <ArrowRight size={16} />}
        </button>
        <Link className="platform-admin-back-link" to="/login">Back to business login</Link>
      </form>
    </main>
  )
}
