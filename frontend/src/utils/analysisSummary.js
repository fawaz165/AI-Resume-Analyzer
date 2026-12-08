const SHORT_CATEGORY_LABELS = {
  'Programming Languages': 'Languages',
  'Frameworks & Libraries': 'Frameworks',
  'AI & Machine Learning': 'AI / ML',
  Databases: 'Databases',
  Cloud: 'Cloud',
  DevOps: 'DevOps',
  Networking: 'Networking',
}

// Exact-match scores built from fewer recognized job skills than this are flagged as low-confidence.
export const LOW_COVERAGE_THRESHOLD = 3

export function getNonEmptyCategories(grouped) {
  if (!grouped || typeof grouped !== 'object') return []
  return Object.entries(grouped).filter(([, items]) => Array.isArray(items) && items.length > 0)
}

export function countGroupedSkills(categories) {
  return categories.reduce((sum, [, items]) => sum + items.length, 0)
}

export function formatMatchScore(score) {
  if (typeof score !== 'number' || Number.isNaN(score)) return 'N/A'
  return Number.isInteger(score) ? `${score}%` : `${score.toFixed(1)}%`
}

export function shortenCategoryLabel(category) {
  return SHORT_CATEGORY_LABELS[category] || category
}

export function formatAnalysisTimestamp(value) {
  if (!value) return 'Unknown date'
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return 'Unknown date'
  return new Intl.DateTimeFormat('en-US', {
    dateStyle: 'medium',
    timeStyle: 'short',
  }).format(date)
}

export function flattenSkillSummary(groupedSkills, maxPreview = 4) {
  const categories = getNonEmptyCategories(groupedSkills)
  const items = categories.flatMap(([, skills]) => skills)
  const unique = Array.from(new Set(items))
  const preview = unique.slice(0, Math.max(0, maxPreview))
  return {
    total: unique.length,
    preview,
    remaining: Math.max(0, unique.length - preview.length),
  }
}

export function buildDashboardSummary(parsedResume) {
  const skillCategories = getNonEmptyCategories(parsedResume?.skills)
  const matchedCategories = getNonEmptyCategories(parsedResume?.matched_skills)
  const missingCategories = getNonEmptyCategories(parsedResume?.missing_skills)
  const jobCategories = getNonEmptyCategories(parsedResume?.job_skills)

  const skillCount = typeof parsedResume?.skill_count === 'number'
    ? parsedResume.skill_count
    : countGroupedSkills(skillCategories)
  const matchedCount = typeof parsedResume?.matched_skill_count === 'number'
    ? parsedResume.matched_skill_count
    : countGroupedSkills(matchedCategories)
  const missingCount = typeof parsedResume?.missing_skill_count === 'number'
    ? parsedResume.missing_skill_count
    : countGroupedSkills(missingCategories)
  const jobSkillCount = typeof parsedResume?.job_skill_count === 'number'
    ? parsedResume.job_skill_count
    : matchedCount + missingCount

  const hasMatchScore = typeof parsedResume?.match_score === 'number' && !Number.isNaN(parsedResume.match_score)
  const matchScore = hasMatchScore ? Math.max(0, Math.min(100, parsedResume.match_score)) : null

  const hasSemanticScore = typeof parsedResume?.semantic_score === 'number' && !Number.isNaN(parsedResume.semantic_score)
  const semanticScore = hasSemanticScore ? Math.max(0, Math.min(100, parsedResume.semantic_score)) : null

  const hasOverallScore = typeof parsedResume?.overall_score === 'number' && !Number.isNaN(parsedResume.overall_score)
  const overallScore = hasOverallScore ? Math.max(0, Math.min(100, parsedResume.overall_score)) : null

  const relatedSkills = parsedResume?.related_skills && typeof parsedResume.related_skills === 'object'
    ? Object.fromEntries(
        Object.entries(parsedResume.related_skills).filter(([, items]) => Array.isArray(items) && items.length > 0)
      )
    : {}
  const extractionWarnings = Array.isArray(parsedResume?.extraction_warnings)
    ? parsedResume.extraction_warnings.filter((item) => typeof item === 'string' && item.trim())
    : []

  const recommendations = Array.isArray(parsedResume?.recommendations)
    ? parsedResume.recommendations.filter((item) => typeof item === 'string' && item.trim())
    : []
  const recommendationsAvailable = Boolean(parsedResume?.recommendations_available) && recommendations.length > 0
  const requirements = buildRequirementsView(parsedResume?.requirements)

  return {
    requirements,
    scopeNote: describeScoreScope(requirements, hasMatchScore ? matchScore : null),
    skillCategories,
    matchedCategories,
    missingCategories,
    jobCategories,
    skillCount,
    matchedCount,
    missingCount,
    jobSkillCount,
    coverage: describeMatchCoverage(matchedCount, jobSkillCount),
    relatedSkills,
    relatedCount: Object.keys(relatedSkills).length,
    extractionWarnings,
    ocrUsed: Boolean(parsedResume?.ocr_used),
    hasMatchScore,
    matchScore,
    formattedMatchScore: formatMatchScore(matchScore),
    hasSemanticScore,
    semanticScore,
    formattedSemanticScore: formatMatchScore(semanticScore),
    semanticStatus: parsedResume?.semantic_status || (hasSemanticScore ? 'available' : 'unavailable'),
    hasOverallScore,
    overallScore,
    formattedOverallScore: formatMatchScore(overallScore),
    recommendations,
    recommendationsAvailable,
    recommendationsStatus: parsedResume?.recommendations_status || (recommendationsAvailable ? 'available' : 'unavailable'),
    recommendationsMessage: parsedResume?.recommendations_message || null,
    recommendationModel: parsedResume?.recommendation_model || 'deepseek-r1:1.5b',
  }
}

