import test from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'

import {
  LOW_COVERAGE_THRESHOLD,
  buildCareerInsights,
  buildCareerInsightsView,
  buildDashboardSummary,
  describeMatchCoverage,
  redactContactInfo,
} from '../src/utils/analysisSummary.js'

const source = (path) => readFileSync(new URL(path, import.meta.url), 'utf8')

const baseResult = {
  skills: { 'AI & Machine Learning': ['XGBoost', 'Pandas'], 'Programming Languages': ['Python', 'SQL'] },
  skill_count: 4,
  match_score: 50,
  semantic_score: 70,
  overall_score: 62,
  matched_skills: { 'Programming Languages': ['Python'] },
  missing_skills: { 'AI & Machine Learning': ['Machine Learning'], DevOps: ['Docker', 'Kubernetes'] },
  matched_skill_count: 1,
  missing_skill_count: 3,
  job_skills: {
    'Programming Languages': ['Python'],
    'AI & Machine Learning': ['Machine Learning'],
    DevOps: ['Docker', 'Kubernetes'],
  },
  job_skill_count: 4,
  related_skills: { 'Machine Learning': ['XGBoost'] },
}

// ---------------------------------------------------------------- match coverage

test('describeMatchCoverage states numerator and denominator', () => {
  const coverage = describeMatchCoverage(3, 7)
  assert.equal(coverage.label, '3 of 7 recognized job skills')
  assert.equal(coverage.shortLabel, '3/7')
  assert.equal(coverage.lowConfidence, false)
  assert.equal(coverage.warning, null)
})

test('describeMatchCoverage warns when very few job skills were recognized', () => {
  assert.equal(LOW_COVERAGE_THRESHOLD, 3)
  const two = describeMatchCoverage(2, 2)
  assert.equal(two.label, '2 of 2 recognized job skills')
  assert.equal(two.lowConfidence, true)
  assert.match(two.warning, /only 2 recognized job skills/)
  assert.match(describeMatchCoverage(1, 1).warning, /only 1 recognized job skill;/)
  assert.equal(describeMatchCoverage(0, 0).lowConfidence, false)
  assert.equal(describeMatchCoverage(0, 0).label, 'No recognized job skills')
  assert.equal(describeMatchCoverage(undefined, null).shortLabel, '0/0')
})

// ---------------------------------------------------------------- Card 04

