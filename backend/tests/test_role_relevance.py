"""Regression tests for four issues found in live testing against the Product Designer sample JD:

1. A generic developer portfolio counted as a product-design portfolio.
2. Recommendations grounded in resume skills but irrelevant to the target role were kept.
3. Recommendations referred to the job seeker by name or in the third person.
4. Fewer than 3 recommendations, or repeats of the same requirement, when more distinct ones were possible.
"""
import json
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


def _fake_ollama(monkeypatch, responses: list[str], prompts: list[str] | None = None):
    queue = list(responses)

    class _Response:
        def __init__(self, text):
            self.body = json.dumps({"done_reason": "stop", "response": text}).encode("utf-8")

        def read(self):
            return self.body

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

    def fake_urlopen(request, timeout=150.0):
        if prompts is not None:
            prompts.append(json.loads(request.data.decode("utf-8"))["prompt"])
        return _Response(queue.pop(0) if len(queue) > 1 else queue[0])

    monkeypatch.setattr("app.services.recommendation_service.urllib.request.urlopen", fake_urlopen)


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


def test_design_prompt_asks_for_a_design_portfolio_not_any_portfolio():
    requirements = _requirements(DEVELOPER_RESUME)
    prompt = rs._build_prompt(DEVELOPER_RESUME, PRODUCT_DESIGNER_JD, {}, {}, 10.0, None, None, requirements=requirements)
    assert "start with 'Build a design portfolio'" in prompt
    assert "Target role: Product Designer." in prompt


# --------------------------------------------------------------------------- 2. off-target advice

OFF_TARGET = "Build a small web application using React and Express.js to deepen your full-stack skills."
ON_TARGET = "Learn Figma by redesigning the checkout flow of one of your React projects as a clickable prototype."


def test_resume_grounded_line_unrelated_to_the_role_is_rejected():
    analysis = rs.analyze_llm_output(
        f"- {OFF_TARGET}\n- {ON_TARGET}\n",
        anchor_terms=["React", "Express.js", "Figma", "Prototyping"],
        job_terms=["Figma", "Prototyping", "Product Design"],
        missing_skills=["Figma", "Prototyping"],
    )
    assert analysis.recommendations == [ON_TARGET]
    assert analysis.dropped == {"off_target": 1}
    assert rs.DROP_REASON_LABELS["off_target"] == "not relevant to the target role's requirements"


def test_off_target_check_is_skipped_without_job_terms():
    # Older callers pass no job terms; resume-grounded lines are still accepted there.
    analysis = rs.analyze_llm_output(f"- {OFF_TARGET}\n", anchor_terms=["React", "Express.js"])
    assert analysis.recommendations == [OFF_TARGET]


def test_designer_jd_generation_drops_developer_only_advice(monkeypatch):
    _fake_ollama(monkeypatch, [f"- {OFF_TARGET}\n- {ON_TARGET}\n"])
    result = _designer_generate()
    assert OFF_TARGET not in result.recommendations
    assert ON_TARGET in result.recommendations
    assert "not relevant to the target role's requirements" in result.message


# --------------------------------------------------------------------------- 3. name / third person


def test_name_is_read_from_the_first_resume_line_only_when_it_looks_like_a_name():
    assert rs.candidate_name_tokens(DEVELOPER_RESUME) == ["Jane", "Doe"]
    assert rs.candidate_name_tokens("FAWAZ AHMED\nSoftware Engineer") == ["FAWAZ", "AHMED"]
    assert rs.candidate_name_tokens("Resume\nJane Doe") == []
    assert rs.candidate_name_tokens("Senior Software Engineer\nJane Doe") == []
    assert rs.candidate_name_tokens("Built APIs in Python for five years.") == []
    assert rs.candidate_name_tokens("") == []


def test_recommendations_naming_the_job_seeker_or_using_third_person_are_rejected():
    named = "Turn the checkout redesign into a Figma prototype case study where Jane has built REST APIs."
    lines = [
        named,
        "Add Figma prototypes to her portfolio to show product design work.",
        "He should learn Figma by redesigning one React screen as a prototype.",
        "Rewrite their resume summary around prototyping and user research.",
        ON_TARGET,
    ]
    analysis = rs.analyze_llm_output(
        "\n".join(f"- {line}" for line in lines),
        name_tokens=["Jane", "Doe"],
        missing_skills=["Figma"],
    )
    assert analysis.recommendations == [ON_TARGET]
    assert analysis.dropped == {"third_person": 4}


