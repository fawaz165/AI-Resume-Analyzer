"""Regression tests for role-aware requirements and rule-based recommendation grounding:

1. A generic developer portfolio counted as a product-design portfolio.
2. Recommendations stay relevant to the target role's missing skills and requirements.
3. Recommendations never refer to the job seeker by name or in the third person.
4. Recommendations are distinct, grounded, and bounded up to 3.
"""
from pathlib import Path

from app.services import recommendation_service as rs
from app.services.requirement_extractor import evaluate_requirements, extract_job_requirements
from app.services.skill_extractor import extract_skills

PRODUCT_DESIGNER_JD = (Path(__file__).parent / "fixtures" / "product_designer_jd.txt").read_text(encoding="utf-8")
BACKEND_JD = (
    "We are hiring a Backend Engineer to build our APIs.\n"
    "Requirements:\n- 3+ years of experience with Python and FastAPI\n- A portfolio or GitHub profile of shipped work\n"
)

# A developer resume like the one that exposed issue 1: it says "portfolio", but shows no design work.
DEVELOPER_RESUME = (
    "Jane Doe\n"
    "Full-stack developer. Portfolio: janedoe.dev\n"
    "Built REST APIs with Express.js and Node.js; React front ends; MongoDB; improved page load by 40%.\n"
    "Worked with designers and product managers to ship features."
)


def _requirements(resume: str, jd: str = PRODUCT_DESIGNER_JD) -> dict:
    return evaluate_requirements(jd, resume, extract_skills(resume).skills)


def _portfolio(requirements: dict) -> dict:
    return next(item for item in requirements["items"] if item["kind"] == "portfolio")


def _designer_generate(resume: str = DEVELOPER_RESUME):
    requirements = _requirements(resume)
    skills = extract_skills(resume).skills
    job = extract_skills(PRODUCT_DESIGNER_JD).skills
    resume_flat = {s.casefold() for items in skills.values() for s in items}
    matched = {c: [s for s in items if s.casefold() in resume_flat] for c, items in job.items()}
    missing = {c: [s for s in items if s.casefold() not in resume_flat] for c, items in job.items()}
    return rs.generate_recommendations(
        resume_text=resume,
        job_description=PRODUCT_DESIGNER_JD,
        matched_skills={c: v for c, v in matched.items() if v},
        missing_skills={c: v for c, v in missing.items() if v},
        requirements=requirements,
    )


# --------------------------------------------------------------------------- 1. design portfolio


def test_role_title_and_design_family_are_detected():
    extracted = extract_job_requirements(PRODUCT_DESIGNER_JD)
    assert extracted.role_title == "Product Designer"
    assert extracted.role_family == "design"
    backend = extract_job_requirements(BACKEND_JD)
    assert backend.role_title == "Backend Engineer"
    assert backend.role_family is None


def test_generic_developer_portfolio_does_not_meet_a_design_portfolio_requirement():
    requirements = _requirements(DEVELOPER_RESUME)
    portfolio = _portfolio(requirements)
    assert portfolio["status"] == "missing"
    assert "developer portfolio does not show product-design work" in portfolio["note"]
    assert requirements["role_family"] == "design"


def test_same_portfolio_still_counts_for_a_non_design_role():
    portfolio = _portfolio(_requirements(DEVELOPER_RESUME, BACKEND_JD))
    assert portfolio["status"] == "met"
    assert portfolio["evidence"] == ["Portfolio"]


def test_design_evidence_makes_a_portfolio_count_for_a_design_role():
    with_case_studies = DEVELOPER_RESUME.replace("Portfolio: janedoe.dev", "Portfolio: janedoe.dev (UX case studies)")
    assert _portfolio(_requirements(with_case_studies))["status"] == "met"
    behance = DEVELOPER_RESUME.replace("Portfolio: janedoe.dev", "Work: behance.net/janedoe")
    assert _portfolio(_requirements(behance))["status"] == "met"
    with_design_skills = DEVELOPER_RESUME + "\nDesigned flows in Figma and built clickable prototyping in Figma; wireframing."
    portfolio = _portfolio(_requirements(with_design_skills))
    assert portfolio["status"] == "met"
    assert "Figma" in portfolio["evidence"]


def test_design_recommendation_asks_for_a_design_portfolio_not_any_portfolio():
    requirements = _requirements(DEVELOPER_RESUME)
    result = rs.generate_recommendations(DEVELOPER_RESUME, PRODUCT_DESIGNER_JD, {}, {}, 10.0, None, None, requirements=requirements)
    assert any(rec.startswith("Build a design portfolio") for rec in result.recommendations)


# --------------------------------------------------------------------------- 2. role relevance, second person, distinct & bounded


def test_designer_recommendations_stay_on_target_for_product_designer():
    result = _designer_generate()
    assert result.available is True
    assert 1 <= len(result.recommendations) <= 3
    assert any(rec.startswith("Build a design portfolio") for rec in result.recommendations)
    assert any("Product Designer" in rec or "Design" in rec or "Figma" in rec for rec in result.recommendations)


def test_recommendations_never_use_candidate_name_or_third_person():
    result = _designer_generate()
    for line in result.recommendations:
        assert "Jane" not in line
        assert "Doe" not in line
        assert "the candidate" not in line.lower()


def test_recommendations_do_not_invent_resume_metrics():
    result = _designer_generate()
    for line in result.recommendations:
        assert "25%" not in line
        assert "40%" not in line


def test_recommendations_are_distinct_and_bounded_to_three():
    result = _designer_generate()
    assert len(result.recommendations) <= 3
    assert len(result.recommendations) == len(set(result.recommendations))
