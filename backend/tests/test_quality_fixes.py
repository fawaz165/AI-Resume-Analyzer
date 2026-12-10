"""Regression tests for the final quality pass: related skills, recommendation honesty, privacy,
Unicode extraction, history insights and schema migration."""
from io import BytesIO
import json
import sqlite3

import numpy as np
import pymupdf as fitz
import pytest
from fastapi.testclient import TestClient

from app.database import aggregate_history_insights, get_analysis_record, init_db, save_analysis_record
from app.main import app
import app.services.job_matcher as job_matcher
from app.services import recommendation_service as rs
from app.services import resume_parser as rp
from app.services.job_matcher import match_resume_to_job
from app.services.related_skills import RELATED_SKILL_EVIDENCE, find_related_evidence
from app.services.skill_extractor import SKILL_CATALOG
from app.utils.privacy import redact_contact_info

client = TestClient(app)


class _FakeEmbeddingModel:
    def __init__(self, model_name: str = "all-MiniLM-L6-v2", **_kwargs) -> None:
        self.model_name = model_name

    def encode(self, chunks):
        return np.vstack([np.array([float("python" in c.lower()), 1.0]) for c in chunks])


class _FakeHttpResponse:
    def __init__(self, payload: dict) -> None:
        self._raw = json.dumps(payload).encode("utf-8")

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False

    def read(self) -> bytes:
        return self._raw


def _fake_ollama(monkeypatch, payload: dict, captured: dict | None = None):
    def fake_urlopen(request, timeout=150.0):
        if captured is not None:
            captured["payload"] = json.loads(request.data.decode("utf-8"))
        return _FakeHttpResponse(payload)

    monkeypatch.setattr("app.services.recommendation_service.urllib.request.urlopen", fake_urlopen)


def _make_pdf(text: str) -> bytes:
    document = fitz.open()
    document.new_page().insert_text((72, 72), text)
    output = BytesIO()
    document.save(output)
    document.close()
    return output.getvalue()


# --------------------------------------------------------------------------- related skills


def test_related_skill_mapping_only_uses_catalog_names():
    catalog = {name for skills in SKILL_CATALOG.values() for name in skills}
    for missing, evidence in RELATED_SKILL_EVIDENCE.items():
        assert missing in catalog, missing
        for item in evidence:
            assert item in catalog, item
            assert item != missing


def test_xgboost_is_related_evidence_for_machine_learning_without_inflating_exact_score():
    resume_skills = {"AI & Machine Learning": ["XGBoost", "Pandas"], "Programming Languages": ["Python"]}
    result = match_resume_to_job(resume_skills, "We need Python and Machine Learning experience.", None)

    assert result.matched_skills == {"Programming Languages": ["Python"]}
    assert result.missing_skills == {"AI & Machine Learning": ["Machine Learning"]}
    assert result.match_score == 50.0  # 1 of 2: related evidence is not counted
    assert result.related_skills == {"Machine Learning": ["XGBoost"]}


def test_find_related_evidence_handles_empty_inputs():
    assert find_related_evidence({}, {"Cloud": ["AWS"]}) == {}
    assert find_related_evidence({"Cloud": ["AWS"]}, {}) == {}
    assert find_related_evidence({"Cloud": ["AWS"]}, {"Cloud": ["Amazon S3"]}) == {"AWS": ["Amazon S3"]}


# --------------------------------------------------------------------------- recommendation honesty


MISSING = {"DevOps": ["Docker", "Kubernetes"], "AI & Machine Learning": ["Machine Learning"]}


@pytest.mark.parametrize(
    "line",
    [
        "Highlight your Kubernetes experience in the summary to match the role.",
        "Emphasize your Docker container work across your backend projects.",
        "Showcase your machine learning background in the projects section.",
    ],
)
def test_lines_implying_experience_with_missing_skills_are_rejected(line):
    analysis = rs.analyze_llm_output(f"- {line}", missing_skills=MISSING)
    assert analysis.recommendations == []
    assert analysis.dropped == {"implies_missing_experience": 1}