export function buildAlignmentPieData(summary) {
  if (!summary.hasMatchScore || summary.jobSkillCount === 0) return []
  return [
    { name: 'Matched', value: summary.matchedCount, color: '#47b086' },
    { name: 'Missing', value: summary.missingCount, color: '#e69b45' },
  ].filter((item) => item.value > 0)
}

export function buildCategoryDistributionData(summary) {
  if (summary.hasMatchScore && summary.jobSkillCount > 0) {
    const matchedMap = Object.fromEntries(summary.matchedCategories)
    const missingMap = Object.fromEntries(summary.missingCategories)
    const categoryOrder = summary.jobCategories.length > 0
      ? summary.jobCategories.map(([category]) => category)
      : Array.from(new Set([
          ...summary.matchedCategories.map(([c]) => c),
          ...summary.missingCategories.map(([c]) => c),
        ]))

    return categoryOrder.map((category) => {
      const matched = matchedMap[category]?.length ?? 0
      const missing = missingMap[category]?.length ?? 0
      return {
        category,
        shortCategory: shortenCategoryLabel(category),
        matched,
        missing,
        required: matched + missing,
      }
    })
  }

  return summary.skillCategories.map(([category, items]) => ({
    category,
    shortCategory: shortenCategoryLabel(category),
    resumeCount: items.length,
  }))
}

export function buildResumeStrengths(summary) {
  const { skillCategories, matchedCategories, jobCategories, skillCount, matchedCount } = summary
  if (skillCount === 0) {
    return {
      topCategories: [],
      matchedHighlights: [],
      additionalSkills: [],
    }
  }

  const topCategories = [...skillCategories]
    .sort((a, b) => b[1].length - a[1].length)
    .slice(0, 3)
    .map(([category, items]) => ({
      category,
      count: items.length,
      skills: items,
    }))

  const matchedHighlights = matchedCount > 0
    ? matchedCategories.map(([category, items]) => ({
        category,
        count: items.length,
        skills: items,
      }))
    : []

  const jobSkillLookup = new Set(
    jobCategories.flatMap(([, items]) => items.map((skill) => skill.toLowerCase()))
  )

  const additionalSkills = jobSkillLookup.size > 0
    ? skillCategories.flatMap(([, items]) =>
        items.filter((skill) => !jobSkillLookup.has(skill.toLowerCase()))
      )
    : []

  return {
    topCategories,
    matchedHighlights,
    additionalSkills,
  }
}

