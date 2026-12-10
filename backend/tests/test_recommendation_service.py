from io import BytesIO
import json
import socket
import urllib.error

from app.services.recommendation_service import (
    DEFAULT_OLLAMA_NUM_PREDICT,
    flatten_skills,
    generate_recommendations,
)


class _FakeUrlopenResponse:
    def __init__(self, body: bytes) -> None:
        self._body = body

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False

    def read(self) -> bytes:
        return self._body


def test_flatten_skills_handles_category_dict_and_prevents_duplicates():
    grouped = {
        "Frameworks & Libraries": ["React", "FastAPI"],
        "Cloud": ["AWS", "React"],
        "Empty": [],
    }

    assert flatten_skills(grouped) == ["React", "FastAPI", "AWS"]
    assert flatten_skills(["Docker", "docker", "Kubernetes"]) == ["Docker", "Kubernetes"]
    assert flatten_skills({}) == []
    assert flatten_skills(None) == []


def test_generate_recommendations_parses_complete_bullets_and_sets_params(monkeypatch):
    captured = {}

    def fake_urlopen(request, timeout=150.0):
        captured["url"] = request.full_url
        captured["timeout"] = timeout
        captured["payload"] = json.loads(request.data.decode("utf-8"))
        return _FakeUrlopenResponse(
            json.dumps(
                {
                    "done_reason": "stop",
                    "response": (
                        "<think>Comparing resume and job skills internally.</think>\n"
                        "1. Highlight your **FastAPI** API development metrics in your top summary.\n"
                        "- Quantify your PostgreSQL schema design and query optimization impact.\n"
                        "- Address missing cloud skills like AWS and Docker by documenting deployment experience if applicable.\n"
                        "- Emphasize end-to-end backend ownership matching the job description."
                    ),
                }
            ).encode("utf-8")
        )

    monkeypatch.setattr("app.services.recommendation_service.urllib.request.urlopen", fake_urlopen)

    result = generate_recommendations(
        resume_text="Backend developer experienced in Python, FastAPI, and PostgreSQL.",
        job_description="Looking for a Python, FastAPI, PostgreSQL, AWS, and Docker engineer.",
        matched_skills={"Programming Languages": ["Python"], "Frameworks & Libraries": ["FastAPI"]},
        missing_skills={"Cloud": ["AWS"], "DevOps": ["Docker"]},
        match_score=60.0,
        semantic_score=82.5,
        overall_score=73.5,
    )

    assert result.available is True
    assert result.status == "available"
    assert result.model == "deepseek-r1:1.5b"
    assert captured["url"].endswith("/api/generate")
    assert captured["payload"]["model"] == "deepseek-r1:1.5b"
    assert captured["payload"]["think"] is True
    assert captured["payload"]["keep_alive"] == "30m"
    assert captured["payload"]["options"]["num_ctx"] == 4096
    assert captured["payload"]["options"]["num_predict"] == 1024
    assert DEFAULT_OLLAMA_NUM_PREDICT == 1024
    assert "does NOT show (2): AWS, Docker" in captured["payload"]["prompt"]
    assert "SHOWS (job requirements already met): Python, FastAPI" in captured["payload"]["prompt"]
    assert "Backend developer experienced in Python" in captured["payload"]["prompt"]
    assert result.recommendations == [
        "Highlight your FastAPI API development metrics in your top summary.",
        "Quantify your PostgreSQL schema design and query optimization impact.",
    ]
    # "documenting deployment experience" for AWS/Docker implies experience the resume does not show,
    # and "end-to-end backend ownership matching the job description" names no requirement or resume
    # evidence, so it is generic advice. Neither is replaced with made-up text.
    assert "2 of 3" in result.message
    assert "implied experience with a missing skill" in result.message
    assert "not tied to a job requirement or resume evidence" in result.message


