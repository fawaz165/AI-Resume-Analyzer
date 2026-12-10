import { useCallback, useEffect, useState } from 'react'
import {
  AlertCircle,
  ArrowLeft,
  ArrowUpRight,
  Bot,
  Calendar,
  FileText,
  History,
  LoaderCircle,
  LockKeyhole,
  RefreshCw,
  Sparkles,
  Trash2,
  X,
} from 'lucide-react'
import AnalysisDashboard from '../components/AnalysisDashboard.jsx'
import AuthPanel from '../components/AuthPanel.jsx'
import {
  deleteAnalysisHistoryRecord,
  getAnalysisHistoryRecord,
  listAnalysisHistory,
} from '../services/api.js'
import {
  describeMatchCoverage,
  flattenSkillSummary,
  formatAnalysisTimestamp,
  formatMatchScore,
} from '../utils/analysisSummary.js'

export default function HistoryPage({
  user,
  authLoading = false,
  authNotice = null,
  onAuthSuccess,
  onNavigateToAnalysis,
}) {
  const [items, setItems] = useState([])
  const [total, setTotal] = useState(0)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState(null)
  const [notice, setNotice] = useState(null)
  const [selectedRecord, setSelectedRecord] = useState(null)
  const [openingId, setOpeningId] = useState(null)
  const [confirmDeleteId, setConfirmDeleteId] = useState(null)
  const [deletingId, setDeletingId] = useState(null)

  const loadHistory = useCallback(async () => {
    if (!user) return
    setLoading(true)
    setError(null)
    setNotice(null)
    try {
      const data = await listAnalysisHistory()
      const nextItems = Array.isArray(data?.items) ? data.items : []
      setItems(nextItems)
      setTotal(typeof data?.total === 'number' ? data.total : nextItems.length)
    } catch (err) {
      setError(err.message || 'Unable to load analysis history.')
    } finally {
      setLoading(false)
    }
  }, [user])

  useEffect(() => {
    if (authLoading) return
    if (!user) {
      setItems([])
      setTotal(0)
      setSelectedRecord(null)
      setError(null)
      setLoading(false)
      return
    }
    loadHistory()
  }, [authLoading, user, loadHistory])

  async function handleOpen(id) {
    setOpeningId(id)
    setNotice(null)
    setConfirmDeleteId(null)
    try {
      const record = await getAnalysisHistoryRecord(id)
      setSelectedRecord(record)
    } catch (err) {
      setNotice({ type: 'error', text: err.message || 'Unable to open the selected record.' })
    } finally {
      setOpeningId(null)
    }
  }

  async function handleDelete(id) {
    setDeletingId(id)
    setNotice(null)
    try {
      await deleteAnalysisHistoryRecord(id)
      setItems((prev) => prev.filter((item) => item.id !== id))
      setTotal((prev) => Math.max(0, prev - 1))
      if (selectedRecord?.id === id) {
        setSelectedRecord(null)
      }
      setConfirmDeleteId(null)
      setNotice({ type: 'success', text: 'Analysis record deleted.' })
    } catch (err) {
      setNotice({ type: 'error', text: err.message || 'Unable to delete the selected record.' })
    } finally {
      setDeletingId(null)
    }
  }

  if (selectedRecord) {
    const isConfirming = confirmDeleteId === selectedRecord.id
    const isDeleting = deletingId === selectedRecord.id

    return (
      <div className="dashboard-content history-page">
        <div className="history-detail-bar">
          <button
            type="button"
            className="history-back-button"
            onClick={() => {
              setSelectedRecord(null)
              setConfirmDeleteId(null)
            }}
          >
            <ArrowLeft size={15} /> Back to analysis history
          </button>

          <div className="history-detail-actions">
            {isConfirming ? (
              <div className="history-confirm-group">
                <span className="history-confirm-label">Delete this record?</span>
                <button
                  type="button"
                  className="history-delete-confirm"
                  disabled={isDeleting}
                  onClick={() => handleDelete(selectedRecord.id)}
                >
                  {isDeleting ? 'Deleting…' : 'Confirm delete'}
                </button>
                <button
                  type="button"
                  className="history-cancel-button"
                  disabled={isDeleting}
                  onClick={() => setConfirmDeleteId(null)}
                >
                  Cancel
                </button>
              </div>
            ) : (
              <button
                type="button"
                className="history-delete-button"
                onClick={() => setConfirmDeleteId(selectedRecord.id)}
              >
                <Trash2 size={14} /> Delete record
              </button>
            )}
          </div>
        </div>

        {notice && (
          <div className={`notice notice-${notice.type}`} role={notice.type === 'error' ? 'alert' : 'status'}>
            <span className="notice-icon">
              {notice.type === 'error' ? <AlertCircle size={17} /> : <Sparkles size={17} />}
            </span>
            <span>{notice.text}</span>
            <button type="button" className="icon-button" aria-label="Dismiss notification" onClick={() => setNotice(null)}>
              <X size={16} />
            </button>
          </div>
        )}

        <AnalysisDashboard parsedResume={selectedRecord} />

        <footer className="page-footer">
          <span>Made for the next chapter of your career.</span>
          <span>
            ResumeAI <span className="footer-divider">·</span> AI-POWERED RESUME ANALYSIS
          </span>
        </footer>
      </div>
    )
  }

  return (
    <div className="dashboard-content history-page">
      <section className="history-hero">
        <div className="history-hero-copy">
          <span className="eyebrow">SAVED ANALYSES</span>
          <h1>Analysis History</h1>
          <p>
            Review past match scores, skill alignment summaries, and AI recommendations. Uploaded PDFs, full resume text,
            and job descriptions are not saved.
          </p>
        </div>
        <div className="history-hero-actions">
          {user && (
            <>
              <span className="history-total-pill">
                {total} {total === 1 ? 'record' : 'records'}
              </span>
              <button
                type="button"
                className="history-refresh-button"
                onClick={loadHistory}
                disabled={loading}
              >
                <RefreshCw size={14} className={loading ? 'spinner' : ''} /> {loading ? 'Refreshing…' : 'Refresh'}
              </button>
            </>
          )}
          {typeof onNavigateToAnalysis === 'function' && (
            <button type="button" className="primary-button history-new-button" onClick={onNavigateToAnalysis}>
              New analysis <ArrowUpRight size={15} />
            </button>
          )}
        </div>
      </section>

      <div className="history-privacy-banner">
        <LockKeyhole size={14} />
        <span>
          PDFs are processed temporarily and not retained. Filenames and analysis summaries (timestamps, scores, skill lists, and AI recommendations) may be saved in the database (PostgreSQL or SQLite). Filenames often contain your name.
        </span>
      </div>

      {notice && (
        <div className={`notice notice-${notice.type}`} role={notice.type === 'error' ? 'alert' : 'status'}>
          <span className="notice-icon">
            {notice.type === 'error' ? <AlertCircle size={17} /> : <Sparkles size={17} />}
          </span>
          <span>{notice.text}</span>
          <button type="button" className="icon-button" aria-label="Dismiss notification" onClick={() => setNotice(null)}>
            <X size={16} />
          </button>
        </div>
      )}

      {authLoading ? (
        <div className="history-state-card">
          <LoaderCircle size={24} className="spinner history-state-icon" />
          <strong>Checking your session…</strong>
          <p>Verifying your private workspace access.</p>
        </div>
      ) : !user ? (
        <div className="auth-page-wrap">
          <AuthPanel
            title="Sign in to view your analysis history"
            subtitle="Only your own saved resume analyses, scores, and recommendations are accessible in your account."
            initialNotice={authNotice}
            onSuccess={onAuthSuccess}
          />
        </div>
      ) : loading ? (
        <div className="history-state-card">
          <LoaderCircle size={24} className="spinner history-state-icon" />
          <strong>Loading analysis history…</strong>
          <p>Fetching your saved resume evaluations.</p>
        </div>
      ) : error ? (
        <div className="history-state-card history-state-error" role="alert">
          <AlertCircle size={24} className="history-state-icon" />
          <strong>Could not load analysis history</strong>
          <p>{error}</p>
          <button type="button" className="history-refresh-button" onClick={loadHistory}>
            Try again
          </button>
        </div>
      ) : items.length === 0 ? (
        <div className="history-state-card">
          <div className="history-empty-badge">
            <History size={22} />
          </div>
          <strong>No saved analyses yet</strong>
          <p>Run a resume analysis first and your scores, matched/missing skills, and AI recommendations will appear here.</p>
          {typeof onNavigateToAnalysis === 'function' && (
            <button type="button" className="primary-button" onClick={onNavigateToAnalysis}>
              Analyze a resume <ArrowUpRight size={16} />
            </button>
          )}
        </div>
      ) : (
        <div className="history-list" aria-label="Saved resume analyses">
          {items.map((item) => {
            const matchedPreview = flattenSkillSummary(item.matched_skills, 4)
            const missingPreview = flattenSkillSummary(item.missing_skills, 4)
            const isOpening = openingId === item.id
            const isConfirming = confirmDeleteId === item.id
            const isDeleting = deletingId === item.id
            const coverage = describeMatchCoverage(item.matched_skill_count, item.job_skill_count)

            return (
              <article key={item.id} className="history-card">
                <div className="history-card-top">
                  <div className="history-file-meta">
                    <div className="history-file-icon">
                      <FileText size={17} />
                    </div>
                    <div>
                      <h2 className="history-filename">{item.filename}</h2>
                      <div className="history-meta-line">
                        <span>
                          <Calendar size={12} /> {formatAnalysisTimestamp(item.created_at)}
                        </span>
                        <span className="history-id-chip">ID: {item.id.slice(0, 8)}</span>
                        <span>
                          {item.total_pages} {item.total_pages === 1 ? 'page' : 'pages'}
                        </span>
                      </div>
                    </div>
                  </div>

                  <div className="history-scores-row" aria-label="Analysis scores">
                    <div className="history-score-pill history-score-overall">
                      <span>Overall</span>
                      <strong>{formatMatchScore(item.overall_score)}</strong>
                    </div>
                    <div className={`history-score-pill ${coverage.lowConfidence ? 'history-score-low' : ''}`} title={coverage.warning || coverage.label}>
                      <span>Exact match</span>
                      <strong>{formatMatchScore(item.match_score)}</strong>
                      <small className="history-coverage">{item.job_skill_count > 0 ? `${coverage.shortLabel} job skills` : 'no job skills'}</small>
                    </div>
                    <div className="history-score-pill">
                      <span>Semantic AI</span>
                      <strong>{formatMatchScore(item.semantic_score)}</strong>
                    </div>
                  </div>
                </div>

                {coverage.lowConfidence && (
                  <p className="coverage-warning history-coverage-warning">
                    <AlertCircle size={12} /> {coverage.warning}
                  </p>
                )}

                <div className="history-skills-summary">
                  <div className="history-skill-column">
                    <span className="history-skill-heading">
                      Matched skills ({item.matched_skill_count ?? matchedPreview.total})
                    </span>
                    {matchedPreview.preview.length > 0 ? (
                      <div className="skill-chips">
                        {matchedPreview.preview.map((skill) => (
                          <span key={skill} className="skill-chip skill-chip-matched">
                            {skill}
                          </span>
                        ))}
                        {matchedPreview.remaining > 0 && (
                          <span className="history-more-chip">+{matchedPreview.remaining} more</span>
                        )}
                      </div>
                    ) : (
                      <p className="history-muted-line">No matched job skills recorded</p>
                    )}
                  </div>

                  <div className="history-skill-column">
                    <span className="history-skill-heading">
                      Missing skills ({item.missing_skill_count ?? missingPreview.total})
                    </span>
                    {missingPreview.preview.length > 0 ? (
                      <div className="skill-chips">
                        {missingPreview.preview.map((skill) => (
                          <span key={skill} className="skill-chip skill-chip-missing">
                            {skill}
                          </span>
                        ))}
                        {missingPreview.remaining > 0 && (
                          <span className="history-more-chip">+{missingPreview.remaining} more</span>
                        )}
                      </div>
                    ) : (
                      <p className="history-muted-line">
                        {item.job_skill_count > 0 ? 'No missing job skills' : 'No job skills evaluated'}
                      </p>
                    )}
                  </div>
                </div>

                <div className="history-card-footer">
                  <div className="history-card-stats">
                    <span>{item.skill_count} resume {item.skill_count === 1 ? 'skill' : 'skills'}</span>
                    <span className="history-dot">·</span>
                    <span className="history-rec-indicator">
                      <Bot size={13} />
                      {item.recommendations_available
                        ? `${item.recommendations_count} AI ${item.recommendations_count === 1 ? 'recommendation' : 'recommendations'}`
                        : 'No AI recommendations'}
                    </span>
                  </div>

                  <div className="history-card-actions">
                    {isConfirming ? (
                      <div className="history-confirm-group">
                        <button
                          type="button"
                          className="history-delete-confirm"
                          disabled={isDeleting}
                          onClick={() => handleDelete(item.id)}
                        >
                          {isDeleting ? 'Deleting…' : 'Confirm delete'}
                        </button>
                        <button
                          type="button"
                          className="history-cancel-button"
                          disabled={isDeleting}
                          onClick={() => setConfirmDeleteId(null)}
                        >
                          Cancel
                        </button>
                      </div>
                    ) : (
                      <button
                        type="button"
                        className="history-delete-button"
                        disabled={isOpening || isDeleting}
                        onClick={() => setConfirmDeleteId(item.id)}
                      >
                        <Trash2 size={14} /> Delete
                      </button>
                    )}

                    <button
                      type="button"
                      className="history-open-button"
                      disabled={isOpening || isDeleting}
                      onClick={() => handleOpen(item.id)}
                    >
                      {isOpening ? (
                        <>
                          <LoaderCircle size={14} className="spinner" /> Opening…
                        </>
                      ) : (
                        <>
                          Open <ArrowUpRight size={14} />
                        </>
                      )}
                    </button>
                  </div>
                </div>
              </article>
            )
          })}
        </div>
      )}

      <footer className="page-footer">
        <span>Made for the next chapter of your career.</span>
        <span>
          ResumeAI <span className="footer-divider">·</span> AI-POWERED RESUME ANALYSIS
        </span>
      </footer>
    </div>
  )
}
