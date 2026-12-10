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


def _register_and_headers(test_client: TestClient, email: str = "user@example.com") -> tuple[dict[str, str], str]:
    resp = test_client.post(
        "/api/auth/register",
        json={"email": email, "password": "strongpassword123", "full_name": "Test User"},
    )
    assert resp.status_code == 201
    body = resp.json()
    return {"Authorization": f"Bearer {body['access_token']}"}, body["user"]["id"]


def test_default_database_path_targets_backend_data_resumeai_db():
    expected = Path(__file__).resolve().parents[1] / "data" / "resumeai.db"
    assert DEFAULT_DB_PATH == expected
    assert DEFAULT_DB_PATH.parts[-3:] == ("backend", "data", "resumeai.db")


def test_completed_analysis_persists_returns_id_and_lists_cleanly():
    headers, _ = _register_and_headers(client, "taylor@example.com")
    pdf_bytes = _make_pdf("Taylor Engineer\nBuilt Python FastAPI PostgreSQL microservices.")
    job_description = "Seeking a backend developer with Python, FastAPI, PostgreSQL, and Docker."

    parse_response = client.post(
        "/api/resumes/parse",
        headers=headers,
        files={"file": ("taylor_cv.pdf", pdf_bytes, "application/pdf")},
        data={"job_description": job_description},
    )

    assert parse_response.status_code == 200
    parsed = parse_response.json()
    analysis_id = parsed["analysis_id"]
    assert isinstance(analysis_id, str) and len(analysis_id) >= 32
    assert parsed["created_at"]

    list_response = client.get("/api/history", headers=headers)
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

    detail_response = client.get(f"/api/history/{analysis_id}", headers=headers)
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
    headers, user_id = _register_and_headers(client, "jordan@example.com")
    secret_resume_phrase = "PRIVATE_SSN_MARKER_987654321"
    secret_jd_phrase = "CONFIDENTIAL_INTERNAL_PROJECT_CODENAME_ORION"
    pdf_bytes = _make_pdf(
        f"Jordan Candidate {secret_resume_phrase}\nExperience with Python and FastAPI."
    )
    jd_text = f"Hiring for {secret_jd_phrase}. Skills needed: Python, FastAPI, Docker."

    response = client.post(
        "/api/resumes/parse",
        headers=headers,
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
        stored_user_id = conn.execute("SELECT user_id FROM analysis_history WHERE id = ?", (analysis_id,)).fetchone()[0]
    finally:
        conn.close()

    assert stored_user_id == user_id
    assert "extracted_text" not in columns
    assert "job_description" not in columns
    assert "pdf_bytes" not in columns
    assert "file_path" not in columns

    detail = client.get(f"/api/history/{analysis_id}", headers=headers).json()
    assert "extracted_text" not in detail
    assert "job_description" not in detail
    assert secret_resume_phrase not in json.dumps(detail)
    assert secret_jd_phrase not in json.dumps(detail)


def test_delete_history_record_and_not_found_handling():
    headers, _ = _register_and_headers(client, "delete@example.com")
    pdf_a = _make_pdf("Candidate One\nPython FastAPI")
    pdf_b = _make_pdf("Candidate Two\nReact TypeScript")

    res_a = client.post(
        "/api/resumes/parse",
        headers=headers,
        files={"file": ("first.pdf", pdf_a, "application/pdf")},
        data={"job_description": "Need Python and FastAPI"},
    )
    res_b = client.post(
        "/api/resumes/parse",
        headers=headers,
        files={"file": ("second.pdf", pdf_b, "application/pdf")},
        data={"job_description": "Need React and TypeScript"},
    )
    id_a = res_a.json()["analysis_id"]
    id_b = res_b.json()["analysis_id"]
    assert id_a != id_b

    # SQL-injection-like ID safely returns 404 without harming other rows.
    injection_resp = client.get("/api/history/' OR '1'='1", headers=headers)
    assert injection_resp.status_code == 404

    delete_injection = client.delete("/api/history/' OR '1'='1", headers=headers)
    assert delete_injection.status_code == 404

    # Delete first record.
    delete_resp = client.delete(f"/api/history/{id_a}", headers=headers)
    assert delete_resp.status_code == 200
    assert delete_resp.json()["deleted_id"] == id_a

    # Deleted record is gone, second remains.
    assert client.get(f"/api/history/{id_a}", headers=headers).status_code == 404
    assert client.delete(f"/api/history/{id_a}", headers=headers).status_code == 404

    listing = client.get("/api/history", headers=headers).json()
    assert listing["total"] == 1
    assert listing["items"][0]["id"] == id_b


def test_database_errors_handled_gracefully(monkeypatch):
    headers, _ = _register_and_headers(client, "dberr@example.com")

    def fail_save(**_kwargs):
        raise HistoryDatabaseError("disk full")

    def fail_list(**_kwargs):
        raise HistoryDatabaseError("locked")

    monkeypatch.setattr("app.routes.resumes.save_analysis_record", fail_save)
    monkeypatch.setattr("app.routes.history.list_analysis_records", fail_list)

    pdf_bytes = _make_pdf("Python developer resume text")
    parse_response = client.post(
        "/api/resumes/parse",
        headers=headers,
        files={"file": ("resilient.pdf", pdf_bytes, "application/pdf")},
        data={"job_description": "Looking for Python engineer."},
    )
    assert parse_response.status_code == 200
    assert parse_response.json()["analysis_id"] is None

    history_response = client.get("/api/history", headers=headers)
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


def test_empty_history_and_insights_return_clean_empty_state():
    headers, _ = _register_and_headers(client, "empty@example.com")
    history_resp = client.get("/api/history", headers=headers)
    assert history_resp.status_code == 200
    assert history_resp.headers["cache-control"] == "no-store"
    assert history_resp.json() == {"items": [], "total": 0}

    insights_resp = client.get("/api/history/insights", headers=headers)
    assert insights_resp.status_code == 200
    assert insights_resp.headers["cache-control"] == "no-store"
    insights = insights_resp.json()
    assert insights["total_analyses"] == 0
    assert insights["averages"]["overall_score"] == {"value": None, "count": 0}
    assert insights["categories"] == []
    assert insights["recurring_missing_skills"] == []
    assert insights["trend"] == []


def test_history_persists_across_restarts_and_refresh_reflects_changes(isolated_test_database, monkeypatch):
    import importlib
    import app.main as main_module

    monkeypatch.setenv("AUTH_SECRET_KEY", "a-stable-test-secret-key-at-least-32-chars")
    headers, _ = _register_and_headers(client, "persist@example.com")

    pdf_bytes = _make_pdf("Taylor Engineer\nPython FastAPI PostgreSQL")
    first_parse = client.post(
        "/api/resumes/parse",
        headers=headers,
        files={"file": (r"C:\Users\Taylor\Desktop\my_resume.pdf", pdf_bytes, "application/pdf")},
        data={"job_description": "Need Python, FastAPI, PostgreSQL, and Docker."},
    )
    assert first_parse.status_code == 200
    first_id = first_parse.json()["analysis_id"]
    assert first_parse.json()["filename"] == "my_resume.pdf"

    # Simulate backend restart by reloading FastAPI app against the same database file & secret.
    restarted_client = TestClient(importlib.reload(main_module).app)
    listed = restarted_client.get("/api/history", headers=headers)
    assert listed.status_code == 200
    assert listed.json()["total"] == 1
    assert listed.json()["items"][0]["id"] == first_id
    assert listed.json()["items"][0]["filename"] == "my_resume.pdf"

    # Refresh after a second analysis and after deletion reflects live database state.
    second_parse = restarted_client.post(
        "/api/resumes/parse",
        headers=headers,
        files={"file": ("second_cv.pdf", _make_pdf("Alex Dev\nPython React"), "application/pdf")},
        data={"job_description": "Need Python, React, and AWS."},
    )
    assert second_parse.status_code == 200
    second_id = second_parse.json()["analysis_id"]

    refreshed_list = restarted_client.get("/api/history", headers=headers).json()
    assert refreshed_list["total"] == 2
    refreshed_insights = restarted_client.get("/api/history/insights", headers=headers).json()
    assert refreshed_insights["total_analyses"] == 2
    assert len(refreshed_insights["trend"]) == 2

    assert restarted_client.delete(f"/api/history/{first_id}", headers=headers).status_code == 200
    after_delete_list = restarted_client.get("/api/history", headers=headers).json()
    assert after_delete_list["total"] == 1
    assert after_delete_list["items"][0]["id"] == second_id
    after_delete_insights = restarted_client.get("/api/history/insights", headers=headers).json()
    assert after_delete_insights["total_analyses"] == 1


def test_postgresql_adapter_migrates_persists_and_never_discards_records(monkeypatch):
    import sys
    import types
    import app.database.history_db as history_db

    backing = sqlite3.connect(":memory:")
    backing.row_factory = sqlite3.Row
    # Pre-seed an older table missing related_skills_json and user_id to verify non-destructive migration.
    backing.execute(
        "CREATE TABLE analysis_history (id TEXT PRIMARY KEY, created_at TEXT NOT NULL, filename TEXT NOT NULL, "
        "total_pages INTEGER NOT NULL DEFAULT 0, character_count INTEGER NOT NULL DEFAULT 0, "
        "skills_json TEXT NOT NULL DEFAULT '{}', skill_count INTEGER NOT NULL DEFAULT 0, "
        "match_score DOUBLE PRECISION, semantic_score DOUBLE PRECISION, overall_score DOUBLE PRECISION, "
        "semantic_status TEXT NOT NULL DEFAULT 'skipped', matched_skills_json TEXT NOT NULL DEFAULT '{}', "
        "missing_skills_json TEXT NOT NULL DEFAULT '{}', job_skills_json TEXT NOT NULL DEFAULT '{}', "
        "matched_skill_count INTEGER NOT NULL DEFAULT 0, missing_skill_count INTEGER NOT NULL DEFAULT 0, "
        "job_skill_count INTEGER NOT NULL DEFAULT 0, recommendations_json TEXT NOT NULL DEFAULT '[]', "
        "recommendations_available INTEGER NOT NULL DEFAULT 0, recommendations_status TEXT NOT NULL DEFAULT 'skipped', "
        "recommendations_message TEXT, recommendation_model TEXT)"
    )
    backing.execute(
        "INSERT INTO analysis_history (id, created_at, filename, match_score) "
        "VALUES ('legacy-pg-1', '2026-01-15T10:00:00+00:00', 'legacy.pdf', 80.0)"
    )
    backing.commit()

    executed_sql: list[str] = []

    class FakePgCursor:
        def __init__(self) -> None:
            self._rows = []
            self.rowcount = 0

        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return False

        def execute(self, sql: str, params=()):
            executed_sql.append(sql)
            assert "rowid" not in sql.lower()
            if "FROM information_schema.columns" in sql:
                cols = backing.execute("PRAGMA table_info(analysis_history)").fetchall()
                self._rows = [{"column_name": c[1]} for c in cols]
                return self
            translated = (
                sql.replace("ADD COLUMN IF NOT EXISTS", "ADD COLUMN")
                .replace("%s", "?")
            )
            cur = backing.execute(translated, params)
            self.rowcount = cur.rowcount
            self._rows = [dict(r) for r in cur.fetchall()] if cur.description else []
            return self

        def fetchall(self):
            return list(self._rows)

        def fetchone(self):
            return self._rows[0] if self._rows else None

    class FakePgConnection:
        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            if exc_type is None:
                backing.commit()
            else:
                backing.rollback()
            return False

        def cursor(self):
            return FakePgCursor()

        def close(self):
            pass

    fake_rows = types.SimpleNamespace(dict_row="dict_row")
    fake_psycopg = types.SimpleNamespace(
        connect=lambda url, row_factory=None, connect_timeout=10: FakePgConnection(),
        rows=fake_rows,
    )
    monkeypatch.setitem(sys.modules, "psycopg", fake_psycopg)
    monkeypatch.setitem(sys.modules, "psycopg.rows", fake_rows)
    monkeypatch.setenv("DATABASE_URL", "postgres://user:pg-secret@pg.example.com:5432/resumeai")
    history_db._POSTGRES_INITIALIZED_URLS.clear()

    try:
        assert history_db.get_database_backend() == "postgresql"
        assert init_db() == "postgresql"

        # Legacy unowned row was preserved in table and is not leaked to any user.
        legacy_count = backing.execute("SELECT COUNT(*) FROM analysis_history WHERE id = 'legacy-pg-1'").fetchone()[0]
        assert legacy_count == 1
        assert history_db.get_analysis_record("legacy-pg-1", user_id="pg-user-1") is None

        # User creation, save, list, insights, health check, and delete all work via PostgreSQL adapter.
        pg_user = history_db.create_user(
            email="pg@example.com",
            password_hash="scrypt$16384$8$1$salt$hash",
            full_name="PG User",
        )
        assert history_db.get_user_by_email("pg@example.com")["id"] == pg_user["id"]

        saved = history_db.save_analysis_record(
            user_id=pg_user["id"],
            filename="new_pg.pdf",
            total_pages=2,
            character_count=500,
            skills={"Programming Languages": ["Python"]},
            skill_count=1,
            match_score=50.0,
            semantic_score=70.0,
            overall_score=62.0,
            semantic_status="available",
            matched_skills={"Programming Languages": ["Python"]},
            missing_skills={"DevOps": ["Docker"]},
            job_skills={"Programming Languages": ["Python"], "DevOps": ["Docker"]},
            matched_skill_count=1,
            missing_skill_count=1,
            job_skill_count=2,
            related_skills={},
            recommendations=["Learn Docker by containerizing a FastAPI app."],
            recommendations_available=True,
            recommendations_status="available",
            recommendations_message=None,
            recommendation_model="deepseek-r1:1.5b",
        )
        items, total = history_db.list_analysis_records(user_id=pg_user["id"])
        assert total == 1
        assert items[0]["id"] == saved["analysis_id"]
        assert history_db.list_analysis_records(user_id="other-user")[1] == 0

        insights = history_db.get_history_insights(user_id=pg_user["id"])
        assert insights["total_analyses"] == 1
        assert insights["recurring_missing_skills"][0]["skill"] == "Docker"
        assert history_db.check_database_health()["status"] == "connected"
        assert history_db.delete_analysis_record(saved["analysis_id"], user_id="other-user") is False
        assert history_db.delete_analysis_record(saved["analysis_id"], user_id=pg_user["id"]) is True
        assert history_db.list_analysis_records(user_id=pg_user["id"])[1] == 0
        assert any("ORDER BY created_at DESC, id DESC" in s for s in executed_sql)
    finally:
        history_db._POSTGRES_INITIALIZED_URLS.clear()
        backing.close()
