import { useEffect, useState } from 'react'
import { Activity, ArrowRight, BarChart3, BriefcaseBusiness, Check, ChevronDown, CircleHelp, FileSearch, History, Lightbulb, Menu, Sparkles, X } from 'lucide-react'
import Dashboard from './pages/Dashboard.jsx'
import { checkHealth } from './services/api.js'
import './App.css'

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
          {navigation.map(({ label, icon: Icon }) => <button key={label} className={`nav-item ${active === label ? 'nav-item-active' : ''}`} onClick={() => { setActive(label); setMenuOpen(false) }}><Icon size={18} strokeWidth={1.8} /><span>{label}</span>{label !== 'Resume Analysis' && <span className="soon-dot" title="Coming soon" />}</button>)}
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
        {active === 'Resume Analysis' ? <Dashboard /> : <section className="placeholder-page"><div className="placeholder-icon">{active === 'Analysis History' ? <History /> : <Lightbulb />}</div><span className="eyebrow">COMING SOON</span><h1>{active}</h1><p>This space is being prepared for your career journey. Resume analysis is ready to use today.</p><button className="primary-button" onClick={() => setActive('Resume Analysis')}>Go to resume analysis <ArrowRight size={16} /></button></section>}
      </main>
    </div>
  )
}
