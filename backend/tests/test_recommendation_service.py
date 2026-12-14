"""Unit and integration tests for the deterministic rule-based recommendation engine."""
from io import BytesIO
import socket
import urllib.request

import numpy as np
import pymupdf as fitz
import pytest
from fastapi.testclient import TestClient

from app.main import app
import app.services.job_matcher as job_matcher
from app.services.recommendation_service import (
    RECOMMENDATION_ENGINE_NAME,
    RecommendationResult,
    flatten_skills,
    format_skills_by_category,
    generate_recommendations,
)

client = TestClient(app)


class FakeEmbeddingModel:
    def __init__(self, model_name: str = "all-MiniLM-L6-v2") -> None:
        self.model_name = model_name

    def encode(self, chunks):
        return np.vstack([np.array([float("python" in text.lower()), 1.0], dtype=float) for text in chunks])


def _make_pdf(text: str) -> bytes:
    document = fitz.open()
    page = document.new_page()
    page.insert_text((72, 72), text)
    output = BytesIO()
    document.save(output)
    document.close()
    return output.getvalue()


def test_flatten_and_format_skills_handle_dict_list_and_empty():
    assert flatten_skills(None) == []
    assert flatten_skills({}) == []
    assert flatten_skills({"Languages": ["Python", "python"], "Web": ["FastAPI"]}) == ["Python", "FastAPI"]
    assert flatten_skills(["Python", "  ", "FastAPI", "python"]) == ["Python", "FastAPI"]

    assert format_skills_by_category(None) == "None detected"
    assert format_skills_by_category({}) == "None detected"
    assert format_skills_by_category({"Languages": ["Python", "SQL"], "Empty": []}) == "- Languages: Python, SQL"
    assert format_skills_by_category(["Python", "SQL"]) == "Python, SQL"


@pytest.mark.parametrize(
    "resume_text,job_description",
    [
        (None, "Need Python and Docker."),
        ("", "Need Python and Docker."),
        ("   \n ", "Need Python and Docker."),
        ("Python FastAPI developer", None),
        ("Python FastAPI developer", ""),
        ("Python FastAPI developer", "   "),
    ],
)
def test_generate_recommendations_skips_missing_or_blank_inputs(resume_text, job_description):
    result = generate_recommendations(resume_text=resume_text, job_description=job_description)

    assert isinstance(result, RecommendationResult)
    assert result.available is False
    assert result.status == "skipped"
    assert result.recommendations == []
    assert result.model == RECOMMENDATION_ENGINE_NAME
    assert "Provide both a resume and a job description" in result.message


def test_generate_recommendations_orders_mandatory_gaps_related_evidence_and_strengths():
    result = generate_recommendations(
        resume_text="Senior Python FastAPI engineer building REST APIs with XGBoost churn models.",
        job_description="Looking for a Backend Engineer skilled in Python, FastAPI, Docker, and Machine Learning.",
        matched_skills={"Programming Languages": ["Python"], "Frameworks": ["FastAPI"]},
        missing_skills={"DevOps": ["Docker"], "AI & Machine Learning": ["Machine Learning"]},
        match_score=50.0,
        semantic_score=74.0,
        related_skills={"Machine Learning": ["XGBoost"]},
    )

    assert result.available is True
    assert result.status == "available"
    assert result.model == RECOMMENDATION_ENGINE_NAME
    assert result.message is None
    assert len(result.recommendations) == 3
    assert result.recommendations[0].startswith("Learn Docker")
    assert "XGBoost" in result.recommendations[1]
    assert "Machine Learning" in result.recommendations[1]
    assert "without overstating direct proficiency" in result.recommendations[1]
    assert "Python and FastAPI" in result.recommendations[2]


