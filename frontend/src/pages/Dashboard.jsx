import { lazy, Suspense, useEffect, useRef, useState } from 'react'
import { AlertCircle, ArrowUpRight, Check, LoaderCircle, LockKeyhole, Sparkles, Target, WandSparkles, X } from 'lucide-react'
import ResumeUpload from '../components/ResumeUpload.jsx'
// Results (with Recharts) load only after the first analysis, keeping the initial bundle small.
const AnalysisDashboard = lazy(() => import('../components/AnalysisDashboard.jsx'))
import { parseResume } from '../services/api.js'

const sample = `About the role\nWe’re looking for a Product Designer to shape thoughtful, intuitive experiences across our digital products. You’ll work closely with product managers and engineers from early discovery through launch.\n\nWhat you’ll do\n• Lead end-to-end product design, from research and journey mapping to polished UI\n• Build and maintain a scalable design system\n• Turn complex workflows into clear, accessible experiences\n• Use prototypes and user feedback to validate design decisions\n\nWhat we’re looking for\n• 3+ years of product design experience at a technology company\n• Strong Figma skills and a portfolio of shipped digital products\n• Experience with design systems, prototyping, and usability testing\n• Clear communication and close cross-functional collaboration\n• Familiarity with HTML and CSS is a plus\n\nNice to have: experience with data-rich products and accessibility standards.`

