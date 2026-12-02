from io import BytesIO

import pymupdf as fitz
from fastapi.testclient import TestClient

from app.main import app
from app.services.job_matcher import match_resume_to_job

client = TestClient(app)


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
        result = match_resume_to_job(resume_skills, candidate)
        assert result.match_score is None
        assert result.job_skill_count == 0
        assert result.matched_skill_count == 0
        assert result.missing_skill_count == 0
        assert result.matched_skills == {}
        assert result.missing_skills == {}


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
    assert data["matched_skills"] == {}
    assert data["missing_skills"] == {}
    assert data["matched_skill_count"] == 0
    assert data["missing_skill_count"] == 0
    assert data["job_skill_count"] == 0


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
    assert data["job_skill_count"] == 0
    assert data["matched_skills"] == {}
    assert data["missing_skills"] == {}
