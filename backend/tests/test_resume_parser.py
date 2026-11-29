from io import BytesIO

import pymupdf as fitz
import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.services.resume_parser import MAX_PDF_SIZE, ParsedResume

client = TestClient(app)


def make_pdf(*pages: str, encryption: bool = False, image_only: bool = False) -> bytes:
    document = fitz.open()
    for text in pages:
        page = document.new_page()
        if image_only:
            pixmap = fitz.Pixmap(fitz.csRGB, fitz.IRect(0, 0, 50, 50), 0)
            pixmap.clear_with(255)
            page.insert_image(page.rect, pixmap=pixmap)
        elif text:
            page.insert_text((72, 72), text)
    options = {}
    if encryption:
        options = {
            "encryption": fitz.PDF_ENCRYPT_AES_256,
            "owner_pw": "owner-test-only",
            "user_pw": "resume-test-only",
        }
    output = BytesIO()
    document.save(output, **options)
    document.close()
    return output.getvalue()


def upload(content: bytes, filename: str = "sample_resume.pdf"):
    return client.post(
        "/api/resumes/parse",
        files={"file": (filename, content, "application/pdf")},
    )


def test_parses_single_page_pdf_and_reports_character_count():
    response = upload(make_pdf("Jordan Example\nProduct Designer"))

    assert response.status_code == 200
    data = response.json()
    assert data["success"] is True
    assert data["filename"] == "sample_resume.pdf"
    assert data["total_pages"] == 1
    assert "Jordan Example" in data["extracted_text"]
    assert "Product Designer" in data["extracted_text"]
    assert data["character_count"] == len(data["extracted_text"])
    assert data["message"] == "Resume text extracted successfully."


def test_parses_multiple_pages():
    response = upload(make_pdf("Page one experience", "Page two education"))

    assert response.status_code == 200
    data = response.json()
    assert data["total_pages"] == 2
    assert "Page one experience" in data["extracted_text"]
    assert "Page two education" in data["extracted_text"]


@pytest.mark.parametrize(
    ("filename", "content", "status", "message"),
    [
        ("empty.pdf", b"", 400, "empty"),
        ("resume.txt", b"%PDF-1.7 fake", 422, "PDF"),
        ("invalid.pdf", b"not a pdf", 400, "signature"),
        ("broken.pdf", b"%PDF-1.7\nnot a valid document", 400, "corrupted"),
        ("large.pdf", b"%PDF-1.7" + b"x" * MAX_PDF_SIZE, 413, "5 MB"),
    ],
)
def test_rejects_invalid_uploads(filename, content, status, message):
    response = upload(content, filename)

    assert response.status_code == status
    assert message.lower() in response.json()["detail"].lower()


def test_rejects_password_protected_pdf():
    response = upload(make_pdf("Private test text", encryption=True))

    assert response.status_code == 422
    assert "password-protected" in response.json()["detail"]


def test_scanned_image_only_pdf_explains_ocr_limit():
    response = upload(make_pdf("", image_only=True))

    assert response.status_code == 422
    assert "OCR is not implemented" in response.json()["detail"]


def test_health_endpoint_still_works():
    response = client.get("/api/health")

    assert response.status_code == 200
    assert response.json()["status"] == "healthy"


def test_frontend_origin_can_post_to_parser():
    response = client.options(
        "/api/resumes/parse",
        headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "POST",
        },
    )

    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == "http://localhost:5173"
    assert "POST" in response.headers["access-control-allow-methods"]


def test_upload_is_not_saved_to_application_filesystem(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    response = upload(make_pdf("Temporary synthetic resume text"))

    assert response.status_code == 200
    assert list(tmp_path.iterdir()) == []


def test_pdf_document_is_closed_after_parsing(monkeypatch):
    content = make_pdf("Close this synthetic document")
    real_open = fitz.open
    documents = []

    def tracked_open(*args, **kwargs):
        document = real_open(*args, **kwargs)
        documents.append(document)
        return document

    monkeypatch.setattr("app.services.resume_parser.fitz.open", tracked_open)
    response = upload(content)

    assert response.status_code == 200
    assert len(documents) == 1
    assert documents[0].is_closed


def test_uploaded_file_is_closed_after_request(monkeypatch):
    uploads = []

    async def capture_upload(uploaded_file):
        uploads.append(uploaded_file)
        return ParsedResume("sample_resume.pdf", 1, 5, "Hello")

    monkeypatch.setattr("app.routes.resumes.parse_resume_pdf", capture_upload)
    response = upload(b"unused", "sample_resume.pdf")

    assert response.status_code == 200
    assert uploads[0].file.closed
