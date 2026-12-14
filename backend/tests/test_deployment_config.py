"""Environment-driven deployment settings: CORS, history toggle, input limits, recommendation engine."""
import importlib
from io import BytesIO
import json

import numpy as np
import pymupdf as fitz
import pytest
from fastapi.testclient import TestClient

from app import config
import app.services.job_matcher as job_matcher
from app.services.recommendation_service import RECOMMENDATION_ENGINE_NAME, generate_recommendations


class _FakeEmbeddingModel:
    def __init__(self, model_name: str = "all-MiniLM-L6-v2", **_kwargs) -> None:
        self.model_name = model_name

    def encode(self, chunks):
        return np.vstack([np.array([float("python" in c.lower()), 1.0]) for c in chunks])


def _make_pdf(text: str) -> bytes:
    document = fitz.open()
    document.new_page().insert_text((72, 72), text)
    output = BytesIO()
    document.save(output)
    document.close()
    return output.getvalue()


@pytest.fixture
def fresh_client(monkeypatch):
    """Build a new app instance so module-level middleware picks up the patched environment."""
    monkeypatch.setattr(job_matcher, "SentenceTransformer", _FakeEmbeddingModel)

    def _build():
        import app.main as main_module

        return TestClient(importlib.reload(main_module).app)

    yield _build
    import app.main as main_module

    importlib.reload(main_module)


def test_cors_origins_default_to_local_dev(monkeypatch):
    monkeypatch.delenv("CORS_ORIGINS", raising=False)
    monkeypatch.delenv("FRONTEND_ORIGIN", raising=False)
    assert config.get_cors_origins() == ["http://127.0.0.1:5173", "http://localhost:5173"]


def test_cors_origins_parse_comma_separated_list_and_strip_trailing_slash(monkeypatch):
    monkeypatch.setenv("CORS_ORIGINS", " https://a.example.com/ ,https://b.example.com,https://a.example.com")
    monkeypatch.setenv("FRONTEND_ORIGIN", "https://ignored.example.com")
    assert config.get_cors_origins() == ["https://a.example.com", "https://b.example.com"]


def test_frontend_origin_still_supported(monkeypatch):
    monkeypatch.delenv("CORS_ORIGINS", raising=False)
    monkeypatch.setenv("FRONTEND_ORIGIN", "https://web.example.com")
    assert config.get_cors_origins() == ["https://web.example.com"]


def test_configured_cors_allows_only_configured_origin(monkeypatch, fresh_client):
    monkeypatch.setenv("CORS_ORIGINS", "https://resumeai-web.example.com")
    client = fresh_client()
    preflight = {"Access-Control-Request-Method": "POST"}

    allowed = client.options("/api/resumes/parse", headers={"Origin": "https://resumeai-web.example.com", **preflight})
    assert allowed.status_code == 200
    assert allowed.headers["access-control-allow-origin"] == "https://resumeai-web.example.com"
    assert "access-control-allow-credentials" not in allowed.headers

    for origin in ("https://evil.example.org", "http://localhost:5173"):
        denied = client.options("/api/resumes/parse", headers={"Origin": origin, **preflight})
        assert "access-control-allow-origin" not in denied.headers