@pytest.mark.parametrize(
    "line",
    [
        "Learn Kubernetes by deploying a small containerized FastAPI service to a local cluster.",
        "Build a Docker-based side project and document the setup in your GitHub README.",
        "Take a short Machine Learning course and add a small prediction project to your resume.",
        "Ramp up on Docker by containerizing one of your existing React projects this month.",
    ],
)
def test_learning_or_project_advice_for_missing_skills_is_kept(line):
    assert rs.analyze_llm_output(f"- {line}", missing_skills=MISSING).recommendations == [line]


def test_related_evidence_framing_is_allowed_but_unrelated_claim_is_not():
    related = {"Machine Learning": ["XGBoost"]}
    ok = "Present your XGBoost churn model as applied machine learning experience in your summary."
    bad = "Present your machine learning experience prominently in your summary section."
    analysis = rs.analyze_llm_output(f"- {ok}\n- {bad}", missing_skills=MISSING, related_skills=related)
    assert analysis.recommendations == [ok]
    assert analysis.dropped == {"implies_missing_experience": 1}


def test_fewer_than_three_valid_recommendations_are_not_padded_and_reason_is_reported(monkeypatch):
    _fake_ollama(monkeypatch, {
        "done_reason": "stop",
        "response": (
            "- Quantify the impact of your FastAPI services with latency and uptime numbers.\n"
            "- Highlight your Kubernetes experience to the hiring manager.\n"
            "- Missing skill: Docker.\n"
        ),
    })
    result = rs.generate_recommendations(
        resume_text="Python FastAPI developer.",
        job_description="Need Python, FastAPI, Docker and Kubernetes.",
        matched_skills={"Programming Languages": ["Python"]},
        missing_skills=MISSING,
    )
    assert result.status == "available"
    assert result.recommendations == ["Quantify the impact of your FastAPI services with latency and uptime numbers."]
    assert "1 of 3" in result.message
    assert "implied experience with a missing skill" in result.message
    assert "unfinished or too short" in result.message


def test_reasoning_only_truncation_reports_incomplete(monkeypatch):
    _fake_ollama(monkeypatch, {"done_reason": "length", "response": "", "thinking": "Let me think about the resume..."})
    result = rs.generate_recommendations(resume_text="Python developer.", job_description="Need Python and Docker.")
    assert result.status == "incomplete"
    assert result.recommendations == []
    assert "reasoning" in result.message


def test_request_enables_think_mode_and_can_be_disabled(monkeypatch):
    captured: dict = {}
    _fake_ollama(monkeypatch, {"done_reason": "stop", "response": ""}, captured)
    rs.generate_recommendations(resume_text="Python developer.", job_description="Need Python.")
    assert captured["payload"]["think"] is True
    assert captured["payload"]["options"]["num_predict"] == 1024

    monkeypatch.setenv("OLLAMA_THINK", "false")
    rs.generate_recommendations(resume_text="Python developer.", job_description="Need Python.")
    assert captured["payload"]["think"] is False


def test_prompt_separates_existing_and_missing_skills_and_redacts_contact_details(monkeypatch):
    captured: dict = {}
    _fake_ollama(monkeypatch, {"done_reason": "stop", "response": ""}, captured)
    rs.generate_recommendations(
        resume_text=(
            "Alex Sample | alex.sample@example.com | +1 (555) 123-4567 | linkedin.com/in/alex-sample\n"
            "Python developer 2019 - 2023, FastAPI."
        ),
        job_description="Contact jobs@example.org. Need Python, Docker.",
        matched_skills={"Programming Languages": ["Python"]},
        missing_skills={"DevOps": ["Docker"]},
        related_skills={},
    )
    prompt = captured["payload"]["prompt"]
    assert "SHOWS (job requirements already met): Python" in prompt
    assert "does NOT show (1): Docker" in prompt
    assert "start with 'Learn Docker'" in prompt
    for secret in ("alex.sample@example.com", "555", "linkedin.com/in/alex-sample", "jobs@example.org"):
        assert secret not in prompt
    assert "[email]" in prompt and "[phone]" in prompt and "[profile link]" in prompt
    assert "2019 - 2023" in prompt


# --------------------------------------------------------------------------- privacy helper


