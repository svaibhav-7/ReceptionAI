import { useEffect, useRef, useState } from 'react'
import { ArrowRight, CalendarCheck2, MessageSquareText, ShieldCheck } from 'lucide-react'
import { Link, Navigate, useNavigate } from 'react-router-dom'
import { useAuth } from '../auth/useAuth'
import ThemeToggle from '../components/ThemeToggle'
import { getErrorMessage } from '../services/api'

let googleIdentityScriptPromise

function loadGoogleIdentityScript() {
  if (window.google?.accounts?.id) return Promise.resolve()
  if (googleIdentityScriptPromise) return googleIdentityScriptPromise

  googleIdentityScriptPromise = new Promise((resolve, reject) => {
    const script = document.createElement('script')
    script.src = 'https://accounts.google.com/gsi/client'
    script.async = true
    script.defer = true
    script.onload = () => {
      if (window.google?.accounts?.id) resolve()
      else reject(new Error('Google sign-in could not be initialized.'))
    }
    script.onerror = () => {
      googleIdentityScriptPromise = null
      reject(new Error('Google sign-in could not be loaded. Please try again.'))
    }
    document.head.appendChild(script)
  })
  return googleIdentityScriptPromise
}

function GoogleSignInButton({ mode, onCredential, onError, disabled }) {
  const buttonRef = useRef(null)
  const handlersRef = useRef({ onCredential, onError })
  const clientId = import.meta.env.VITE_GOOGLE_CLIENT_ID

  useEffect(() => {
    handlersRef.current = { onCredential, onError }
  }, [onCredential, onError])

  useEffect(() => {
    if (!clientId) return undefined
    const button = buttonRef.current
    let cancelled = false

    loadGoogleIdentityScript()
      .then(() => {
        if (cancelled || !button) return
        window.google.accounts.id.initialize({
          client_id: clientId,
          callback: (response) => {
            if (response.credential) {
              handlersRef.current.onCredential(response.credential)
            } else {
              handlersRef.current.onError('Google did not return an identity credential.')
            }
          },
          auto_select: false,
        })
        button.replaceChildren()
        window.google.accounts.id.renderButton(button, {
          theme: 'outline',
          size: 'large',
          shape: 'rectangular',
          text: mode === 'login' ? 'signin_with' : 'signup_with',
          width: 340,
        })
      })
      .catch((error) => {
        if (!cancelled) handlersRef.current.onError(error.message)
      })

    return () => {
      cancelled = true
      button?.replaceChildren()
    }
  }, [clientId, mode])

  if (!clientId) {
    return (
      <div className="google-signin-unavailable">
        <button type="button" className="button button-google" disabled>
          <svg className="google-logo-icon" viewBox="0 0 24 24" width="18" height="18" aria-hidden="true">
            <path fill="#4285F4" d="M23.49 12.27c0-.79-.07-1.54-.2-2.27H12v4.51h6.44a5.5 5.5 0 0 1-2.39 3.61v3h3.86c2.26-2.08 3.58-5.15 3.58-8.85Z" />
            <path fill="#34A853" d="M12 24c3.24 0 5.95-1.07 7.93-2.91l-3.86-3c-1.07.72-2.45 1.15-4.07 1.15-3.13 0-5.78-2.11-6.73-4.96H1.28v3.09A12 12 0 0 0 12 24Z" />
            <path fill="#FBBC05" d="M5.27 14.28A7.2 7.2 0 0 1 4.89 12c0-.79.14-1.56.38-2.28V6.63H1.28A12 12 0 0 0 0 12c0 1.94.46 3.77 1.28 5.37l3.99-3.09Z" />
            <path fill="#EA4335" d="M12 4.76c1.76 0 3.34.61 4.59 1.8l3.44-3.44C17.95 1.19 15.24 0 12 0 7.31 0 3.25 2.69 1.28 6.63l3.99 3.09c.95-2.85 3.6-4.96 6.73-4.96Z" />
          </svg>
          <span>Continue with Google</span>
        </button>
        <small>Google sign-in is not configured for this deployment.</small>
      </div>
    )
  }

  return (
    <div
      className={`google-signin-button ${disabled ? 'is-disabled' : ''}`}
      ref={buttonRef}
      aria-label={mode === 'login' ? 'Sign in with Google' : 'Sign up with Google'}
      aria-disabled={disabled}
    />
  )
}