def test_generate_recommendations_rejects_incomplete_trailing_fragment_only(monkeypatch):
    def fake_urlopen(request, timeout=150.0):
        return _FakeUrlopenResponse(
            json.dumps(
                {
                    "done_reason": "length",
                    "response": (
                        "<think>Evaluating candidate web development experience...</think>\n"
                        "- Leverage their web development skills to enhance their"
                    ),
                }
            ).encode("utf-8")
        )

    monkeypatch.setattr("app.services.recommendation_service.urllib.request.urlopen", fake_urlopen)

    result = generate_recommendations(
        resume_text="Web developer with HTML, CSS, JavaScript, and React projects.",
        job_description="Frontend engineer building accessible React applications.",
    )

    assert result.available is False
    assert result.status == "incomplete"
    assert result.recommendations == []
    assert "incomplete" in (result.message or "").lower()


def test_generate_recommendations_drops_truncated_tail_and_keeps_complete_items(monkeypatch):
    def fake_urlopen(request, timeout=150.0):
        return _FakeUrlopenResponse(
            json.dumps(
                {
                    "done_reason": "length",
                    "response": (
                        "<think>Analyzing Python and React alignment.</think>\n"
                        "- Emphasize your production React component architecture in your recent role.\n"
                        "- Highlight Python backend API endpoints you built and tested.\n"
                        "- Add measurable latency or reliability outcomes for PostgreSQL queries.\n"
                        "- Leverage their web development skills to enhance their"
                    ),
                }
            ).encode("utf-8")
        )

    monkeypatch.setattr("app.services.recommendation_service.urllib.request.urlopen", fake_urlopen)

    result = generate_recommendations(
        resume_text="Built React UIs and Python APIs backed by PostgreSQL.",
        job_description="Full-stack engineer with React, Python, PostgreSQL, and Docker.",
    )

    assert result.available is True
    assert result.status == "available"
    assert result.recommendations == [
        "Emphasize your production React component architecture in your recent role.",
        "Highlight Python backend API endpoints you built and tested.",
        "Add measurable latency or reliability outcomes for PostgreSQL queries.",
    ]


def test_generate_recommendations_handles_unclosed_think_block_and_invalid_json(monkeypatch):
    def unclosed_think_urlopen(request, timeout=150.0):
        return _FakeUrlopenResponse(
            json.dumps(
                {
                    "done_reason": "length",
                    "response": "<think>Thinking through the candidate's resume without finishing",
                }
            ).encode("utf-8")
        )

    monkeypatch.setattr("app.services.recommendation_service.urllib.request.urlopen", unclosed_think_urlopen)
    unclosed = generate_recommendations(resume_text="Python dev", job_description="Python role")
    assert unclosed.available is False
    assert unclosed.status == "incomplete"
    assert unclosed.recommendations == []

    def invalid_json_urlopen(request, timeout=150.0):
        return _FakeUrlopenResponse(b"not-valid-json")

    monkeypatch.setattr("app.services.recommendation_service.urllib.request.urlopen", invalid_json_urlopen)
    invalid = generate_recommendations(resume_text="Python dev", job_description="Python role")
    assert invalid.available is False
    assert invalid.status == "unavailable"
    assert invalid.recommendations == []


def test_generate_recommendations_skips_empty_inputs():
    result = generate_recommendations(resume_text="Python developer", job_description="   ")
    assert result.available is False
    assert result.status == "skipped"
    assert result.recommendations == []


def test_generate_recommendations_handles_missing_ollama_model(monkeypatch):
    def fake_urlopen(request, timeout=150.0):
        raise urllib.error.HTTPError(
            url=request.full_url,
            code=404,
            msg="Not Found",
            hdrs=None,
            fp=BytesIO(b'{"error": "model \'deepseek-r1:1.5b\' not found"}'),
        )

    monkeypatch.setattr("app.services.recommendation_service.urllib.request.urlopen", fake_urlopen)

    result = generate_recommendations(
        resume_text="Python developer",
        job_description="Need Python and Docker",
        missing_skills={"DevOps": ["Docker"]},
    )

    assert result.available is False
    assert result.status == "model_missing"
    assert result.recommendations == []
    assert "ollama pull deepseek-r1:1.5b" in (result.message or "")


