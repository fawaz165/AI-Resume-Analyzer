from io import BytesIO
import json
from pathlib import Path
import sqlite3

import numpy as np
import pymupdf as fitz
import pytest
from fastapi.testclient import TestClient

from app.database import DEFAULT_DB_PATH, HistoryDatabaseError, get_db_path, init_db
from app.main import app
import app.services.job_matcher as job_matcher

client = TestClient(app)


class FakeHistoryEmbeddingModel:
    """Deterministic lightweight replacement for SentenceTransformer('all-MiniLM-L6-v2')."""

    def __init__(self, model_name: str = "all-MiniLM-L6-v2", **_kwargs) -> None:
        self.model_name = model_name

    def encode(self, chunks):
        vectors = []
        for text in chunks:
            lowered = text.lower()
            vectors.append(
                np.array(
                    [
                        float("python" in lowered or "fastapi" in lowered),
                        float("postgresql" in lowered or "docker" in lowered),
                        float("react" in lowered or "aws" in lowered),
                        1.0,
                    ],
                    dtype=float,
                )
            )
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
def mock_ai_services(monkeypatch):
    monkeypatch.setattr(job_matcher, "SentenceTransformer", FakeHistoryEmbeddingModel)
    monkeypatch.setattr(
        "app.services.recommendation_service.urllib.request.urlopen",
        lambda req, timeout=150.0: _FakeHttpResponse(
            {
                "response": (
                    "- Highlight your Python and FastAPI backend API experience.\n"
                    "- Emphasize your PostgreSQL schema design skills.\n"
                    "- Note willingness to ramp up on Docker container workflows."
                )
            }
        ),
    )


def _make_pdf(text: str) -> bytes:
    document = fitz.open()
    page = document.new_page()
    page.insert_text((72, 72), text)
    output = BytesIO()
    document.save(output)
    document.close()
    return output.getvalue()


def test_default_database_path_targets_backend_data_resumeai_db():
    expected = Path(__file__).resolve().parents[1] / "data" / "resumeai.db"
    assert DEFAULT_DB_PATH == expected
    assert DEFAULT_DB_PATH.parts[-3:] == ("backend", "data", "resumeai.db")


def test_completed_analysis_persists_returns_id_and_lists_cleanly():
    pdf_bytes = _make_pdf("Taylor Engineer\nBuilt Python FastAPI PostgreSQL microservices.")
    job_description = "Seeking a backend developer with Python, FastAPI, PostgreSQL, and Docker."

    parse_response = client.post(
        "/api/resumes/parse",
        files={"file": ("taylor_cv.pdf", pdf_bytes, "application/pdf")},
        data={"job_description": job_description},
    )

    assert parse_response.status_code == 200
    parsed = parse_response.json()
    analysis_id = parsed["analysis_id"]
    assert isinstance(analysis_id, str) and len(analysis_id) >= 32
    assert parsed["created_at"]

    list_response = client.get("/api/history")
    assert list_response.status_code == 200
    history_payload = list_response.json()
    assert history_payload["total"] == 1
    assert len(history_payload["items"]) == 1

    item = history_payload["items"][0]
    assert item["id"] == analysis_id
    assert item["created_at"] == parsed["created_at"]
    assert item["filename"] == "taylor_cv.pdf"
    assert item["match_score"] == parsed["match_score"]
    assert item["semantic_score"] == parsed["semantic_score"]
    assert item["overall_score"] == parsed["overall_score"]
    assert item["matched_skills"] == parsed["matched_skills"]
    assert item["missing_skills"] == parsed["missing_skills"]
    assert item["recommendations_available"] is True
    assert item["recommendations_count"] == 3

    detail_response = client.get(f"/api/history/{analysis_id}")
    assert detail_response.status_code == 200
    detail = detail_response.json()
    assert detail["id"] == analysis_id
    assert detail["analysis_id"] == analysis_id
    assert detail["filename"] == "taylor_cv.pdf"
    assert detail["skills"] == parsed["skills"]
    assert detail["job_skills"] == parsed["job_skills"]
    assert detail["matched_skills"] == parsed["matched_skills"]
    assert detail["missing_skills"] == parsed["missing_skills"]
    assert detail["recommendations"] == parsed["recommendations"]