def test_production_vercel_cors_preflight_health_and_startup_diagnostics(monkeypatch, fresh_client, caplog):
    vercel_origin = "https://ai-resume-analyzer-puce-omega-38.vercel.app"
    monkeypatch.setenv("CORS_ORIGINS", vercel_origin)
    monkeypatch.setenv("HISTORY_ENABLED", "true")

    with caplog.at_level("INFO", logger="resumeai.startup"):
        with fresh_client() as client:
            health = client.get("/api/health", headers={"Origin": vercel_origin})
            assert health.status_code == 200
            assert health.headers["access-control-allow-origin"] == vercel_origin
            assert health.headers["access-control-allow-origin"] != "*"
            assert "access-control-allow-credentials" not in health.headers
            assert health.headers["cache-control"] == "no-store"
            assert health.headers["x-content-type-options"] == "nosniff"
            health_body = health.json()
            assert health_body["status"] == "healthy"
            assert health_body["history_enabled"] is True
            assert health_body["database"]["status"] == "connected"
            assert health_body["database"]["backend"] == "sqlite"

            for method, path in (
                ("POST", "/api/resumes/parse"),
                ("POST", "/api/auth/login"),
                ("GET", "/api/auth/me"),
                ("GET", "/api/history"),
                ("GET", "/api/history/insights"),
                ("DELETE", "/api/history/test-id"),
            ):
                preflight = client.options(
                    path,
                    headers={
                        "Origin": vercel_origin,
                        "Access-Control-Request-Method": method,
                        "Access-Control-Request-Headers": "Accept, Content-Type, Cache-Control, Authorization",
                    },
                )
                assert preflight.status_code == 200
                assert preflight.headers["access-control-allow-origin"] == vercel_origin
                assert preflight.headers["access-control-allow-origin"] != "*"
                allow_hdrs = preflight.headers["access-control-allow-headers"].lower()
                assert "content-type" in allow_hdrs
                assert "authorization" in allow_hdrs
                assert "access-control-allow-credentials" not in preflight.headers

            disallowed = client.get("/api/health", headers={"Origin": "http://localhost:5173"})
            assert disallowed.status_code == 200
            assert "access-control-allow-origin" not in disallowed.headers

            unauth_history = client.get("/api/history", headers={"Origin": vercel_origin})
            assert unauth_history.status_code == 401
            assert unauth_history.headers["access-control-allow-origin"] == vercel_origin

            reg = client.post(
                "/api/auth/register",
                headers={"Origin": vercel_origin},
                json={"email": "vercel-user@example.com", "password": "strongpassword123"},
            )
            assert reg.status_code == 201
            token = reg.json()["access_token"]

            history = client.get(
                "/api/history",
                headers={"Origin": vercel_origin, "Authorization": f"Bearer {token}"},
            )
            assert history.status_code == 200
            assert history.headers["access-control-allow-origin"] == vercel_origin
            assert history.headers["cache-control"] == "no-store"

    startup_messages = [rec.message for rec in caplog.records if rec.name == "resumeai.startup"]
    assert any(vercel_origin in msg and "history=enabled" in msg for msg in startup_messages)


def test_history_disabled_returns_403_and_reports_disabled_in_health(monkeypatch, fresh_client):
    vercel_origin = "https://ai-resume-analyzer-puce-omega-38.vercel.app"
    monkeypatch.setenv("CORS_ORIGINS", vercel_origin)
    monkeypatch.setenv("HISTORY_ENABLED", "false")

    with fresh_client() as client:
        health = client.get("/api/health", headers={"Origin": vercel_origin})
        assert health.status_code == 200
        assert health.json()["status"] == "healthy"
        assert health.json()["history_enabled"] is False
        assert health.json()["database"]["status"] == "disabled"

        blocked_history = client.get("/api/history", headers={"Origin": vercel_origin})
        assert blocked_history.status_code == 403
        assert blocked_history.headers["access-control-allow-origin"] == vercel_origin


def test_render_blueprint_enables_production_history_postgres_and_vercel_cors():
    import yaml

    repo_root = importlib.import_module("pathlib").Path(__file__).resolve().parents[2]
    blueprint = yaml.safe_load((repo_root / "render.yaml").read_text(encoding="utf-8"))
    raw_text = (repo_root / "render.yaml").read_text(encoding="utf-8")
    assert "ngrok" not in raw_text.lower()
    assert "databases" not in blueprint

    api_service = next(svc for svc in blueprint["services"] if svc["name"] == "resumeai-api")
    assert api_service["plan"] == "free"
    env = {item["key"]: item for item in api_service["envVars"]}
    assert env["HISTORY_ENABLED"]["value"] == "true"
    assert env["CORS_ORIGINS"]["value"] == "https://ai-resume-analyzer-puce-omega-38.vercel.app"
    assert env["DATABASE_URL"] == {"key": "DATABASE_URL", "sync": False}
    assert env["SEMANTIC_ONNX_VARIANT"]["value"] == "fp32"
    assert env["AUTH_SECRET_KEY"]["generateValue"] is True
    assert api_service["healthCheckPath"] == "/api/health"


