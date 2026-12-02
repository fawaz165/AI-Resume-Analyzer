import { useState } from 'react'
import { AlertCircle, ArrowUpRight, Check, FileSearch, Lightbulb, LoaderCircle, LockKeyhole, Sparkles, Target, WandSparkles, X } from 'lucide-react'
import ResumeUpload from '../components/ResumeUpload.jsx'
import FeatureCard from '../components/FeatureCard.jsx'
import { parseResume } from '../services/api.js'

const sample = `About the role\nWe’re looking for a Product Designer to shape thoughtful, intuitive experiences across our digital products. You’ll work closely with product managers and engineers from early discovery through launch.\n\nWhat you’ll do\n• Lead end-to-end product design, from research and journey mapping to polished UI\n• Build and maintain a scalable design system\n• Turn complex workflows into clear, accessible experiences\n• Use prototypes and user feedback to validate design decisions\n\nWhat we’re looking for\n• 3+ years of product design experience at a technology company\n• Strong Figma skills and a portfolio of shipped digital products\n• Experience with design systems, prototyping, and usability testing\n• Clear communication and close cross-functional collaboration\n• Familiarity with HTML and CSS is a plus\n\nNice to have: experience with data-rich products and accessibility standards.`

const nonEmptyCategories = (grouped) =>
  grouped && typeof grouped === 'object'
    ? Object.entries(grouped).filter(([, items]) => Array.isArray(items) && items.length > 0)
    : []

const countSkills = (categories) => categories.reduce((sum, [, items]) => sum + items.length, 0)

const formatMatchScore = (score) =>
  Number.isInteger(score) ? `${score}%` : `${score.toFixed(1)}%`