export function buildImprovementAreas(summary) {
  if (!summary.hasMatchScore || summary.missingCount === 0) return []

  const jobMap = Object.fromEntries(summary.jobCategories)
  return [...summary.missingCategories]
    .sort((a, b) => b[1].length - a[1].length)
    .map(([category, items]) => ({
      category,
      missingCount: items.length,
      requiredCount: jobMap[category]?.length ?? items.length,
      skills: items,
    }))
}

/**
 * Describe exact-match coverage with an explicit numerator and denominator, and flag scores that rest on
 * very few recognized job skills (e.g. 100% from 2 of 2 skills).
 */
export function describeMatchCoverage(matched, total) {
  const safeMatched = Number.isFinite(matched) ? Math.max(0, matched) : 0
  const safeTotal = Number.isFinite(total) ? Math.max(0, total) : 0
  const lowConfidence = safeTotal > 0 && safeTotal < LOW_COVERAGE_THRESHOLD
  return {
    matched: safeMatched,
    total: safeTotal,
    label: safeTotal > 0
      ? `${safeMatched} of ${safeTotal} recognized job ${safeTotal === 1 ? 'skill' : 'skills'}`
      : 'No recognized job skills',
    shortLabel: safeTotal > 0 ? `${safeMatched}/${safeTotal}` : '0/0',
    lowConfidence,
    warning: lowConfidence
      ? `Based on only ${safeTotal} recognized job ${safeTotal === 1 ? 'skill' : 'skills'}; treat this score as a rough signal.`
      : null,
  }
}

const REQUIREMENT_KIND_LABELS = {
  skill: 'Skill',
  experience: 'Experience',
  portfolio: 'Portfolio',
  education: 'Education',
  domain: 'Domain',
  soft_skill: 'Soft skill',
}
const REQUIREMENT_STATUS_LABELS = { met: 'Met', missing: 'Missing', unverified: "Can't verify" }
const ASSESSMENT_LABELS = {
  comprehensive: 'Comprehensive',
  partial: 'Partial assessment',
  limited: 'Limited assessment',
  none: 'Not assessed',
}

function countStatuses(items) {
  return {
    total: items.length,
    met: items.filter((item) => item.status === 'met').length,
    missing: items.filter((item) => item.status === 'missing').length,
    unverified: items.filter((item) => item.status === 'unverified').length,
  }
}

/**
 * Shape the API's `requirements` object (job-description requirements with priority and status) for display.
 * Older history records have no requirements; `available` is then false and callers fall back to skills only.
 */
export function buildRequirementsView(requirements) {
  const rawItems = Array.isArray(requirements?.items) ? requirements.items : []
  const normalizePriority = (value) => {
    if (value === 'nice_to_have') return 'nice_to_have'
    if (value === 'unspecified') return 'unspecified'
    return 'mandatory'
  }
  const items = rawItems
    .filter((item) => item && typeof item.label === 'string' && item.label.trim())
    .map((item) => ({
      label: item.label,
      kind: item.kind,
      kindLabel: REQUIREMENT_KIND_LABELS[item.kind] || 'Requirement',
      priority: normalizePriority(item.priority),
      status: REQUIREMENT_STATUS_LABELS[item.status] ? item.status : 'missing',
      statusLabel: REQUIREMENT_STATUS_LABELS[item.status] || 'Missing',
      evidence: Array.isArray(item.evidence) ? item.evidence.filter(Boolean) : [],
      note: typeof item.note === 'string' && item.note ? item.note : null,
    }))
  const mandatory = items.filter((item) => item.priority === 'mandatory')
  const niceToHave = items.filter((item) => item.priority === 'nice_to_have')
  const unspecified = items.filter((item) => item.priority === 'unspecified')
  const totals = countStatuses(items)
  const unrecognizedLines = Array.isArray(requirements?.unrecognized_lines)
    ? requirements.unrecognized_lines.filter((line) => typeof line === 'string' && line.trim())
    : []
  const lineCount = Number.isFinite(requirements?.line_count) ? requirements.line_count : 0
  const recognizedLineCount = Number.isFinite(requirements?.recognized_line_count)
    ? requirements.recognized_line_count
    : Math.max(0, lineCount - unrecognizedLines.length)
  const assessment = ASSESSMENT_LABELS[requirements?.assessment] ? requirements.assessment : 'none'
  const available = Boolean(requirements) && (items.length > 0 || lineCount > 0 || assessment !== 'none')

  return {
    available,
    assessment,
    assessmentLabel: ASSESSMENT_LABELS[assessment],
    assessmentMessage: typeof requirements?.assessment_message === 'string' ? requirements.assessment_message : null,
    isComprehensive: assessment === 'comprehensive',
    mandatory: { items: mandatory, counts: countStatuses(mandatory) },
    niceToHave: { items: niceToHave, counts: countStatuses(niceToHave) },
    unspecified: { items: unspecified, counts: countStatuses(unspecified) },
    totals,
    totalLabel: `${totals.total} ${totals.total === 1 ? 'requirement' : 'requirements'} checked (${totals.met} met · ${totals.missing} missing${totals.unverified ? ` · ${totals.unverified} can't verify` : ''})`,
    unrecognizedLines,
    lineCount,
    recognizedLineCount,
    lineLabel: lineCount > 0
      ? `${recognizedLineCount} of ${lineCount} requirement ${lineCount === 1 ? 'line' : 'lines'} recognized`
      : 'No requirement lines found',
  }
}