def test_database_url_normalization_and_startup_failure_reporting(monkeypatch, fresh_client):
    monkeypatch.setenv("DATABASE_URL", "postgres://user:secret-pass@db.example.com:5432/resumeai")
    assert config.get_database_url() == "postgresql://user:secret-pass@db.example.com:5432/resumeai"

    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://user:secret-pass@db.example.com:5432/resumeai")
    assert config.get_database_url() == "postgresql://user:secret-pass@db.example.com:5432/resumeai"

    # Simulate a failing database connection at startup and during health checks;
    # the service must stay up in degraded state without leaking credentials.
    monkeypatch.setenv("DATABASE_URL", "mysql://user:secret-pass@bad-host/db")
    monkeypatch.setenv("HISTORY_ENABLED", "true")
    with fresh_client() as client:
        health = client.get("/api/health")
        assert health.status_code == 200
        body = health.json()
        assert body["status"] == "degraded"
        assert body["database"]["status"] == "error"
        assert "secret-pass" not in json.dumps(body)
        assert "bad-host" not in json.dumps(body)


def test_production_ephemeral_storage_warning_when_sqlite_default_used(monkeypatch, fresh_client, caplog):
    monkeypatch.delenv("PYTEST_CURRENT_TEST", raising=False)
    monkeypatch.setenv("RENDER", "true")
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.delenv("RESUMEAI_DB_PATH", raising=False)
    monkeypatch.setenv("HISTORY_ENABLED", "true")

    with caplog.at_level("WARNING"):
        with fresh_client() as client:
            health = client.get("/api/health").json()
            assert health["database"]["persistent"] is False
            assert health["recommendations"]["configured"] is True
            assert health["recommendations"]["engine"] == RECOMMENDATION_ENGINE_NAME
            assert health["auth"]["configured"] is False
            assert health["status"] == "degraded"

    db_warnings = [rec.message for rec in caplog.records if rec.name == "resumeai.database"]
    assert any("ephemeral" in msg.lower() for msg in db_warnings)
    startup_warnings = [rec.message for rec in caplog.records if rec.name == "resumeai.startup"]
    assert any("CORS_ORIGINS" in msg for msg in startup_warnings)


@pytest.mark.parametrize("value,expected", [(None, True), ("true", True), ("1", True), ("false", False), ("0", False), ("OFF", False)])
def test_history_enabled_flag(monkeypatch, value, expected):
    if value is None:
        monkeypatch.delenv("HISTORY_ENABLED", raising=False)
    else:
        monkeypatch.setenv("HISTORY_ENABLED", value)
    assert config.history_enabled() is expected


