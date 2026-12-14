"""Deterministic rule-based recommendation engine grounded in resume and job analysis."""
from dataclasses import dataclass, field
from typing import Iterable

from app.services.related_skills import find_related_evidence
from app.services.requirement_extractor import evaluate_requirements, requirement_gaps
from app.services.skill_extractor import extract_skills

RECOMMENDATION_ENGINE_NAME = "rule-based-v1"
MAX_RECOMMENDATIONS = 3


@dataclass(frozen=True)
class RecommendationResult:
    """Structured recommendations returned by the rule-based recommendation engine."""

    recommendations: list[str] = field(default_factory=list)
    available: bool = False
    status: str = "skipped"
    message: str | None = None
    model: str = RECOMMENDATION_ENGINE_NAME


def flatten_skills(skills: dict[str, list[str]] | Iterable[str] | None) -> list[str]:
    """Normalize a category-grouped skill dictionary or flat iterable into a unique list."""
    if not skills:
        return []

    seen: set[str] = set()
    flattened: list[str] = []

    if isinstance(skills, dict):
        values = [item for items in skills.values() if isinstance(items, (list, tuple, set)) for item in items]
    else:
        values = list(skills)

    for item in values:
        name = str(item).strip()
        if not name:
            continue
        key = name.casefold()
        if key in seen:
            continue
        seen.add(key)
        flattened.append(name)

    return flattened


def format_skills_by_category(skills: dict[str, list[str]] | Iterable[str] | None) -> str:
    """Format categorized or flat skills cleanly as readable category lines."""
    if not skills:
        return "None detected"

    if isinstance(skills, dict):
        lines = [
            f"- {category}: {', '.join(items)}"
            for category, items in skills.items()
            if items
        ]
        return "\n".join(lines) if lines else "None detected"

    flat = flatten_skills(skills)
    return ", ".join(flat) if flat else "None detected"


def _join_labels(items: list[str], limit: int = 3) -> str:
    selected = [item for item in items if item][:limit]
    if not selected:
        return ""
    if len(selected) == 1:
        return selected[0]
    if len(selected) == 2:
        return f"{selected[0]} and {selected[1]}"
    return f"{', '.join(selected[:-1])}, and {selected[-1]}"


def _sanitize_role_label(role_title: str | None) -> str:
    """Keep role labels clean and avoid copying arbitrary JD phrases or identifiers."""
    if not role_title:
        return "target role"
    cleaned = role_title.strip()
    if (
        cleaned.casefold().startswith(("for ", "at ", "in ", "on ", "with ", "to "))
        or "_" in cleaned
        or any(ch.isdigit() for ch in cleaned)
        or len(cleaned) > 40
    ):
        return "target role"
    return cleaned


def _pick_priority_missing_skills(
    missing_flat: list[str],
    related: dict[str, list[str]],
    gaps: dict[str, list[str]],
) -> list[str]:
    """Order missing skills so mandatory and uncovered gaps come first."""
    if not missing_flat:
        return []
    mandatory = {label.casefold() for label in gaps.get("missing_mandatory", [])}
    return sorted(
        missing_flat,
        key=lambda skill: (
            bool(mandatory) and skill.casefold() not in mandatory,
            bool(related.get(skill)),
        ),
    )


def _derive_context_if_needed(
    resume_text: str,
    job_description: str,
    matched_skills: dict[str, list[str]] | Iterable[str] | None,
    missing_skills: dict[str, list[str]] | Iterable[str] | None,
    related_skills: dict[str, list[str]] | None,
    requirements: dict | None,
) -> tuple[list[str], list[str], list[str], dict[str, list[str]], dict]:
    resume_extracted = extract_skills(resume_text)
    resume_flat = flatten_skills(resume_extracted.skills)

    if matched_skills is None and missing_skills is None:
        job_extracted = extract_skills(job_description)
        resume_lookup = {skill.casefold() for skill in resume_flat}
        matched_dict: dict[str, list[str]] = {}
        missing_dict: dict[str, list[str]] = {}
        for category, required_items in job_extracted.skills.items():
            matched_items = [s for s in required_items if s.casefold() in resume_lookup]
            missing_items = [s for s in required_items if s.casefold() not in resume_lookup]
            if matched_items:
                matched_dict[category] = matched_items
            if missing_items:
                missing_dict[category] = missing_items
        resolved_matched = flatten_skills(matched_dict)
        resolved_missing = flatten_skills(missing_dict)
        resolved_related = (
            related_skills
            if related_skills is not None
            else find_related_evidence(missing_dict, resume_extracted.skills)
        )
    else:
        resolved_matched = flatten_skills(matched_skills)
        resolved_missing = flatten_skills(missing_skills)
        resolved_related = related_skills or {}

    resolved_requirements = (
        requirements
        if requirements is not None
        else evaluate_requirements(job_description, resume_text, resume_extracted.skills)
    )
    return resume_flat, resolved_matched, resolved_missing, resolved_related, resolved_requirements


