from dataclasses import dataclass

import pymupdf as fitz
from fastapi import UploadFile

MAX_PDF_SIZE = 5 * 1024 * 1024
READ_CHUNK_SIZE = 64 * 1024


class ResumeParseError(Exception):
    """A safe, user-facing PDF parsing error."""

    def __init__(self, message: str, status_code: int) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code


@dataclass(frozen=True)
class ParsedResume:
    filename: str
    total_pages: int
    character_count: int
    extracted_text: str


def _safe_filename(filename: str | None) -> str:
    # Upload names are metadata only; strip both Windows and POSIX path components.
    return (filename or "resume.pdf").replace("\\", "/").rsplit("/", 1)[-1] or "resume.pdf"


async def parse_resume_pdf(upload: UploadFile) -> ParsedResume:
    filename = _safe_filename(upload.filename)
    if not filename.lower().endswith(".pdf"):
        raise ResumeParseError("Unsupported file format. Upload a PDF file.", 422)

    contents = bytearray()
    try:
        while len(contents) <= MAX_PDF_SIZE:
            chunk = await upload.read(min(READ_CHUNK_SIZE, MAX_PDF_SIZE + 1 - len(contents)))
            if not chunk:
                break
            contents.extend(chunk)
            if len(contents) > MAX_PDF_SIZE:
                raise ResumeParseError("The PDF exceeds the 5 MB upload limit.", 413)
    except ResumeParseError:
        raise
    except Exception as exc:
        raise ResumeParseError("Unable to read the uploaded file.", 400) from exc

    if not contents:
        raise ResumeParseError("The uploaded file is empty.", 400)
    if b"%PDF-" not in contents[:1024]:
        raise ResumeParseError("The file does not contain a valid PDF signature.", 400)

    document = None
    try:
        document = fitz.open(stream=bytes(contents), filetype="pdf")
        if document.needs_pass:
            raise ResumeParseError(
                "This PDF is password-protected. Remove the password and upload it again.",
                422,
            )
        if document.page_count == 0:
            raise ResumeParseError("The PDF contains no pages.", 400)

        page_text = [page.get_text("text", sort=True).strip() for page in document]
        extracted_text = "\n\n".join(text for text in page_text if text).strip()
        if not extracted_text:
            raise ResumeParseError(
                "No selectable text was found. This may be a scanned PDF; OCR is not implemented yet.",
                422,
            )

        return ParsedResume(
            filename=filename,
            total_pages=document.page_count,
            character_count=len(extracted_text),
            extracted_text=extracted_text,
        )
    except ResumeParseError:
        raise
    except Exception as exc:
        # Do not expose parser internals or uploaded content in the API response.
        raise ResumeParseError("The PDF is corrupted or could not be read.", 400) from exc
    finally:
        if document is not None:
            document.close()