def test_generate_recommendations_handles_ollama_unavailable_and_timeout(monkeypatch):
    def refused_urlopen(request, timeout=150.0):
        raise urllib.error.URLError(ConnectionRefusedError("Connection refused"))

    monkeypatch.setattr("app.services.recommendation_service.urllib.request.urlopen", refused_urlopen)
    offline = generate_recommendations(resume_text="Python dev", job_description="Python role")
    assert offline.available is False
    assert offline.status == "unavailable"
    assert offline.recommendations == []

    def timeout_urlopen(request, timeout=150.0):
        raise socket.timeout("timed out")

    monkeypatch.setattr("app.services.recommendation_service.urllib.request.urlopen", timeout_urlopen)
    timed_out = generate_recommendations(resume_text="Python dev", job_description="Python role")
    assert timed_out.available is False
    assert timed_out.status == "timeout"
    assert timed_out.recommendations == []


def test_regression_valid_output_with_deepseek_formatting_variants(monkeypatch):
    def fake_urlopen(request, timeout=150.0):
        return _FakeUrlopenResponse(
            json.dumps(
                {
                    "done_reason": "stop",
                    "thinking": "Reasoning stays in the thinking field.",
                    "response": (
                        "```markdown\n"
                        "**1.** Tailor your Python backend endpoints for API reliability\n"
                        "- **Recommendation 2:** Learn Docker by containerizing one FastAPI service\n"
                        "(3) **Bullet 3:** Reword your summary to emphasize PostgreSQL indexing.\n"
                        "```"
                    ),
                }
            ).encode("utf-8")
        )

    monkeypatch.setattr("app.services.recommendation_service.urllib.request.urlopen", fake_urlopen)
    result = generate_recommendations(
        resume_text="Built Python and FastAPI microservices backed by PostgreSQL.",
        job_description="Need Python, FastAPI, PostgreSQL, and Docker.",
        matched_skills={"Programming Languages": ["Python"], "Databases": ["PostgreSQL"]},
        missing_skills={"DevOps": ["Docker"]},
    )
    assert result.available is True
    assert result.status == "available"
    assert result.recommendations == [
        "Tailor your Python backend endpoints for API reliability.",
        "Learn Docker by containerizing one FastAPI service.",
        "Reword your summary to emphasize PostgreSQL indexing.",
    ]


def test_regression_incomplete_trailing_conjunction_and_reasoning_tags(monkeypatch):
    def fake_urlopen(request, timeout=150.0):
        return _FakeUrlopenResponse(
            json.dumps(
                {
                    "done_reason": "stop",
                    "response": (
                        "<thinking>Evaluating resume and missing requirements...</thinking>\n"
                        "- Build a small FastAPI project and\n"
                        "<think>Unclosed trailing reasoning should not leak"
                    ),
                }
            ).encode("utf-8")
        )

    monkeypatch.setattr("app.services.recommendation_service.urllib.request.urlopen", fake_urlopen)
    result = generate_recommendations(
        resume_text="Python FastAPI developer.",
        job_description="Need Python, FastAPI, and Docker.",
        matched_skills={"Programming Languages": ["Python"]},
        missing_skills={"DevOps": ["Docker"]},
    )
    assert result.available is False
    assert result.status == "incomplete"
    assert result.recommendations == []


