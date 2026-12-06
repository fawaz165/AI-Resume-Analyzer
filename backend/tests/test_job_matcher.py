from io import BytesIO
import json

import numpy as np
import pymupdf as fitz
import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.routes.resumes import reset_analysis_cache
import app.services.job_matcher as job_matcher
import app.services.recommendation_service as rs_module
from app.services.job_matcher import chunk_text, match_resume_to_job, reset_embedding_model_cache

client = TestClient(app)


class FakeEmbeddingModel:
    """Deterministic lightweight replacement for SentenceTransformer('all-MiniLM-L6-v2')."""

    def __init__(self, model_name: str = "all-MiniLM-L6-v2") -> None:
        self.model_name = model_name
        self.calls: list[list[str]] = []

    def encode(self, chunks):
        self.calls.append(list(chunks))
        vectors = []
        for text in chunks:
            lowered = text.lower()
            vec = np.array(
                [
                    float("python" in lowered or "fastapi" in lowered or "backend" in lowered),
                    float("react" in lowered or "typescript" in lowered or "frontend" in lowered),
                    float("postgres" in lowered or "docker" in lowered or "aws" in lowered),
                    1.0,
                ],
                dtype=float,
            )
            vectors.append(vec)
        return np.vstack(vectors)


class _FakeHttpResponse:
    def __init__(self, payload: dict) -> None:
        self._raw = json.dumps(payload).encode("utf-8")

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False

    def read(self) -> bytes:
        return self._raw


@pytest.fixture(autouse=True)
def mock_ai_dependencies(monkeypatch):
    """Prevent model downloads or live Ollama network calls during tests."""
    reset_embedding_model_cache()
    reset_analysis_cache()
    monkeypatch.setattr(job_matcher, "SentenceTransformer", FakeEmbeddingModel)
    monkeypatch.setattr(
        "app.services.recommendation_service.urllib.request.urlopen",
        lambda req, timeout=150.0: _FakeHttpResponse(
            {
                "response": (
                    "- Emphasize your Python and FastAPI backend services directly in your summary.\n"
                    "- Highlight hands-on PostgreSQL schema and query work.\n"
                    "- Learn AWS basics by deploying a small React and FastAPI project to the cloud."
                )
            }
        ),
    )
    yield
    reset_embedding_model_cache()
    reset_analysis_cache()


def _make_pdf(text: str) -> bytes:
    document = fitz.open()
    page = document.new_page()
    page.insert_text((72, 72), text)
    output = BytesIO()
    document.save(output)
    document.close()
    return output.getvalue()


def test_full_match_returns_100_and_no_missing_skills():
    resume_skills = {
        "Programming Languages": ["Python", "TypeScript"],
        "Frameworks & Libraries": ["FastAPI", "React"],
        "Databases": ["PostgreSQL"],
        "DevOps": ["Docker"],
    }
    job_description = (
        "Looking for an engineer skilled in Python, TS, FastAPI, ReactJS, Postgres, and Docker."
    )

    result = match_resume_to_job(resume_skills, job_description)

    assert result.match_score == 100.0
    assert result.semantic_score is None
    assert result.overall_score is None
    assert result.job_skill_count == 6
    assert result.matched_skill_count == 6
    assert result.missing_skill_count == 0
    assert result.matched_skills == {
        "Programming Languages": ["Python", "TypeScript"],
        "Frameworks & Libraries": ["FastAPI", "React"],
        "Databases": ["PostgreSQL"],
        "DevOps": ["Docker"],
    }
    assert result.missing_skills == {}


def test_partial_match_groups_matched_and_missing_skills_by_category():
    resume_skills = {
        "Programming Languages": ["Python"],
        "Frameworks & Libraries": ["FastAPI"],
        "Databases": ["PostgreSQL"],
    }
    job_description = (
        "Requirements: Python, FastAPI, React, Postgres, Redis, Docker, and Kubernetes."
    )

    result = match_resume_to_job(resume_skills, job_description)

    assert result.job_skill_count == 7
    assert result.matched_skill_count == 3
    assert result.missing_skill_count == 4
    assert result.match_score == 42.9
    assert result.matched_skills == {
        "Programming Languages": ["Python"],
        "Frameworks & Libraries": ["FastAPI"],
        "Databases": ["PostgreSQL"],
    }
    assert result.missing_skills == {
        "Frameworks & Libraries": ["React"],
        "Databases": ["Redis"],
        "DevOps": ["Docker", "Kubernetes"],
    }


