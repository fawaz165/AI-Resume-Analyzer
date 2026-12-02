from dataclasses import dataclass

from app.services.skill_extractor import extract_skills


@dataclass(frozen=True)
class JobMatchResult:
    """Comparison of normalized resume skills against job-description requirements."""

    match_score: float | None
    matched_skills: dict[str, list[str]]
    missing_skills: dict[str, list[str]]
    matched_skill_count: int
    missing_skill_count: int
    job_skills: dict[str, list[str]]
    job_skill_count: int


def match_resume_to_job(
    resume_skills: dict[str, list[str]],
    job_description: str | None,
) -> JobMatchResult:
    """Extract job-description skills and compare them with normalized resume skills."""
    job_extracted = extract_skills(job_description)
    if job_extracted.skill_count == 0:
        return JobMatchResult(
            match_score=None,
            matched_skills={},
            missing_skills={},
            matched_skill_count=0,
            missing_skill_count=0,
            job_skills={},
            job_skill_count=0,
        )

    resume_skill_lookup = {
        skill.casefold()
        for category_skills in resume_skills.values()
        for skill in category_skills
    }

    matched_by_category: dict[str, list[str]] = {}
    missing_by_category: dict[str, list[str]] = {}
    matched_count = 0
    missing_count = 0

    for category, required_skills in job_extracted.skills.items():
        matched_items: list[str] = []
        missing_items: list[str] = []
        for skill in required_skills:
            if skill.casefold() in resume_skill_lookup:
                matched_items.append(skill)
                matched_count += 1
            else:
                missing_items.append(skill)
                missing_count += 1

        if matched_items:
            matched_by_category[category] = matched_items
        if missing_items:
            missing_by_category[category] = missing_items

    match_score = round((matched_count / job_extracted.skill_count) * 100, 1)

    return JobMatchResult(
        match_score=match_score,
        matched_skills=matched_by_category,
        missing_skills=missing_by_category,
        matched_skill_count=matched_count,
        missing_skill_count=missing_count,
        job_skills=job_extracted.skills,
        job_skill_count=job_extracted.skill_count,
    )