/**
 * A score is only as complete as the requirements behind it. When the job description was not fully
 * recognized, say so; a 100% exact match then means "all recognized skills", not "fully aligned".
 */
export function describeScoreScope(requirementsView, matchScore) {
  if (!requirementsView?.available || requirementsView.isComprehensive) return null
  const prefix = matchScore === 100
    ? '100% covers only the recognized job skills, not the whole job description. '
    : ''
  return `${prefix}${requirementsView.assessmentMessage || requirementsView.assessmentLabel}`
}

function listPreview(labels, max = 4) {
  return labels.slice(0, max).join(', ') + (labels.length > max ? `, +${labels.length - max} more` : '')
}

/** Card 04 insights built from must-have / nice-to-have requirements, when the API provided them. */
function buildRequirementInsights(summary) {
  const { mandatory, niceToHave } = summary.requirements
  const insights = []
  const missingMust = mandatory.items.filter((item) => item.status === 'missing')
  const unverifiedMust = mandatory.items.filter((item) => item.status === 'unverified')
  const missingNice = niceToHave.items.filter((item) => item.status === 'missing')

  if (missingMust.length > 0) {
    insights.push({
      kind: 'gap',
      label: 'Biggest must-have gaps',
      text: `${missingMust.length} of ${mandatory.counts.total} must-have requirements are missing: ${listPreview(missingMust.map((i) => i.label))}.`,
    })
  } else if (mandatory.counts.total > 0) {
    insights.push({
      kind: 'gap',
      label: 'Must-have requirements',
      text: `None missing: ${mandatory.counts.met} of ${mandatory.counts.total} recognized must-haves are met`
        + (unverifiedMust.length ? `; ${unverifiedMust.length} cannot be verified from the resume.` : '.'),
    })
  }

  const met = mandatory.items.filter((item) => item.status === 'met')
  if (met.length > 0) {
    insights.push({
      kind: 'strength',
      label: 'Must-haves you already show',
      text: `${listPreview(met.map((i) => i.label), 5)} (${met.length} of ${mandatory.counts.total}).`,
    })
  }

  const relatedEntries = Object.entries(summary.relatedSkills || {})
  if (relatedEntries.length > 0) {
    const [missing, evidence] = relatedEntries[0]
    insights.push({
      kind: 'related',
      label: 'Related evidence',
      text: `Your ${evidence.join(', ')} work is related to the missing ${missing} requirement. Describe that connection explicitly; it is not counted as an exact match.`,
    })
  }

  if (unverifiedMust.length > 0) {
    insights.push({
      kind: 'unverified',
      label: "Can't verify from your resume",
      text: `${listPreview(unverifiedMust.map((i) => i.label))}. If you have this, add concrete evidence (dates, examples, results) so it can be seen.`,
    })
  }

  // Next step: the first missing must-have that has no related evidence; otherwise a nice-to-have.
  const nextTarget = [...missingMust, ...missingNice].find((item) => item.kind !== 'skill' || !summary.relatedSkills?.[item.label])
  if (nextTarget) {
    const text = nextTarget.kind === 'portfolio'
      ? 'Build a portfolio with two or three case studies from projects already on your resume, showing your process and outcomes.'
      : nextTarget.kind === 'skill'
        ? `Learn ${nextTarget.label} through a small hands-on project, then add it to your resume once you can show real work.`
        : `Close the "${nextTarget.label}" gap with real work before claiming it on your resume.`
    insights.push({ kind: 'next', label: nextTarget.priority === 'mandatory' ? 'Suggested next step' : 'Next step (nice-to-have)', text })
  }

  if (!summary.requirements.isComprehensive) {
    insights.push({
      kind: 'coverage',
      label: summary.requirements.assessmentLabel,
      text: summary.requirements.assessmentMessage || summary.requirements.lineLabel,
    })
  }
  return insights
}

