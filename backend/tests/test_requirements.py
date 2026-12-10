"""Regression tests for job-description requirement analysis, using the Product Designer JD that the
app ships as its "Try a sample" text (tests/fixtures/product_designer_jd.txt)."""
from io import BytesIO
import json
from pathlib import Path

import numpy as np
import pymupdf as fitz
import pytest
from fastapi.testclient import TestClient

from app.database import get_analysis_record
from app.main import app
import app.services.job_matcher as job_matcher
from app.services import recommendation_service as rs
from app.services.job_matcher import match_resume_to_job
from app.services.requirement_extractor import (
    evaluate_requirements,
    extract_job_requirements,
    requirement_gaps,
)
from app.services.skill_extractor import extract_skills

PRODUCT_DESIGNER_JD = (Path(__file__).parent / "fixtures" / "product_designer_jd.txt").read_text(encoding="utf-8")

# A front-end leaning resume: has the two "is a plus" skills and nothing design-specific.
HTML_CSS_RESUME = (
    "Sam Rivera, Web Developer. Built marketing websites with HTML, CSS and JavaScript. "
    "Worked closely with the content team to launch landing pages."
)

# A designer resume that covers every recognized must-have.
DESIGNER_RESUME = (
    "Alex Morgan, Product Designer with 5+ years of product design experience.\n"
    "Portfolio: alexmorgan.design (case studies of shipped products).\n"
    "Led end-to-end product design in Figma: user research, journey mapping, prototyping and usability testing.\n"
    "Built and maintained a design system used by 4 product teams.\n"
    "Partnered with engineers and product managers; strong communication and cross-functional collaboration.\n"
    "Comfortable with HTML and CSS; WCAG accessibility audits for data-rich dashboards."
)

EXPECTED_MANDATORY = {
    "Product Design",
    "Collaboration",
    "Journey Mapping",
    "Design Systems",
    "Prototyping",
    "3+ years of product design experience",
    "Figma",
    "Portfolio",
    "Usability Testing",
    "Communication",
}
EXPECTED_NICE = {"HTML", "CSS", "Accessibility", "Data-rich products"}


class _FakeEmbeddingModel:
    def __init__(self, model_name: str = "all-MiniLM-L6-v2", **_kwargs) -> None:
        self.model_name = model_name

    def encode(self, chunks):
        return np.vstack([np.array([1.0, float(len(c) % 7)]) for c in chunks])


def _by_label(requirements: dict) -> dict[str, dict]:
    return {item["label"]: item for item in requirements["items"]}


# --------------------------------------------------------------------------- extraction


def test_product_designer_jd_extracts_role_specific_requirements_beyond_technical_skills():
    extracted = extract_job_requirements(PRODUCT_DESIGNER_JD)
    by_kind: dict[str, set[str]] = {}
    for requirement in extracted.requirements:
        by_kind.setdefault(requirement.kind, set()).add(requirement.label)

    assert by_kind["skill"] == {
        "Product Design", "Journey Mapping", "Design Systems", "Prototyping", "Figma",
        "Usability Testing", "HTML", "CSS", "Accessibility",
    }
    assert by_kind["experience"] == {"3+ years of product design experience"}
    assert by_kind["portfolio"] == {"Portfolio"}
    assert by_kind["soft_skill"] == {"Communication", "Collaboration"}
    assert by_kind["domain"] == {"Data-rich products"}
    experience = next(r for r in extracted.requirements if r.kind == "experience")
    assert experience.years == 3


def test_design_skills_are_recognized_by_the_skill_catalog():
    design = extract_skills(
        "Figma, Adobe XD, design systems, prototyping, wireframes, usability testing, user research, "
        "journey maps, information architecture, WCAG accessibility, A/B testing"
    ).skills["Design & UX"]
    assert design == [
        "Figma", "Adobe XD", "Design Systems", "Prototyping", "Wireframing", "Usability Testing",
        "UX Research", "Journey Mapping", "Information Architecture", "Accessibility", "A/B Testing",
    ]


def test_generic_words_are_not_mistaken_for_design_skills():
    skills = extract_skills("I sketch ideas, do research on APIs and build UI components in React.").skills
    assert "Design & UX" not in skills