def test_history_disabled_blocks_endpoints_and_skips_persistence(monkeypatch, fresh_client, isolated_test_database):
    monkeypatch.setenv("HISTORY_ENABLED", "false")
    client = fresh_client()

    for method, path in (("get", "/api/history"), ("get", "/api/history/abc"), ("delete", "/api/history/abc")):
        response = getattr(client, method)(path)
        assert response.status_code == 403
        assert response.json()["detail"] == "Analysis history is disabled on this server."

    response = client.post(
        "/api/resumes/parse",
        files={"file": ("resume.pdf", _make_pdf("Python FastAPI developer"), "application/pdf")},
        data={"job_description": "Need Python and Docker."},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["analysis_id"] is None
    assert body["match_score"] == 50.0
    assert not isolated_test_database.exists()


def test_job_description_length_limit(monkeypatch, fresh_client):
    monkeypatch.setenv("MAX_JOB_DESCRIPTION_CHARS", "50")
    client = fresh_client()
    pdf = _make_pdf("Python developer")

    too_long = client.post(
        "/api/resumes/parse",
        files={"file": ("resume.pdf", pdf, "application/pdf")},
        data={"job_description": "x" * 51},
    )
    assert too_long.status_code == 422
    assert "50-character limit" in too_long.json()["detail"]

    ok = client.post(
        "/api/resumes/parse",
        files={"file": ("resume.pdf", pdf, "application/pdf")},
        data={"job_description": "Python " * 7},
    )
    assert ok.status_code == 200


def test_max_job_description_chars_falls_back_on_bad_values(monkeypatch):
    for bad in ("abc", "0", "-5"):
        monkeypatch.setenv("MAX_JOB_DESCRIPTION_CHARS", bad)
        assert config.max_job_description_chars() == config.DEFAULT_MAX_JOB_DESCRIPTION_CHARS


def test_generate_recommendations_succeeds_without_external_llm():
    resume = "Built dashboards with React and TypeScript for internal teams."
    job = "Familiarity with Kubernetes and AWS deployments is a strong plus."
    result = generate_recommendations(resume_text=resume, job_description=job)
    assert result.available is True
    assert result.status == "available"
    assert result.model == RECOMMENDATION_ENGINE_NAME
    assert len(result.recommendations) >= 2


def test_local_windows_launchers_enable_history_by_default():
    repo_root = importlib.import_module("pathlib").Path(__file__).resolve().parents[2]
    content = (repo_root / "start_project.bat").read_text(encoding="utf-8")

    assert "HISTORY_ENABLED=false" not in content
    assert "HISTORY_ENABLED=true" in content
    assert "requirements-lock.txt" in content
    for pkg in ("onnxruntime", "tokenizers", "numpy"):
        assert pkg in content
    assert "ngrok" not in content.lower()
    assert "ollama" not in content.lower()
    assert "requirements-torch-cpu.txt" not in content


def test_local_default_config_enables_history_and_authenticated_crud_workflow(monkeypatch, fresh_client):
    monkeypatch.delenv("HISTORY_ENABLED", raising=False)
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.delenv("CORS_ORIGINS", raising=False)

    with fresh_client() as client:
        health = client.get("/api/health").json()
        assert health["status"] == "healthy"
        assert health["history_enabled"] is True
        assert health["database"]["backend"] == "sqlite"
        assert health["database"]["status"] == "connected"

        reg = client.post(
            "/api/auth/register",
            json={"email": "localdev@example.com", "password": "StrongPassword123"},
        )
        assert reg.status_code == 201
        headers = {"Authorization": f"Bearer {reg.json()['access_token']}"}

        parsed = client.post(
            "/api/resumes/parse",
            headers=headers,
            files={"file": ("local.pdf", _make_pdf("Python developer"), "application/pdf")},
            data={"job_description": "Need Python and Docker."},
        )
        assert parsed.status_code == 200
        analysis_id = parsed.json()["analysis_id"]
        assert analysis_id is not None

        history = client.get("/api/history", headers=headers)
        assert history.status_code == 200
        assert history.json()["total"] == 1
        assert history.json()["items"][0]["id"] == analysis_id

        insights = client.get("/api/history/insights", headers=headers)
        assert insights.status_code == 200
        assert insights.json()["total_analyses"] == 1

        deleted = client.delete(f"/api/history/{analysis_id}", headers=headers)
        assert deleted.status_code == 200
        assert client.get("/api/history", headers=headers).json()["total"] == 0


def test_cloud_run_environment_enforces_production_auth_db_and_recommendation_config(monkeypatch, fresh_client):
    from app.database import is_persistent_database_configured

    monkeypatch.delenv("PYTEST_CURRENT_TEST", raising=False)
    monkeypatch.delenv("RESUMEAI_ENV", raising=False)
    monkeypatch.setenv("K_SERVICE", "resumeai-api")
    monkeypatch.setenv("K_REVISION", "resumeai-api-00001")
    monkeypatch.delenv("AUTH_SECRET_KEY", raising=False)
    monkeypatch.delenv("DATABASE_URL", raising=False)

    assert config.is_production_env() is True
    assert config.is_auth_configured() is False
    with monkeypatch.context() as sub:
        sub.delenv("RESUMEAI_DB_PATH", raising=False)
        assert is_persistent_database_configured() is False

    # Missing AUTH_SECRET_KEY on Cloud Run must fail closed (503) and mark health degraded.
    with fresh_client() as client:
        health = client.get("/api/health").json()
        assert health["status"] == "degraded"
        assert health["auth"]["configured"] is False
        assert health["recommendations"]["configured"] is True
        assert health["recommendations"]["engine"] == RECOMMENDATION_ENGINE_NAME
        assert health["recommendations"]["model"] == RECOMMENDATION_ENGINE_NAME
        reg = client.post(
            "/api/auth/register",
            json={"email": "cloudrun@example.com", "password": "StrongPassword123"},
        )
        assert reg.status_code == 503

    repo_root = importlib.import_module("pathlib").Path(__file__).resolve().parents[2]
    render_yaml = (repo_root / "render.yaml").read_text(encoding="utf-8")
    assert "OLLAMA_" not in render_yaml

    # With valid Neon PostgreSQL URL, >=32-char AUTH_SECRET_KEY, and Vercel CORS, Cloud Run is healthy.
    monkeypatch.setenv("AUTH_SECRET_KEY", "cloud-run-production-secret-key-at-least-32-chars")
    monkeypatch.setenv("DATABASE_URL", "postgresql://user:pass@ep-demo.us-east-2.aws.neon.tech/neondb?sslmode=require")
    monkeypatch.setenv("CORS_ORIGINS", "https://ai-resume-analyzer-puce-omega-38.vercel.app")
    assert config.is_auth_configured() is True
    assert config.get_cors_origins() == ["https://ai-resume-analyzer-puce-omega-38.vercel.app"]


def test_cloud_run_dockerfile_and_dockerignore_configuration():
    repo_root = importlib.import_module("pathlib").Path(__file__).resolve().parents[2]
    dockerfile = (repo_root / "Dockerfile").read_text(encoding="utf-8")
    dockerignore = (repo_root / ".dockerignore").read_text(encoding="utf-8")

    assert "FROM python:3.11.9-slim" in dockerfile
    assert "requirements-torch-cpu.txt" not in dockerfile
    assert "download.pytorch.org" not in dockerfile
    assert "requirements-lock.txt" in dockerfile
    assert "ensure_onnx_model_files()" in dockerfile
    assert "ONNX_MODEL_DIR=/app/.onnx-cache/all-MiniLM-L6-v2" in dockerfile
    assert "PORT=8080" in dockerfile
    assert "${PORT:-8080}" in dockerfile
    assert "--workers 1" in dockerfile
    assert "app.main:app" in dockerfile
    assert "USER appuser" in dockerfile

    for ignored in (".env", "backend/data", "frontend", "backend/venv", "backend/.onnx-cache", "*.db", "*.pdf"):
        assert ignored in dockerignore


def test_render_blueprint_uses_free_tier_onnx_fp32_and_external_neon_database():
    repo_root = importlib.import_module("pathlib").Path(__file__).resolve().parents[2]
    render_yaml = (repo_root / "render.yaml").read_text(encoding="utf-8")

    # Never auto-provision Render-managed databases (30-day expiry on free or paid billing).
    assert "databases:" not in render_yaml
    assert "resumeai-db" not in render_yaml
    assert "fromDatabase:" not in render_yaml

    assert "plan: free" in render_yaml
    assert "runtime: python" in render_yaml
    assert "rootDir: backend" in render_yaml
    assert "ensure_onnx_model_files()" in render_yaml
    assert "--workers 1" in render_yaml
    assert "--port $PORT" in render_yaml
    assert "healthCheckPath: /api/health" in render_yaml
    assert "value: fp32" in render_yaml
    assert "sync: false" in render_yaml
    assert "generateValue: true" in render_yaml
    assert "https://ai-resume-analyzer-puce-omega-38.vercel.app" in render_yaml
