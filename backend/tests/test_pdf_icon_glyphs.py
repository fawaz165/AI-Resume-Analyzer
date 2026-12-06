"""Icon-font glyph removal on real PDF bytes, not a fake page.

The PDFs here are written by hand so they reference fonts named like the ones resume templates use
(FontAwesome5Brands-Regular, FontAwesome5Free-Solid). PyMuPDF reports those names per text span,
which is what the parser uses to recognise icon glyphs.

Set RESUMEAI_LOCAL_RESUME to the path of a real resume PDF to also check it; the file is only read.
"""
from collections import Counter
import os
from pathlib import Path
import re

import pymupdf as fitz
import pytest

from app.services import resume_parser as rp

_FONTS = {
    "F1": "Helvetica",
    "F2": "FontAwesome5Brands-Regular",
    "F3": "FontAwesome5Free-Solid",
}


def _escape(raw: bytes) -> bytes:
    return raw.replace(b"\\", b"\\\\").replace(b"(", b"\\(").replace(b")", b"\\)")


def _build_pdf(runs: list[tuple[int, list[tuple[str, bytes]]]]) -> bytes:
    """One-page PDF. ``runs`` is a list of (y, [(font key, WinAnsi bytes), ...]) drawn left to right."""
    content = bytearray()
    for y, pieces in runs:
        content += b"BT 72 %d Td " % y
        for font, text in pieces:
            content += b"/%s 11 Tf (%s) Tj " % (font.encode(), _escape(text))
        content += b"ET\n"

    font_objects = [
        b"<< /Type /Font /Subtype /Type1 /BaseFont /%s /Encoding /WinAnsiEncoding >>" % name.encode()
        for name in _FONTS.values()
    ]
    font_refs = b" ".join(b"/%s %d 0 R" % (key.encode(), 5 + i) for i, key in enumerate(_FONTS))
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << "
        + font_refs
        + b" >> >> >>",
        b"<< /Length %d >>\nstream\n" % len(content) + bytes(content) + b"endstream",
        *font_objects,
    ]

    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % number + body + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    for offset in offsets:
        out += b"%010d 00000 n \n" % offset
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, xref)
    return bytes(out)


def _extract(pdf: bytes) -> tuple[str, list[str], bool]:
    with fitz.open(stream=pdf, filetype="pdf") as document:
        return rp.extract_document_text(document)


def _raw_text(pdf: bytes) -> str:
    with fitz.open(stream=pdf, filetype="pdf") as document:
        return "".join(page.get_text("text") for page in document)


# WinAnsi bytes: 0x95 bullet, 0x97 em dash, 0xA7 section sign, 0xEF i-diaeresis, 0xE9 e-acute.
BODY_RUNS = [
    (740, [("F1", b"Jane Doe")]),
    (720, [("F2", b"\xa7"), ("F1", b" github.com/jane-doe   "), ("F3", b"\xef"), ("F1", b" Pune, India")]),
    (700, [("F1", b"\x95 Built REST APIs with Python \x97 FastAPI & C++ (2023), 40% faster.")]),
    (680, [("F1", b"\x95 Skills: SQL, Node.js, R\xe9sum\xe9 parsing; e.g. A/B tests <5 ms>.")]),
]


def test_real_pdf_reports_icon_font_names_per_span():
    pdf = _build_pdf(BODY_RUNS)
    with fitz.open(stream=pdf, filetype="pdf") as document:
        fonts = {
            span["font"]
            for block in document[0].get_text("dict")["blocks"]
            for line in block.get("lines", [])
            for span in line["spans"]
        }
    # The test is only meaningful if PyMuPDF exposes the icon font names.
    assert any("FontAwesome" in font for font in fonts)


def test_icon_glyphs_are_removed_from_real_pdf_and_normal_text_is_intact():
    pdf = _build_pdf(BODY_RUNS)
    raw = _raw_text(pdf)
    assert "§" in raw and "ï" in raw  # the glyphs really are in the PDF text layer

    text, warnings, ocr_used = _extract(pdf)
    assert "§" not in text
    assert "ï" not in text
    assert warnings == [] and ocr_used is False
    # Normal text, bullets, symbols, punctuation and accents survive unchanged.
    for expected in (
        "Jane Doe",
        "github.com/jane-doe",
        "Pune, India",
        "• Built REST APIs with Python — FastAPI & C++ (2023), 40% faster.",
        "• Skills: SQL, Node.js, Résumé parsing; e.g. A/B tests <5 ms>.",
    ):
        assert expected in text
    # Line structure is preserved: one line per drawn run.
    assert [line.strip() for line in text.splitlines() if line.strip()][0] == "Jane Doe"
    assert len([line for line in text.splitlines() if line.strip()]) == len(BODY_RUNS)


def test_character_used_by_icon_font_and_normal_text_is_never_removed():
    pdf = _build_pdf(
        [
            (740, [("F3", b"\xef"), ("F1", b" Mumbai")]),
            (720, [("F1", b"Na\xefve Bayes classifier, \xa7 4 compliance notes.")]),
            (700, [("F2", b"\xa7"), ("F1", b" linkedin.com/in/jane")]),
        ]
    )
    text, _, _ = _extract(pdf)
    # "ï" and "§" both also occur in normal text, so removing them could damage it: keep them.
    assert "Naïve Bayes classifier, § 4 compliance notes." in text
    assert "linkedin.com/in/jane" in text


def test_pdf_without_icon_fonts_is_unchanged_by_icon_stripping():
    pdf = _build_pdf([(740, [("F1", b"\x95 Python \xa7 3.2 \x97 Docker \xef")])])
    text, _, _ = _extract(pdf)
    assert "• Python § 3.2 — Docker ï" in text


_LOCAL_RESUME = os.getenv("RESUMEAI_LOCAL_RESUME")


@pytest.mark.skipif(not _LOCAL_RESUME, reason="set RESUMEAI_LOCAL_RESUME to check a real local resume PDF")
def test_local_resume_icon_glyphs_removed_without_losing_words():
    path = Path(_LOCAL_RESUME)
    pdf = path.read_bytes()
    text, warnings, _ = _extract(pdf)
    raw = rp.normalize_extracted_text(_raw_text(pdf))

    assert not any(0xE000 <= ord(ch) <= 0xF8FF for ch in text), "private-use icon glyphs remain"
    assert rp.count_unreliable_characters(text) == 0
    # Every word and number from the normal text layer is still present, the same number of times.
    tokens = lambda value: Counter(re.findall(r"[A-Za-z0-9]+", value))
    assert tokens(text) == tokens(raw)
    # Bullet characters present in the PDF are kept.
    for bullet in ("•", "◦", "–"):
        assert text.count(bullet) == raw.count(bullet)
    assert warnings == []
