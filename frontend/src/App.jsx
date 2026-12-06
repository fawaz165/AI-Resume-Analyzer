import { lazy, Suspense, useEffect, useState } from 'react'
import { Activity, ArrowRight, BarChart3, ChevronDown, CircleHelp, FileSearch, History, LoaderCircle, Menu, Sparkles, X } from 'lucide-react'
import Dashboard from './pages/Dashboard.jsx'
import { checkHealth } from './services/api.js'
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

export default function App() {
  const [backend, setBackend] = useState({ state: 'checking', label: 'Checking connection…' })
  const [checking, setChecking] = useState(false)
  const [active, setActive] = useState('Resume Analysis')
  const [menuOpen, setMenuOpen] = useState(false)

  async function refreshHealth() {
    setChecking(true)
    try {
      await checkHealth()
      setBackend({ state: 'connected', label: 'Connected to backend' })
    } catch {
      setBackend({ state: 'disconnected', label: 'Backend is unavailable' })
    } finally {
      setChecking(false)
    }
  }

  // Check the real API on mount; an unavailable API is shown as disconnected.
  useEffect(() => { refreshHealth() }, [])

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
        <div className="sidebar-footer"><div className="avatar">YW</div><div className="user-meta"><strong>Your workspace</strong><span>Personal workspace</span></div><ChevronDown size={15} className="footer-chevron" /></div>
      </aside>
      {menuOpen && <button className="mobile-scrim" aria-label="Close navigation" onClick={() => setMenuOpen(false)} />}
      <main className="main-area">
        <header className="topbar"><button className="icon-button mobile-menu" aria-label="Open navigation" onClick={() => setMenuOpen(true)}><Menu size={20} /></button><div className="breadcrumb"><span>Workspace</span><span className="breadcrumb-slash">/</span><strong>{active}</strong></div><div className="topbar-right"><span className="topbar-status"><span className={`status-dot status-${backend.state}`} />{backend.state === 'connected' ? 'System operational' : backend.state === 'checking' ? 'Connecting' : 'API offline'}</span><button className="help-button" aria-label="Help"><CircleHelp size={18} /></button></div></header>
        <Suspense fallback={<PageLoading />}>{active === 'Analysis History' ? <HistoryPage onNavigateToAnalysis={() => setActive('Resume Analysis')} /> : active === 'Career Insights' ? <CareerInsights onNavigateToAnalysis={() => setActive('Resume Analysis')} /> : <Dashboard />}</Suspense>
      </main>
    </div>
  )
}