export default function Dashboard({ user = null, onOpenAuth }) {
  const [file, setFile] = useState(null)
  const [description, setDescription] = useState('')
  const [notice, setNotice] = useState(null)
  const [loading, setLoading] = useState(false)
  const [parsedResume, setParsedResume] = useState(null)
  const [fieldErrors, setFieldErrors] = useState({})
  const abortRef = useRef(null)
  const charCount = description.length

  useEffect(() => () => {
    abortRef.current?.abort()
  }, [])

  async function analyze(event) {
    event.preventDefault()
    if (loading) return
    const errors = {}
    if (!file) errors.file = true
    if (!description.trim()) errors.description = true
    setFieldErrors(errors)
    setNotice(null)
    if (Object.keys(errors).length) {
      setNotice({ type: 'error', text: 'Add a PDF resume and a job description to continue.' })
      return
    }
    const controller = new AbortController()
    abortRef.current = controller
    setLoading(true)
    setParsedResume(null)
    try {
      const result = await parseResume(file, description, { signal: controller.signal })
      setParsedResume(result)
      setNotice({
        type: 'success',
        text: user && result.analysis_id
          ? 'Resume analysis completed and saved to your private history.'
          : 'Resume analysis completed successfully. Sign in to save future analyses to your history.',
      })
    } catch (error) {
      setNotice({ type: 'error', text: error.message || 'The resume could not be analyzed. Please try again.' })
    } finally {
      if (abortRef.current === controller) abortRef.current = null
      setLoading(false)
    }
  }

  return <div className="dashboard-content">
    <section className="hero"><div className="hero-copy"><div className="hero-kicker"><span className="kicker-line" /> YOUR NEXT MOVE STARTS HERE</div><h1>Make your next move<br /><span>with confidence.</span></h1><p>Discover how your resume aligns with your dream role. Get the clarity to take your next career step.</p><div className="hero-note"><div className="note-avatars"><span>J</span><span>M</span><span>A</span></div><span>Built for your next opportunity</span></div></div><div className="hero-art" aria-hidden="true"><div className="art-orbit orbit-one" /><div className="art-orbit orbit-two" /><div className="art-spark spark-one"><Sparkles size={18} /></div><div className="art-spark spark-two"><Sparkles size={13} /></div><div className="resume-illustration"><div className="resume-top"><div className="resume-avatar"><span /></div><div className="resume-heading"><i /><i /><i /></div><span className="resume-badge"><Check size={13} /></span></div><div className="resume-rule" /><div className="resume-section-label">EXPERIENCE</div><div className="resume-row"><b /><span /><span /></div><div className="resume-row"><b /><span /><span /></div><div className="resume-section-label resume-label-lower">CORE SKILLS</div><div className="resume-pills"><i /><i /><i /><i /></div></div><div className="match-float"><div className="match-float-icon"><Target size={16} /></div><div><span>Career fit</span><strong>In focus</strong></div><ArrowUpRight size={16} className="match-arrow" /></div><div className="art-caption"><span className="art-caption-dot" /> A clearer path forward</div></div><div className="hero-glow" /></section>

    <div className="section-heading"><div><span className="eyebrow">LET’S GET STARTED</span><h2>Your next opportunity, in focus</h2></div><div className="secure-note"><span className="secure-check"><Check size={12} /></span>PDFs are not retained</div></div>

    <form onSubmit={analyze} noValidate>
      <div className="input-grid">
        <section className={`input-card ${fieldErrors.file ? 'input-card-invalid' : ''}`}><div className="card-heading"><div className="step-label"><span className="step-number">01</span><span>YOUR RESUME</span></div><span className="optional-label">REQUIRED</span></div><h3>Start with your story</h3><p className="card-description">Share your resume so we can understand your experience.</p><ResumeUpload file={file} onChange={(nextFile) => { setFile(nextFile); setParsedResume(null); setFieldErrors((prev) => ({ ...prev, file: false })); setNotice(null) }} /><div className="privacy-note"><LockKeyhole size={12} className="privacy-lock" /> PDF processed temporarily and not retained; filename and analysis summary may be saved to history <span className="privacy-separator">·</span> Max 5 MB</div></section>
        <section className={`input-card description-card ${fieldErrors.description ? 'input-card-invalid' : ''}`}><div className="card-heading"><div className="step-label"><span className="step-number">02</span><span>THE OPPORTUNITY</span></div><button type="button" className="sample-button" onClick={() => { setDescription(sample); setFieldErrors((prev) => ({ ...prev, description: false })); setNotice(null) }}><WandSparkles size={14} /> Try a sample</button></div><h3>Where do you want to go?</h3><p className="card-description">Paste the job description you’re excited about.</p><div className="textarea-wrap"><textarea value={description} onChange={(event) => { setDescription(event.target.value); setFieldErrors((prev) => ({ ...prev, description: false })); setNotice(null) }} maxLength={5000} placeholder={'Paste the job description here…\n\nInclude the responsibilities, qualifications, and skills the employer is looking for.'} aria-label="Job description" aria-invalid={Boolean(fieldErrors.description)} /><div className="textarea-footer"><span>{charCount.toLocaleString()} <span className="count-divider">/</span> 5,000 characters</span>{charCount > 0 && <button type="button" className="clear-button" onClick={() => { setDescription(''); setFieldErrors((prev) => ({ ...prev, description: false })); setNotice(null) }}><X size={13} /> Clear</button>}</div></div></section>
      </div>

      <div className="analyze-row"><div className="analysis-caption"><Sparkles size={15} /><span>A thoughtful first step toward your next role.</span></div><button className="primary-button analyze-button" type="submit" disabled={loading} aria-busy={loading}>{loading ? <><LoaderCircle size={17} className="spinner" /> Analyzing your resume…</> : <>Analyze my resume <ArrowUpRight size={17} /></>}</button></div>
    </form>
    {notice && <div className={`notice notice-${notice.type}`} role={notice.type === 'error' ? 'alert' : 'status'}><span className="notice-icon">{notice.type === 'error' ? <AlertCircle size={17} /> : <Sparkles size={17} />}</span><span>{notice.text}</span><button type="button" className="icon-button" aria-label="Dismiss notification" onClick={() => setNotice(null)}><X size={16} /></button></div>}
    {parsedResume && <Suspense fallback={<div className="history-state-card"><LoaderCircle size={24} className="spinner history-state-icon" /><strong>Preparing your results…</strong></div>}><AnalysisDashboard parsedResume={parsedResume} /></Suspense>}

    <footer className="page-footer"><span>Made for the next chapter of your career.</span><span>ResumeAI <span className="footer-divider">·</span> AI-POWERED RESUME ANALYSIS</span></footer>
  </div>
}
