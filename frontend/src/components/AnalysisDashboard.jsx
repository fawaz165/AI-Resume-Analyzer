import {
  AlertTriangle,
  Award,
  Bot,
  Brain,
  CheckCircle2,
  Compass,
  FileSearch,
  Layers,
  Target,
  TrendingUp,
} from 'lucide-react'
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Legend,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'
import {
  buildAlignmentPieData,
  buildCareerInsights,
  buildCategoryDistributionData,
  buildDashboardSummary,
  buildImprovementAreas,
  buildResumeStrengths,
} from '../utils/analysisSummary.js'

function ChartTooltip({ active, payload, label }) {
  if (!active || !payload?.length) return null
  const fullLabel = payload[0]?.payload?.category || label
  return (
    <div className="chart-tooltip">
      {fullLabel && <div className="chart-tooltip-title">{fullLabel}</div>}
      {payload.map((entry) => (
        <div key={entry.name} className="chart-tooltip-row">
          <span className="chart-tooltip-dot" style={{ background: entry.color || entry.payload?.color }} />
          <span>{entry.name}:</span>
          <strong>{entry.value}</strong>
        </div>
      ))}
    </div>
  )
}

export default function AnalysisDashboard({ parsedResume }) {
  const summary = buildDashboardSummary(parsedResume)
  const pieData = buildAlignmentPieData(summary)
  const categoryData = buildCategoryDistributionData(summary)
  const strengths = buildResumeStrengths(summary)
  const improvementAreas = buildImprovementAreas(summary)
  const careerInsights = buildCareerInsights(summary)

  const {
    skillCategories,
    matchedCategories,
    missingCategories,
    skillCount,
    matchedCount,
    missingCount,
    jobSkillCount,
    hasMatchScore,
    formattedMatchScore,
    hasSemanticScore,
    semanticScore,
    formattedSemanticScore,
    hasOverallScore,
    overallScore,
    formattedOverallScore,
    recommendations,
    recommendationsAvailable,
    recommendationsMessage,
    recommendationModel,
  } = summary

  const totalPages = parsedResume.total_pages ?? 0
  const characterCount = parsedResume.character_count ?? 0

  return (
    <section className="extraction-preview results-dashboard" aria-labelledby="extraction-title">
      <div className="extraction-heading">
        <div>
          <span className="eyebrow">ANALYSIS DASHBOARD</span>
          <h2 id="extraction-title">{parsedResume.filename}</h2>
        </div>
        <div className="extraction-stats">
          <span>{totalPages} {totalPages === 1 ? 'page' : 'pages'}</span>
          <span>{characterCount.toLocaleString()} characters</span>
          <span>{skillCount} resume {skillCount === 1 ? 'skill' : 'skills'}</span>
        </div>
      </div>

      <div className="ai-cards-grid" aria-label="AI match scores, recommendations, and career insights">
        <article className="ai-card ai-card-overall">
          <div className="ai-card-header">
            <div>
              <span className="eyebrow">CARD 01 · OVERALL ALIGNMENT</span>
              <h3>Overall match score</h3>
            </div>
            <div className="kpi-icon kpi-icon-violet"><Target size={16} /></div>
          </div>
          <div className="ai-score-row">
            <strong className={`ai-score-number ${hasOverallScore ? '' : 'kpi-value-muted'}`}>
              {formattedOverallScore}
            </strong>
            <span className="ai-score-formula">0.4 × Exact + 0.6 × Semantic</span>
          </div>
          {hasOverallScore && (
            <div className="score-bar" aria-hidden="true">
              <div className="score-bar-fill score-bar-overall" style={{ width: `${overallScore}%` }} />
            </div>
          )}
          <p className="ai-card-caption">
            {hasOverallScore
              ? `Combines ${formattedMatchScore} exact skill match (${matchedCount}/${jobSkillCount}) with ${formattedSemanticScore} semantic similarity.`
              : hasMatchScore
                ? 'Overall score is unavailable because semantic similarity could not be computed.'
                : 'Overall score is unavailable because exact skill matching requires recognized technical skills in the job description.'}
          </p>
        </article>

        <article className="ai-card ai-card-semantic">
          <div className="ai-card-header">
            <div>
              <span className="eyebrow">CARD 02 · EMBEDDING SIMILARITY</span>
              <h3>Semantic AI similarity</h3>
            </div>
            <div className="kpi-icon kpi-icon-blue"><Brain size={16} /></div>
          </div>
          <div className="ai-score-row">
            <strong className={`ai-score-number ${hasSemanticScore ? '' : 'kpi-value-muted'}`}>
              {formattedSemanticScore}
            </strong>
            <span className="model-pill">all-MiniLM-L6-v2</span>
          </div>
          {hasSemanticScore && (
            <div className="score-bar" aria-hidden="true">
              <div className="score-bar-fill score-bar-semantic" style={{ width: `${semanticScore}%` }} />
            </div>
          )}
          <p className="ai-card-caption">
            {hasSemanticScore
              ? 'Chunked resume and job-description cosine similarity across full context.'
              : 'Semantic similarity is currently unavailable (embedding model missing or text could not be encoded).'}
          </p>
        </article>

        <article className="ai-card ai-card-llm">
          <div className="ai-card-header">
            <div>
              <span className="eyebrow">CARD 03 · LOCAL OLLAMA LLM</span>
              <h3>LLM recommendations</h3>
            </div>
            <div className="kpi-icon kpi-icon-mint"><Bot size={16} /></div>
          </div>
          <div className="ai-card-meta">
            <span className="model-pill">{recommendationModel}</span>
            <span className={`status-pill ${recommendationsAvailable ? 'status-pill-ok' : 'status-pill-muted'}`}>
              {recommendationsAvailable ? `${recommendations.length} generated` : 'Unavailable'}
            </span>
          </div>
          {recommendationsAvailable ? (
            <ul className="llm-list">
              {recommendations.map((item, idx) => (
                <li key={idx}>{item}</li>
              ))}
            </ul>
          ) : (
            <p className="skills-empty">
              {recommendationsMessage || 'Local Ollama LLM recommendations are currently unavailable.'}
            </p>
          )}
        </article>

        <article className="ai-card ai-card-insights">
          <div className="ai-card-header">
            <div>
              <span className="eyebrow">CARD 04 · ANALYSIS SUMMARY</span>
              <h3>Career insights</h3>
            </div>
            <div className="kpi-icon kpi-icon-amber"><Compass size={16} /></div>
          </div>
          {careerInsights.length > 0 ? (
            <ul className="insight-list">
              {careerInsights.map((line, idx) => (
                <li key={idx}>{line}</li>
              ))}
            </ul>
          ) : (
            <p className="skills-empty">
              No recognized technical skills or comparison metrics were produced for this upload.
            </p>
          )}
        </article>
      </div>

      <div className="kpi-grid" aria-label="Exact skill match metrics">
        <article className="kpi-card kpi-card-accent">
          <div className="kpi-top">
            <span>Exact skill match</span>
            <div className="kpi-icon kpi-icon-violet"><Target size={15} /></div>
          </div>
          <strong className={`kpi-value ${hasMatchScore ? '' : 'kpi-value-muted'}`}>{formattedMatchScore}</strong>
          <small>
            {hasMatchScore
              ? `${matchedCount} of ${jobSkillCount} required matched`
              : 'No recognized job skills'}
          </small>
        </article>

        <article className="kpi-card">
          <div className="kpi-top">
            <span>Matched skills</span>
            <div className="kpi-icon kpi-icon-mint"><CheckCircle2 size={15} /></div>
          </div>
          <strong className="kpi-value">{matchedCount}</strong>
          <small>
            {hasMatchScore
              ? `Across ${matchedCategories.length} ${matchedCategories.length === 1 ? 'category' : 'categories'}`
              : 'Requires recognized job skills'}
          </small>
        </article>

        <article className="kpi-card">
          <div className="kpi-top">
            <span>Missing skills</span>
            <div className="kpi-icon kpi-icon-amber"><AlertTriangle size={15} /></div>
          </div>
          <strong className="kpi-value">{missingCount}</strong>
          <small>
            {hasMatchScore
              ? (missingCount === 0
                ? 'All recognized skills covered'
                : `Across ${missingCategories.length} ${missingCategories.length === 1 ? 'category' : 'categories'}`)
              : 'Requires recognized job skills'}
          </small>
        </article>

        <article className="kpi-card">
          <div className="kpi-top">
            <span>Total required skills</span>
            <div className="kpi-icon kpi-icon-blue"><Layers size={15} /></div>
          </div>
          <strong className="kpi-value">{jobSkillCount}</strong>
          <small>
            {jobSkillCount > 0
              ? 'Recognized from job description'
              : 'None recognized in job description'}
          </small>
        </article>
      </div>

      <div className="charts-grid" aria-label="Skill match visualizations">
        <article className="chart-card">
          <div className="chart-card-header">
            <div>
              <span className="eyebrow">OVERALL ALIGNMENT</span>
              <h3>Matched vs. missing share</h3>
            </div>
            {hasMatchScore && (
              <span className="chart-badge">{matchedCount}/{jobSkillCount}</span>
            )}
          </div>
          {hasMatchScore && pieData.length > 0 ? (
            <div className="donut-wrap">
              <div className="donut-chart-box">
                <ResponsiveContainer width="100%" height={205}>
                  <PieChart>
                    <Pie
                      data={pieData}
                      dataKey="value"
                      nameKey="name"
                      cx="50%"
                      cy="50%"
                      innerRadius={56}
                      outerRadius={80}
                      paddingAngle={pieData.length > 1 ? 3 : 0}
                      stroke="none"
                    >
                      {pieData.map((entry) => (
                        <Cell key={entry.name} fill={entry.color} />
                      ))}
                    </Pie>
                    <Tooltip content={<ChartTooltip />} />
                  </PieChart>
                </ResponsiveContainer>
                <div className="donut-center">
                  <strong>{formattedMatchScore}</strong>
                  <span>Exact</span>
                </div>
              </div>
              <div className="donut-legend">
                <div className="donut-legend-item">
                  <span className="legend-swatch swatch-matched" />
                  <span>Matched skills</span>
                  <strong>{matchedCount}</strong>
                </div>
                <div className="donut-legend-item">
                  <span className="legend-swatch swatch-missing" />
                  <span>Missing skills</span>
                  <strong>{missingCount}</strong>
                </div>
                <div className="donut-legend-item">
                  <span className="legend-swatch swatch-resume" />
                  <span>Total resume skills</span>
                  <strong>{skillCount}</strong>
                </div>
              </div>
            </div>
          ) : (
            <div className="chart-empty-state">
              <FileSearch size={20} />
              <p>
                No recognized technical skills were found in the job description, so an exact-skill alignment chart is unavailable.
              </p>
            </div>
          )}
        </article>

        <article className="chart-card">
          <div className="chart-card-header">
            <div>
              <span className="eyebrow">CATEGORY DISTRIBUTION</span>
              <h3>
                {hasMatchScore
                  ? 'Matched and missing skills by category'
                  : 'Detected resume skills by category'}
              </h3>
            </div>
          </div>
          {categoryData.length > 0 ? (
            <div className="bar-chart-box">
              <ResponsiveContainer width="100%" height={225}>
                <BarChart data={categoryData} margin={{ top: 8, right: 8, left: -18, bottom: 4 }}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#ececf4" vertical={false} />
                  <XAxis
                    dataKey="shortCategory"
                    tick={{ fontSize: 10, fill: '#71748c' }}
                    axisLine={{ stroke: '#e5e6f0' }}
                    tickLine={false}
                  />
                  <YAxis
                    allowDecimals={false}
                    tick={{ fontSize: 10, fill: '#71748c' }}
                    axisLine={false}
                    tickLine={false}
                  />
                  <Tooltip content={<ChartTooltip />} />
                  <Legend wrapperStyle={{ fontSize: '10px', paddingTop: '6px' }} />
                  {hasMatchScore ? (
                    <>
                      <Bar dataKey="matched" name="Matched" stackId="skills" fill="#47b086" radius={[0, 0, 0, 0]} />
                      <Bar dataKey="missing" name="Missing" stackId="skills" fill="#e69b45" radius={[4, 4, 0, 0]} />
                    </>
                  ) : (
                    <Bar dataKey="resumeCount" name="Resume skills" fill="#6654d9" radius={[4, 4, 0, 0]} />
                  )}
                </BarChart>
              </ResponsiveContainer>
            </div>
          ) : (
            <div className="chart-empty-state">
              <FileSearch size={20} />
              <p>No recognized technical skills were detected in the resume or job description.</p>
            </div>
          )}
        </article>
      </div>

      {hasMatchScore ? (
        <div className="match-columns" aria-label="Matched and missing skills by category">
          <div className="match-panel match-panel-matched">
            <div className="match-panel-header">
              <h4>Matched skills</h4>
              <span>{matchedCount}</span>
            </div>
            {matchedCategories.length > 0 ? (
              <div className="match-category-list">
                {matchedCategories.map(([category, items]) => (
                  <div key={category} className="match-category">
                    <span className="match-category-name">{category}</span>
                    <div className="skill-chips">
                      {items.map((skill) => (
                        <span key={skill} className="skill-chip skill-chip-matched">{skill}</span>
                      ))}
                    </div>
                  </div>
                ))}
              </div>
            ) : (
              <p className="skills-empty">None of the recognized job-description skills were detected in your resume.</p>
            )}
          </div>

          <div className="match-panel match-panel-missing">
            <div className="match-panel-header">
              <h4>Missing skills</h4>
              <span>{missingCount}</span>
            </div>
            {missingCategories.length > 0 ? (
              <div className="match-category-list">
                {missingCategories.map(([category, items]) => (
                  <div key={category} className="match-category">
                    <span className="match-category-name">{category}</span>
                    <div className="skill-chips">
                      {items.map((skill) => (
                        <span key={skill} className="skill-chip skill-chip-missing">{skill}</span>
                      ))}
                    </div>
                  </div>
                ))}
              </div>
            ) : (
              <p className="skills-empty">No missing technical skills from the recognized job requirements.</p>
            )}
          </div>
        </div>
      ) : (
        <div className="match-unavailable-banner">
          <AlertTriangle size={16} />
          <span>
            No recognized technical skills were found in the job description, so matched/missing job comparison is unavailable.
          </span>
        </div>
      )}

      <div className="insights-grid" aria-label="Resume strengths and improvement areas">
        <article className="insight-card insight-strengths">
          <div className="insight-header">
            <div className="insight-title">
              <div className="insight-icon insight-icon-mint"><Award size={16} /></div>
              <div>
                <span className="eyebrow">BASED ON DETECTED SKILLS</span>
                <h3>Resume strengths</h3>
              </div>
            </div>
            <span className="insight-count">{skillCount} detected</span>
          </div>

          {skillCount > 0 ? (
            <div className="insight-body">
              <div className="insight-block">
                <span className="insight-label">Strongest skill areas</span>
                <ul className="insight-list">
                  {strengths.topCategories.map((entry) => (
                    <li key={entry.category}>
                      <strong>{entry.category}</strong> ({entry.count}{' '}
                      {entry.count === 1 ? 'skill' : 'skills'}): {entry.skills.join(', ')}
                    </li>
                  ))}
                </ul>
              </div>

              {strengths.matchedHighlights.length > 0 && (
                <div className="insight-block">
                  <span className="insight-label">Direct job-description alignment</span>
                  <ul className="insight-list">
                    {strengths.matchedHighlights.map((entry) => (
                      <li key={entry.category}>
                        <strong>{entry.category}</strong>: {entry.skills.join(', ')}
                      </li>
                    ))}
                  </ul>
                </div>
              )}

              {strengths.additionalSkills.length > 0 && (
                <div className="insight-block">
                  <span className="insight-label">Additional detected skills beyond the job description</span>
                  <div className="skill-chips">
                    {strengths.additionalSkills.map((skill) => (
                      <span key={skill} className="skill-chip">{skill}</span>
                    ))}
                  </div>
                </div>
              )}
            </div>
          ) : (
            <p className="skills-empty">No recognized technical skills were detected in the extracted resume text.</p>
          )}
        </article>

        <article className="insight-card insight-improvements">
          <div className="insight-header">
            <div className="insight-title">
              <div className="insight-icon insight-icon-amber"><TrendingUp size={16} /></div>
              <div>
                <span className="eyebrow">BASED ON MISSING JOB SKILLS</span>
                <h3>Areas for improvement</h3>
              </div>
            </div>
            <span className="insight-count">
              {hasMatchScore ? `${missingCount} missing` : 'Unavailable'}
            </span>
          </div>

          {!hasMatchScore ? (
            <p className="skills-empty">
              No recognized technical skills were found in the job description, so missing skill gaps cannot be identified.
            </p>
          ) : improvementAreas.length === 0 ? (
            <p className="skills-empty">
              All {jobSkillCount} recognized technical {jobSkillCount === 1 ? 'skill' : 'skills'} in the job description were detected in your resume.
            </p>
          ) : (
            <div className="insight-body">
              {improvementAreas.map((area) => (
                <div key={area.category} className="improvement-group">
                  <div className="improvement-group-top">
                    <strong>{area.category}</strong>
                    <span>
                      {area.missingCount} of {area.requiredCount} required missing
                    </span>
                  </div>
                  <div className="skill-chips">
                    {area.skills.map((skill) => (
                      <span key={skill} className="skill-chip skill-chip-missing">{skill}</span>
                    ))}
                  </div>
                </div>
              ))}
            </div>
          )}
        </article>
      </div>

      <div className="skills-section" aria-label="Extracted technical skills">
        <div className="skills-header">
          <div>
            <span className="eyebrow">RESUME TECHNICAL SKILLS</span>
            <h3>All detected skills by category</h3>
          </div>
          <span className="skills-total">{skillCount} {skillCount === 1 ? 'skill' : 'skills'} detected</span>
        </div>
        {skillCategories.length > 0 ? (
          <div className="skill-groups">
            {skillCategories.map(([category, items]) => (
              <div key={category} className="skill-group">
                <div className="skill-group-header">
                  <strong>{category}</strong>
                  <span>{items.length}</span>
                </div>
                <div className="skill-chips">
                  {items.map((skill) => (
                    <span key={skill} className="skill-chip">{skill}</span>
                  ))}
                </div>
              </div>
            ))}
          </div>
        ) : (
          <p className="skills-empty">No matching technical skills were detected in the extracted resume text.</p>
        )}
      </div>

      <details className="extracted-text-details">
        <summary>View extracted resume text</summary>
        <pre className="extracted-text">{parsedResume.extracted_text}</pre>
      </details>
    </section>
  )
}
