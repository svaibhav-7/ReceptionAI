import { useState } from 'react'
import { ArrowRight, CalendarCheck2, MessageSquareText, ShieldCheck } from 'lucide-react'
import { Link, Navigate, useNavigate } from 'react-router-dom'
import { useAuth } from '../auth/useAuth'
import { getErrorMessage } from '../services/api'

export default function Login() {
  const { user, ready, login, register } = useAuth()
  const navigate = useNavigate()
  const [mode, setMode] = useState('login')
  const [form, setForm] = useState({
    email: '',
    password: '',
    full_name: '',
    business_name: '',
    business_phone: '',
  })
  const [error, setError] = useState('')
  const [submitting, setSubmitting] = useState(false)

  if (!ready) return <div className="full-screen-loading">Loading your workspace…</div>
  if (user) return <Navigate to="/app" replace />

  function update(event) {
    setForm((current) => ({ ...current, [event.target.name]: event.target.value }))
  }

  async function submit(event) {
    event.preventDefault()
    setError('')
    setSubmitting(true)
    try {
      if (mode === 'register') {
        await register({
          email: form.email,
          password: form.password,
          full_name: form.full_name,
          business_name: form.business_name,
          business_phone: form.business_phone || null,
        })
      } else {
        await login(form.email, form.password)
      }
      navigate('/app', { replace: true })
    } catch (requestError) {
      setError(getErrorMessage(requestError))
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <main className="auth-page">
      <section className="auth-story">
        <Link to="/" className="brand auth-brand">
          <span className="brand-mark">r</span>
          <span>reception<span className="brand-light">ai</span></span>
        </Link>
        <div className="story-content">
          <div className="eyebrow"><span className="eyebrow-dot" /> YOUR BUSINESS, IN GOOD HANDS</div>
          <h1>A calmer way to<br /><em>run your day.</em></h1>
          <p className="story-lead">One thoughtful assistant for your appointments, conversations, and customers.</p>
          <div className="story-points">
            <div><span className="story-icon"><CalendarCheck2 size={18} /></span><span><strong>Bookings, made simple</strong><small>See every visit at a glance.</small></span></div>
            <div><span className="story-icon"><MessageSquareText size={18} /></span><span><strong>Conversations that connect</strong><small>Let AI help, step in whenever you want.</small></span></div>
            <div><span className="story-icon"><ShieldCheck size={18} /></span><span><strong>Your business stays yours</strong><small>Your dashboard is scoped to your account.</small></span></div>
          </div>
        </div>
        <div className="story-footer">A little more breathing room, every day.</div>
        <div className="story-decoration story-decoration-one" />
        <div className="story-decoration story-decoration-two" />
      </section>

      <section className="auth-form-side">
        <div className="auth-form-wrap">
          <div className="mobile-auth-brand brand">
            <span className="brand-mark">r</span>
            <span>reception<span className="brand-light">ai</span></span>
          </div>
          <div className="form-kicker">{mode === 'login' ? 'WELCOME BACK' : 'LET’S GET STARTED'}</div>
          <h2>{mode === 'login' ? 'Sign in to your account' : 'Create your workspace'}</h2>
          <p className="form-subtitle">
            {mode === 'login' ? 'Your business is right where you left it.' : 'Set up your business and meet your new assistant.'}
          </p>

          <form onSubmit={submit} className="auth-form">
            {mode === 'register' && (
              <>
                <label>Full name<input name="full_name" value={form.full_name} onChange={update} autoComplete="name" required /></label>
                <label>Business name<input name="business_name" value={form.business_name} onChange={update} autoComplete="organization" required /></label>
                <label>Business phone <span className="optional-label">optional</span><input name="business_phone" value={form.business_phone} onChange={update} autoComplete="tel" /></label>
              </>
            )}
            <label>Email address<input name="email" type="email" value={form.email} onChange={update} autoComplete="email" required /></label>
            <label>Password<input name="password" type="password" value={form.password} onChange={update} autoComplete={mode === 'login' ? 'current-password' : 'new-password'} minLength={8} required /></label>

            {error && <div className="form-alert" role="alert">{error}</div>}
            <button type="submit" className="button button-primary auth-submit" disabled={submitting}>
              {submitting ? 'Please wait…' : mode === 'login' ? 'Sign in' : 'Create account'}
              {!submitting && <ArrowRight size={17} />}
            </button>
          </form>

          <p className="auth-switch">
            {mode === 'login' ? 'New to ReceptionAI?' : 'Already have an account?'}
            <button type="button" onClick={() => { setError(''); setMode(mode === 'login' ? 'register' : 'login') }}>
              {mode === 'login' ? 'Create a workspace' : 'Sign in'}
            </button>
          </p>
          <div className="auth-demo-link">
            <span>Want to see the customer experience?</span>
            <Link to={`/demo/${import.meta.env.VITE_DEMO_BUSINESS_ID || 1}`}>Preview the chat widget <ArrowRight size={14} /></Link>
          </div>
        </div>
      </section>
    </main>
  )
}
