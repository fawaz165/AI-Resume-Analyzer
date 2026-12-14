import test from 'node:test'
import assert from 'node:assert/strict'

import {
  buildAlignmentPieData,
  buildCareerInsights,
  buildCategoryDistributionData,
  buildDashboardSummary,
  buildImprovementAreas,
  buildResumeStrengths,
  flattenSkillSummary,
  formatAnalysisTimestamp,
} from '../src/utils/analysisSummary.js'

test('buildDashboardSummary handles partial match response cleanly', () => {
  const summary = buildDashboardSummary({
    filename: 'resume.pdf',
    total_pages: 1,
    character_count: 420,
    skills: {
      'Programming Languages': ['Python', 'TypeScript'],
      Databases: ['PostgreSQL', 'Redis'],
    },
    skill_count: 4,
    match_score: 66.7,
    semantic_score: 80.0,
    overall_score: 74.7,
    recommendations: ['Highlight FastAPI and PostgreSQL experience.'],
    recommendations_available: true,
    recommendations_status: 'available',
    recommendation_model: 'rule-based-v1',
    matched_skills: {
      'Programming Languages': ['Python'],
      Databases: ['PostgreSQL'],
    },
    missing_skills: {
      DevOps: ['Docker'],
    },
    matched_skill_count: 2,
    missing_skill_count: 1,
    job_skills: {
      'Programming Languages': ['Python'],
      Databases: ['PostgreSQL'],
      DevOps: ['Docker'],
    },
    job_skill_count: 3,
  })

  assert.equal(summary.hasMatchScore, true)
  assert.equal(summary.formattedMatchScore, '66.7%')
  assert.equal(summary.formattedSemanticScore, '80%')
  assert.equal(summary.formattedOverallScore, '74.7%')
  assert.equal(summary.recommendationsAvailable, true)
  assert.equal(summary.recommendations.length, 1)
  assert.equal(summary.matchedCount, 2)
  assert.equal(summary.missingCount, 1)
  assert.equal(summary.jobSkillCount, 3)
  assert.equal(summary.skillCount, 4)

  const insights = buildCareerInsights(summary)
  assert.equal(insights.length >= 3, true)
  // Card 04 no longer repeats the overall-score formula that Card 01 already shows.
  assert.equal(insights.some((item) => /74\.7%/.test(item.text)), false)
  assert.equal(insights[0].kind, 'gap')
  assert.match(insights[0].text, /DevOps: Docker/)

  assert.deepEqual(buildAlignmentPieData(summary), [
    { name: 'Matched', value: 2, color: '#47b086' },
    { name: 'Missing', value: 1, color: '#e69b45' },
  ])

  assert.deepEqual(buildCategoryDistributionData(summary), [
    { category: 'Programming Languages', shortCategory: 'Languages', matched: 1, missing: 0, required: 1 },
    { category: 'Databases', shortCategory: 'Databases', matched: 1, missing: 0, required: 1 },
    { category: 'DevOps', shortCategory: 'DevOps', matched: 0, missing: 1, required: 1 },
  ])
})

test('strengths and improvement areas derive strictly from detected and missing skills', () => {
  const summary = buildDashboardSummary({
    skills: {
      'Programming Languages': ['Python', 'TypeScript'],
      Databases: ['PostgreSQL', 'Redis'],
      Cloud: ['AWS'],
    },
    skill_count: 5,
    match_score: 50.0,
    matched_skills: {
      'Programming Languages': ['Python'],
      Databases: ['PostgreSQL'],
    },
    missing_skills: {
      DevOps: ['Docker', 'Kubernetes'],
    },
    matched_skill_count: 2,
    missing_skill_count: 2,
    job_skills: {
      'Programming Languages': ['Python'],
      Databases: ['PostgreSQL'],
      DevOps: ['Docker', 'Kubernetes'],
    },
    job_skill_count: 4,
  })

  const strengths = buildResumeStrengths(summary)
  assert.equal(strengths.topCategories[0].category, 'Programming Languages')
  assert.equal(strengths.matchedHighlights.length, 2)
  assert.deepEqual(strengths.additionalSkills, ['TypeScript', 'Redis', 'AWS'])

  const improvements = buildImprovementAreas(summary)
  assert.deepEqual(improvements, [
    {
      category: 'DevOps',
      missingCount: 2,
      requiredCount: 2,
      skills: ['Docker', 'Kubernetes'],
    },
  ])
})

test('unavailable match score falls back gracefully without artificial zero score', () => {
  const summary = buildDashboardSummary({
    skills: {
      'Programming Languages': ['Python'],
      DevOps: ['Docker'],
    },
    skill_count: 2,
    match_score: null,
    matched_skills: {},
    missing_skills: {},
    matched_skill_count: 0,
    missing_skill_count: 0,
    job_skills: {},
    job_skill_count: 0,
  })

  assert.equal(summary.hasMatchScore, false)
  assert.equal(summary.formattedMatchScore, 'N/A')
  assert.deepEqual(buildAlignmentPieData(summary), [])
  assert.deepEqual(buildCategoryDistributionData(summary), [
    { category: 'Programming Languages', shortCategory: 'Languages', resumeCount: 1 },
    { category: 'DevOps', shortCategory: 'DevOps', resumeCount: 1 },
  ])
  assert.deepEqual(buildImprovementAreas(summary), [])
})

test('completely empty result produces empty chart data and insights without errors', () => {
  const summary = buildDashboardSummary({
    skills: {},
    skill_count: 0,
    match_score: null,
    matched_skills: {},
    missing_skills: {},
    matched_skill_count: 0,
    missing_skill_count: 0,
    job_skills: {},
    job_skill_count: 0,
  })

  assert.equal(summary.skillCount, 0)
  assert.equal(summary.recommendationModel, 'rule-based-v1')
  assert.equal(summary.formattedMatchScore, 'N/A')
  assert.deepEqual(buildAlignmentPieData(summary), [])
  assert.deepEqual(buildCategoryDistributionData(summary), [])
  assert.deepEqual(buildResumeStrengths(summary), {
    topCategories: [],
    matchedHighlights: [],
    additionalSkills: [],
  })
  assert.deepEqual(buildImprovementAreas(summary), [])
})

test('flattenSkillSummary previews grouped skills and counts remaining items', () => {
  const result = flattenSkillSummary(
    {
      'Programming Languages': ['Python', 'TypeScript'],
      Databases: ['PostgreSQL', 'Redis'],
      DevOps: ['Docker', 'Kubernetes'],
    },
    4
  )

  assert.equal(result.total, 6)
  assert.deepEqual(result.preview, ['Python', 'TypeScript', 'PostgreSQL', 'Redis'])
  assert.equal(result.remaining, 2)
})

test('formatAnalysisTimestamp formats ISO dates and handles invalid inputs', () => {
  assert.equal(formatAnalysisTimestamp(null), 'Unknown date')
  assert.equal(formatAnalysisTimestamp('not-a-date'), 'Unknown date')
  const formatted = formatAnalysisTimestamp('2026-12-05T14:00:00Z')
  assert.match(formatted, /2026/)
})