@pytest.mark.parametrize(
    "text,expected",
    [
        ("Mail me at jane.doe@mail.co.uk today", "Mail me at [email] today"),
        ("Phone: +91 98765 43210", "Phone: [phone]"),
        ("Call (555) 123-4567 now", "Call [phone] now"),
        ("Worked 2019 - 2023 at Acme", "Worked 2019 - 2023 at Acme"),
        ("From 01/2020 to 05/2024", "From 01/2020 to 05/2024"),
        ("Order ID 12345", "Order ID 12345"),
        ("See https://example.com/portfolio", "See [link]"),
    ],
)
def test_redact_contact_info(text, expected):
    assert redact_contact_info(text) == expected


# --------------------------------------------------------------------------- Unicode extraction


def test_normalize_keeps_legitimate_characters_and_fixes_artefacts():
    raw = "ﬁnance école Résumé • ◦ – José 北京 Ελληνικά co​de soft­ware \x07bell"
    cleaned = rp.normalize_extracted_text(raw)
    assert cleaned == "finance école Résumé • ◦ – José 北京 Ελληνικά code software bell"


def test_unreliable_text_detection():
    assert rp.is_text_unreliable("") is True
    assert rp.is_text_unreliable("Python developer with FastAPI • React") is False
    garbled = "Pyon dev �� (cid:12)(cid:13)"
    assert rp.count_unreliable_characters(garbled) == 8
    assert rp.is_text_unreliable(garbled) is True


class _FakePage:
    def __init__(self, text: str, spans: list[tuple[str, str]]):
        self._text = text
        self._spans = spans

    def get_text(self, kind="text", sort=False, **_):
        if kind == "dict":
            return {"blocks": [{"lines": [{"spans": [{"font": f, "text": t} for f, t in self._spans]}]}]}
        return self._text


def test_icon_font_glyphs_are_removed_but_shared_characters_are_kept():
    page = _FakePage(
        "Jane Doe\n§ jane-github   § jane-linkedin\nSection § 4 of the policy\n",
        [("Palladio-Roman", "Jane Doe"), ("FontAwesome5Brands-Regular", "§"), ("Palladio-Roman", " jane-github")],
    )
    # "§" also appears in body text? No: only the icon font emitted it here, so all icon occurrences go.
    text, removed = rp._strip_icon_glyphs(page)
    assert removed == 3
    assert "§" not in text
    assert "jane-github jane-linkedin" in text

    mixed = _FakePage(
        "§ link\nSection § 4\n",
        [("FontAwesome5Brands-Regular", "§"), ("Palladio-Roman", "Section § 4")],
    )
    text, removed = rp._strip_icon_glyphs(mixed)
    assert removed == 0 and text.count("§") == 2  # ambiguous: never delete legitimate characters


def test_unreliable_pdf_text_without_ocr_returns_warning(monkeypatch):
    monkeypatch.setattr(rp, "_ocr_available", lambda: False)
    page = _FakePage("Pyon  developer\n", [("Body", "x")])
    text, warnings, ocr_used = rp.extract_document_text([page])
    assert text.startswith("Py")
    assert ocr_used is False
    assert len(warnings) == 1 and "could not be decoded reliably" in warnings[0]


def test_unreliable_pdf_text_uses_ocr_when_available(monkeypatch):
    monkeypatch.setattr(rp, "_ocr_available", lambda: True)
    monkeypatch.setattr(rp, "_ocr_document_text", lambda document: "Python developer with FastAPI")
    page = _FakePage("\n", [("Body", "x")])
    text, warnings, ocr_used = rp.extract_document_text([page])
    assert text == "Python developer with FastAPI"
    assert ocr_used is True
    assert "OCR" in warnings[0]


def _register_headers(email: str = "quality@example.com") -> tuple[dict[str, str], str]:
    resp = client.post(
        "/api/auth/register",
        json={"email": email, "password": "strongpassword123"},
    ).json()
    return {"Authorization": f"Bearer {resp['access_token']}"}, resp["user"]["id"]