def test_mandatory_and_nice_to_have_requirements_are_separated():
    result = evaluate_requirements(PRODUCT_DESIGNER_JD, HTML_CSS_RESUME, extract_skills(HTML_CSS_RESUME).skills)
    mandatory = {i["label"] for i in result["items"] if i["priority"] == "mandatory"}
    nice = {i["label"] for i in result["items"] if i["priority"] == "nice_to_have"}
    assert mandatory == EXPECTED_MANDATORY
    assert nice == EXPECTED_NICE
    # Must-haves are listed before nice-to-haves.
    priorities = [i["priority"] for i in result["items"]]
    assert priorities == sorted(priorities, key=lambda p: p != "mandatory")


def test_recognized_and_unrecognized_requirement_lines_are_reported():
    result = evaluate_requirements(PRODUCT_DESIGNER_JD, "", {})
    assert result["line_count"] == 12
    assert result["recognized_line_count"] == 11
    assert result["unrecognized_lines"] == ["Turn complex workflows into clear, accessible experiences"]
    # Headings and the company intro are not requirement lines in their own right.
    assert not any(line.startswith(("About the role", "What you", "Nice to have")) for line in result["unrecognized_lines"])


# --------------------------------------------------------------------------- status against the resume


def test_html_css_resume_is_not_reported_as_aligned_with_the_product_designer_role(monkeypatch):
    monkeypatch.setattr(job_matcher, "SentenceTransformer", _FakeEmbeddingModel)
    result = match_resume_to_job(extract_skills(HTML_CSS_RESUME).skills, PRODUCT_DESIGNER_JD, HTML_CSS_RESUME)

    # Before this change only HTML and CSS were recognized, so this resume scored 100%.
    assert result.job_skill_count == 9
    assert result.matched_skill_count == 2
    assert result.match_score == 22.2

    requirements = result.requirements
    items = _by_label(requirements)
    assert items["HTML"]["status"] == "met" and items["HTML"]["priority"] == "nice_to_have"
    assert items["Figma"]["status"] == "missing" and items["Figma"]["priority"] == "mandatory"
    assert items["Portfolio"]["status"] == "missing"
    assert items["3+ years of product design experience"]["status"] == "unverified"
    assert items["Collaboration"]["status"] == "met"  # "Worked closely with ..."
    assert requirements["summary"]["mandatory"] == {"total": 10, "met": 1, "missing": 7, "unverified": 2}
    assert requirements["assessment"] == "partial"
    assert "1 of 12 requirement lines were not recognized" in requirements["assessment_message"]


def test_strong_designer_resume_meets_all_must_haves_but_assessment_stays_honest(monkeypatch):
    monkeypatch.setattr(job_matcher, "SentenceTransformer", _FakeEmbeddingModel)
    result = match_resume_to_job(extract_skills(DESIGNER_RESUME).skills, PRODUCT_DESIGNER_JD, DESIGNER_RESUME)
    assert result.match_score == 100.0

    requirements = result.requirements
    assert requirements["summary"]["mandatory"] == {"total": 10, "met": 10, "missing": 0, "unverified": 0}
    assert _by_label(requirements)["3+ years of product design experience"]["evidence"] == ["Resume states 5+ years of experience"]
    # 100% of recognized skills is still not a complete assessment: one JD line was not understood.
    assert requirements["assessment"] == "partial"
    assert requirements["unrecognized_lines"] == ["Turn complex workflows into clear, accessible experiences"]


def test_years_of_experience_are_compared_when_the_resume_states_them():
    stated_fewer = evaluate_requirements(PRODUCT_DESIGNER_JD, "Designer with 2 years of experience in Figma.", {})
    assert _by_label(stated_fewer)["3+ years of product design experience"]["status"] == "missing"
    stated_more = evaluate_requirements(PRODUCT_DESIGNER_JD, "8 years of design experience.", {})
    assert _by_label(stated_more)["3+ years of product design experience"]["status"] == "met"


def test_related_evidence_is_noted_but_not_counted_as_met():
    resume = "UI designer working in Adobe XD on visual design for web apps."
    result = evaluate_requirements(PRODUCT_DESIGNER_JD, resume, extract_skills(resume).skills)
    figma = _by_label(result)["Figma"]
    assert figma["status"] == "missing"
    assert figma["evidence"] == ["Adobe XD"]
    assert "not an exact match" in figma["note"]


# --------------------------------------------------------------------------- priority rules and assessment levels