def test_privacy_raw_pdf_resume_text_and_job_description_never_stored():
    secret_resume_phrase = "PRIVATE_SSN_MARKER_987654321"
    secret_jd_phrase = "CONFIDENTIAL_INTERNAL_PROJECT_CODENAME_ORION"
    pdf_bytes = _make_pdf(
        f"Jordan Candidate {secret_resume_phrase}\nExperience with Python and FastAPI."
    )
    jd_text = f"Hiring for {secret_jd_phrase}. Skills needed: Python, FastAPI, Docker."

    response = client.post(
        "/api/resumes/parse",
        files={"file": ("private_resume.pdf", pdf_bytes, "application/pdf")},
        data={"job_description": jd_text},
    )
    assert response.status_code == 200
    analysis_id = response.json()["analysis_id"]

    db_path = get_db_path()
    assert db_path.exists()

    raw_db_bytes = db_path.read_bytes()
    assert secret_resume_phrase.encode("utf-8") not in raw_db_bytes
    assert secret_jd_phrase.encode("utf-8") not in raw_db_bytes
    assert b"%PDF-" not in raw_db_bytes

    conn = sqlite3.connect(db_path)
    try:
        columns = {row[1] for row in conn.execute("PRAGMA table_info(analysis_history)").fetchall()}
    finally:
        conn.close()

    assert "extracted_text" not in columns
    assert "job_description" not in columns
    assert "pdf_bytes" not in columns
    assert "file_path" not in columns

    detail = client.get(f"/api/history/{analysis_id}").json()
    assert "extracted_text" not in detail
    assert "job_description" not in detail
    assert secret_resume_phrase not in json.dumps(detail)
    assert secret_jd_phrase not in json.dumps(detail)


def test_delete_history_record_and_not_found_handling():
    pdf_a = _make_pdf("Candidate One\nPython FastAPI")
    pdf_b = _make_pdf("Candidate Two\nReact TypeScript")

    res_a = client.post(
        "/api/resumes/parse",
        files={"file": ("first.pdf", pdf_a, "application/pdf")},
        data={"job_description": "Need Python and FastAPI"},
    )
    res_b = client.post(
        "/api/resumes/parse",
        files={"file": ("second.pdf", pdf_b, "application/pdf")},
        data={"job_description": "Need React and TypeScript"},
    )
    id_a = res_a.json()["analysis_id"]
    id_b = res_b.json()["analysis_id"]
    assert id_a != id_b

    # SQL-injection-like ID safely returns 404 without harming other rows.
    injection_resp = client.get("/api/history/' OR '1'='1")
    assert injection_resp.status_code == 404

    delete_injection = client.delete("/api/history/' OR '1'='1")
    assert delete_injection.status_code == 404

    # Delete first record.
    delete_resp = client.delete(f"/api/history/{id_a}")
    assert delete_resp.status_code == 200
    assert delete_resp.json()["deleted_id"] == id_a

    # Deleted record is gone, second remains.
    assert client.get(f"/api/history/{id_a}").status_code == 404
    assert client.delete(f"/api/history/{id_a}").status_code == 404

    listing = client.get("/api/history").json()
    assert listing["total"] == 1
    assert listing["items"][0]["id"] == id_b


def test_database_errors_handled_gracefully(monkeypatch):
    def fail_save(**_kwargs):
        raise HistoryDatabaseError("disk full")

    def fail_list(**_kwargs):
        raise HistoryDatabaseError("locked")

    monkeypatch.setattr("app.routes.resumes.save_analysis_record", fail_save)
    monkeypatch.setattr("app.routes.history.list_analysis_records", fail_list)

    pdf_bytes = _make_pdf("Python developer resume text")
    parse_response = client.post(
        "/api/resumes/parse",
        files={"file": ("resilient.pdf", pdf_bytes, "application/pdf")},
        data={"job_description": "Looking for Python engineer."},
    )
    assert parse_response.status_code == 200
    assert parse_response.json()["analysis_id"] is None

    history_response = client.get("/api/history")
    assert history_response.status_code == 500
    assert "history database" in history_response.json()["detail"].lower()


def test_cors_allows_delete_on_history_endpoints():
    response = client.options(
        "/api/history/test-id",
        headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "DELETE",
        },
    )
    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == "http://localhost:5173"
    assert "DELETE" in response.headers["access-control-allow-methods"]