def test_parse_endpoint_returns_extraction_fields(monkeypatch):
    monkeypatch.setattr(job_matcher, "SentenceTransformer", _FakeEmbeddingModel)
    _fake_ollama(monkeypatch, {"done_reason": "stop", "response": ""})
    headers, user_id = _register_headers("extract@example.com")
    response = client.post(
        "/api/resumes/parse",
        headers=headers,
        files={"file": ("resume.pdf", _make_pdf("Python developer, XGBoost models"), "application/pdf")},
        data={"job_description": "Need Python and Machine Learning."},
    )
    body = response.json()
    assert response.status_code == 200
    assert body["extraction_warnings"] == []
    assert body["ocr_used"] is False
    assert body["related_skills"] == {"Machine Learning": ["XGBoost"]}
    assert body["match_score"] == 50.0
    saved = get_analysis_record(body["analysis_id"], user_id=user_id)
    assert saved["related_skills"] == {"Machine Learning": ["XGBoost"]}


# --------------------------------------------------------------------------- history insights


def _row(created_at, match, semantic, overall, skills, matched, missing, job):
    return {
        "created_at": created_at,
        "match_score": match,
        "semantic_score": semantic,
        "overall_score": overall,
        "skills": skills,
        "matched_skills": matched,
        "missing_skills": missing,
        "job_skills": job,
        "matched_skill_count": sum(len(v) for v in matched.values()),
        "job_skill_count": sum(len(v) for v in job.values()),
    }


def test_aggregate_insights_empty_history():
    result = aggregate_history_insights([])
    assert result["total_analyses"] == 0
    assert result["averages"]["overall_score"] == {"value": None, "count": 0}
    assert result["pooled_coverage"] == {"matched": 0, "required": 0, "percent": None}
    assert result["categories"] == [] and result["recurring_missing_skills"] == [] and result["trend"] == []


def test_aggregate_insights_computes_averages_strengths_gaps_and_trend():
    rows = [
        _row("2026-12-02T10:00:00+00:00", 50.0, 70.0, 62.0,
             {"Programming Languages": ["Python"], "DevOps": ["Git"]},
             {"Programming Languages": ["Python"]}, {"DevOps": ["Docker"]},
             {"Programming Languages": ["Python"], "DevOps": ["Docker"]}),
        _row("2026-12-01T10:00:00+00:00", 100.0, None, None,
             {"Programming Languages": ["Python"]},
             {"Programming Languages": ["Python"]}, {},
             {"Programming Languages": ["Python"]}),
        _row("2026-12-03T10:00:00+00:00", 25.0, 60.0, 46.0,
             {"Programming Languages": ["Python", "SQL"]},
             {"Programming Languages": ["Python"]}, {"DevOps": ["Docker", "Kubernetes"], "Cloud": ["AWS"]},
             {"Programming Languages": ["Python"], "DevOps": ["Docker", "Kubernetes"], "Cloud": ["AWS"]}),
    ]
    result = aggregate_history_insights(rows)

    assert result["total_analyses"] == 3
    assert result["averages"]["match_score"] == {"value": 58.3, "count": 3}
    assert result["averages"]["overall_score"] == {"value": 54.0, "count": 2}
    assert result["pooled_coverage"] == {"matched": 3, "required": 7, "percent": 42.9}
    assert result["low_coverage_analyses"] == 2  # analyses with 1 and 2 recognized job skills
    assert result["categories"][0]["category"] == "Programming Languages"
    assert result["categories"][0]["coverage"] == 100.0
    assert result["categories"][0]["top_skills"][0] == "Python"
    docker = result["recurring_missing_skills"][0]
    assert docker == {"skill": "Docker", "category": "DevOps", "count": 2, "share": 66.7}
    assert [point["created_at"][:10] for point in result["trend"]] == ["2026-12-01", "2026-12-02", "2026-12-03"]
    assert result["trend"][0]["low_coverage"] is True and result["trend"][2]["low_coverage"] is False


def test_insights_endpoint_reads_saved_history(monkeypatch):
    monkeypatch.setattr(job_matcher, "SentenceTransformer", _FakeEmbeddingModel)
    _fake_ollama(monkeypatch, {"done_reason": "stop", "response": ""})
    headers, _ = _register_headers("insights@example.com")
    empty = client.get("/api/history/insights", headers=headers)
    assert empty.status_code == 200 and empty.json()["total_analyses"] == 0

    for jd in ("Need Python and Docker.", "Need Python, Docker and AWS."):
        client.post(
            "/api/resumes/parse",
            headers=headers,
            files={"file": ("resume.pdf", _make_pdf("Python developer"), "application/pdf")},
            data={"job_description": jd},
        )
    body = client.get("/api/history/insights", headers=headers).json()
    assert body["total_analyses"] == 2
    assert body["recurring_missing_skills"][0]["skill"] == "Docker"
    assert body["recurring_missing_skills"][0]["count"] == 2