@pytest.mark.parametrize(
    "jd, label, priority",
    [
        ("Requirements:\n- Python and SQL\n\nBonus points:\n- Docker", "Docker", "nice_to_have"),
        ("Requirements:\n- Python and SQL\n\nBonus points:\n- Docker", "Python", "mandatory"),
        ("We need strong React skills. TypeScript is a plus.", "TypeScript", "nice_to_have"),
        ("Preferred: experience with Kubernetes.", "Kubernetes", "nice_to_have"),
        ("Must have: Figma and prototyping.", "Figma", "mandatory"),
        # Asked for as a must-have anywhere wins over a nice-to-have mention elsewhere.
        ("Nice to have: accessibility.\nRequirements:\n- Accessibility and WCAG knowledge", "Accessibility", "mandatory"),
    ],
)
def test_priority_rules(jd, label, priority):
    items = _by_label(evaluate_requirements(jd, "", {}))
    assert items[label]["priority"] == priority


def test_only_a_few_recognized_requirements_give_a_limited_assessment():
    result = evaluate_requirements("Must know HTML and CSS.", "HTML and CSS developer.", extract_skills("HTML, CSS").skills)
    assert result["assessment"] == "limited"
    assert result["summary"]["mandatory"]["met"] == 2
    assert "Limited assessment" in result["assessment_message"]


def test_job_description_without_recognizable_requirements():
    result = evaluate_requirements("We are a friendly team in a sunny office.", "Anything", {})
    assert result["assessment"] == "none"
    assert result["items"] == [] and result["unrecognized_lines"] == []


def test_requirement_gaps_for_the_prompt():
    result = evaluate_requirements(PRODUCT_DESIGNER_JD, HTML_CSS_RESUME, extract_skills(HTML_CSS_RESUME).skills)
    gaps = requirement_gaps(result)
    assert gaps["missing_mandatory"][:3] == ["Product Design", "Journey Mapping", "Design Systems"]
    assert "Portfolio" in gaps["missing_mandatory"]
    assert gaps["missing_nice_to_have"] == ["Accessibility"]
    assert gaps["unverified_mandatory"] == ["3+ years of product design experience", "Communication"]


# --------------------------------------------------------------------------- recommendations


def _requirements_for(resume: str) -> dict:
    return evaluate_requirements(PRODUCT_DESIGNER_JD, resume, extract_skills(resume).skills)


def test_prompt_lists_requirement_gaps_by_priority_and_targets_a_must_have():
    requirements = _requirements_for(HTML_CSS_RESUME)
    prompt = rs._build_prompt(
        HTML_CSS_RESUME,
        PRODUCT_DESIGNER_JD,
        {"Programming Languages": ["HTML", "CSS"]},
        {"Design & UX": ["Product Design", "Journey Mapping", "Design Systems", "Prototyping", "Figma", "Usability Testing", "Accessibility"]},
        22.2,
        None,
        None,
        requirements=requirements,
    )
    assert "Must-have requirements the resume does NOT show: Product Design, Journey Mapping, Design Systems, Prototyping, Figma, Portfolio, Usability Testing" in prompt
    assert "Nice-to-have requirements the resume does NOT show: Accessibility" in prompt
    assert "cannot be verified from the resume (never claim them): 3+ years of product design experience, Communication" in prompt
    # The learning bullet targets a must-have, never the nice-to-have Accessibility.
    assert "start with 'Learn Product Design'" in prompt
    assert "No generic advice" in prompt


def test_missing_portfolio_gets_a_build_rule_when_no_skill_is_missing():
    resume = DESIGNER_RESUME.replace("Portfolio: alexmorgan.design (case studies of shipped products).\n", "")
    requirements = _requirements_for(resume)
    assert _by_label(requirements)["Portfolio"]["status"] == "missing"
    prompt = rs._build_prompt(resume, PRODUCT_DESIGNER_JD, {}, {}, 100.0, None, None, requirements=requirements)
    # A design role asks for a design portfolio showing the design process, not any portfolio.
    assert "start with 'Build a design portfolio'" in prompt


def _fake_ollama(monkeypatch, response: str):
    class _Response:
        def __enter__(self):
            return self

        def __exit__(self, *_):
            return False

        def read(self):
            return json.dumps({"done_reason": "stop", "response": response}).encode("utf-8")

    monkeypatch.setattr("app.services.recommendation_service.urllib.request.urlopen", lambda request, timeout=0: _Response())