def test_no_match_returns_zero_when_job_has_recognized_skills():
    resume_skills = {
        "Programming Languages": ["Python"],
        "Databases": ["SQLite"],
    }
    job_description = "Seeking a Java, Spring Boot, AWS, and Terraform specialist."

    result = match_resume_to_job(resume_skills, job_description)

    assert result.job_skill_count == 4
    assert result.matched_skill_count == 0
    assert result.missing_skill_count == 4
    assert result.match_score == 0.0
    assert result.matched_skills == {}
    assert result.missing_skills == {
        "Programming Languages": ["Java"],
        "Frameworks & Libraries": ["Spring Boot"],
        "Cloud": ["AWS"],
        "DevOps": ["Terraform"],
    }


def test_empty_and_non_technical_job_descriptions_return_none_score():
    resume_skills = {"Programming Languages": ["Python"]}

    for candidate in (None, "", "   \n\t ", "Strong communication, leadership, and time management."):
        result = match_resume_to_job(
            resume_skills,
            candidate,
            resume_text="Experienced Python developer building web services.",
        )
        assert result.match_score is None
        assert result.overall_score is None
        assert result.job_skill_count == 0
        assert result.matched_skill_count == 0
        assert result.missing_skill_count == 0
        assert result.matched_skills == {}
        assert result.missing_skills == {}


def test_semantic_similarity_and_weighted_overall_score_with_chunking():
    long_resume = " ".join(["Backend engineer building Python FastAPI PostgreSQL APIs."] * 70)
    long_job = " ".join(["Looking for Python FastAPI PostgreSQL backend engineer."] * 60)

    chunks = chunk_text(long_resume, max_words=160, overlap_words=30)
    assert len(chunks) > 1

    result = match_resume_to_job(
        {"Programming Languages": ["Python"], "Frameworks & Libraries": ["FastAPI"]},
        long_job,
        resume_text=long_resume,
    )

    assert result.match_score == 66.7
    assert result.semantic_score == 100.0
    assert result.semantic_status == "available"
    assert result.overall_score == round((0.4 * 66.7) + (0.6 * 100.0), 1)


def test_missing_embedding_model_degrades_gracefully(monkeypatch):
    reset_embedding_model_cache()

    def broken_model(_name):
        raise OSError("Model weights not found locally")

    monkeypatch.setattr(job_matcher, "SentenceTransformer", broken_model)

    result = match_resume_to_job(
        {"Programming Languages": ["Python"]},
        "Seeking Python and Docker engineer.",
        resume_text="Experienced Python engineer.",
    )

    assert result.match_score == 50.0
    assert result.semantic_score is None
    assert result.semantic_status == "unavailable"
    assert result.overall_score is None


def test_parse_endpoint_preserves_backward_compatibility_without_job_description():
    pdf_bytes = _make_pdf("Taylor Sample\nSkills: Python, FastAPI, PostgreSQL")

    response = client.post(
        "/api/resumes/parse",
        files={"file": ("resume.pdf", pdf_bytes, "application/pdf")},
    )

    assert response.status_code == 200
    data = response.json()
    assert data["success"] is True
    assert data["filename"] == "resume.pdf"
    assert data["total_pages"] == 1
    assert data["character_count"] > 0
    assert "Taylor Sample" in data["extracted_text"]
    assert data["skills"] == {
        "Programming Languages": ["Python"],
        "Frameworks & Libraries": ["FastAPI"],
        "Databases": ["PostgreSQL"],
    }
    assert data["skill_count"] == 3
    assert data["match_score"] is None
    assert data["semantic_score"] is None
    assert data["overall_score"] is None
    assert data["matched_skills"] == {}
    assert data["missing_skills"] == {}
    assert data["matched_skill_count"] == 0
    assert data["missing_skill_count"] == 0
    assert data["job_skill_count"] == 0
    assert data["recommendations"] == []
    assert data["recommendations_available"] is False