def test_insights_endpoint_disabled_with_history(monkeypatch):
    headers, _ = _register_headers("disabled@example.com")
    monkeypatch.setenv("HISTORY_ENABLED", "false")
    response = client.get("/api/history/insights", headers=headers)
    assert response.status_code == 403


# --------------------------------------------------------------------------- schema migration


def test_existing_database_without_related_skills_column_is_migrated(isolated_test_database):
    connection = sqlite3.connect(isolated_test_database)
    connection.execute(
        "CREATE TABLE analysis_history (id TEXT PRIMARY KEY, created_at TEXT NOT NULL, filename TEXT NOT NULL, "
        "total_pages INTEGER NOT NULL DEFAULT 0, character_count INTEGER NOT NULL DEFAULT 0, "
        "skills_json TEXT NOT NULL DEFAULT '{}', skill_count INTEGER NOT NULL DEFAULT 0, match_score REAL, "
        "semantic_score REAL, overall_score REAL, semantic_status TEXT NOT NULL DEFAULT 'skipped', "
        "matched_skills_json TEXT NOT NULL DEFAULT '{}', missing_skills_json TEXT NOT NULL DEFAULT '{}', "
        "job_skills_json TEXT NOT NULL DEFAULT '{}', matched_skill_count INTEGER NOT NULL DEFAULT 0, "
        "missing_skill_count INTEGER NOT NULL DEFAULT 0, job_skill_count INTEGER NOT NULL DEFAULT 0, "
        "recommendations_json TEXT NOT NULL DEFAULT '[]', recommendations_available INTEGER NOT NULL DEFAULT 0, "
        "recommendations_status TEXT NOT NULL DEFAULT 'skipped', recommendations_message TEXT, recommendation_model TEXT)"
    )
    connection.execute("INSERT INTO analysis_history (id, created_at, filename) VALUES ('old', '2026-01-01', 'old.pdf')")
    connection.commit()
    connection.close()

    init_db()
    # Legacy row without user_id is preserved in DB, never returned to users, and new user-owned rows migrate cleanly.
    assert get_analysis_record("old", user_id="any-user") is None
    saved = save_analysis_record(
        user_id="user-1",
        filename="new.pdf", total_pages=1, character_count=10, skills={}, skill_count=0,
        match_score=None, semantic_score=None, overall_score=None, semantic_status="skipped",
        matched_skills={}, missing_skills={}, job_skills={}, matched_skill_count=0,
        missing_skill_count=0, job_skill_count=0, recommendations=[], recommendations_available=False,
        recommendations_status="skipped", recommendations_message=None, recommendation_model=None,
        related_skills={"Machine Learning": ["XGBoost"]},
    )
    assert get_analysis_record(saved["analysis_id"], user_id="user-1")["related_skills"] == {"Machine Learning": ["XGBoost"]}


def test_lines_repeating_prompt_instructions_are_rejected():
    raw = (
        "- To address the gap, tell the candidate to learn Redis and AWS with an example project.\n"
        "- Bullet 2: learn Docker by building a small project.\n"
        "- Learn Redis by adding a caching layer to one of your existing FastAPI projects.\n"
    )
    analysis = rs.analyze_llm_output(raw, missing_skills={"Databases": ["Redis"], "Cloud": ["AWS"], "DevOps": ["Docker"]})
    # "Bullet 2:" is a label and is stripped; "tell the candidate" repeats the prompt and is rejected.
    assert analysis.recommendations == [
        "learn Docker by building a small project.",
        "Learn Redis by adding a caching layer to one of your existing FastAPI projects.",
    ]
    assert analysis.dropped == {"instruction_echo": 1}


