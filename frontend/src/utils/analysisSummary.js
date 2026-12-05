const SHORT_CATEGORY_LABELS = {
  'Programming Languages': 'Languages',
  'Frameworks & Libraries': 'Frameworks',
  'AI & Machine Learning': 'AI / ML',
  Databases: 'Databases',
  Cloud: 'Cloud',
  DevOps: 'DevOps',
  Networking: 'Networking',
}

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

  const recommendations = Array.isArray(parsedResume?.recommendations)
    ? parsedResume.recommendations.filter((item) => typeof item === 'string' && item.trim())
    : []
  const recommendationsAvailable = Boolean(parsedResume?.recommendations_available) && recommendations.length > 0

  return {
    skillCategories,
    matchedCategories,
    missingCategories,
    jobCategories,
    skillCount,
    matchedCount,
    missingCount,
    jobSkillCount,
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

export function buildCareerInsights(summary) {
  const insights = []

  if (summary.hasOverallScore) {
    insights.push(
      `Combined alignment is ${summary.formattedOverallScore} (40% exact skill match at ${summary.formattedMatchScore}, 60% semantic similarity at ${summary.formattedSemanticScore}).`
    )
  } else if (summary.hasMatchScore) {
    insights.push(
      `Exact skill match is ${summary.formattedMatchScore} (${summary.matchedCount} of ${summary.jobSkillCount} recognized job skills matched); overall score is unavailable without semantic similarity.`
    )
  } else if (summary.hasSemanticScore) {
    insights.push(
      `Semantic text similarity is ${summary.formattedSemanticScore}; overall weighted score is unavailable because no recognized technical skills were found in the job description.`
    )
  }

  if (summary.skillCount > 0) {
    const strongest = [...summary.skillCategories].sort((a, b) => b[1].length - a[1].length)[0]
    if (strongest) {
      insights.push(
        `Broadest detected resume category is ${strongest[0]} (${strongest[1].length} ${strongest[1].length === 1 ? 'skill' : 'skills'}: ${strongest[1].join(', ')}).`
      )
    }
  }

  if (summary.hasMatchScore) {
    if (summary.missingCount > 0) {
      const topGap = [...summary.missingCategories].sort((a, b) => b[1].length - a[1].length)[0]
      if (topGap) {
        insights.push(
          `Largest skill gap is in ${topGap[0]} (${topGap[1].length} missing: ${topGap[1].join(', ')}).`
        )
      }
    } else if (summary.jobSkillCount > 0) {
      insights.push(
        `All ${summary.jobSkillCount} recognized job-description technical skills appear in your resume.`
      )
    }
  }

  const strengths = buildResumeStrengths(summary)
  if (strengths.additionalSkills.length > 0) {
    insights.push(
      `Detected ${strengths.additionalSkills.length} additional resume ${strengths.additionalSkills.length === 1 ? 'skill' : 'skills'} beyond the job description (${strengths.additionalSkills.slice(0, 5).join(', ')}${strengths.additionalSkills.length > 5 ? ', ...' : ''}).`
    )
  }

  return insights
}