test('Card 04 shows biggest gap, strongest area, related evidence and a next step without the score formula', () => {
  const summary = buildDashboardSummary(baseResult)
  const insights = buildCareerInsights(summary)
  const byKind = Object.fromEntries(insights.map((item) => [item.kind, item]))

  assert.match(byKind.gap.text, /^DevOps: Docker, Kubernetes \(2 of 3 missing skills\)/)
  assert.match(byKind.strength.text, /^Programming Languages: Python \(1 of 1 required/)
  assert.match(byKind.related.text, /XGBoost work is related to the missing Machine Learning requirement/)
  assert.match(byKind.related.text, /not counted as an exact match/)
  // The next step skips skills already backed by related evidence.
  assert.match(byKind.next.text, /^Learn Docker through a small hands-on project/)
  assert.ok(byKind.extra)
  for (const item of insights) {
    assert.doesNotMatch(item.text, /0\.4|0\.6|40%|60%|62%/)
  }
})

test('Card 04 flags low-confidence scores and handles a fully matched job', () => {
  const summary = buildDashboardSummary({
    ...baseResult,
    match_score: 100,
    matched_skills: { 'Programming Languages': ['Python', 'SQL'] },
    missing_skills: {},
    matched_skill_count: 2,
    missing_skill_count: 0,
    job_skills: { 'Programming Languages': ['Python', 'SQL'] },
    job_skill_count: 2,
    related_skills: {},
  })
  const insights = buildCareerInsights(summary)
  const kinds = insights.map((item) => item.kind)
  assert.match(insights.find((i) => i.kind === 'gap').text, /None: all 2 recognized job skills appear/)
  assert.ok(kinds.includes('coverage'))
  assert.ok(!kinds.includes('next'))
  assert.ok(!kinds.includes('related'))
})

test('related evidence is exposed separately and does not change the exact score', () => {
  const summary = buildDashboardSummary(baseResult)
  assert.deepEqual(summary.relatedSkills, { 'Machine Learning': ['XGBoost'] })
  assert.equal(summary.relatedCount, 1)
  assert.equal(summary.matchScore, 50)
  assert.equal(summary.matchedCount, 1)
  assert.equal(buildDashboardSummary({ ...baseResult, related_skills: { X: [] } }).relatedCount, 0)
})

test('extraction warnings and OCR flag are surfaced', () => {
  const summary = buildDashboardSummary({ ...baseResult, extraction_warnings: ['Some characters were unreadable.', ''], ocr_used: true })
  assert.deepEqual(summary.extractionWarnings, ['Some characters were unreadable.'])
  assert.equal(summary.ocrUsed, true)
  assert.deepEqual(buildDashboardSummary(baseResult).extractionWarnings, [])
})

// ---------------------------------------------------------------- redaction

test('redactContactInfo hides email addresses and phone numbers only', () => {
  const text = 'Jane Doe\njane.doe@example.com | +91 98765 43210 | (555) 123-4567\nAcme 2019 - 2023, 01/2020 to 05/2024, ID 12345'
  const result = redactContactInfo(text)
  assert.equal(result.count, 3)
  assert.equal(
    result.text,
    'Jane Doe\n[email hidden] | [phone hidden] | [phone hidden]\nAcme 2019 - 2023, 01/2020 to 05/2024, ID 12345'
  )
  assert.deepEqual(redactContactInfo(''), { text: '', count: 0 })
  assert.deepEqual(redactContactInfo(null), { text: '', count: 0 })
})

// ---------------------------------------------------------------- Career Insights view

test('buildCareerInsightsView handles empty or missing data', () => {
  for (const input of [null, undefined, { total_analyses: 0, trend: [], categories: [] }]) {
    const view = buildCareerInsightsView(input)
    assert.equal(view.isEmpty, true)
    assert.equal(view.total, 0)
    assert.equal(view.hasTrend, false)
    assert.deepEqual(view.strongest, [])
    assert.deepEqual(view.recurringGaps, [])
    assert.equal(view.pooledLabel, 'No recognized job skills yet')
  }
})

test('buildCareerInsightsView shapes averages, strongest categories, gaps and trend', () => {
  const view = buildCareerInsightsView({
    total_analyses: 3,
    low_coverage_analyses: 1,
    low_coverage_threshold: 3,
    averages: {
      overall_score: { value: 54, count: 2 },
      match_score: { value: 58.3, count: 3 },
      semantic_score: { value: null, count: 0 },
    },
    pooled_coverage: { matched: 3, required: 7, percent: 42.9 },
    categories: [
      { category: 'Programming Languages', matched: 3, required: 3, coverage: 100, resume_analyses: 3, top_skills: ['Python'] },
      { category: 'DevOps', matched: 0, required: 3, coverage: 0, resume_analyses: 1, top_skills: ['Git'] },
      { category: 'Databases', matched: 0, required: 0, coverage: null, resume_analyses: 2, top_skills: ['SQLite'] },
    ],
    recurring_missing_skills: [{ skill: 'Docker', category: 'DevOps', count: 2, share: 66.7 }],
    trend: [
      { created_at: '2026-12-01T10:00:00Z', overall_score: null, match_score: 100, semantic_score: null, matched_skill_count: 1, job_skill_count: 1 },
      { created_at: '2026-12-02T10:00:00Z', overall_score: 62, match_score: 50, semantic_score: 70, matched_skill_count: 1, job_skill_count: 2 },
    ],
  })
  assert.equal(view.isEmpty, false)
  assert.deepEqual(view.averages.semantic, { value: null, count: 0 })
  assert.equal(view.averages.exact.value, 58.3)
  assert.equal(view.pooledLabel, '3 of 7 recognized job skills')
  assert.deepEqual(view.strongest.map((c) => c.category), ['Programming Languages', 'DevOps'])
  assert.deepEqual(view.resumeOnly.map((c) => c.category), ['Databases'])
  assert.equal(view.recurringGaps[0].skill, 'Docker')
  assert.equal(view.hasTrend, true)
  assert.equal(view.trend[0].coverage.lowConfidence, true)
  assert.equal(view.trend[1].exact, 50)
  assert.equal(view.lowCoverageCount, 1)
})

// ---------------------------------------------------------------- UI wiring (source-level checks)

test('Career Insights is a real page connected to the sidebar and lazily loaded', () => {
  const app = source('../src/App.jsx')
  assert.match(app, /lazy\(\(\) => import\('\.\/pages\/CareerInsights\.jsx'\)\)/)
  assert.match(app, /active === 'Career Insights' \? <CareerInsights/)
  assert.doesNotMatch(app, /COMING SOON|soon-dot/)
  const page = source('../src/pages/CareerInsights.jsx')
  assert.match(page, /getCareerInsights/)
  assert.match(page, /No saved analyses yet/)
  assert.match(page, /onClick=\{load\}/)
  assert.match(page, /<AuthPanel/)
  const history = source('../src/pages/HistoryPage.jsx')
  assert.match(history, /listAnalysisHistory/)
  assert.match(history, /onClick=\{loadHistory\}/)
  assert.match(history, /No saved analyses yet/)
  assert.match(history, /<AuthPanel/)
  assert.match(app, /onUnauthorized/)
  assert.match(app, /handleLogout/)
  const authPanel = source('../src/components/AuthPanel.jsx')
  assert.match(authPanel, /loginUser/)
  assert.match(authPanel, /registerUser/)
})

test('AI card label is renamed and keeps the model information', () => {
  const dashboard = source('../src/components/AnalysisDashboard.jsx')
  assert.match(dashboard, /<h3>AI Insights &amp; Recommendations<\/h3>/)
  assert.match(dashboard, /className="model-pill">\{recommendationModel\}/)
  assert.doesNotMatch(dashboard, /<h3>LLM recommendations<\/h3>/)
})

test('privacy text says PDFs are not retained and summaries may be saved', () => {
  const dashboard = source('../src/pages/Dashboard.jsx')
  const history = source('../src/pages/HistoryPage.jsx')
  assert.match(dashboard, /processed temporarily and not retained; filename and analysis summary may be saved/)
  assert.doesNotMatch(dashboard, /never stored|Your files stay private/)
  assert.match(history, /Filenames and analysis summaries .* may be saved in the database/)
})

test('results views and charts are code-split out of the initial bundle', () => {
  assert.match(source('../src/pages/Dashboard.jsx'), /lazy\(\(\) => import\('\.\.\/components\/AnalysisDashboard\.jsx'\)\)/)
  assert.match(source('../src/App.jsx'), /lazy\(\(\) => import\('\.\/pages\/HistoryPage\.jsx'\)\)/)
  assert.match(source('../vite.config.js'), /return 'charts'/)
})

test('Card 04 biggest gap prefers uncovered skills when gap sizes tie', () => {
  const summary = buildDashboardSummary({
    ...baseResult,
    missing_skills: { 'AI & Machine Learning': ['Machine Learning'], Cloud: ['AWS'] },
    missing_skill_count: 2,
    job_skills: { 'Programming Languages': ['Python'], 'AI & Machine Learning': ['Machine Learning'], Cloud: ['AWS'] },
    job_skill_count: 3,
  })
  const gap = buildCareerInsights(summary).find((item) => item.kind === 'gap')
  assert.match(gap.text, /^Cloud: AWS/)
})

// ---------------------------------------------------------------- extracted-text preview masking

test('extracted-text preview is masked by default and the reveal toggle swaps the text', () => {
  const dashboard = source('../src/components/AnalysisDashboard.jsx')
  // Hidden by default.
  assert.match(dashboard, /const \[revealContacts, setRevealContacts\] = useState\(false\)/)
  // The preview shows the masked text unless the user reveals it.
  assert.match(dashboard, /\{revealContacts \? parsedResume\.extracted_text : redactedPreview\.text\}/)
  // The button toggles both ways and reports its state.
  assert.match(dashboard, /onClick=\{\(\) => setRevealContacts\(\(value\) => !value\)\} aria-pressed=\{revealContacts\}/)
  assert.match(dashboard, /Reveal contact details/)
  assert.match(dashboard, /Hide contact details/)
})

test('redactContactInfo masks common resume header phone and email formats', () => {
  const header = [
    'Jane Doe',
    'jane_doe+jobs@mail.example.co.in',
    '+91-98765-43210 | +91 98765 43210 | (+91) 9876543210 | 098765 43210',
    '+1 (555) 123-4567 | 555.123.4567 | +44 20 7946 0958',
    'github.com/jane-doe | Pune, India',
  ].join('\n')
  const { text, count } = redactContactInfo(header)
  assert.equal(count, 8)
  assert.doesNotMatch(text, /@/)
  assert.doesNotMatch(text, /\d{3}[\s.-]?\d{4}/)
  assert.match(text, /^Jane Doe\n\[email hidden\]\n/)
  assert.match(text, /\n\[phone hidden\] \| \[phone hidden\] \| \[phone hidden\] \| \[phone hidden\]\n/)
  assert.match(text, /github\.com\/jane-doe \| Pune, India$/)
})

test('redactContactInfo keeps dates, years, percentages and version numbers', () => {
  const body = 'B.Tech 2019 - 2023, CGPA 8.9/10, 01/2020 to 05/2024, Python 3.11.9, 40% faster, 12,000 users'
  assert.deepEqual(redactContactInfo(body), { text: body, count: 0 })
})