def test_near_copies_of_resume_lines_are_rejected():
    resume = "Data analyst. Skills: Python, Pandas, XGBoost churn model, SQL, Git. Built dashboards and REST APIs."
    raw = (
        "- Data analyst. Skills: Python, Pandas, XGBoost, SQL, Git. Built dashboards and REST APIs.\n"
        "- Learn Docker by containerizing the REST APIs behind your existing dashboards.\n"
    )
    analysis = rs.analyze_llm_output(raw, source_texts=(resume,), missing_skills={"DevOps": ["Docker"]})
    assert analysis.recommendations == ["Learn Docker by containerizing the REST APIs behind your existing dashboards."]
    assert analysis.dropped == {"echo": 1}


def test_prompt_has_no_third_person_instruction_to_copy():
    prompt = rs._build_prompt("Python developer.", "Need Python and Docker.", {"P": ["Python"]}, {"D": ["Docker"]}, 50.0, None, None)
    assert "the candidate" not in prompt
    assert "start with 'Learn Docker'" in prompt


def test_restated_prompt_instructions_are_rejected(monkeypatch):
    _fake_ollama(monkeypatch, {
        "done_reason": "stop",
        "response": (
            "- Reword your resume summary or project descriptions for this role, using only skills you already show.\n"
            "- Learn Docker by containerizing your FastAPI service and documenting the setup.\n"
        ),
    })
    result = rs.generate_recommendations(
        resume_text="Python FastAPI developer.",
        job_description="Need Python, FastAPI and Docker.",
        matched_skills={"Programming Languages": ["Python"]},
        missing_skills={"DevOps": ["Docker"]},
    )
    assert result.recommendations == ["Learn Docker by containerizing your FastAPI service and documenting the setup."]
    assert "copied from the resume, job description or prompt" in result.message


# --------------------------------------------------------------------------- concise recommendations and retries


def _sequenced_ollama(monkeypatch, responses: list, calls: list | None = None):
    """Fake Ollama that returns the given responses in order (an Exception instance is raised)."""
    queue = list(responses)

    def fake_urlopen(request, timeout=150.0):
        body = json.loads(request.data.decode("utf-8"))
        if calls is not None:
            calls.append({"temperature": body["options"]["temperature"], "timeout": timeout})
        item = queue.pop(0) if len(queue) > 1 else queue[0]
        if isinstance(item, Exception):
            raise item
        return _FakeHttpResponse(item)

    monkeypatch.setattr("app.services.recommendation_service.urllib.request.urlopen", fake_urlopen)


def _bullets(*lines: str) -> dict:
    return {"done_reason": "stop", "response": "\n".join(f"- {line}" for line in lines)}


GOOD_1 = "Quantify your FastAPI work by adding request latency and uptime numbers to your backend project bullet."
GOOD_2 = "Learn Docker by containerizing your FastAPI project and documenting the build steps in its README."
GOOD_3 = "Rewrite your summary to open with Python API development, naming your FastAPI and PostgreSQL projects."


def _generate():
    return rs.generate_recommendations(
        resume_text="Python FastAPI developer. Built REST APIs on PostgreSQL.",
        job_description="Need Python, FastAPI, PostgreSQL and Docker.",
        matched_skills={"Programming Languages": ["Python"], "Frameworks": ["FastAPI"]},
        missing_skills={"DevOps": ["Docker"]},
    )


def test_count_sentences_ignores_dots_in_names_and_abbreviations():
    assert rs.count_sentences("Learn Node.js, e.g. with Express. Build one API.") == 2
    assert rs.count_sentences("Use Vue.js vs. React for a small dashboard.") == 1
    assert rs.count_sentences("One. Two. Three.") == 3


@pytest.mark.parametrize(
    "line, reason",
    [
        ("Learn Docker now. Containerize your API. Then write a README. Then publish it.", "too_long"),
        (
            "Learn Docker by containerizing your FastAPI project and then writing a detailed README that explains "
            "every build step, every environment variable, every volume and every port so that recruiters, reviewers "
            "and hiring managers can clone it and run the whole thing locally.",
            "too_long",
        ),
        ("Show your React and Node.js skills in a clear and relevant way.", "vague"),
        ("Present your Python projects in a concise and effective manner.", "vague"),
    ],
)
def test_long_or_vague_recommendations_are_rejected(line, reason):
    analysis = rs.analyze_llm_output(f"- {line}", missing_skills={"DevOps": ["Docker"]})
    assert analysis.recommendations == []
    assert analysis.dropped == {reason: 1}


