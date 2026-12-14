import builtins
from io import BytesIO
import threading
import time

import numpy as np
import pymupdf as fitz
import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.routes.resumes import reset_analysis_cache
import app.services.job_matcher as job_matcher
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


@pytest.fixture(autouse=True)
def mock_ai_dependencies(monkeypatch):
    """Prevent SentenceTransformer model downloads during tests."""
    reset_embedding_model_cache()
    reset_analysis_cache()
    monkeypatch.setattr(job_matcher, "SentenceTransformer", FakeEmbeddingModel)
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
    recommendation_calls = 0
    import app.routes.resumes as resumes_route

    original_generate = resumes_route.generate_recommendations

    def counting_generate(*args, **kwargs):
        nonlocal recommendation_calls
        recommendation_calls += 1
        return original_generate(*args, **kwargs)

    monkeypatch.setattr(resumes_route, "generate_recommendations", counting_generate)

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
    assert recommendation_calls == 1
    assert any("PDF extraction completed" in rec.message for rec in caplog.records)
    assert any("AI pipeline timings" in rec.message for rec in caplog.records)
    assert any("Reusing cached analysis result" in rec.message for rec in caplog.records)


def test_concurrent_cold_start_initialization_completes_before_inference(monkeypatch):
    reset_embedding_model_cache()
    init_started = threading.Event()
    concurrent_started = threading.Event()
    init_finished = threading.Event()
    init_calls = 0
    init_count_lock = threading.Lock()
    numpy_import_after_init: list[bool] = []
    encode_after_init: list[bool] = []

    class SlowInitFakeModel(FakeEmbeddingModel):
        def __init__(self, model_name: str = "all-MiniLM-L6-v2", **kwargs) -> None:
            nonlocal init_calls
            with init_count_lock:
                init_calls += 1
            init_started.set()
            concurrent_started.wait(timeout=2.0)
            time.sleep(0.05)
            super().__init__(model_name)
            init_finished.set()

        def encode(self, chunks):
            encode_after_init.append(init_finished.is_set())
            return super().encode(chunks)

    original_import = builtins.__import__

    def tracking_import(name, globals=None, locals=None, fromlist=(), level=0):
        if name == "numpy" and threading.current_thread() is not threading.main_thread():
            numpy_import_after_init.append(init_finished.is_set())
        return original_import(name, globals, locals, fromlist, level)

    monkeypatch.setattr(job_matcher, "SentenceTransformer", SlowInitFakeModel)
    monkeypatch.setattr(builtins, "__import__", tracking_import)

    results = []
    errors = []

    def run_match() -> None:
        try:
            concurrent_started.set()
            res = match_resume_to_job(
                {"Programming Languages": ["Python"], "Frameworks & Libraries": ["FastAPI"]},
                "Hiring backend engineer with Python, FastAPI, and PostgreSQL.",
                resume_text="Backend engineer building Python FastAPI APIs.",
            )
            results.append(res)
        except Exception as exc:
            errors.append(exc)

    preload_thread = threading.Thread(target=job_matcher.preload_embedding_model)
    preload_thread.start()
    assert init_started.wait(timeout=2.0)

    workers = [threading.Thread(target=run_match) for _ in range(3)]
    for worker in workers:
        worker.start()

    preload_thread.join(timeout=5.0)
    for worker in workers:
        worker.join(timeout=5.0)

    assert not preload_thread.is_alive()
    assert all(not worker.is_alive() for worker in workers)
    assert errors == []
    assert init_calls == 1
    assert len(results) == 3
    assert len(numpy_import_after_init) == 3
    assert all(numpy_import_after_init)
    assert len(encode_after_init) == 6
    assert all(encode_after_init)
    for res in results:
        assert res.semantic_status == "available"
        assert isinstance(res.semantic_score, float)
        assert isinstance(res.overall_score, float)


def test_onnx_variant_and_cache_dir_helpers(monkeypatch, tmp_path):
    monkeypatch.setenv("ONNX_MODEL_DIR", str(tmp_path / "custom-onnx"))
    monkeypatch.setenv("SEMANTIC_ONNX_VARIANT", "int8")
    assert job_matcher.get_onnx_cache_dir() == tmp_path / "custom-onnx"
    assert job_matcher.get_onnx_variant() == "int8"

    monkeypatch.setenv("SEMANTIC_ONNX_VARIANT", "unknown-value")
    assert job_matcher.get_onnx_variant() == "fp32"

    with pytest.raises(FileNotFoundError):
        job_matcher.ensure_onnx_model_files(local_files_only=True)
