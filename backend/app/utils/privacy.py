"""Remove personal contact details from text before it leaves the analysis pipeline (e.g. to the LLM)."""
import re

EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")

# A phone number: optional +country code, then digit groups separated by spaces, dots, dashes
# or parentheses, with 10-15 digits in total. Slashes are not separators, so dates such as
# 01/2020 are left alone, and year ranges like 2019 - 2023 have too few digits to match.
PHONE_RE = re.compile(r"(?<![\w/])(?:\(?\+\d{1,3}\)?[\s.-]?)?(?:\(?\d{2,5}\)?[\s.-]?){2,5}\d{2,5}(?![\w/])")

PROFILE_URL_RE = re.compile(
    r"(?:https?://)?(?:www\.)?(?:linkedin\.com|github\.com|gitlab\.com|twitter\.com|x\.com)/[^\s,;|)]+",
    re.IGNORECASE,
)
GENERIC_URL_RE = re.compile(r"https?://[^\s,;|)]+", re.IGNORECASE)


def _redact_phone(match: re.Match[str]) -> str:
    digits = sum(ch.isdigit() for ch in match.group(0))
    return "[phone]" if 10 <= digits <= 15 else match.group(0)


def redact_contact_info(text: str | None) -> str:
    """Replace email addresses, phone numbers and profile/web URLs with placeholders."""
    if not text:
        return ""
    redacted = EMAIL_RE.sub("[email]", text)
    redacted = PROFILE_URL_RE.sub("[profile link]", redacted)
    redacted = GENERIC_URL_RE.sub("[link]", redacted)
    return PHONE_RE.sub(_redact_phone, redacted)
