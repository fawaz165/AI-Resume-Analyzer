// Job-description requirement analysis in the dashboard, using real backend output for the
// Product Designer sample JD (tests/fixtures/productDesignerRequirements.json is generated from
// backend/app/services/requirement_extractor.py).
import test from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'

import {
  buildCareerInsights,
  buildDashboardSummary,
  buildRequirementsView,
  describeScoreScope,
} from '../src/utils/analysisSummary.js'

const fixture = JSON.parse(readFileSync(new URL('./fixtures/productDesignerRequirements.json', import.meta.url), 'utf8'))
const source = (path) => readFileSync(new URL(path, import.meta.url), 'utf8')

const htmlCssResult = {
  skills: { 'Programming Languages': ['JavaScript', 'HTML', 'CSS'] },
  skill_count: 3,
  match_score: 22.2,
  semantic_score: 41,
  overall_score: 33.5,
  matched_skills: { 'Programming Languages': ['HTML', 'CSS'] },
  missing_skills: { 'Design & UX': ['Product Design', 'Journey Mapping', 'Design Systems', 'Prototyping', 'Figma', 'Usability Testing', 'Accessibility'] },
  matched_skill_count: 2,
  missing_skill_count: 7,
  job_skills: {
    'Programming Languages': ['HTML', 'CSS'],
    'Design & UX': ['Product Design', 'Journey Mapping', 'Design Systems', 'Prototyping', 'Figma', 'Usability Testing', 'Accessibility'],
  },
  job_skill_count: 9,
  related_skills: {},
  requirements: fixture.htmlCssResume,
}

test('the fixture JD is the app\'s Product Designer sample', () => {
  const sample = source('../src/pages/Dashboard.jsx').match(/const sample = `([\s\S]*?)`/)[1].replaceAll('\\n', '\n')
  assert.equal(sample.trim(), fixture.jd.trim())
})

test('requirements view separates must-haves from nice-to-haves with statuses', () => {
  const view = buildRequirementsView(fixture.htmlCssResume)
  assert.equal(view.available, true)
  assert.deepEqual(view.mandatory.counts, { total: 10, met: 1, missing: 7, unverified: 2 })
  assert.deepEqual(view.niceToHave.items.map((i) => i.label), ['HTML', 'CSS', 'Accessibility', 'Data-rich products'])
  const figma = view.mandatory.items.find((i) => i.label === 'Figma')
  assert.equal(figma.statusLabel, 'Missing')
  assert.equal(figma.kindLabel, 'Skill')
  const years = view.mandatory.items.find((i) => i.kind === 'experience')
  assert.equal(years.statusLabel, "Can't verify")
  assert.match(years.note, /does not state years of experience/)
  assert.equal(view.mandatory.items.find((i) => i.kind === 'portfolio').status, 'missing')
})

test('recognized versus unrecognized requirement lines are shown', () => {
  const view = buildRequirementsView(fixture.htmlCssResume)
  assert.equal(view.lineLabel, '11 of 12 requirement lines recognized')
  assert.deepEqual(view.unrecognizedLines, ['Turn complex workflows into clear, accessible experiences'])
  assert.equal(view.assessmentLabel, 'Partial assessment')
})

test('a 100% exact match is never presented as a comprehensive assessment', () => {
  const view = buildRequirementsView(fixture.designerResume)
  assert.deepEqual(view.mandatory.counts, { total: 10, met: 10, missing: 0, unverified: 0 })
  const note = describeScoreScope(view, 100)
  assert.match(note, /^100% covers only the recognized job skills, not the whole job description\./)
  assert.match(note, /1 of 12 requirement lines were not recognized/)

  const comprehensive = { ...fixture.designerResume, assessment: 'comprehensive', unrecognized_lines: [] }
  assert.equal(describeScoreScope(buildRequirementsView(comprehensive), 100), null)
  assert.equal(describeScoreScope(buildRequirementsView(undefined), 100), null)
})

test('Card 04 uses must-have gaps, unverifiable requirements and a grounded next step', () => {
  const insights = buildCareerInsights(buildDashboardSummary(htmlCssResult))
  const byKind = Object.fromEntries(insights.map((item) => [item.kind, item]))
  assert.match(byKind.gap.text, /^7 of 10 must-have requirements are missing: Product Design, Journey Mapping, Design Systems, Prototyping, \+3 more\./)
  assert.match(byKind.strength.text, /^Collaboration \(1 of 10\)/)
  assert.match(byKind.unverified.text, /^3\+ years of product design experience, Communication\./)
  assert.equal(byKind.next.text, 'Learn Product Design through a small hands-on project, then add it to your resume once you can show real work.')
  assert.equal(byKind.coverage.label, 'Partial assessment')
  // Keys are unique so React can render the list.
  assert.equal(new Set(insights.map((i) => i.kind)).size, insights.length)
})

test('Card 04 suggests building a portfolio when that is the remaining must-have gap', () => {
  const requirements = structuredClone(fixture.designerResume)
  requirements.items.find((i) => i.kind === 'portfolio').status = 'missing'
  const insights = buildCareerInsights(buildDashboardSummary({ ...htmlCssResult, requirements }))
  assert.match(insights.find((i) => i.kind === 'next').text, /^Build a portfolio with two or three case studies/)
})

test('older results without requirements keep the skill-only behaviour', () => {
  const { requirements, ...legacy } = htmlCssResult
  const summary = buildDashboardSummary(legacy)
  assert.equal(summary.requirements.available, false)
  assert.equal(summary.scopeNote, null)
  assert.equal(buildCareerInsights(summary).find((i) => i.kind === 'gap').label, 'Biggest skill gap')
})

test('dashboard renders the requirements panel and the score-scope note', () => {
  const dashboard = source('../src/components/AnalysisDashboard.jsx')
  assert.match(dashboard, /<h3 id="requirements-title">Must-haves vs\. nice-to-haves<\/h3>/)
  assert.match(dashboard, /<RequirementColumn title="Must-have"/)
  assert.match(dashboard, /<RequirementColumn title="Nice-to-have"/)
  assert.match(dashboard, /not recognized \(not included in any score\)/)
  assert.match(dashboard, /\{scopeNote && <p className="coverage-warning scope-note">/)
})

test('requirements view reconciles checked requirement totals and preserves unspecified priority', () => {
  const view = buildRequirementsView({
    ...fixture.htmlCssResume,
    items: [
      ...fixture.htmlCssResume.items,
      { label: 'Docker', kind: 'skill', category: 'DevOps', priority: 'unspecified', status: 'missing' },
    ],
  })
  assert.equal(view.totals.total, 15)
  assert.equal(view.mandatory.counts.total + view.niceToHave.counts.total + view.unspecified.counts.total, view.totals.total)
  assert.equal(view.totals.met + view.totals.missing + view.totals.unverified, view.totals.total)
  assert.equal(view.unspecified.items.map((i) => i.label).join(','), 'Docker')
  assert.match(view.totalLabel, /^15 requirements checked \(/)
})
