import { useState } from 'react'
import { AlertCircle, ArrowRight, LoaderCircle, LockKeyhole, UserPlus, X } from 'lucide-react'
import { loginUser, registerUser } from '../services/api.js'

export default function AuthPanel({
  title = 'Sign in to your workspace',
  subtitle = 'Access your private analysis history and career insights across sessions.',
  initialNotice = null,
  onSuccess,
  onCancel,
}) {
  const [mode, setMode] = useState('login')
  const [fullName, setFullName] = useState('')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [submitting, setSubmitting] = useState(false)
  const [error, setError] = useState(initialNotice || null)

  async function handleSubmit(event) {
    event.preventDefault()
    if (submitting) return

    const trimmedEmail = email.trim()
    if (!trimmedEmail || !trimmedEmail.includes('@')) {
      setError('Enter a valid email address.')
      return
    }
    if (mode === 'register' && password.length < 8) {
      setError('Password must be at least 8 characters long.')
      return
    }
    if (!password) {
      setError('Enter your password.')
      return
    }

    setSubmitting(true)
    setError(null)
    try {
      const data =
        mode === 'register'
          ? await registerUser({ email: trimmedEmail, password, fullName: fullName.trim() })
          : await loginUser({ email: trimmedEmail, password })
      if (typeof onSuccess === 'function') {
        onSuccess(data.user)
      }
    } catch (err) {
      setError(err.message || 'Authentication failed.')
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <div className="auth-card">
      <div className="auth-card-top">
        <div className="history-empty-badge">
          {mode === 'register' ? <UserPlus size={20} /> : <LockKeyhole size={20} />}
        </div>
        {typeof onCancel === 'function' && (
          <button type="button" className="icon-button" aria-label="Close sign in" onClick={onCancel}>
            <X size={17} />
          </button>
        )}
      </div>

      <span className="eyebrow">PRIVATE ACCOUNT</span>
      <h2>{title}</h2>
      <p className="auth-subtitle">{subtitle}</p>

      <div className="auth-tabs" role="tablist" aria-label="Authentication mode">
        <button
          type="button"
          role="tab"
          aria-selected={mode === 'login'}
          className={`auth-tab ${mode === 'login' ? 'auth-tab-active' : ''}`}
          onClick={() => {
            setMode('login')
            setError(null)
          }}
        >
          Sign in
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={mode === 'register'}
          className={`auth-tab ${mode === 'register' ? 'auth-tab-active' : ''}`}
          onClick={() => {
            setMode('register')
            setError(null)
          }}
        >
          Create account
        </button>
      </div>

      {error && (
        <div className="notice notice-error auth-error" role="alert">
          <span className="notice-icon">
            <AlertCircle size={16} />
          </span>
          <span>{error}</span>
        </div>
      )}

      <form className="auth-form" onSubmit={handleSubmit} noValidate>
        {mode === 'register' && (
          <label className="auth-field">
            <span>Full name (optional)</span>
            <input
              type="text"
              className="auth-input"
              value={fullName}
              onChange={(e) => setFullName(e.target.value)}
              placeholder="Alex Rivera"
              maxLength={100}
              autoComplete="name"
            />
          </label>
        )}

        <label className="auth-field">
          <span>Email address</span>
          <input
            type="email"
            className="auth-input"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            placeholder="you@example.com"
            maxLength={254}
            autoComplete="email"
            required
          />
        </label>

        <label className="auth-field">
          <span>Password {mode === 'register' ? '(min 8 characters)' : ''}</span>
          <input
            type="password"
            className="auth-input"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            placeholder="••••••••"
            maxLength={128}
            autoComplete={mode === 'register' ? 'new-password' : 'current-password'}
            required
          />
        </label>

        <button type="submit" className="primary-button auth-submit" disabled={submitting}>
          {submitting ? (
            <>
              <LoaderCircle size={15} className="spinner" /> {mode === 'register' ? 'Creating account…' : 'Signing in…'}
            </>
          ) : (
            <>
              {mode === 'register' ? 'Create account' : 'Sign in'} <ArrowRight size={15} />
            </>
          )}
        </button>
      </form>

      <p className="auth-privacy-note">
        <LockKeyhole size={12} /> Saved analysis summaries are isolated to your account. Uploaded PDFs and full resume text are never stored.
      </p>
    </div>
  )
}