def test_generate_recommendations_respects_semantic_alignment_and_secondary_quantification():
    result = generate_recommendations(
        resume_text="Built REST APIs with Python, FastAPI, PostgreSQL, and Docker.",
        job_description="Hiring a Backend Engineer with Python and FastAPI expertise.",
        matched_skills={"Programming Languages": ["Python"], "Frameworks": ["FastAPI"]},
        missing_skills={},
        match_score=100.0,
        semantic_score=48.0,
    )

    assert result.available is True
    assert result.status == "available"
    assert result.model == RECOMMENDATION_ENGINE_NAME
    assert len(result.recommendations) == 3
    assert any("measurable delivery or reliability outcomes" in item for item in result.recommendations)
    assert any("currently 48%" in item for item in result.recommendations)
    assert any("concrete metrics already supported by your resume" in item for item in result.recommendations)


def test_generate_recommendations_adds_unverified_and_nice_to_have_guidance():
    result = generate_recommendations(
        resume_text="Python developer working with FastAPI.",
        job_description=(
            "Requirements:\n"
            "- 3+ years of experience with Python\n"
            "- 2+ years of experience in fintech\n"
            "Nice to have:\n"
            "- GraphQL and Redis\n"
        ),
        matched_skills={"Programming Languages": ["Python"]},
        missing_skills={},
        match_score=100.0,
        semantic_score=82.0,
    )

    assert result.available is True
    assert len(result.recommendations) >= 2
    assert any("Add concrete dates, scope, or team outcomes" in item for item in result.recommendations)
    assert any("nice-to-have" in item.lower() for item in result.recommendations)


def test_generate_recommendations_handles_non_technical_jd_safely():
    result = generate_recommendations(
        resume_text="Operations coordinator managing schedules, vendor invoicing, and team onboarding.",
        job_description="Seeking an organized Operations Specialist to coordinate calendars and cross-functional meetings.",
    )

    assert result.available is True
    assert result.status == "available"
    assert result.model == RECOMMENDATION_ENGINE_NAME
    assert len(result.recommendations) == 1
    assert "general role alignment" in result.message


def test_generate_recommendations_makes_no_network_calls(monkeypatch):
    def fail_network(*args, **kwargs):
        raise AssertionError("Rule-based recommendations must not make HTTP or socket requests.")

    monkeypatch.setattr(urllib.request, "urlopen", fail_network)
    monkeypatch.setattr(socket, "create_connection", fail_network)

    result = generate_recommendations(
        resume_text="Python FastAPI backend developer.",
        job_description="Need Python, FastAPI, Docker, and PostgreSQL.",
    )

    assert result.available is True
    assert result.status == "available"
    assert result.model == RECOMMENDATION_ENGINE_NAME
    assert len(result.recommendations) >= 2


def test_parse_endpoint_saves_rule_based_recommendations_in_history(monkeypatch):
    monkeypatch.setattr(job_matcher, "SentenceTransformer", FakeEmbeddingModel)

    reg = client.post(
        "/api/auth/register",
        json={"email": "rulebased@example.com", "password": "strongpassword123"},
    )
    assert reg.status_code == 201
    headers = {"Authorization": f"Bearer {reg.json()['access_token']}"}

    response = client.post(
        "/api/resumes/parse",
        headers=headers,
        files={"file": ("resume.pdf", _make_pdf("Python developer with FastAPI and SQL experience."), "application/pdf")},
        data={"job_description": "Hiring Backend Engineer with Python, FastAPI, and Docker."},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["recommendations_available"] is True
    assert body["recommendations_status"] == "available"
    assert body["recommendation_model"] == RECOMMENDATION_ENGINE_NAME
    assert len(body["recommendations"]) >= 2
    assert any("Docker" in rec for rec in body["recommendations"])

    history = client.get("/api/history", headers=headers)
    assert history.status_code == 200
    saved_summary = history.json()["items"][0]
    assert saved_summary["recommendations_available"] is True
    assert saved_summary["recommendations_count"] == len(body["recommendations"])

    detail = client.get(f"/api/history/{body['analysis_id']}", headers=headers)
    assert detail.status_code == 200
    detail_json = detail.json()
    assert detail_json["recommendation_model"] == RECOMMENDATION_ENGINE_NAME
    assert detail_json["recommendations"] == body["recommendations"]