def test_two_short_sentences_are_allowed():
    line = "Learn Docker by containerizing your FastAPI project. Add the Dockerfile and run steps to its README."
    assert rs.analyze_llm_output(f"- {line}", missing_skills={"DevOps": ["Docker"]}).recommendations == [line]


def test_near_duplicates_of_earlier_recommendations_are_rejected():
    analysis = rs.analyze_llm_output(
        "- Learn Docker by containerizing your FastAPI project and documenting the build steps in the README.\n"
        f"- {GOOD_3}",
        missing_skills={"DevOps": ["Docker"]},
        already_kept=[GOOD_1, GOOD_2],
    )
    assert analysis.recommendations == [GOOD_3]
    assert analysis.dropped == {"duplicate": 1}


def test_retry_collects_exactly_three_real_recommendations(monkeypatch):
    calls: list = []
    _sequenced_ollama(
        monkeypatch,
        [
            _bullets(GOOD_1, "Highlight your Docker experience in the summary.", GOOD_2),
            _bullets(GOOD_2, GOOD_3, "Show your Python skills in a clear and relevant way."),
        ],
        calls,
    )
    result = _generate()
    assert result.status == "available"
    assert result.recommendations == [GOOD_1, GOOD_2, GOOD_3]
    assert result.message is None
    # Two real generations; the second one used a higher temperature for variety.
    assert [call["temperature"] for call in calls] == [0.3, 0.5]


def test_retry_stops_after_first_attempt_when_three_pass(monkeypatch):
    calls: list = []
    _sequenced_ollama(monkeypatch, [_bullets(GOOD_1, GOOD_2, GOOD_3)], calls)
    assert _generate().recommendations == [GOOD_1, GOOD_2, GOOD_3]
    assert len(calls) == 1


def test_retry_is_bounded_and_never_pads(monkeypatch):
    calls: list = []
    _sequenced_ollama(monkeypatch, [_bullets(GOOD_1, "Highlight your Docker experience in the summary.")], calls)
    result = _generate()
    assert len(calls) == rs.DEFAULT_OLLAMA_MAX_ATTEMPTS == 3
    assert result.recommendations == [GOOD_1]
    assert "1 of 3" in result.message and "across 3 attempts" in result.message
    assert "Missing recommendations are not filled in automatically" in result.message


def test_retry_failure_keeps_earlier_valid_recommendations(monkeypatch):
    import socket

    _sequenced_ollama(monkeypatch, [_bullets(GOOD_1, GOOD_2), socket.timeout("timed out")])
    result = _generate()
    assert result.status == "available"
    assert result.recommendations == [GOOD_1, GOOD_2]
    assert "2 of 3" in result.message


def test_retries_share_one_time_budget(monkeypatch):
    calls: list = []
    monkeypatch.setenv("OLLAMA_TIMEOUT_SECONDS", "100")
    _sequenced_ollama(monkeypatch, [_bullets(GOOD_1)], calls)
    _generate()
    assert calls[0]["timeout"] == 100.0
    assert all(call["timeout"] <= 100.0 for call in calls[1:])


def test_retry_attempts_can_be_configured(monkeypatch):
    calls: list = []
    monkeypatch.setenv("OLLAMA_MAX_ATTEMPTS", "1")
    _sequenced_ollama(monkeypatch, [_bullets(GOOD_1)], calls)
    result = _generate()
    assert len(calls) == 1
    assert "1 of 3" in result.message and "attempts" not in result.message


def test_gap_bullet_focuses_on_one_missing_skill_without_related_evidence():
    prompt = rs._build_prompt(
        "Python developer with XGBoost models.",
        "Need Python, Machine Learning, Docker and Kubernetes.",
        {"P": ["Python"]},
        {"AI": ["Machine Learning"], "DevOps": ["Docker", "Kubernetes"]},
        25.0,
        None,
        None,
        related_skills={"Machine Learning": ["XGBoost"]},
    )
    assert "start with 'Learn Docker'" in prompt
    assert "You do not have Docker yet" in prompt
    assert "one or two short sentences, at most 35 words" in prompt


