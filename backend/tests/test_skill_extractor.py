from io import BytesIO

import pymupdf as fitz
from fastapi.testclient import TestClient

from app.main import app
from app.services.skill_extractor import SKILL_CATALOG, extract_skills

client = TestClient(app)


def _make_pdf(text: str) -> bytes:
    document = fitz.open()
    page = document.new_page()
    page.insert_text((72, 72), text)
    output = BytesIO()
    document.save(output)
    document.close()
    return output.getvalue()


def test_detects_skills_across_all_supported_categories():
    resume_text = (
        "Languages: Python, TypeScript, C++, C#, Go\n"
        "Frameworks: FastAPI, React, Next.js, Tailwind CSS\n"
        "AI/ML: PyTorch, Scikit-learn, NLP, RAG\n"
        "Databases: PostgreSQL, Redis, MongoDB\n"
        "Cloud: AWS, Google Cloud, Azure\n"
        "DevOps: Docker, Kubernetes, CI/CD, GitHub Actions\n"
        "Networking: TCP/IP, HTTP/HTTPS, TLS/SSL, OAuth 2.0, CORS\n"
        "Design: Figma, design systems, usability testing"
    )

    result = extract_skills(resume_text)

    assert set(result.skills.keys()) == set(SKILL_CATALOG.keys())
    assert result.skills["Programming Languages"] == ["Python", "TypeScript", "C++", "C#", "Go"]
    assert result.skills["Frameworks & Libraries"] == ["FastAPI", "React", "Next.js", "Tailwind CSS"]
    assert result.skills["AI & Machine Learning"] == ["Machine Learning", "PyTorch", "Scikit-learn", "NLP", "RAG"]
    assert result.skills["Databases"] == ["PostgreSQL", "Redis", "MongoDB"]
    assert result.skills["Cloud"] == ["AWS", "Google Cloud", "Azure"]
    assert result.skills["DevOps"] == ["Docker", "Kubernetes", "CI/CD", "GitHub Actions"]
    assert result.skills["Networking"] == ["TCP/IP", "HTTP/HTTPS", "TLS/SSL", "OAuth 2.0", "CORS"]
    assert result.skills["Design & UX"] == ["Figma", "Design Systems", "Usability Testing"]
    assert result.skill_count == 32


def test_normalizes_aliases_and_ignores_case():
    resume_text = (
        "built services with PYTHON 3, js, ts, golang, postgres, k8s, gcp, "
        "amazon web services, natural language processing, sklearn, and reactjs."
    )

    result = extract_skills(resume_text)

    assert result.skills["Programming Languages"] == ["Python", "JavaScript", "TypeScript", "Go"]
    assert result.skills["Frameworks & Libraries"] == ["React"]
    assert result.skills["AI & Machine Learning"] == ["NLP", "Scikit-learn"]
    assert result.skills["Databases"] == ["PostgreSQL"]
    assert result.skills["Cloud"] == ["Google Cloud", "AWS"]
    assert result.skills["DevOps"] == ["Kubernetes"]
    assert result.skill_count == 11


def test_prevents_duplicates_across_variants_and_repeated_mentions():
    resume_text = (
        "Python, python, Python 3, React, React.js, ReactJS, "
        "PostgreSQL, Postgres, Kubernetes, K8s, REST, RESTful APIs, rest api"
    )

    result = extract_skills(resume_text)

    assert result.skills["Programming Languages"] == ["Python"]
    assert result.skills["Frameworks & Libraries"] == ["React", "REST API"]
    assert result.skills["Databases"] == ["PostgreSQL"]
    assert result.skills["DevOps"] == ["Kubernetes"]
    assert result.skill_count == 5


def test_prevents_partial_matches_and_handles_punctuation_boundaries():
    resume_text = (
        "Built JavaScript apps, used PostgreSQL, Tailwind CSS, and GitHub Actions. "
        "Worked on Objective-C, R&D, main.js, styles.css, python.org, c/o office, "
        "Spring 2025, go-to-market, Django-based, and deployed with Python. "
        "Also experienced with C/C++."
    )

    result = extract_skills(resume_text)

    assert result.skills["Programming Languages"] == ["JavaScript", "Python", "C", "C++"]
    assert result.skills["Frameworks & Libraries"] == ["Tailwind CSS", "Django"]
    assert result.skills["Databases"] == ["PostgreSQL"]
    assert result.skills["DevOps"] == ["GitHub Actions"]
    assert "Java" not in result.skills.get("Programming Languages", [])
    assert "SQL" not in result.skills.get("Programming Languages", [])
    assert "CSS" not in result.skills.get("Programming Languages", [])
    assert "Go" not in result.skills.get("Programming Languages", [])
    assert "R" not in result.skills.get("Programming Languages", [])
    assert "Git" not in result.skills.get("DevOps", [])
    assert "GitHub" not in result.skills.get("DevOps", [])
    assert "Spring Boot" not in result.skills.get("Frameworks & Libraries", [])
    assert result.skill_count == 8


def test_handles_empty_or_skill_free_text():
    assert extract_skills("").skills == {}
    assert extract_skills("").skill_count == 0
    assert extract_skills("   \n\t  ").skill_count == 0
    assert extract_skills(None).skill_count == 0

    non_tech = extract_skills("Dedicated team leader with strong communication and budgeting skills.")
    assert non_tech.skills == {}
    assert non_tech.skill_count == 0


def test_parse_endpoint_returns_categorized_skills_and_count():
    pdf_bytes = _make_pdf("Taylor Sample\nSkills: Python, FastAPI, React, PostgreSQL, Docker, AWS, TCP/IP")

    response = client.post(
        "/api/resumes/parse",
        files={"file": ("skills_resume.pdf", pdf_bytes, "application/pdf")},
    )

    assert response.status_code == 200
    data = response.json()
    assert data["success"] is True
    assert data["filename"] == "skills_resume.pdf"
    assert data["skill_count"] == 7
    assert data["skills"] == {
        "Programming Languages": ["Python"],
        "Frameworks & Libraries": ["FastAPI", "React"],
        "Databases": ["PostgreSQL"],
        "Cloud": ["AWS"],
        "DevOps": ["Docker"],
        "Networking": ["TCP/IP"],
    }


def test_parse_endpoint_returns_empty_skills_when_none_detected():
    pdf_bytes = _make_pdf("Taylor Sample\nExperienced Operations Coordinator")

    response = client.post(
        "/api/resumes/parse",
        files={"file": ("non_tech_resume.pdf", pdf_bytes, "application/pdf")},
    )

    assert response.status_code == 200
    data = response.json()
    assert data["skills"] == {}
    assert data["skill_count"] == 0