def test_ordinary_words_are_not_mistaken_for_pronouns_or_names():
    lines = [
        "Learn Figma by rebuilding the help center flow you shipped as a clickable prototype.",
        "Describe how users benefited when they used your accessible dashboard redesign.",
    ]
    analysis = rs.analyze_llm_output("\n".join(f"- {line}" for line in lines), name_tokens=["Jane", "Doe"], missing_skills=["Figma"])
    assert analysis.recommendations == lines


def test_prompt_hides_the_name_and_forbids_using_it(monkeypatch):
    prompts: list[str] = []
    _fake_ollama(monkeypatch, [f"- {ON_TARGET}\n"], prompts)
    _designer_generate()
    excerpt = prompts[0].split("Resume excerpt:", 1)[1].split("Job description excerpt:", 1)[0]
    assert "Jane" not in excerpt and "Doe" not in excerpt
    assert "[Name]" in excerpt
    assert "never use their name" in prompts[0]


def test_generation_rejects_a_line_that_names_the_job_seeker(monkeypatch):
    named = "Present Jane's REST API work as Figma prototype handoff experience for product design."
    _fake_ollama(monkeypatch, [f"- {named}\n- {ON_TARGET}\n"])
    result = _designer_generate()
    assert all("Jane" not in item for item in result.recommendations)
    assert "referred to you by name or in the third person" in result.message


# --------------------------------------------------------------------------- 4. distinct, honest, up to 3

PROTOTYPE_AGAIN = "Add a Figma prototype of your landing page to show interaction design for this role."
PORTFOLIO = "Build a design portfolio with two case studies showing research, wireframes and prototypes from your projects."
COLLAB = "Rewrite your summary to stress collaboration with designers and product managers on shipped features."


def test_second_line_about_the_same_requirement_is_a_duplicate():
    collab_again = "Describe your collaboration with product managers in each project bullet, naming what you shipped."
    analysis = rs.analyze_llm_output(
        f"- {COLLAB}\n- {collab_again}\n- {PORTFOLIO}\n",
        job_terms=["Figma", "Collaboration", "portfolio", "case studies"],
        missing_skills=["Figma", "portfolio"],
    )
    # Different wording, same requirement (collaboration): only the first is kept.
    assert analysis.recommendations == [COLLAB, PORTFOLIO]
    assert analysis.dropped == {"duplicate": 1}


def test_numbers_not_on_the_resume_are_rejected_but_resume_numbers_are_allowed():
    invented = "Rewrite your summary to say your React work raised conversion by 25% for product teams."
    real = "Rewrite your summary to lead with the 40% page-load improvement from your React work."
    analysis = rs.analyze_llm_output(f"- {invented}\n- {real}\n", evidence_text=DEVELOPER_RESUME)
    assert analysis.recommendations == [real]
    assert analysis.dropped == {"invented_detail": 1}


def test_retry_prompt_lists_what_is_already_written(monkeypatch):
    prompts: list[str] = []
    _fake_ollama(monkeypatch, [f"- {ON_TARGET}\n- {PROTOTYPE_AGAIN}\n", f"- {PORTFOLIO}\n- {COLLAB}\n"], prompts)
    result = _designer_generate()
    assert len(prompts) == 2
    assert "Already written" not in prompts[0]
    retry_head = prompts[1].split("Resume excerpt:", 1)[0]
    assert f"- {ON_TARGET}" in retry_head
    assert "about other requirements" in retry_head
    # Three distinct recommendations, each about a different requirement, none invented.
    assert result.recommendations == [ON_TARGET, PORTFOLIO, COLLAB]
    assert result.message is None


def test_never_pads_when_the_model_only_repeats_one_requirement(monkeypatch):
    _fake_ollama(monkeypatch, [f"- {ON_TARGET}\n- {PROTOTYPE_AGAIN}\n"])
    result = _designer_generate()
    assert result.recommendations == [ON_TARGET]
    assert "1 of 3" in result.message
    assert "Missing recommendations are not filled in automatically." in result.message
