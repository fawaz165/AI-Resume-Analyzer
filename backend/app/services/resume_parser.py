from collections import Counter
from dataclasses import dataclass, field
import logging
import re
import unicodedata

import pymupdf as fitz
from fastapi import UploadFile

logger = logging.getLogger("resumeai.parser")

MAX_PDF_SIZE = 5 * 1024 * 1024
READ_CHUNK_SIZE = 64 * 1024


# Fonts whose glyphs are pictures (social/contact icons), not text. PyMuPDF maps their glyphs to
# arbitrary code points such as "\u00a7", which then show up as stray symbols in the text.
_ICON_FONT_RE = re.compile(
    r"fontawesome|font\s*awesome|materialicons|material\s*(?:icons|symbols)|glyphicons|icomoon|"
    r"academicons|ionicons|octicons|devicons?|bootstrap-?icons|feather|fa-(?:solid|regular|brands)",
    re.IGNORECASE,
)
# Characters that are formatting artefacts rather than content.
_ZERO_WIDTH = dict.fromkeys(map(ord, "\u00ad\u200b\u200c\u200d\u2060\ufeff"), None)
_SPACE_LIKE = dict.fromkeys(map(ord, "\u00a0\u2000\u2001\u2002\u2003\u2004\u2005\u2006\u2007\u2008\u2009\u200a\u202f\u205f\u3000"), " ")
_LIGATURES = {chr(cp): unicodedata.normalize("NFKC", chr(cp)) for cp in range(0xFB00, 0xFB07)}
_CID_RE = re.compile(r"\(cid:\d+\)")
_REMOVED = "\x00"

UNRELIABLE_RATIO = 0.02
UNRELIABLE_MIN_COUNT = 5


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
    extraction_warnings: list[str] = field(default_factory=list)
    ocr_used: bool = False


def _safe_filename(filename: str | None) -> str:
    # Upload names are metadata only; strip both Windows and POSIX path components.
    return (filename or "resume.pdf").replace("\\", "/").rsplit("/", 1)[-1] or "resume.pdf"


def normalize_extracted_text(text: str) -> str:
    """Safe Unicode clean-up: NFC, expand ligatures, unify odd spaces, drop zero-width and control characters.

    Legitimate symbols (bullets, dashes, accented letters, non-Latin scripts) are kept.
    """
    if not text:
        return ""
    cleaned = unicodedata.normalize("NFC", text)
    cleaned = "".join(_LIGATURES.get(ch, ch) for ch in cleaned)
    cleaned = cleaned.translate(_ZERO_WIDTH).translate(_SPACE_LIKE)
    cleaned = "".join(
        ch for ch in cleaned
        if ch in "\n\t" or unicodedata.category(ch) != "Cc"
    )
    return cleaned


def count_unreliable_characters(text: str) -> int:
    """Characters that signal a font without a usable Unicode mapping."""
    count = len(_CID_RE.findall(text))
    for ch in text:
        code = ord(ch)
        if ch == "\ufffd" or 0xE000 <= code <= 0xF8FF or code >= 0xF0000:
            count += 1
    return count


def is_text_unreliable(text: str) -> bool:
    visible = sum(1 for ch in text if not ch.isspace())
    bad = count_unreliable_characters(text)
    return visible == 0 or (bad >= UNRELIABLE_MIN_COUNT and bad / visible >= UNRELIABLE_RATIO)


def _strip_icon_glyphs(page) -> tuple[str, int]:
    """Plain page text with icon-font glyphs removed.

    A character is removed only if every occurrence of it on the page comes from an icon font,
    so a legitimate character that also appears in normal text is never deleted.
    """
    text = page.get_text("text", sort=True)
    icon_chars: Counter[str] = Counter()
    text_chars: Counter[str] = Counter()
    for block in page.get_text("dict").get("blocks", []):
        for line in block.get("lines", []):
            for span in line.get("spans", []):
                target = icon_chars if _ICON_FONT_RE.search(span.get("font", "")) else text_chars
                target.update(ch for ch in span.get("text", "") if not ch.isspace())

    removable = [ch for ch in icon_chars if text_chars[ch] == 0]
    if not removable:
        return text, 0
    removed = sum(text.count(ch) for ch in removable)
    for ch in removable:
        text = text.replace(ch, _REMOVED)
    text = re.sub(rf"[ \t]*{_REMOVED}+[ \t]*", " ", text)
    return "\n".join(line.strip() for line in text.splitlines()), removed


def _ocr_available() -> bool:
    try:
        return bool(fitz.get_tessdata())
    except Exception:
        return False


def _ocr_document_text(document) -> str:
    parts = []
    for page in document:
        textpage = page.get_textpage_ocr(full=True, dpi=200)
        parts.append(page.get_text("text", textpage=textpage, sort=True).strip())
    return normalize_extracted_text("\n\n".join(part for part in parts if part)).strip()


def extract_document_text(document) -> tuple[str, list[str], bool]:
    """Return (text, warnings, ocr_used) for an opened PDF, with icon glyph removal, normalization and OCR fallback."""
    warnings: list[str] = []
    page_texts = []
    icon_glyphs = 0
    for page in document:
        page_text, removed = _strip_icon_glyphs(page)
        icon_glyphs += removed
        page_texts.append(normalize_extracted_text(page_text).strip())
    text = "\n\n".join(part for part in page_texts if part).strip()
    if icon_glyphs:
        logger.info("Removed %d icon-font glyph(s) that do not represent text.", icon_glyphs)

    unreliable = is_text_unreliable(text)
    if not unreliable:
        return text, warnings, False

    if _ocr_available():
        try:
            ocr_text = _ocr_document_text(document)
        except Exception as exc:
            logger.warning("OCR fallback failed: %s", exc)
            ocr_text = ""
        if ocr_text and not is_text_unreliable(ocr_text):
            warnings.append(
                "The PDF's embedded text could not be decoded reliably, so the text was recovered with OCR. "
                "Check the extracted text for recognition errors."
            )
            return ocr_text, warnings, True

    if text:
        bad = count_unreliable_characters(text)
        warnings.append(
            f"{bad} character(s) in this PDF could not be decoded reliably (the font has no Unicode mapping), "
            "so some words may be missing or garbled and skill detection may be incomplete. "
            "Export the resume again with embedded Unicode fonts, or install Tesseract OCR on the server to enable OCR fallback."
        )
    return text, warnings, False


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

        extracted_text, warnings, ocr_used = extract_document_text(document)
        if not extracted_text:
            raise ResumeParseError(
                "No selectable text was found. This may be a scanned PDF, and OCR is not available on this server.",
                422,
            )

        return ParsedResume(
            filename=filename,
            total_pages=document.page_count,
            character_count=len(extracted_text),
            extracted_text=extracted_text,
            extraction_warnings=warnings,
            ocr_used=ocr_used,
        )
    except ResumeParseError:
        raise
    except Exception as exc:
        # Do not expose parser internals or uploaded content in the API response.
        raise ResumeParseError("The PDF is corrupted or could not be read.", 400) from exc
    finally:
        if document is not None:
            document.close()