/**
 * Card 04: decision-oriented insights (biggest gap, strongest area, related evidence, next step).
 * Deliberately does not restate the overall score formula, which Card 01 already shows.
 */
export function buildCareerInsights(summary) {
  if (summary.requirements?.available && summary.requirements.mandatory.counts.total + summary.requirements.niceToHave.counts.total > 0) {
    return buildRequirementInsights(summary)
  }
  const insights = []

  if (summary.hasMatchScore && summary.missingCount > 0) {
    // Most missing skills first; on ties prefer gaps with no related resume evidence (the truly uncovered ones).
    const uncovered = ([, items]) => items.filter((skill) => !summary.relatedSkills?.[skill]).length
    const topGap = [...summary.missingCategories].sort((a, b) => b[1].length - a[1].length || uncovered(b) - uncovered(a))[0]
    insights.push({
      kind: 'gap',
      label: 'Biggest skill gap',
      text: `${topGap[0]}: ${topGap[1].join(', ')} (${topGap[1].length} of ${summary.missingCount} missing ${summary.missingCount === 1 ? 'skill' : 'skills'}).`,
    })
  } else if (summary.hasMatchScore && summary.jobSkillCount > 0) {
    insights.push({
      kind: 'gap',
      label: 'Biggest skill gap',
      text: `None: all ${summary.jobSkillCount} recognized job ${summary.jobSkillCount === 1 ? 'skill appears' : 'skills appear'} in your resume.`,
    })
  }

  if (summary.matchedCount > 0) {
    const jobMap = Object.fromEntries(summary.jobCategories)
    const strongest = [...summary.matchedCategories].sort((a, b) => {
      const coverageA = a[1].length / (jobMap[a[0]]?.length || a[1].length)
      const coverageB = b[1].length / (jobMap[b[0]]?.length || b[1].length)
      return b[1].length - a[1].length || coverageB - coverageA
    })[0]
    const required = jobMap[strongest[0]]?.length ?? strongest[1].length
    insights.push({
      kind: 'strength',
      label: 'Strongest area for this role',
      text: `${strongest[0]}: ${strongest[1].join(', ')} (${strongest[1].length} of ${required} required in this category).`,
    })
  } else if (summary.skillCount > 0) {
    const broadest = [...summary.skillCategories].sort((a, b) => b[1].length - a[1].length)[0]
    insights.push({
      kind: 'strength',
      label: 'Strongest resume area',
      text: `${broadest[0]} (${broadest[1].length} ${broadest[1].length === 1 ? 'skill' : 'skills'}: ${broadest[1].join(', ')}), though none of it is a recognized requirement of this job.`,
    })
  }

  const relatedEntries = Object.entries(summary.relatedSkills || {})
  if (relatedEntries.length > 0) {
    const [missing, evidence] = relatedEntries[0]
    insights.push({
      kind: 'related',
      label: 'Related evidence',
      text: `Your ${evidence.join(', ')} work is related to the missing ${missing} requirement. Describe that connection explicitly; it is not counted as an exact match.`
        + (relatedEntries.length > 1 ? ` ${relatedEntries.length - 1} more missing ${relatedEntries.length - 1 === 1 ? 'skill has' : 'skills have'} related evidence.` : ''),
    })
  }

  if (summary.coverage?.lowConfidence) {
    insights.push({ kind: 'coverage', label: 'Low-confidence score', text: summary.coverage.warning })
  } else if (summary.hasMatchScore === false && summary.skillCount > 0) {
    insights.push({
      kind: 'coverage',
      label: 'No exact comparison',
      text: 'The job description contains no recognized technical skills, so only semantic similarity is available.',
    })
  }

  if (summary.hasMatchScore && summary.missingCount > 0) {
    const firstMissing = summary.missingCategories.flatMap(([, items]) => items)
      .find((skill) => !summary.relatedSkills?.[skill])
    if (firstMissing) {
      insights.push({
        kind: 'next',
        label: 'Suggested next step',
        text: `Learn ${firstMissing} through a small hands-on project, then add it to your resume once you can show real work.`,
      })
    }
  }

  const strengths = buildResumeStrengths(summary)
  if (strengths.additionalSkills.length > 0) {
    insights.push({
      kind: 'extra',
      label: 'Beyond the job description',
      text: `${strengths.additionalSkills.length} more resume ${strengths.additionalSkills.length === 1 ? 'skill' : 'skills'} (${strengths.additionalSkills.slice(0, 5).join(', ')}${strengths.additionalSkills.length > 5 ? ', ...' : ''}) may still help in interviews.`,
    })
  }

  return insights
}

