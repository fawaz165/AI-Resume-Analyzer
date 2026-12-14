"""Regression tests for the final quality pass: related skills, recommendation honesty, privacy,
Unicode extraction, history insights and schema migration."""
from io import BytesIO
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


def test_missing_skills_are_framed_as_learning_gaps_never_claimed_experience():
    result = rs.generate_recommendations(
        resume_text="Python FastAPI developer with PostgreSQL experience.",
        job_description="Need Python, FastAPI, Docker, Kubernetes, and Machine Learning.",
        matched_skills={"Programming Languages": ["Python"], "Frameworks": ["FastAPI"]},
        missing_skills=MISSING,
        match_score=40.0,
    )
    assert result.status == "available"
    assert result.model == rs.RECOMMENDATION_ENGINE_NAME
    assert any(rec.startswith("Learn Docker") for rec in result.recommendations)
    assert not any("your Docker" in rec or "your Kubernetes" in rec or "your Machine Learning" in rec for rec in result.recommendations)


def test_related_evidence_is_framed_without_claiming_missing_skill():
    result = rs.generate_recommendations(
        resume_text="Python developer building XGBoost churn models.",
        job_description="Need Python, Docker, and Machine Learning.",
        matched_skills={"Programming Languages": ["Python"]},
        missing_skills={"DevOps": ["Docker"], "AI & Machine Learning": ["Machine Learning"]},
        related_skills={"Machine Learning": ["XGBoost"]},
    )
    assert any("XGBoost" in rec and "transferable foundations" in rec and "without overstating direct proficiency" in rec for rec in result.recommendations)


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


def test_rule_based_recommendations_prioritize_uncovered_missing_skill_over_related_gap():
    result = rs.generate_recommendations(
        "Python developer with XGBoost models.",
        "Need Python, Machine Learning, Docker and Kubernetes.",
        {"Programming Languages": ["Python"]},
        {"AI & Machine Learning": ["Machine Learning"], "DevOps": ["Docker", "Kubernetes"]},
        25.0,
        None,
        None,
        related_skills={"Machine Learning": ["XGBoost"]},
    )
    assert any(rec.startswith("Learn Docker") for rec in result.recommendations)
    assert any("XGBoost" in rec for rec in result.recommendations)


def test_redaction_handles_parenthesised_country_codes():
    assert redact_contact_info("(+91) 9876543210 | +1 (555) 123-4567 | 2019 - 2023") == "[phone] | [phone] | 2019 - 2023"
