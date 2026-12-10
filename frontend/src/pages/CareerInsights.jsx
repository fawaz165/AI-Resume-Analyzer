import { useCallback, useEffect, useState } from 'react'
import {
  AlertCircle,
  AlertTriangle,
  ArrowUpRight,
  BarChart3,
  Brain,
  Layers,
  LoaderCircle,
  RefreshCw,
  Target,
  TrendingUp,
} from 'lucide-react'
import {
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'
import AuthPanel from '../components/AuthPanel.jsx'
import { getCareerInsights } from '../services/api.js'
import { buildCareerInsightsView, formatMatchScore } from '../utils/analysisSummary.js'

function AverageCard({ label, average, icon: Icon, tone, note }) {
  return (
    <article className="kpi-card">
      <div className="kpi-top">
        <span>{label}</span>
        <div className={`kpi-icon kpi-icon-${tone}`}><Icon size={15} /></div>
      </div>
      <strong className={`kpi-value ${average.value === null ? 'kpi-value-muted' : ''}`}>{formatMatchScore(average.value)}</strong>
      <small>{note || (average.count > 0 ? `Average of ${average.count} ${average.count === 1 ? 'analysis' : 'analyses'}` : 'No scores yet')}</small>
    </article>
  )
}

function TrendTooltip({ active, payload }) {
  if (!active || !payload?.length) return null
  const point = payload[0].payload
  return (
    <div className="chart-tooltip">
      <div className="chart-tooltip-title">{point.label}</div>
      {payload.map((entry) => (
        <div key={entry.name} className="chart-tooltip-row">
          <span className="chart-tooltip-dot" style={{ background: entry.color }} />
          <span>{entry.name}:</span>
          <strong>{formatMatchScore(entry.value)}</strong>
        </div>
      ))}
      <div className="chart-tooltip-row">Exact match from {point.coverage.label}</div>
      {point.coverage.lowConfidence && <div className="chart-tooltip-row insights-warning-text">Low-confidence score</div>}
    </div>
  )
}

export default function CareerInsights({
  user,
  authLoading = false,
  authNotice = null,
  onAuthSuccess,
  onNavigateToAnalysis,
}) {
  const [data, setData] = useState(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState(null)

  const load = useCallback(async () => {
    if (!user) return
    setLoading(true)
    setError(null)
    try {
      setData(await getCareerInsights())
    } catch (err) {
      setError(err.message || 'Unable to load career insights.')
    } finally {
      setLoading(false)
    }
  }, [user])

  useEffect(() => {
    if (authLoading) return
    if (!user) {
      setData(null)
      setError(null)
      setLoading(false)
      return
    }
    load()
  }, [authLoading, user, load])

  const view = buildCareerInsightsView(data)

  return (
    <div className="dashboard-content history-page career-insights-page">
      <section className="history-hero">
        <div className="history-hero-copy">
          <span className="eyebrow">ACROSS YOUR SAVED ANALYSES</span>
          <h1>Career Insights</h1>
          <p>Average scores, the skill areas where you match best, the gaps that keep coming up, and how your scores change over time.</p>
        </div>
        <div className="history-hero-actions">
          {user && !loading && !error && (
            <span className="history-total-pill">{view.total} {view.total === 1 ? 'analysis' : 'analyses'}</span>
          )}
          {user && (
            <button type="button" className="history-refresh-button" onClick={load} disabled={loading}>
              <RefreshCw size={14} className={loading ? 'spinner' : ''} /> {loading ? 'Refreshing…' : 'Refresh'}
            </button>
          )}
        </div>
      </section>

      {authLoading ? (
        <div className="history-state-card">
          <LoaderCircle size={24} className="spinner history-state-icon" />
          <strong>Checking your session…</strong>
          <p>Verifying your private workspace access.</p>
        </div>
      ) : !user ? (
        <div className="auth-page-wrap">
          <AuthPanel
            title="Sign in to view your career insights"
            subtitle="Insights are computed exclusively from your own saved resume analyses."
            initialNotice={authNotice}
            onSuccess={onAuthSuccess}
          />
        </div>
      ) : loading ? (
        <div className="history-state-card">
          <LoaderCircle size={24} className="spinner history-state-icon" />
          <strong>Loading career insights…</strong>
          <p>Summarizing your saved analyses.</p>
        </div>
      ) : error ? (
        <div className="history-state-card history-state-error" role="alert">
          <AlertCircle size={24} className="history-state-icon" />
          <strong>Could not load career insights</strong>
          <p>{error}</p>
          <button type="button" className="history-refresh-button" onClick={load}>Try again</button>
        </div>
      ) : view.isEmpty ? (
        <div className="history-state-card">
          <div className="history-empty-badge"><BarChart3 size={22} /></div>
          <strong>No saved analyses yet</strong>
          <p>Career insights are built from your analysis history. Analyze a resume against a job description to get started.</p>
          {typeof onNavigateToAnalysis === 'function' && (
            <button type="button" className="primary-button" onClick={onNavigateToAnalysis}>
              Analyze a resume <ArrowUpRight size={16} />
            </button>
          )}
        </div>
      ) : (
        <>
          <div className="kpi-grid insights-kpis" aria-label="Average scores">
            <AverageCard label="Average overall" average={view.averages.overall} icon={Target} tone="violet" />
            <AverageCard label="Average exact match" average={view.averages.exact} icon={Layers} tone="mint" />
            <AverageCard label="Average semantic AI" average={view.averages.semantic} icon={Brain} tone="blue" />
            <article className="kpi-card">
              <div className="kpi-top">
                <span>Pooled skill coverage</span>
                <div className="kpi-icon kpi-icon-amber"><TrendingUp size={15} /></div>
              </div>
              <strong className={`kpi-value ${view.pooled.percent === null ? 'kpi-value-muted' : ''}`}>{formatMatchScore(view.pooled.percent)}</strong>
              <small>{view.pooledLabel}</small>
            </article>
          </div>

          {view.lowCoverageCount > 0 && (
            <div className="match-unavailable-banner insights-coverage-banner">
              <AlertTriangle size={16} />
              <span>
                {view.lowCoverageCount} of {view.total} {view.total === 1 ? 'analysis is' : 'analyses are'} based on fewer than {view.lowCoverageThreshold} recognized job skills, so their exact-match scores are rough signals.
              </span>
            </div>
          )}

          <article className="chart-card insights-trend-card">
            <div className="chart-card-header">
              <div>
                <span className="eyebrow">SCORE TREND</span>
                <h3>Scores over time</h3>
              </div>
            </div>
            {view.hasTrend ? (
              <div className="bar-chart-box">
                <ResponsiveContainer width="100%" height={240}>
                  <LineChart data={view.trend} margin={{ top: 8, right: 12, left: -18, bottom: 4 }}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#ececf4" vertical={false} />
                    <XAxis dataKey="index" tick={{ fontSize: 10, fill: '#71748c' }} axisLine={{ stroke: '#e5e6f0' }} tickLine={false} />
                    <YAxis domain={[0, 100]} tick={{ fontSize: 10, fill: '#71748c' }} axisLine={false} tickLine={false} />
                    <Tooltip content={<TrendTooltip />} />
                    <Legend wrapperStyle={{ fontSize: '10px', paddingTop: '6px' }} />
                    <Line type="monotone" dataKey="overall" name="Overall" stroke="#6654d9" strokeWidth={2} connectNulls dot={{ r: 3 }} />
                    <Line type="monotone" dataKey="exact" name="Exact match" stroke="#47b086" strokeWidth={2} connectNulls dot={{ r: 3 }} />
                    <Line type="monotone" dataKey="semantic" name="Semantic AI" stroke="#4d8fe0" strokeWidth={2} connectNulls dot={{ r: 3 }} />
                  </LineChart>
                </ResponsiveContainer>
              </div>
            ) : (
              <div className="chart-empty-state">
                <TrendingUp size={20} />
                <p>A trend appears once you have at least two scored analyses.</p>
              </div>
            )}
          </article>

          <div className="insights-grid">
            <article className="insight-card insight-strengths">
              <div className="insight-header">
                <div className="insight-title">
                  <div className="insight-icon insight-icon-mint"><Layers size={16} /></div>
                  <div>
                    <span className="eyebrow">MATCHED ÷ REQUIRED, ALL ANALYSES</span>
                    <h3>Strongest skill categories</h3>
                  </div>
                </div>
              </div>
              {view.strongest.length > 0 ? (
                <ul className="insights-category-list">
                  {view.strongest.map((category) => (
                    <li key={category.category}>
                      <div className="insights-category-top">
                        <strong>{category.category}</strong>
                        <span>{formatMatchScore(category.coverage)} · {category.matched} of {category.required} required</span>
                      </div>
                      <div className="score-bar" aria-hidden="true">
                        <div className="score-bar-fill score-bar-semantic" style={{ width: `${category.coverage}%` }} />
                      </div>
                      {category.top_skills.length > 0 && (
                        <small>Most frequent on your resume: {category.top_skills.join(', ')}</small>
                      )}
                    </li>
                  ))}
                </ul>
              ) : (
                <p className="skills-empty">No recognized job skills have been compared yet.</p>
              )}
            </article>

            <article className="insight-card insight-improvements">
              <div className="insight-header">
                <div className="insight-title">
                  <div className="insight-icon insight-icon-amber"><AlertTriangle size={16} /></div>
                  <div>
                    <span className="eyebrow">MISSING ACROSS ANALYSES</span>
                    <h3>Recurring missing skills</h3>
                  </div>
                </div>
              </div>
              {view.recurringGaps.length > 0 ? (
                <ul className="insights-gap-list">
                  {view.recurringGaps.map((gap) => (
                    <li key={gap.skill}>
                      <span className={`skill-chip skill-chip-missing ${gap.count > 1 ? 'insights-gap-recurring' : ''}`}>{gap.skill}</span>
                      <span className="insights-gap-meta">{gap.category} · missing in {gap.count} of {view.total} ({formatMatchScore(gap.share)})</span>
                    </li>
                  ))}
                </ul>
              ) : (
                <p className="skills-empty">No missing job skills recorded in your history.</p>
              )}
            </article>
          </div>
        </>
      )}
    </div>
  )
}