const EMAIL_PATTERN = /[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}/g
// Optional +country code, then digit groups separated by spaces, dots, dashes or parentheses (10-15 digits).
// Slashes are not separators, so dates like 01/2020 are kept; year ranges have too few digits to match.
const PHONE_PATTERN = /(?<![\w/])(?:\(?\+\d{1,3}\)?[\s.-]?)?(?:\(?\d{2,5}\)?[\s.-]?){2,5}\d{2,5}(?![\w/])/g

/** Mask email addresses and phone numbers in display text. Returns the masked text and how many were masked. */
export function redactContactInfo(text) {
  if (typeof text !== 'string' || !text) return { text: '', count: 0 }
  let count = 0
  const withoutEmails = text.replace(EMAIL_PATTERN, () => { count += 1; return '[email hidden]' })
  const masked = withoutEmails.replace(PHONE_PATTERN, (match) => {
    const digits = (match.match(/\d/g) || []).length
    if (digits < 10 || digits > 15) return match
    count += 1
    return '[phone hidden]'
  })
  return { text: masked, count }
}

/** Shape /api/history/insights data for the Career Insights page. */
export function buildCareerInsightsView(data) {
  const total = typeof data?.total_analyses === 'number' ? data.total_analyses : 0
  const averages = data?.averages || {}
  const pick = (key) => ({
    value: typeof averages[key]?.value === 'number' ? averages[key].value : null,
    count: averages[key]?.count ?? 0,
  })
  const trend = Array.isArray(data?.trend)
    ? data.trend.map((point, index) => ({
        index: index + 1,
        label: formatAnalysisTimestamp(point.created_at),
        overall: typeof point.overall_score === 'number' ? point.overall_score : null,
        exact: typeof point.match_score === 'number' ? point.match_score : null,
        semantic: typeof point.semantic_score === 'number' ? point.semantic_score : null,
        coverage: describeMatchCoverage(point.matched_skill_count, point.job_skill_count),
      }))
    : []
  const categories = Array.isArray(data?.categories) ? data.categories : []
  const pooled = data?.pooled_coverage || { matched: 0, required: 0, percent: null }

  return {
    total,
    isEmpty: total === 0,
    averages: { overall: pick('overall_score'), exact: pick('match_score'), semantic: pick('semantic_score') },
    pooled,
    pooledLabel: pooled.required > 0 ? `${pooled.matched} of ${pooled.required} recognized job skills` : 'No recognized job skills yet',
    strongest: categories.filter((c) => typeof c.coverage === 'number').slice(0, 5),
    resumeOnly: categories.filter((c) => c.coverage === null && c.resume_analyses > 0),
    recurringGaps: (Array.isArray(data?.recurring_missing_skills) ? data.recurring_missing_skills : []).filter((g) => g.count > 0),
    trend,
    hasTrend: trend.filter((p) => p.overall !== null || p.exact !== null || p.semantic !== null).length >= 2,
    lowCoverageCount: data?.low_coverage_analyses ?? 0,
    lowCoverageThreshold: data?.low_coverage_threshold ?? LOW_COVERAGE_THRESHOLD,
  }
}