export default function Login() {
  const { user, ready, login, register, authenticateWithGoogle } = useAuth()
  const navigate = useNavigate()
  const [mode, setMode] = useState('login')
  const [form, setForm] = useState({
    email: '',
    password: '',
    full_name: '',
    business_name: '',
    business_phone: '',
    business_email: '',
    website_url: '',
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
          business_email: form.business_email || null,
          website_url: form.website_url || null,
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

  async function handleGoogleCredential(credential) {
    setError('')
    if (mode === 'register' && !form.business_name.trim()) {
      setError('Enter your business name before continuing with Google.')
      return
    }

    setSubmitting(true)
    try {
      await authenticateWithGoogle({
        credential,
        mode,
        full_name: form.full_name || undefined,
        business_name: form.business_name || undefined,
        business_email: form.business_email || undefined,
        business_phone: form.business_phone || undefined,
        website_url: form.website_url || undefined,
      })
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
        <ThemeToggle className="auth-theme-toggle" />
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
                <label>
                  Preferred business email <span className="optional-label">optional</span>
                  <input name="business_email" type="email" value={form.business_email} onChange={update} autoComplete="work email" />
                  <small className="auth-field-help">Used for business contact; defaults to your sign-in email.</small>
                </label>
                <label>
                  Business website link <span className="optional-label">optional</span>
                  <input name="website_url" type="url" value={form.website_url} onChange={update} autoComplete="url" placeholder="https://example.com" />
                  <small className="auth-field-help">If you don’t provide one, you can choose a ReceptionAI hosted page in Business &amp; AI settings.</small>
                </label>
              </>
            )}
            <label>{mode === 'login' ? 'Email address' : 'Account email'}<input name="email" type="email" value={form.email} onChange={update} autoComplete="email" required /></label>
            <label>Password<input name="password" type="password" value={form.password} onChange={update} autoComplete={mode === 'login' ? 'current-password' : 'new-password'} minLength={8} required /></label>

            {error && <div className="form-alert" role="alert">{error}</div>}
            <button type="submit" className="button button-primary auth-submit" disabled={submitting}>
              {submitting ? 'Please wait…' : mode === 'login' ? 'Sign in' : 'Create account'}
              {!submitting && <ArrowRight size={17} />}
            </button>
          </form>

          <div className="auth-divider"><span>or</span></div>
          {mode === 'register' && (
            <p className="google-signup-help">Google provides your sign-in identity. Your business name and preferred contact email stay separate.</p>
          )}
          <GoogleSignInButton
            mode={mode}
            onCredential={handleGoogleCredential}
            onError={setError}
            disabled={submitting}
          />

          <p className="auth-switch">
            {mode === 'login' ? 'New to ReceptionAI?' : 'Already have an account?'}
            <button type="button" onClick={() => { setError(''); setMode(mode === 'login' ? 'register' : 'login') }}>
              {mode === 'login' ? 'Create a workspace' : 'Sign in'}
            </button>
          </p>
          <div className="auth-demo-link">
            <span>Want to see the customer experience?</span>
            <Link to={`/demo/${import.meta.env.VITE_DEMO_BUSINESS_ID || 1}`}>Preview the chat widget <ArrowRight size={14} /></Link>
            <span>Platform administrator?</span>
            <Link to="/platform-admin/login">Admin sign in <ArrowRight size={14} /></Link>
          </div>
        </div>
      </section>
    </main>
  )
}
