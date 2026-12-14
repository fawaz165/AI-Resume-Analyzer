import { lazy, Suspense, useEffect, useState } from 'react'
import { Activity, ArrowRight, BarChart3, CircleHelp, FileSearch, History, LoaderCircle, LogIn, LogOut, Menu, Sparkles, X } from 'lucide-react'
import AuthPanel from './components/AuthPanel.jsx'
import Dashboard from './pages/Dashboard.jsx'
import { API_UNCONFIGURED_MESSAGE, checkHealth, clearAuthToken, fetchCurrentUser, getAuthToken, logoutUser, onUnauthorized } from './services/api.js'
import './App.css'

// Secondary pages (and their Recharts code) load only when opened.
const HistoryPage = lazy(() => import('./pages/HistoryPage.jsx'))
const CareerInsights = lazy(() => import('./pages/CareerInsights.jsx'))

function PageLoading() {
  return <div className="dashboard-content"><div className="history-state-card"><LoaderCircle size={24} className="spinner history-state-icon" /><strong>Loading…</strong></div></div>
}

const navigation = [
  { label: 'Resume Analysis', icon: FileSearch },
  { label: 'Analysis History', icon: History },
  { label: 'Career Insights', icon: BarChart3 },
]

function getUserInitials(user) {
  const source = (user?.full_name || user?.email || '').trim()
  if (!source) return 'YW'
  const parts = source.split(/[\s@._-]+/).filter(Boolean)
  if (parts.length >= 2) {
    return (parts[0][0] + parts[1][0]).toUpperCase()
  }
  return source.slice(0, 2).toUpperCase()
}

export default function App() {
  const [backend, setBackend] = useState({ state: 'checking', label: 'Checking connection…' })
  const [checking, setChecking] = useState(false)
  const [active, setActive] = useState('Resume Analysis')
  const [menuOpen, setMenuOpen] = useState(false)
  const [user, setUser] = useState(null)
  const [authLoading, setAuthLoading] = useState(() => Boolean(getAuthToken()))
  const [authNotice, setAuthNotice] = useState(null)
  const [authModalOpen, setAuthModalOpen] = useState(false)

  async function refreshHealth() {
    setChecking(true)
    try {
      await checkHealth()
      setBackend({ state: 'connected', label: 'Connected to backend' })
    } catch (err) {
      setBackend({
        state: 'disconnected',
        label: err?.message === API_UNCONFIGURED_MESSAGE ? 'Backend API URL not configured' : 'Backend is unavailable',
      })
    } finally {
      setChecking(false)
    }
  }

  useEffect(() => {
    refreshHealth()
    const unsubscribe = onUnauthorized(() => {
      setUser(null)
      setAuthNotice('Your session expired. Please sign in again.')
    })

    if (getAuthToken()) {
      fetchCurrentUser()
        .then((profile) => {
          setUser(profile)
          setAuthNotice(null)
        })
        .catch(() => {
          clearAuthToken()
          setUser(null)
        })
        .finally(() => setAuthLoading(false))
    }

    return unsubscribe
  }, [])

  function handleAuthSuccess(signedInUser) {
    setUser(signedInUser)
    setAuthNotice(null)
    setAuthModalOpen(false)
  }

  function handleLogout() {
    logoutUser()
    setUser(null)
    setAuthNotice(null)
  }

  return (
    <div className="app-shell">
      <aside className={`sidebar ${menuOpen ? 'sidebar-open' : ''}`}>
        <div className="brand"><div className="brand-mark"><Sparkles size={19} /></div><div><div className="brand-name">Resume<span>AI</span></div><div className="brand-caption">CAREER INTELLIGENCE</div></div><button className="icon-button sidebar-close" aria-label="Close menu" onClick={() => setMenuOpen(false)}><X size={18} /></button></div>
        <div className="workspace-label">WORKSPACE</div>
        <nav className="nav-list" aria-label="Main navigation">
          {navigation.map(({ label, icon: Icon }) => <button key={label} className={`nav-item ${active === label ? 'nav-item-active' : ''}`} onClick={() => { setActive(label); setMenuOpen(false) }}><Icon size={18} strokeWidth={1.8} /><span>{label}</span></button>)}
        </nav>
        <div className="sidebar-spacer" />
        <div className="connection-card">
          <div className="connection-top"><div className="connection-icon"><Activity size={17} /></div><span className="connection-title">API connection</span><span className={`status-dot status-${backend.state}`} /></div>
          <p className="connection-copy">{backend.label}</p>
          <button className="connection-button" onClick={refreshHealth} disabled={checking}>{checking ? 'Checking…' : 'Check connection'}<ArrowRight size={14} /></button>
        </div>
        <div className="sidebar-footer">
          <div className="avatar">{getUserInitials(user)}</div>
          <div className="user-meta">
            <strong>{user ? (user.full_name || user.email) : 'Guest session'}</strong>
            <span>{user ? user.email : 'Sign in to save history'}</span>
          </div>
          {user ? (
            <button type="button" className="sidebar-auth-button" aria-label="Sign out" title="Sign out" onClick={handleLogout}>
              <LogOut size={15} />
            </button>
          ) : (
            <button type="button" className="sidebar-auth-button" aria-label="Sign in" title="Sign in" onClick={() => { setAuthModalOpen(true); setMenuOpen(false) }}>
              <LogIn size={15} />
            </button>
          )}
        </div>
      </aside>
      {menuOpen && <button className="mobile-scrim" aria-label="Close navigation" onClick={() => setMenuOpen(false)} />}
      <main className="main-area">
        <header className="topbar"><button className="icon-button mobile-menu" aria-label="Open navigation" onClick={() => setMenuOpen(true)}><Menu size={20} /></button><div className="breadcrumb"><span>Workspace</span><span className="breadcrumb-slash">/</span><strong>{active}</strong></div><div className="topbar-right"><span className="topbar-status"><span className={`status-dot status-${backend.state}`} />{backend.state === 'connected' ? 'System operational' : backend.state === 'checking' ? 'Connecting' : 'API offline'}</span><button className="help-button" aria-label="Help"><CircleHelp size={18} /></button></div></header>
        <Suspense fallback={<PageLoading />}>{active === 'Analysis History' ? <HistoryPage user={user} authLoading={authLoading} authNotice={authNotice} onAuthSuccess={handleAuthSuccess} onNavigateToAnalysis={() => setActive('Resume Analysis')} /> : active === 'Career Insights' ? <CareerInsights user={user} authLoading={authLoading} authNotice={authNotice} onAuthSuccess={handleAuthSuccess} onNavigateToAnalysis={() => setActive('Resume Analysis')} /> : <Dashboard user={user} onOpenAuth={() => setAuthModalOpen(true)} />}</Suspense>
      </main>
      {authModalOpen && (
        <div className="auth-modal-backdrop" role="dialog" aria-modal="true" aria-label="Sign in to ResumeAI">
          <div className="auth-modal-shell">
            <AuthPanel
              initialNotice={authNotice}
              onSuccess={handleAuthSuccess}
              onCancel={() => setAuthModalOpen(false)}
            />
          </div>
        </div>
      )}
    </div>
  )
}