def test_regression_repeated_hallucinations_and_partial_results_never_fabricated(monkeypatch):
    monkeypatch.setenv("OLLAMA_MAX_ATTEMPTS", "1")
    monkeypatch.setenv("OLLAMA_THINK", "true")

    def fake_urlopen(request, timeout=150.0):
        return _FakeUrlopenResponse(
            json.dumps(
                {
                    "done_reason": "stop",
                    "message": {
                        "content": (
                            "- Tailor your FastAPI API project to emphasize database latency.\n"
                            "- Rewrite your summary with FastAPI endpoints you shipped at scale.\n"
                            "- Highlight your Kubernetes orchestration skills in production.\n"
                            "- Quantify your Python API throughput gains by 45% in your summary.\n"
                        )
                    },
                }
            ).encode("utf-8")
        )

    monkeypatch.setattr("app.services.recommendation_service.urllib.request.urlopen", fake_urlopen)
    result = generate_recommendations(
        resume_text="Python and FastAPI developer.",
        job_description="Need Python, FastAPI, and Kubernetes.",
        matched_skills={"Programming Languages": ["Python"], "Frameworks": ["FastAPI"]},
        missing_skills={"DevOps": ["Kubernetes"]},
    )
    assert result.available is True
    assert result.status == "available"
    assert result.recommendations == ["Tailor your FastAPI API project to emphasize database latency."]
    assert "1 of 3" in (result.message or "")
    assert "duplicate" in (result.message or "")
    assert "implied experience with a missing skill" in (result.message or "")
    assert "stated numbers or results not on the resume" in (result.message or "")
    assert "Missing recommendations are not filled in automatically." in (result.message or "")


def test_empty_invalid_or_unconfigured_production_ollama_degrades_gracefully(monkeypatch):
    def fail_if_called(*_args, **_kwargs):
        raise AssertionError("urlopen should not be called when Ollama is unconfigured/invalid")

    monkeypatch.setattr("app.services.recommendation_service.urllib.request.urlopen", fail_if_called)

    for bad_url in ("", "   ", "disabled", "none"):
        monkeypatch.setenv("OLLAMA_BASE_URL", bad_url)
        res = generate_recommendations(resume_text="Python developer", job_description="Python role")
        assert res.available is False
        assert res.status == "unavailable"
        assert res.recommendations == []

    monkeypatch.setenv("OLLAMA_BASE_URL", "not-a-valid-url")
    invalid = generate_recommendations(resume_text="Python developer", job_description="Python role")
    assert invalid.available is False
    assert invalid.status == "unavailable"
    assert "invalid" in (invalid.message or "").lower()

    # In production with OLLAMA_BASE_URL unset, never attempt localhost loopback.
    monkeypatch.delenv("OLLAMA_BASE_URL", raising=False)
    monkeypatch.delenv("PYTEST_CURRENT_TEST", raising=False)
    monkeypatch.setenv("RENDER", "true")
    prod = generate_recommendations(resume_text="Python developer", job_description="Python role")
    assert prod.available is False
    assert prod.status == "unavailable"


def test_parse_endpoint_succeeds_and_persists_history_when_ollama_fails(monkeypatch):
    from io import BytesIO
    import numpy as np
    import pymupdf as fitz
    from fastapi.testclient import TestClient
    from app.main import app
    import app.services.job_matcher as job_matcher

    class _FakeModel:
        def encode(self, chunks):
            return np.vstack([np.array([1.0, 1.0]) for _ in chunks])

    monkeypatch.setattr(job_matcher, "SentenceTransformer", lambda *_a, **_kw: _FakeModel())
    monkeypatch.setattr(
        "app.routes.resumes.generate_recommendations",
        lambda **_kwargs: (_ for _ in ()).throw(RuntimeError("unexpected Ollama failure")),
    )

    doc = fitz.open()
    doc.new_page().insert_text((72, 72), "Python FastAPI engineer")
    buf = BytesIO()
    doc.save(buf)
    doc.close()

    test_client = TestClient(app)
    reg = test_client.post(
        "/api/auth/register",
        json={"email": "ollama-fallback@example.com", "password": "strongpassword123"},
    ).json()
    headers = {"Authorization": f"Bearer {reg['access_token']}"}
    resp = test_client.post(
        "/api/resumes/parse",
        headers=headers,
        files={"file": ("cv.pdf", buf.getvalue(), "application/pdf")},
        data={"job_description": "Need Python and Docker."},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["match_score"] == 50.0
    assert body["recommendations_available"] is False
    assert body["recommendations_status"] == "unavailable"
    assert body["analysis_id"] is not None
    assert test_client.get("/api/history", headers=headers).json()["total"] == 1
