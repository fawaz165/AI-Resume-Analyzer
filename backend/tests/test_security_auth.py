"""Security tests: authentication, authorization, cross-user isolation, validation, and rate limiting."""
from io import BytesIO
import json
import sqlite3
import time

import numpy as np
import pymupdf as fitz
import pytest
from fastapi.testclient import TestClient

from app.database import get_db_path, init_db
from app.main import app
from app.services import auth_service
import app.services.job_matcher as job_matcher

client = TestClient(app)


class _FakeEmbeddingModel:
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
                        float("docker" in lowered or "aws" in lowered),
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
def mock_ai(monkeypatch):
    monkeypatch.setattr(job_matcher, "SentenceTransformer", _FakeEmbeddingModel)
    monkeypatch.setattr(
        "app.services.recommendation_service.urllib.request.urlopen",
        lambda req, timeout=150.0: _FakeHttpResponse(
            {"response": "- Emphasize your Python backend engineering outcomes."}
        ),
    )


def _make_pdf(text: str) -> bytes:
    doc = fitz.open()
    doc.new_page().insert_text((72, 72), text)
    buf = BytesIO()
    doc.save(buf)
    doc.close()
    return buf.getvalue()


def _register(email: str, password: str = "SuperSecret123!", full_name: str | None = None) -> dict:
    resp = client.post(
        "/api/auth/register",
        json={"email": email, "password": password, "full_name": full_name},
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


# --------------------------------------------------------------------------- Auth & Validation


def test_register_login_me_and_password_hashing():
    reg = _register("Alice@Example.com", "StrongPass!99", "Alice Coder")
    assert reg["token_type"] == "bearer"
    assert reg["user"]["email"] == "alice@example.com"
    assert reg["user"]["full_name"] == "Alice Coder"
    user_id = reg["user"]["id"]
    token = reg["access_token"]

    # Password is stored as a salted scrypt hash, never plaintext.
    conn = sqlite3.connect(get_db_path())
    try:
        stored_hash = conn.execute("SELECT password_hash FROM users WHERE id = ?", (user_id,)).fetchone()[0]
    finally:
        conn.close()
    assert stored_hash.startswith("scrypt$")
    assert "StrongPass!99" not in stored_hash

    # Duplicate email registration is rejected with 409.
    dup = client.post(
        "/api/auth/register",
        json={"email": "alice@example.com", "password": "AnotherPassword123"},
    )
    assert dup.status_code == 409

    # Login succeeds with valid credentials and rejects bad password/unknown email.
    login_ok = client.post(
        "/api/auth/login",
        json={"email": "ALICE@example.com", "password": "StrongPass!99"},
    )
    assert login_ok.status_code == 200
    assert login_ok.json()["user"]["id"] == user_id

    for bad_email, bad_pw in (
        ("alice@example.com", "WrongPassword123"),
        ("nobody@example.com", "StrongPass!99"),
    ):
        bad_login = client.post("/api/auth/login", json={"email": bad_email, "password": bad_pw})
        assert bad_login.status_code == 401
        assert bad_login.json()["detail"] == "Invalid email or password."

    # /api/auth/me validates token and returns current user.
    me = client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert me.status_code == 200
    assert me.json()["id"] == user_id
    assert "password_hash" not in me.json()


def test_registration_validation_rejects_invalid_email_and_short_password():
    bad_email = client.post(
        "/api/auth/register",
        json={"email": "not-an-email", "password": "StrongPassword123"},
    )
    assert bad_email.status_code == 422

    short_pw = client.post(
        "/api/auth/register",
        json={"email": "valid@example.com", "password": "short"},
    )
    assert short_pw.status_code == 422


# --------------------------------------------------------------------------- Unauthorized Access


def test_history_and_insights_reject_unauthenticated_and_invalid_tokens():
    reg = _register("owner@example.com")
    token = reg["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    # Tamper token signature.
    header_part, payload_part, sig_part = token.split(".")
    tampered_sig = ("A" if sig_part[0] != "A" else "B") + sig_part[1:]
    tampered_token = f"{header_part}.{payload_part}.{tampered_sig}"

    # Expired token.
    expired_token, _ = auth_service.create_access_token(
        user_id=reg["user"]["id"],
        email=reg["user"]["email"],
    )
    # Create an already-expired token directly.
    import base64, hashlib, hmac
    from app.config import get_auth_secret_key

    h_b64 = base64.urlsafe_b64encode(b'{"alg":"HS256","typ":"JWT"}').rstrip(b"=").decode()
    p_b64 = base64.urlsafe_b64encode(
        json.dumps({"sub": reg["user"]["id"], "exp": int(time.time()) - 10}).encode()
    ).rstrip(b"=").decode()
    s_bytes = hmac.new(get_auth_secret_key().encode(), f"{h_b64}.{p_b64}".encode(), hashlib.sha256).digest()
    s_b64 = base64.urlsafe_b64encode(s_bytes).rstrip(b"=").decode()
    really_expired = f"{h_b64}.{p_b64}.{s_b64}"

    # Save one real record to target.
    parsed = client.post(
        "/api/resumes/parse",
        headers=headers,
        files={"file": ("owner.pdf", _make_pdf("Python developer"), "application/pdf")},
        data={"job_description": "Need Python"},
    ).json()
    record_id = parsed["analysis_id"]

    bad_header_sets = [
        {},
        {"Authorization": "Basic dXNlcjpwYXNz"},
        {"Authorization": "Bearer not-a-jwt"},
        {"Authorization": f"Bearer {tampered_token}"},
        {"Authorization": f"Bearer {really_expired}"},
    ]

    for bad_headers in bad_header_sets:
        for method, path in (
            ("get", "/api/auth/me"),
            ("get", "/api/history"),
            ("get", "/api/history/insights"),
            ("get", f"/api/history/{record_id}"),
            ("delete", f"/api/history/{record_id}"),
        ):
            resp = getattr(client, method)(path, headers=bad_headers)
            assert resp.status_code == 401, f"{method} {path} with {bad_headers} returned {resp.status_code}"

    # Invalid Authorization header on /api/resumes/parse also fails closed (401).
    bad_parse = client.post(
        "/api/resumes/parse",
        headers={"Authorization": f"Bearer {tampered_token}"},
        files={"file": ("cv.pdf", _make_pdf("Python"), "application/pdf")},
    )
    assert bad_parse.status_code == 401


def test_anonymous_parse_does_not_persist_to_database():
    init_db()
    resp = client.post(
        "/api/resumes/parse",
        files={"file": ("anon.pdf", _make_pdf("Python FastAPI developer"), "application/pdf")},
        data={"job_description": "Need Python and Docker."},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["analysis_id"] is None
    assert body["created_at"] is None
    assert body["match_score"] == 50.0

    conn = sqlite3.connect(get_db_path())
    try:
        count = conn.execute("SELECT COUNT(*) FROM analysis_history").fetchone()[0]
    finally:
        conn.close()
    assert count == 0


def test_production_missing_or_weak_auth_secret_fails_closed(monkeypatch):
    monkeypatch.delenv("PYTEST_CURRENT_TEST", raising=False)
    monkeypatch.setenv("RESUMEAI_ENV", "production")
    monkeypatch.setenv("AUTH_SECRET_KEY", "too-short")

    reg = client.post(
        "/api/auth/register",
        json={"email": "prod@example.com", "password": "StrongPassword123"},
    )
    assert reg.status_code == 503
    assert client.get("/api/health").json()["auth"]["configured"] is False
    assert client.get("/api/health").json()["status"] == "degraded"


# --------------------------------------------------------------------------- Cross-User Isolation


def test_strict_cross_user_isolation_across_history_insights_cache_and_delete():
    alice = _register("alice.isolated@example.com")
    bob = _register("bob.isolated@example.com")
    alice_headers = {"Authorization": f"Bearer {alice['access_token']}"}
    bob_headers = {"Authorization": f"Bearer {bob['access_token']}"}

    shared_pdf = _make_pdf("Python FastAPI Docker developer")
    shared_jd = "Looking for Python, FastAPI, Docker, and AWS."

    # Alice runs two analyses (one shared PDF+JD, one Python-only).
    alice_r1 = client.post(
        "/api/resumes/parse",
        headers=alice_headers,
        files={"file": ("alice_cv.pdf", shared_pdf, "application/pdf")},
        data={"job_description": shared_jd},
    ).json()
    alice_r2 = client.post(
        "/api/resumes/parse",
        headers=alice_headers,
        files={"file": ("alice_cv2.pdf", _make_pdf("Python developer"), "application/pdf")},
        data={"job_description": "Need Python and Kubernetes."},
    ).json()

    # Bob runs the exact same shared PDF+JD — must NOT hit Alice's cache or share her analysis_id!
    bob_r1 = client.post(
        "/api/resumes/parse",
        headers=bob_headers,
        files={"file": ("bob_cv.pdf", shared_pdf, "application/pdf")},
        data={"job_description": shared_jd},
    ).json()

    assert alice_r1["analysis_id"] is not None
    assert bob_r1["analysis_id"] is not None
    assert bob_r1["analysis_id"] != alice_r1["analysis_id"]

    # Seed a legacy unowned row (user_id IS NULL); neither Alice nor Bob should see it.
    conn = sqlite3.connect(get_db_path())
    try:
        conn.execute(
            "INSERT INTO analysis_history (id, created_at, filename, match_score) "
            "VALUES ('legacy-unowned', '2026-01-01T00:00:00+00:00', 'legacy_secret.pdf', 99.0)"
        )
        conn.commit()
    finally:
        conn.close()

    # Alice sees only her 2 records; Bob sees only his 1 record.
    alice_list = client.get("/api/history", headers=alice_headers).json()
    bob_list = client.get("/api/history", headers=bob_headers).json()
    assert alice_list["total"] == 2
    assert {item["id"] for item in alice_list["items"]} == {alice_r1["analysis_id"], alice_r2["analysis_id"]}
    assert bob_list["total"] == 1
    assert [item["id"] for item in bob_list["items"]] == [bob_r1["analysis_id"]]

    # Insights are strictly isolated per user.
    alice_insights = client.get("/api/history/insights", headers=alice_headers).json()
    bob_insights = client.get("/api/history/insights", headers=bob_headers).json()
    assert alice_insights["total_analyses"] == 2
    assert bob_insights["total_analyses"] == 1
    alice_missing = {item["skill"] for item in alice_insights["recurring_missing_skills"]}
    bob_missing = {item["skill"] for item in bob_insights["recurring_missing_skills"]}
    assert "Kubernetes" in alice_missing
    assert "Kubernetes" not in bob_missing

    # Bob cannot read or delete Alice's records or legacy unowned rows (always 404).
    for target_id in (alice_r1["analysis_id"], alice_r2["analysis_id"], "legacy-unowned"):
        assert client.get(f"/api/history/{target_id}", headers=bob_headers).status_code == 404
        assert client.delete(f"/api/history/{target_id}", headers=bob_headers).status_code == 404

    # Alice's records are completely intact after Bob's unauthorized delete attempts.
    assert client.get(f"/api/history/{alice_r1['analysis_id']}", headers=alice_headers).status_code == 200
    assert client.get("/api/history", headers=alice_headers).json()["total"] == 2

    # Alice deletes her own record, Bob's remains intact.
    assert client.delete(f"/api/history/{alice_r1['analysis_id']}", headers=alice_headers).status_code == 200
    assert client.get("/api/history", headers=alice_headers).json()["total"] == 1
    assert client.get("/api/history", headers=bob_headers).json()["total"] == 1


# --------------------------------------------------------------------------- Rate Limiting


def test_rate_limiting_protects_auth_parse_and_history_per_user(monkeypatch):
    monkeypatch.setenv("RATE_LIMIT_WINDOW_SECONDS", "60")
    monkeypatch.setenv("RATE_LIMIT_AUTH_MAX", "3")
    monkeypatch.setenv("RATE_LIMIT_PARSE_MAX", "2")
    monkeypatch.setenv("RATE_LIMIT_HISTORY_MAX", "2")

    # 3 auth requests succeed (register + 2 logins), 4th returns 429 with Retry-After.
    alice = _register("ratelimit-a@example.com")
    alice_headers = {"Authorization": f"Bearer {alice['access_token']}"}
    assert client.post("/api/auth/login", json={"email": "ratelimit-a@example.com", "password": "wrong"}).status_code == 401
    assert client.post("/api/auth/login", json={"email": "ratelimit-a@example.com", "password": "wrong"}).status_code == 401
    throttled_auth = client.post("/api/auth/login", json={"email": "ratelimit-a@example.com", "password": "wrong"})
    assert throttled_auth.status_code == 429
    assert int(throttled_auth.headers["retry-after"]) >= 1

    # Parse rate limit: 2 allowed, 3rd returns 429.
    pdf = _make_pdf("Python")
    assert client.post("/api/resumes/parse", headers=alice_headers, files={"file": ("a.pdf", pdf, "application/pdf")}).status_code == 200
    assert client.post("/api/resumes/parse", headers=alice_headers, files={"file": ("b.pdf", pdf, "application/pdf")}).status_code == 200
    throttled_parse = client.post("/api/resumes/parse", headers=alice_headers, files={"file": ("c.pdf", pdf, "application/pdf")})
    assert throttled_parse.status_code == 429

    # History rate limit is scoped per user: exhausting Alice's limit does not block Bob.
    monkeypatch.setenv("RATE_LIMIT_AUTH_MAX", "10")
    bob = _register("ratelimit-b@example.com")
    bob_headers = {"Authorization": f"Bearer {bob['access_token']}"}

    assert client.get("/api/history", headers=alice_headers).status_code == 200
    assert client.get("/api/history/insights", headers=alice_headers).status_code == 200
    assert client.get("/api/history", headers=alice_headers).status_code == 429
    assert client.get("/api/history", headers=bob_headers).status_code == 200