def test_parse_endpoint_matches_resume_against_job_description():
    pdf_bytes = _make_pdf("Alex Sample\nBackend engineer using Python, FastAPI, Postgres, Docker")

    response = client.post(
        "/api/resumes/parse",
        files={"file": ("alex_resume.pdf", pdf_bytes, "application/pdf")},
        data={
            "job_description": (
                "Hiring backend engineer with Python, FastAPI, PostgreSQL, React, and AWS."
            )
        },
    )

    assert response.status_code == 200
    data = response.json()
    assert data["match_score"] == 60.0
    assert isinstance(data["semantic_score"], float)
    assert 0.0 <= data["semantic_score"] <= 100.0
    assert data["overall_score"] == round((0.4 * data["match_score"]) + (0.6 * data["semantic_score"]), 1)
    assert data["job_skill_count"] == 5
    assert data["matched_skill_count"] == 3
    assert data["missing_skill_count"] == 2
    assert data["matched_skills"] == {
        "Programming Languages": ["Python"],
        "Frameworks & Libraries": ["FastAPI"],
        "Databases": ["PostgreSQL"],
    }
    assert data["missing_skills"] == {
        "Frameworks & Libraries": ["React"],
        "Cloud": ["AWS"],
    }
    assert data["job_skills"] == {
        "Programming Languages": ["Python"],
        "Frameworks & Libraries": ["FastAPI", "React"],
        "Databases": ["PostgreSQL"],
        "Cloud": ["AWS"],
    }
    assert data["recommendations_available"] is True
    assert len(data["recommendations"]) == 3


def test_parse_endpoint_returns_null_score_when_job_description_has_no_recognized_skills():
    pdf_bytes = _make_pdf("Alex Sample\nSkills: Python, Docker")

    response = client.post(
        "/api/resumes/parse",
        files={"file": ("alex_resume.pdf", pdf_bytes, "application/pdf")},
        data={"job_description": "Seeking an organized coordinator with great communication skills."},
    )

    assert response.status_code == 200
    data = response.json()
    assert data["match_score"] is None
    assert data["overall_score"] is None
    assert data["semantic_score"] is not None
    assert data["job_skill_count"] == 0
    assert data["matched_skills"] == {}
    assert data["missing_skills"] == {}


def test_embedding_model_prefers_local_cache_and_reuses_singleton(monkeypatch):
    reset_embedding_model_cache()
    init_calls: list[tuple[str, dict]] = []

    class LocalAwareFakeModel(FakeEmbeddingModel):
        def __init__(self, model_name: str = "all-MiniLM-L6-v2", **kwargs) -> None:
            init_calls.append((model_name, kwargs))
            super().__init__(model_name)

    monkeypatch.setattr(job_matcher, "SentenceTransformer", LocalAwareFakeModel)

    first = match_resume_to_job(
        {"Programming Languages": ["Python"]},
        "Need Python engineer.",
        resume_text="Python developer.",
    )
    second = match_resume_to_job(
        {"Programming Languages": ["Python"]},
        "Need Python engineer.",
        resume_text="Python developer.",
    )

    assert first.semantic_score is not None
    assert second.semantic_score == first.semantic_score
    assert init_calls == [("all-MiniLM-L6-v2", {"local_files_only": True})]


def test_retry_for_identical_resume_and_jd_avoids_duplicate_inference(monkeypatch, caplog):
    ollama_calls = 0

    def counting_urlopen(req, timeout=150.0):
        nonlocal ollama_calls
        ollama_calls += 1
        return _FakeHttpResponse(
            {
                "response": (
                    "- Highlight Python and FastAPI experience.\n"
                    "- Demonstrate PostgreSQL query optimization."
                )
            }
        )

    monkeypatch.setattr("app.services.recommendation_service.urllib.request.urlopen", counting_urlopen)

    pdf_bytes = _make_pdf("Alex Sample\nPython FastAPI PostgreSQL backend engineer")
    jd = "Looking for Python, FastAPI, PostgreSQL, and AWS."

    with caplog.at_level("INFO", logger="resumeai.timing"):
        resp1 = client.post(
            "/api/resumes/parse",
            files={"file": ("alex.pdf", pdf_bytes, "application/pdf")},
            data={"job_description": jd},
        )
        resp2 = client.post(
            "/api/resumes/parse",
            files={"file": ("alex.pdf", pdf_bytes, "application/pdf")},
            data={"job_description": jd},
        )

    assert resp1.status_code == 200
    assert resp2.status_code == 200
    assert resp1.json() == resp2.json()
    # Only 2 of 3 lines pass, so the first request retries (3 real attempts); the identical
    # second request reuses the cached result and makes no new Ollama call.
    assert ollama_calls == rs_module.DEFAULT_OLLAMA_MAX_ATTEMPTS
    assert any("PDF extraction completed" in rec.message for rec in caplog.records)
    assert any("AI pipeline timings" in rec.message for rec in caplog.records)
    assert any("Reusing cached analysis result" in rec.message for rec in caplog.records)