def test_recommendations_must_come_from_requirements_or_resume_evidence(monkeypatch):
    requirements = _requirements_for(HTML_CSS_RESUME)
    _fake_ollama(
        monkeypatch,
        "- Learn Figma by redesigning one of your HTML and CSS landing pages as a clickable prototype.\n"
        "- Tailor your resume to the role and keep it to one page with strong action verbs.\n"
        "- Add your portfolio link to the top of your resume so recruiters can see your work.\n"
        "- Create a portfolio with two case studies from the landing pages you launched, showing before and after.\n",
    )
    result = rs.generate_recommendations(
        resume_text=HTML_CSS_RESUME,
        job_description=PRODUCT_DESIGNER_JD,
        matched_skills={"Programming Languages": ["HTML", "CSS"]},
        missing_skills={"Design & UX": ["Figma", "Prototyping"]},
        requirements=requirements,
    )
    assert result.recommendations == [
        "Learn Figma by redesigning one of your HTML and CSS landing pages as a clickable prototype.",
        "Create a portfolio with two case studies from the landing pages you launched, showing before and after.",
    ]
    # Generic advice and a claimed (missing) portfolio are rejected, and nothing is invented to fill the gap.
    assert "not tied to a job requirement or resume evidence" in result.message
    assert "implied experience with a missing skill" in result.message
    assert "2 of 3" in result.message


# --------------------------------------------------------------------------- API and history privacy


def _make_pdf(text: str) -> bytes:
    document = fitz.open()
    page = document.new_page()
    page.insert_textbox(fitz.Rect(54, 54, 560, 800), text, fontsize=10)
    output = BytesIO()
    document.save(output)
    document.close()
    return output.getvalue()


def test_parse_endpoint_returns_requirements_and_history_does_not_store_jd_lines(monkeypatch, isolated_test_database):
    monkeypatch.setattr(job_matcher, "SentenceTransformer", _FakeEmbeddingModel)
    _fake_ollama(monkeypatch, "")
    client = TestClient(app)
    auth = client.post(
        "/api/auth/register",
        json={"email": "designer@example.com", "password": "strongpassword123"},
    ).json()
    headers = {"Authorization": f"Bearer {auth['access_token']}"}
    response = client.post(
        "/api/resumes/parse",
        headers=headers,
        files={"file": ("designer.pdf", _make_pdf(HTML_CSS_RESUME), "application/pdf")},
        data={"job_description": PRODUCT_DESIGNER_JD},
    )
    assert response.status_code == 200
    body = response.json()
    requirements = body["requirements"]
    assert requirements["assessment"] == "partial"
    assert requirements["summary"]["mandatory"]["total"] == 10
    assert requirements["unrecognized_lines"] == ["Turn complex workflows into clear, accessible experiences"]
    assert body["match_score"] == 22.2

    saved = get_analysis_record(body["analysis_id"], user_id=auth["user"]["id"])
    assert "requirements" not in saved
    raw_db = isolated_test_database.read_bytes()
    assert b"Turn complex workflows" not in raw_db
    assert b"portfolio of shipped digital products" not in raw_db


# --------------------------------------------------------------------------- heading variants, intern JD & counts


@pytest.mark.parametrize(
    "heading, expected_priority",
    [
        ("Required Skills", "mandatory"),
        ("Must-have Skills", "mandatory"),
        ("Essential Skills", "mandatory"),
        ("### Essential Skills:", "mandatory"),
        ("Preferred Skills", "nice_to_have"),
        ("**Preferred Skills:**", "nice_to_have"),
        ("Nice-to-have Skills", "nice_to_have"),
        ("Optional Skills", "nice_to_have"),
        ("Bonus Skills", "nice_to_have"),
        ("Technical Skills (Preferred)", "nice_to_have"),
    ],
)
def test_heading_variants_assign_correct_priority_and_exclude_headings_from_lines(heading, expected_priority):
    jd = f"{heading}\n- Python\n- Docker\n- Participate in weekly engineering syncs"
    result = evaluate_requirements(jd, "Python developer.", {"Programming Languages": ["Python"]})
    items = _by_label(result)
    assert items["Python"]["priority"] == expected_priority
    assert items["Docker"]["priority"] == expected_priority
    # Heading itself is never counted as a requirement line or unrecognized line.
    assert result["line_count"] == 3
    assert result["recognized_line_count"] == 2
    assert result["unrecognized_lines"] == ["Participate in weekly engineering syncs"]