def test_redaction_handles_parenthesised_country_codes():
    assert redact_contact_info("(+91) 9876543210 | +1 (555) 123-4567 | 2019 - 2023") == "[phone] | [phone] | 2019 - 2023"


@pytest.mark.parametrize(
    "raw, expected",
    [
        ("- First bullet: Add latency numbers to your FastAPI project description.", "Add latency numbers to your FastAPI project description."),
        ("- **Third recommendation:** Rename your summary to lead with Python APIs.", "Rename your summary to lead with Python APIs."),
        ("- 2nd tip - Link your GitHub repository next to each project title.", "Link your GitHub repository next to each project title."),
    ],
)
def test_ordinal_line_labels_are_stripped(raw, expected):
    assert rs.analyze_llm_output(raw).recommendations == [expected]


def test_questions_are_not_accepted_as_recommendations():
    raw = (
        "- How can you use your Python skills to demonstrate your churn model built with XGBoost?\n"
        "- How can the resume present XGBoost for a churn model? Use it in a churn prediction model.\n"
        "- Add the churn model's accuracy and dataset size to your XGBoost project bullet.\n"
    )
    analysis = rs.analyze_llm_output(raw)
    assert analysis.recommendations == ["Add the churn model's accuracy and dataset size to your XGBoost project bullet."]
    assert analysis.dropped == {"question": 2}


def test_heading_style_lines_and_prompt_phrases_are_rejected():
    raw = (
        "- How to present React and Python for web applications, using them to build scalable apps.\n"
        "- Rewrite your summary to focus on React and Node.js, avoiding generic advice.\n"
        "- Learn Docker by containerizing your Node.js and React portfolio app and adding run steps to its README.\n"
    )
    analysis = rs.analyze_llm_output(raw, missing_skills={"DevOps": ["Docker"]})
    assert analysis.recommendations == [
        "Learn Docker by containerizing your Node.js and React portfolio app and adding run steps to its README."
    ]
    assert analysis.dropped == {"question": 1, "instruction_echo": 1}


def test_only_one_learning_recommendation_per_skill():
    raw = (
        "- Learn Redis by adding a cache to your FastAPI project and measuring the response-time change.\n"
        "- Learn Redis, developing a small project to store user sessions using Redis.\n"
        "- Learn Docker by containerizing your FastAPI project and documenting the build steps.\n"
    )
    analysis = rs.analyze_llm_output(raw, missing_skills={"Databases": ["Redis"], "DevOps": ["Docker"]})
    assert [line.split()[1] for line in analysis.recommendations] == ["Redis", "Docker"]
    assert analysis.dropped == {"duplicate": 1}
    # Also across retry attempts.
    again = rs.analyze_llm_output(
        "- Learn Redis: build a leaderboard with sorted sets.",
        missing_skills={"Databases": ["Redis"]},
        already_kept=analysis.recommendations,
    )
    assert again.recommendations == [] and again.dropped == {"duplicate": 1}


@pytest.mark.parametrize(
    "line",
    [
        'Start with "Learn AWS" and name a small project to learn AWS, such as setting up a database.',
        "Learn AWS and name one small, specific project you could build with it.",
        "Highlight how they can present their Python skills in a project that uses XGBoost.",
        "I can learn Docker and a project (To-Do web application) that could be scaled using Docker.",
        "Start with 'Learn Docker' and name one small, specific project you could build with it: a Node.js API.",
        "I demonstrated expertise in building a containerized service with Docker and CI/CD tools.",
        "Use Python for data analysis and show how I can learn Docker and AWS to enhance my skills.",
    ],
)
def test_restated_prompt_or_third_person_lines_are_rejected(line):
    analysis = rs.analyze_llm_output(f"- {line}", missing_skills={"Cloud": ["AWS"]})
    assert analysis.recommendations == []
    assert analysis.dropped == {"instruction_echo": 1}


def test_doubled_list_markers_are_stripped():
    raw = "- - Learn Redis by caching API responses in your FastAPI project.\n1. - Add uptime numbers to your FastAPI project."
    assert rs.analyze_llm_output(raw).recommendations == [
        "Learn Redis by caching API responses in your FastAPI project.",
        "Add uptime numbers to your FastAPI project.",
    ]