def generate_recommendations(
    resume_text: str | None,
    job_description: str | None,
    matched_skills: dict[str, list[str]] | Iterable[str] | None = None,
    missing_skills: dict[str, list[str]] | Iterable[str] | None = None,
    match_score: float | None = None,
    semantic_score: float | None = None,
    overall_score: float | None = None,
    related_skills: dict[str, list[str]] | None = None,
    requirements: dict | None = None,
) -> RecommendationResult:
    """Generate deterministic, grounded recommendations from resume and job matching results."""
    del overall_score  # Overall alignment is derived from match_score and semantic_score.

    if not resume_text or not resume_text.strip() or not job_description or not job_description.strip():
        return RecommendationResult(
            recommendations=[],
            available=False,
            status="skipped",
            message="Provide both a resume and a job description to generate recommendations.",
            model=RECOMMENDATION_ENGINE_NAME,
        )

    resume_flat, matched_flat, missing_flat, related, resolved_requirements = _derive_context_if_needed(
        resume_text=resume_text,
        job_description=job_description,
        matched_skills=matched_skills,
        missing_skills=missing_skills,
        related_skills=related_skills,
        requirements=requirements,
    )

    gaps = requirement_gaps(resolved_requirements)
    role_title = (resolved_requirements or {}).get("role_title")
    role_label = _sanitize_role_label(role_title)
    design_role = (resolved_requirements or {}).get("role_family") == "design"
    missing_mandatory = gaps.get("missing_mandatory", [])
    missing_nice = gaps.get("missing_nice_to_have", [])
    unverified_mandatory = gaps.get("unverified_mandatory", [])

    recommendations: list[str] = []
    covered_topics: set[str] = set()

    def add_recommendation(text: str, topic: str | None = None) -> None:
        cleaned = text.strip()
        if not cleaned or cleaned in recommendations:
            return
        if len(recommendations) >= MAX_RECOMMENDATIONS:
            return
        recommendations.append(cleaned)
        if topic:
            covered_topics.add(topic.casefold())

    # 1. Address highest-priority missing skill or portfolio gaps without claiming unshown experience.
    prioritized_missing = _pick_priority_missing_skills(missing_flat, related, gaps)
    portfolio_missing = "Portfolio" in missing_mandatory or "Portfolio" in missing_nice
    uncovered_missing = [skill for skill in prioritized_missing if not related.get(skill)]

    if portfolio_missing and (design_role or not uncovered_missing):
        if design_role:
            add_recommendation(
                "Build a design portfolio featuring two or three case studies that walk through your user research, wireframes, prototypes, and testing decisions.",
                topic="portfolio",
            )
        else:
            add_recommendation(
                "Build a project portfolio with two or three focused case studies documenting architecture choices, implementation details, and outcomes.",
                topic="portfolio",
            )

    if uncovered_missing:
        primary_gap = uncovered_missing[0]
        extra_gaps = [s for s in uncovered_missing[1:3] if s != primary_gap]
        if extra_gaps:
            add_recommendation(
                f"Learn {primary_gap} through a small hands-on project and document the setup on your resume before targeting {_join_labels(extra_gaps)} next.",
                topic=primary_gap,
            )
        else:
            add_recommendation(
                f"Learn {primary_gap} by building a small, concrete project so you can demonstrate practical experience before applying.",
                topic=primary_gap,
            )

    # 2. Frame adjacent/related resume evidence honestly where an exact required skill is missing.
    for missing_skill, evidence in related.items():
        if evidence and missing_skill.casefold() not in covered_topics:
            evidence_text = _join_labels(list(evidence), limit=2)
            add_recommendation(
                f"Describe your {evidence_text} work explicitly in terms of transferable foundations for the missing {missing_skill} requirement without overstating direct proficiency.",
                topic=missing_skill,
            )
            break

    # 3. Highlight matched strengths with measurable impact or substantiate unverified requirements.
    if unverified_mandatory:
        unverified_text = _join_labels(unverified_mandatory, limit=2)
        add_recommendation(
            f"Add concrete dates, scope, or team outcomes to your experience bullets so requirements like {unverified_text} can be verified directly.",
            topic="unverified",
        )
    elif matched_flat:
        top_matched = _join_labels(matched_flat, limit=3)
        if match_score is not None and match_score >= 75:
            add_recommendation(
                f"Lead your resume summary and top bullets with your matching {top_matched} experience, pairing each project with measurable delivery or reliability outcomes.",
                topic="matched_strengths",
            )
        else:
            add_recommendation(
                f"Tailor your summary and project descriptions for the {role_label} by foregrounding your hands-on {top_matched} work.",
                topic="matched_strengths",
            )
    elif resume_flat:
        top_resume = _join_labels(resume_flat, limit=3)
        add_recommendation(
            f"Reframe your existing {top_resume} projects around the core responsibilities of the {role_label} using clear role-relevant terminology.",
            topic="resume_strengths",
        )

    # 4. Fill remaining slot with secondary gaps, portfolio, or semantic alignment improvements.
    if len(recommendations) < MAX_RECOMMENDATIONS and portfolio_missing and "portfolio" not in covered_topics:
        if design_role:
            add_recommendation(
                "Build a design portfolio featuring two or three case studies that walk through your user research, wireframes, prototypes, and testing decisions.",
                topic="portfolio",
            )
        else:
            add_recommendation(
                "Build a project portfolio with two or three focused case studies documenting architecture choices, implementation details, and outcomes.",
                topic="portfolio",
            )

    if len(recommendations) < MAX_RECOMMENDATIONS and semantic_score is not None and semantic_score < 60:
        add_recommendation(
            f"Align your experience wording more closely with the job description's workflow and domain terminology to strengthen overall context similarity (currently {semantic_score:.0f}%).",
            topic="semantic_alignment",
        )

    if len(recommendations) < MAX_RECOMMENDATIONS:
        remaining_nice = [
            item
            for item in missing_nice
            if item.casefold() not in covered_topics and item.casefold() != "portfolio"
        ]
        if remaining_nice:
            add_recommendation(
                f"Consider gaining familiarity with nice-to-have requirements such as {_join_labels(remaining_nice, limit=2)} to stand out beyond core qualifications.",
                topic="nice_to_have",
            )

    if len(recommendations) < MAX_RECOMMENDATIONS and matched_flat:
        if "matched_strengths" not in covered_topics:
            add_recommendation(
                f"Tailor your summary and project descriptions for the {role_label} by foregrounding your hands-on {_join_labels(matched_flat, limit=3)} work.",
                topic="matched_strengths",
            )
        elif len(matched_flat) > 1:
            add_recommendation(
                f"Quantify the scope and results of your {matched_flat[1]} work in your experience section using concrete metrics already supported by your resume.",
                topic="quantify_secondary",
            )

    if not recommendations:
        add_recommendation(
            f"Tailor your resume summary and top experience bullets to reflect the core responsibilities of the {role_label} with clear, verifiable outcomes.",
            topic="general_alignment",
        )

    status_note = None
    if not matched_flat and not missing_flat and not missing_mandatory and not missing_nice:
        status_note = (
            "Recommendations are based on general role alignment because no recognized technical skills or structured requirements were detected in the job description."
        )

    return RecommendationResult(
        recommendations=recommendations[:MAX_RECOMMENDATIONS],
        available=True,
        status="available",
        message=status_note,
        model=RECOMMENDATION_ENGINE_NAME,
    )