export default function Dashboard() {
  const [file, setFile] = useState(null)
  const [description, setDescription] = useState('')
  const [notice, setNotice] = useState(null)
  const [loading, setLoading] = useState(false)
  const [parsedResume, setParsedResume] = useState(null)
  const [fieldErrors, setFieldErrors] = useState({})
  const charCount = description.length
  const skillCategories = nonEmptyCategories(parsedResume?.skills)
  const skillCount = typeof parsedResume?.skill_count === 'number'
    ? parsedResume.skill_count
    : countSkills(skillCategories)
  const matchedCategories = nonEmptyCategories(parsedResume?.matched_skills)
  const missingCategories = nonEmptyCategories(parsedResume?.missing_skills)
  const matchedCount = typeof parsedResume?.matched_skill_count === 'number'
    ? parsedResume.matched_skill_count
    : countSkills(matchedCategories)
  const missingCount = typeof parsedResume?.missing_skill_count === 'number'
    ? parsedResume.missing_skill_count
    : countSkills(missingCategories)
  const jobSkillCount = typeof parsedResume?.job_skill_count === 'number'
    ? parsedResume.job_skill_count
    : matchedCount + missingCount
  const hasMatchScore = typeof parsedResume?.match_score === 'number' && !Number.isNaN(parsedResume.match_score)
  const formattedMatchScore = hasMatchScore ? formatMatchScore(parsedResume.match_score) : 'N/A'

  async function analyze(event) {
    event.preventDefault()
    const errors = {}
    if (!file) errors.file = true
    if (!description.trim()) errors.description = true
    setFieldErrors(errors)
    setNotice(null)
    if (Object.keys(errors).length) {
      setNotice({ type: 'error', text: 'Add a PDF resume and a job description to continue.' })
      return
    }
    setLoading(true)
    setParsedResume(null)
    try {
      const result = await parseResume(file, description)
      setParsedResume(result)
      setNotice({ type: 'success', text: result.message || 'Resume text extracted successfully.' })
    } catch (error) {
      setNotice({ type: 'error', text: error.message || 'The resume could not be parsed. Please try again.' })
    } finally {
      setLoading(false)
    }
  }

  return <div className="dashboard-content">
    <section className="hero"><div className="hero-copy"><div className="hero-kicker"><span className="kicker-line" /> YOUR NEXT MOVE STARTS HERE</div><h1>Make your next move<br /><span>with confidence.</span></h1><p>Discover how your resume aligns with your dream role. Get the clarity to take your next career step.</p><div className="hero-note"><div className="note-avatars"><span>J</span><span>M</span><span>A</span></div><span>Built for your next opportunity</span></div></div><div className="hero-art" aria-hidden="true"><div className="art-orbit orbit-one" /><div className="art-orbit orbit-two" /><div className="art-spark spark-one"><Sparkles size={18} /></div><div className="art-spark spark-two"><Sparkles size={13} /></div><div className="resume-illustration"><div className="resume-top"><div className="resume-avatar"><span /></div><div className="resume-heading"><i /><i /><i /></div><span className="resume-badge"><Check size={13} /></span></div><div className="resume-rule" /><div className="resume-section-label">EXPERIENCE</div><div className="resume-row"><b /><span /><span /></div><div className="resume-row"><b /><span /><span /></div><div className="resume-section-label resume-label-lower">CORE SKILLS</div><div className="resume-pills"><i /><i /><i /><i /></div></div><div className="match-float"><div className="match-float-icon"><Target size={16} /></div><div><span>Career fit</span><strong>In focus</strong></div><ArrowUpRight size={16} className="match-arrow" /></div><div className="art-caption"><span className="art-caption-dot" /> A clearer path forward</div></div><div className="hero-glow" /></section>

    <div className="section-heading"><div><span className="eyebrow">LET’S GET STARTED</span><h2>Your next opportunity, in focus</h2></div><div className="secure-note"><span className="secure-check"><Check size={12} /></span>Your files stay private</div></div>

    <form onSubmit={analyze} noValidate>
      <div className="input-grid">
        <section className={`input-card ${fieldErrors.file ? 'input-card-invalid' : ''}`}><div className="card-heading"><div className="step-label"><span className="step-number">01</span><span>YOUR RESUME</span></div><span className="optional-label">REQUIRED</span></div><h3>Start with your story</h3><p className="card-description">Share your resume so we can understand your experience.</p><ResumeUpload file={file} onChange={(nextFile) => { setFile(nextFile); setParsedResume(null); setFieldErrors((prev) => ({ ...prev, file: false })); setNotice(null) }} /><div className="privacy-note"><LockKeyhole size={12} className="privacy-lock" /> Processed in memory; not stored on the server <span className="privacy-separator">·</span> Max 5 MB</div></section>
        <section className={`input-card description-card ${fieldErrors.description ? 'input-card-invalid' : ''}`}><div className="card-heading"><div className="step-label"><span className="step-number">02</span><span>THE OPPORTUNITY</span></div><button type="button" className="sample-button" onClick={() => { setDescription(sample); setFieldErrors((prev) => ({ ...prev, description: false })); setNotice(null) }}><WandSparkles size={14} /> Try a sample</button></div><h3>Where do you want to go?</h3><p className="card-description">Paste the job description you’re excited about.</p><div className="textarea-wrap"><textarea value={description} onChange={(event) => { setDescription(event.target.value); setFieldErrors((prev) => ({ ...prev, description: false })); setNotice(null) }} maxLength={5000} placeholder={'Paste the job description here…\n\nInclude the responsibilities, qualifications, and skills the employer is looking for.'} aria-label="Job description" aria-invalid={Boolean(fieldErrors.description)} /><div className="textarea-footer"><span>{charCount.toLocaleString()} <span className="count-divider">/</span> 5,000 characters</span>{charCount > 0 && <button type="button" className="clear-button" onClick={() => { setDescription(''); setFieldErrors((prev) => ({ ...prev, description: false })); setNotice(null) }}><X size={13} /> Clear</button>}</div></div></section>
      </div>

      <div className="analyze-row"><div className="analysis-caption"><Sparkles size={15} /><span>A thoughtful first step toward your next role.</span></div><button className="primary-button analyze-button" type="submit" disabled={loading} aria-busy={loading}>{loading ? <><LoaderCircle size={17} className="spinner" /> Parsing your resume…</> : <>Analyze my resume <ArrowUpRight size={17} /></>}</button></div>
    </form>
    {notice && <div className={`notice notice-${notice.type}`} role={notice.type === 'error' ? 'alert' : 'status'}><span className="notice-icon">{notice.type === 'error' ? <AlertCircle size={17} /> : <Sparkles size={17} />}</span><span>{notice.text}</span><button type="button" className="icon-button" aria-label="Dismiss notification" onClick={() => setNotice(null)}><X size={16} /></button></div>}
    {parsedResume && <section className="extraction-preview" aria-labelledby="extraction-title"><div className="extraction-heading"><div><span className="eyebrow">PDF EXTRACTION &amp; MATCH</span><h2 id="extraction-title">{parsedResume.filename}</h2></div><div className="extraction-stats"><span>{parsedResume.total_pages} {parsedResume.total_pages === 1 ? 'page' : 'pages'}</span><span>{parsedResume.character_count.toLocaleString()} characters</span><span>{skillCount} {skillCount === 1 ? 'skill' : 'skills'}</span><span>Match: {formattedMatchScore}</span></div></div><div className="job-match-section" aria-label="Job description skill match"><div className="match-summary-card"><div className="match-summary-copy"><span className="eyebrow">JOB DESCRIPTION MATCH</span><h3>Technical skill alignment</h3><p>{hasMatchScore ? `${matchedCount} of ${jobSkillCount} recognized job ${jobSkillCount === 1 ? 'skill' : 'skills'} matched in your resume.` : 'No recognized technical skills were found in the job description, so a technical match score is unavailable.'}</p></div><div className="match-score-box"><span className={`match-score-value ${hasMatchScore ? '' : 'match-score-na'}`}>{formattedMatchScore}</span>{hasMatchScore && <div className="match-progress" aria-hidden="true"><div className="match-progress-fill" style={{ width: `${Math.max(0, Math.min(100, parsedResume.match_score))}%` }} /></div>}</div></div>{hasMatchScore && <div className="match-columns"><div className="match-panel match-panel-matched"><div className="match-panel-header"><h4>Matched skills</h4><span>{matchedCount}</span></div>{matchedCategories.length > 0 ? <div className="match-category-list">{matchedCategories.map(([category, items]) => <div key={category} className="match-category"><span className="match-category-name">{category}</span><div className="skill-chips">{items.map((skill) => <span key={skill} className="skill-chip skill-chip-matched">{skill}</span>)}</div></div>)}</div> : <p className="skills-empty">None of the recognized job-description skills were detected in your resume.</p>}</div><div className="match-panel match-panel-missing"><div className="match-panel-header"><h4>Missing skills</h4><span>{missingCount}</span></div>{missingCategories.length > 0 ? <div className="match-category-list">{missingCategories.map(([category, items]) => <div key={category} className="match-category"><span className="match-category-name">{category}</span><div className="skill-chips">{items.map((skill) => <span key={skill} className="skill-chip skill-chip-missing">{skill}</span>)}</div></div>)}</div> : <p className="skills-empty">No missing technical skills from the recognized job requirements.</p>}</div></div>}</div><div className="skills-section" aria-label="Extracted technical skills"><div className="skills-header"><div><span className="eyebrow">RESUME TECHNICAL SKILLS</span><h3>Extracted skills by category</h3></div><span className="skills-total">{skillCount} {skillCount === 1 ? 'skill' : 'skills'} detected</span></div>{skillCategories.length > 0 ? <div className="skill-groups">{skillCategories.map(([category, items]) => <div key={category} className="skill-group"><div className="skill-group-header"><strong>{category}</strong><span>{items.length}</span></div><div className="skill-chips">{items.map((skill) => <span key={skill} className="skill-chip">{skill}</span>)}</div></div>)}</div> : <p className="skills-empty">No matching technical skills were detected in the extracted resume text.</p>}</div><details className="extracted-text-details"><summary>View extracted resume text</summary><pre className="extracted-text">{parsedResume.extracted_text}</pre></details></section>}

    <section className="capabilities"><div className="capabilities-heading"><div><span className="eyebrow">COMING INTO VIEW</span><h2>A more thoughtful way forward</h2></div><span className="preview-label"><span /> A PREVIEW OF WHAT’S AHEAD</span></div><div className="feature-grid"><FeatureCard icon={Target} tone="lavender" title="Job match score" description="See how closely your experience fits the role." /><FeatureCard icon={FileSearch} tone="blue" title="Skills analysis" description="Find your strengths and uncover what’s missing." /><FeatureCard icon={Lightbulb} tone="amber" title="AI recommendations" description="Get practical ideas to make your resume stronger." /><FeatureCard icon={Sparkles} tone="mint" title="Career insights" description="Spot new ways to stand out in your job search." /></div></section>
    <footer className="page-footer"><span>Made for the next chapter of your career.</span><span>ResumeAI <span className="footer-divider">·</span> DAY 01</span></footer>
  </div>
}