def test_ambiguous_or_neutral_sections_do_not_default_to_must_have():
    jd = (
        "Technical Skills\n"
        "- Python and SQL\n"
        "- Currently exploring React\n"
        "Working with Git daily."
    )
    result = evaluate_requirements(jd, "Python and Git developer.", {"Programming Languages": ["Python"], "DevOps": ["Git"]})
    items = _by_label(result)
    assert items["Python"]["priority"] == "unspecified"
    assert items["SQL"]["priority"] == "unspecified"
    assert items["React"]["priority"] == "unspecified"
    assert items["Git"]["priority"] == "unspecified"
    assert result["summary"]["mandatory"]["total"] == 0
    assert result["summary"]["nice_to_have"]["total"] == 0
    assert result["summary"]["unspecified"]["total"] == 4
    assert result["summary"]["total"] == {"total": 4, "met": 2, "missing": 2, "unverified": 0}


def test_software_engineering_intern_jd_separates_preferred_multiline_and_reconciles_counts(monkeypatch):
    monkeypatch.setattr(job_matcher, "SentenceTransformer", _FakeEmbeddingModel)
    intern_jd = (
        "Software Engineering Intern\n"
        "About the Role\n"
        "Join our core platform team for a 12-week paid internship.\n\n"
        "Required Skills\n"
        "- Proficiency in Python, Java, and SQL\n"
        "- Experience with Git and REST APIs\n"
        "- Strong communication and problem-solving skills\n"
        "- Currently pursuing a Bachelor's degree in Computer Science\n"
        "- Eager to collaborate in code reviews cleanly\n\n"
        "### Preferred Skills\n"
        "- Familiarity with Docker and Kubernetes\n"
        "- Experience with React or TypeScript\n"
        "- Interest in automated CI/CD pipelines\n"
        "- Curiosity about distributed systems internals\n"
    )
    intern_resume = (
        "Samira Patel\n"
        "B.S. Computer Science student\n"
        "Built REST APIs in Python and SQL, tracked code with Git, and practiced problem-solving in team projects.\n"
    )
    resume_skills = extract_skills(intern_resume).skills
    match_result = match_resume_to_job(resume_skills, intern_jd, intern_resume)
    reqs = match_result.requirements
    items = _by_label(reqs)

    # Required Skills -> mandatory
    for label in ("Python", "Java", "SQL", "Git", "REST API", "Communication", "Problem Solving", "Bachelor's degree", "Collaboration"):
        assert items[label]["priority"] == "mandatory", label

    # Preferred Skills (multiline bullet list) -> nice_to_have, never mandatory
    for label in ("Docker", "Kubernetes", "React", "TypeScript", "CI/CD"):
        assert items[label]["priority"] == "nice_to_have", label

    # Sub-line / multi-item reconciliation: recognized lines + unrecognized lines == line_count
    assert reqs["recognized_line_count"] + len(reqs["unrecognized_lines"]) == reqs["line_count"]
    assert reqs["unrecognized_lines"] == ["Curiosity about distributed systems internals"]
    assert reqs["line_count"] == 9
    assert reqs["recognized_line_count"] == 8

    # Summary totals across all priority buckets equal len(items) and status sums reconcile exactly.
    s = reqs["summary"]
    assert s["mandatory"]["total"] + s["nice_to_have"]["total"] + s["unspecified"]["total"] == s["total"]["total"] == len(reqs["items"])
    assert s["total"]["met"] + s["total"]["missing"] + s["total"]["unverified"] == s["total"]["total"]
    assert s["nice_to_have"]["total"] == 5
    assert f"checked {len(reqs['items'])} requirements from 8 of 9 recognized lines" in reqs["assessment_message"]
    assert "1 of 9 requirement lines were not recognized" in reqs["assessment_message"]
    # Exact skill matching score ignores unrecognized lines ("Curiosity about distributed systems internals").
    assert match_result.job_skill_count == 10  # Python, Java, SQL, Git, REST API, Docker, Kubernetes, React, TypeScript, CI/CD
    assert match_result.matched_skill_count == 4  # Python, SQL, Git, REST API
    assert match_result.match_score == 40.0
