from collections import Counter
from dataclasses import dataclass, field
import json
import logging
import os
import re
import socket
import threading
import time
from typing import Iterable
import urllib.error
import urllib.request

from app.config import is_production_env
from app.services.requirement_extractor import (
    DOMAIN_CATALOG,
    SOFT_SKILL_CATALOG,
    requirement_gaps,
)
from app.services.skill_extractor import extract_skills
from app.utils.privacy import redact_contact_info

logger = logging.getLogger("resumeai.timing")

DEFAULT_OLLAMA_BASE_URL = "http://127.0.0.1:11434"
DEFAULT_OLLAMA_MODEL = "deepseek-r1:1.5b"
DEFAULT_OLLAMA_KEEP_ALIVE = "30m"
DEFAULT_OLLAMA_TIMEOUT = 240.0
DEFAULT_OLLAMA_NUM_CTX = 4096
# deepseek-r1 always reasons before answering, and reasoning tokens count toward num_predict,
# so the budget must cover reasoning plus three short bullets.
DEFAULT_OLLAMA_NUM_PREDICT = 1024
# With think=true Ollama returns reasoning in a separate "thinking" field. With think=false,
# deepseek-r1:1.5b (Ollama 0.33) still reasons inside "response", often in an unclosed <think>
# block, and runs out of tokens before writing the bullets.
DEFAULT_OLLAMA_THINK = True
MAX_RESUME_CHARS = 2400
MAX_JOB_CHARS = 1600
MAX_RECOMMENDATIONS = 3
# Each recommendation must be short: at most two sentences and this many words.
MAX_RECOMMENDATION_SENTENCES = 2
MAX_RECOMMENDATION_WORDS = 40
# When fewer than 3 lines pass the checks, ask the model again (a real new generation, never a filler)
# up to this many attempts in total, all within OLLAMA_TIMEOUT_SECONDS.
DEFAULT_OLLAMA_MAX_ATTEMPTS = 3
RETRY_TEMPERATURES = (0.3, 0.5, 0.7)
# Do not start another attempt with less time than this left in the budget.
MIN_RETRY_SECONDS = 20.0

# Serialize live Ollama requests so concurrent retries cannot pile up on Ollama's runner slot.
_ollama_lock = threading.Lock()

_TERMINAL_PUNCT_RE = re.compile(r'[.!?]["\'\)\]]*$')
_NON_WORD_RE = re.compile(r"[^0-9a-z+#]+")
_META_PREFIXES = (
    "here are",
    "below are",
    "based on the",
    "recommendations:",
    "sure,",
    "certainly,",
    "note:",
)


@dataclass(frozen=True)
class RecommendationResult:
    """Personalized LLM recommendations returned from local Ollama."""

    recommendations: list[str] = field(default_factory=list)
    available: bool = False
    status: str = "unavailable"
    message: str | None = None
    model: str = DEFAULT_OLLAMA_MODEL


def flatten_skills(skills: dict[str, list[str]] | Iterable[str] | None) -> list[str]:
    """Normalize a category-grouped skill dictionary or flat iterable into a unique list."""
    if not skills:
        return []

    seen: set[str] = set()
    flattened: list[str] = []

    if isinstance(skills, dict):
        values = [item for items in skills.values() if isinstance(items, (list, tuple, set)) for item in items]
    else:
        values = list(skills)

    for item in values:
        name = str(item).strip()
        if not name:
            continue
        key = name.casefold()
        if key in seen:
            continue
        seen.add(key)
        flattened.append(name)

    return flattened


def format_skills_by_category(skills: dict[str, list[str]] | Iterable[str] | None) -> str:
    """Format categorized or flat skills cleanly for LLM prompt context."""
    if not skills:
        return "None detected"

    if isinstance(skills, dict):
        lines = [
            f"- {category}: {', '.join(items)}"
            for category, items in skills.items()
            if items
        ]
        return "\n".join(lines) if lines else "None detected"

    flat = flatten_skills(skills)
    return ", ".join(flat) if flat else "None detected"


def _is_complete_sentence(text: str) -> bool:
    """Verify a parsed recommendation is a finished, well-formed sentence."""
    if not text or len(text) < 20:
        return False
    if len(text.split()) < 4:
        return False
    if text.lower().startswith(_META_PREFIXES):
        return False
    if not _TERMINAL_PUNCT_RE.search(text):
        return False
    if text.count("(") != text.count(")"):
        return False
    return True


def _normalize_for_echo_check(text: str) -> str:
    return _NON_WORD_RE.sub(" ", text.casefold()).strip()


NEAR_COPY_TRIGRAM_RATIO = 0.6


def _trigrams(words: list[str]) -> set[tuple[str, str, str]]:
    return {tuple(words[i:i + 3]) for i in range(len(words) - 2)}


def _is_echo_of_source(candidate: str, normalized_sources: list[str]) -> bool:
    """True when a line is copied, or nearly copied, from the resume or job description rather than advice.

    Exact copies are caught by substring match; near copies (a few words dropped or changed) by the share
    of the line's word trigrams that also occur in a source.
    """
    normalized = _normalize_for_echo_check(candidate)
    if not normalized:
        return False
    if any(normalized in source for source in normalized_sources):
        return True
    line_trigrams = _trigrams(normalized.split())
    if len(line_trigrams) < 4:
        return False
    for source in normalized_sources:
        shared = len(line_trigrams & _trigrams(source.split()))
        if shared / len(line_trigrams) >= NEAR_COPY_TRIGRAM_RATIO:
            return True
    return False


# A sentence that names a missing skill must be about acquiring it, not about already having it.
_LEARNING_CUE_RE = re.compile(
    r"\b(?:learn(?:ing)?|build(?:ing)?|study|studying|practi[cs]e|course|courses|certif\w*|tutorials?|"
    r"acquire|upskill\w*|hands-on|side project|pick up|get familiar|familiari[sz]e|explore|start|begin|"
    r"train(?:ing)?|gain|ramp(?:ing)? up|get up to speed|develop(?:ing)? (?:skills|experience|proficiency)|"
    r"create|assemble|put together|set up|compile)\b",
    re.IGNORECASE,
)

# Phrases from the prompt's own instructions; a line containing them is the model repeating the prompt.
_LINE_LABEL_RE = re.compile(
    r"^(?:\*\*)?(?:(?:bullet|line|recommendation|tip|point)\s*\d+"
    r"|(?:first|second|third|1st|2nd|3rd)\s+(?:bullet|line|recommendation|tip|point))"
    r"\s*(?:\([^)]*\))?\s*(?:\*\*)?\s*[:.\-\u2013\u2014]\s*",
    re.IGNORECASE,
)
_INSTRUCTION_ECHO_RE = re.compile(
    r"\bthe candidate\b|\bresume (?:SHOWS|does not show)\b|\bNOT list\b|\bgeneric advice\b"
    r"|\bstart with [\"'“‘]?learn\b|\bname (?:one|a) small(?:, specific)? project\b"
    r"|\bhow (?:they|he|she) can\b|^i\s|\bI (?:can|could|will|would|should|have|am)\b|\bmy (?:skills|resume|projects?|experience)\b",
    re.IGNORECASE,
)
_LEARN_SKILL_RE = re.compile(r"^learn(?:ing)?\s+([A-Za-z0-9.+#-]+)", re.IGNORECASE)


def _learned_skill(text: str) -> str | None:
    """The skill a "Learn X ..." recommendation is about, casefolded, or None."""
    match = _LEARN_SKILL_RE.match(text)
    return match.group(1).rstrip(".,:;").casefold() if match else None


# Advice must address the job seeker as "you": third-person references are rejected.
_THIRD_PERSON_RE = re.compile(
    r"\b(?:he|she|him|hers|himself|herself)\b"
    r"|\b(?:his|her|their)\s+(?:resume|cv|skills?|experience|projects?|portfolio|work|background|profile|career)\b"
    r"|\bthe (?:candidate|applicant|job seeker|jobseeker)(?:'s)?\b",
    re.IGNORECASE,
)
# Words that start a resume but are not a person's name.
_NOT_NAME_WORDS = frozenset(
    """resume curriculum vitae cv profile summary contact developer engineer designer manager analyst scientist
    intern student software senior junior lead full stack frontend backend web data product ux ui page portfolio
    objective experience education skills about me professional""".split()
)
# Common words that are also first names; matching them in advice would reject ordinary sentences.
_AMBIGUOUS_NAME_WORDS = frozenset(
    """will may mark grace joy hope faith rose bill art dean chase hunter page lane young king long brown white
    green black gray grey summer april june august sky river""".split()
)
_NAME_TOKEN_RE = re.compile(r"^[A-Za-z][A-Za-z'\-]*$")


def candidate_name_tokens(resume_text: str | None) -> list[str]:
    """Best guess at the job seeker's name from the first resume line, as separate tokens.

    Only a short line of two to four capitalized words qualifies, so headings, contact lines
    and sentences are never treated as a name.
    """
    for raw_line in (resume_text or "").splitlines():
        line = re.sub(r"\s+", " ", raw_line).strip(" \t|,-")
        if not line:
            continue
        words = line.split(" ")
        if not 2 <= len(words) <= 4:
            return []
        if not all(_NAME_TOKEN_RE.match(w) and (w[0].isupper()) for w in words):
            return []
        if any(w.casefold() in _NOT_NAME_WORDS for w in words):
            return []
        return [w for w in words if len(w) >= 3 and w.casefold() not in _AMBIGUOUS_NAME_WORDS]
    return []


def _names_person(text: str, name_tokens: Iterable[str]) -> bool:
    for token in name_tokens:
        for form in {token, token.title(), token.upper()}:
            if re.search(r"(?<![A-Za-z])" + re.escape(form) + r"(?![A-Za-z])", text):
                return True
    return False


def _hide_name(text: str, name_tokens: Iterable[str]) -> str:
    for token in name_tokens:
        text = re.sub(r"(?<![A-Za-z])" + re.escape(token) + r"(?![A-Za-z])", "[Name]", text, flags=re.IGNORECASE)
    return text


# Numbers that state a result: "by 30%", "2x faster", "10k users". They must come from the resume.
_METRIC_RE = re.compile(
    r"(?<![\w.])(\d[\d,.]*)\s*(?:%|percent\b|x\b|k\b|\+?\s*(?:users|customers|clients|downloads|visitors|"
    r"sessions|sales|signups|sign-ups|hours|minutes|seconds|ms)\b)",
    re.IGNORECASE,
)


def _invents_metric(text: str, evidence_text: str) -> bool:
    evidence_numbers = {n.replace(",", "") for n in re.findall(r"\d[\d,.]*", evidence_text or "")}
    for match in _METRIC_RE.finditer(text):
        number = match.group(1).rstrip(".,").replace(",", "")
        if number not in evidence_numbers:
            return True
    return False


# Headings or questions such as "How to present React..." are not instructions.
_QUESTION_START_RE = re.compile(r"^(?:how|what|why|which|when|where)\b", re.IGNORECASE)

DROP_REASON_LABELS = {
    "instruction_echo": "repeated the prompt instructions",
    "incomplete": "unfinished or too short",
    "meta": "introductory text instead of advice",
    "echo": "copied from the resume, job description or prompt",
    "implies_missing_experience": "implied experience with a missing skill",
    "duplicate": "duplicate",
    "too_long": "longer than 2 sentences or 40 words",
    "vague": "too vague to act on",
    "question": "a question instead of advice",
    "ungrounded": "not tied to a job requirement or resume evidence",
    "off_target": "not relevant to the target role's requirements",
    "third_person": "referred to you by name or in the third person",
    "invented_detail": "stated numbers or results not on the resume",
}


@dataclass
class LlmOutputAnalysis:
    """Recommendations that passed validation plus why other lines were discarded."""

    recommendations: list[str] = field(default_factory=list)
    candidate_count: int = 0
    dropped: dict[str, int] = field(default_factory=dict)


def _skill_pattern(skill: str) -> re.Pattern[str]:
    return re.compile(r"(?<![A-Za-z0-9+#])" + re.escape(skill) + r"(?![A-Za-z0-9+#])", re.IGNORECASE)


def _implies_missing_experience(
    candidate: str,
    missing_skills: list[str],
    related_skills: dict[str, list[str]],
) -> bool:
    """True when a line names a missing skill without advising how to learn it or citing real related evidence."""
    mentioned = [skill for skill in missing_skills if _skill_pattern(skill).search(candidate)]
    if not mentioned:
        return False
    # Look for learning cues outside skill names, so "Machine Learning" itself is not a cue.
    without_skills = candidate
    for skill in missing_skills:
        without_skills = _skill_pattern(skill).sub(" ", without_skills)
    if _LEARNING_CUE_RE.search(without_skills):
        return False
    # Framing real related evidence (e.g. "present your XGBoost work as machine learning experience") is honest.
    for skill in mentioned:
        evidence = related_skills.get(skill, [])
        if not any(_skill_pattern(item).search(candidate) for item in evidence):
            return True
    return False


_ABBREVIATION_RE = re.compile(r"\b(?:e\.g|i\.e|etc|vs|approx|incl)\.", re.IGNORECASE)
_SENTENCE_END_RE = re.compile(r"[.!?]+(?=\s|$)")

# Filler that names no concrete action, e.g. "Show your React skills in a clear and relevant way."
_VAGUE_RE = re.compile(
    r"\bin an? (?:clear|concise|relevant|effective|compelling|professional)"
    r"(?:,? (?:and|or) (?:clear|concise|relevant|effective|compelling|professional))? (?:way|manner)\b"
    r"|\bmake (?:your|the) resume stand out\b",
    re.IGNORECASE,
)


def count_sentences(text: str) -> int:
    """Count sentences, ignoring dots inside abbreviations and names such as e.g. or Node.js."""
    return len(_SENTENCE_END_RE.findall(_ABBREVIATION_RE.sub("abbr", text)))


def _is_too_long(text: str) -> bool:
    return len(text.split()) > MAX_RECOMMENDATION_WORDS or count_sentences(text) > MAX_RECOMMENDATION_SENTENCES


def _drop_reason(text: str) -> str | None:
    if text.lower().startswith(_META_PREFIXES):
        return "meta"
    if not _is_complete_sentence(text):
        return "incomplete"
    return None


_CODE_FENCE_RE = re.compile(r"^```.*$")
_LIST_MARKER_RE = re.compile(r"^(?:(?:[-*•\u2022\u2013\u2014]+|(?:\(?\d+\)?[.)]|\[\d+\]))\s*)+")
_DANGLING_END_WORDS = frozenset(
    """a an and as at by for from in into of on or the to using with your their its our""".split()
)


def _strip_reasoning_blocks(raw_text: str) -> str:
    """Remove closed or unclosed <think>/<thinking> blocks emitted by reasoning models."""
    cleaned = re.sub(r"<think(?:ing)?>.*?</think(?:ing)?>", "", raw_text, flags=re.DOTALL | re.IGNORECASE)
    cleaned = re.sub(r"<think(?:ing)?>.*$", "", cleaned, flags=re.DOTALL | re.IGNORECASE)
    return cleaned.strip()


def _clean_candidate_line(raw_line: str) -> str:
    """Normalize DeepSeek/Ollama list markers, labels, and inline markdown wrappers."""
    line = raw_line.strip()
    if not line or _CODE_FENCE_RE.match(line) or set(line) <= {"-", "*", "_", "=", "`"}:
        return ""
    cleaned = line.replace("**", "").replace("__", "").replace("`", "").strip()
    cleaned = _LIST_MARKER_RE.sub("", cleaned).strip()
    cleaned = _LINE_LABEL_RE.sub("", cleaned).strip()
    cleaned = _LIST_MARKER_RE.sub("", cleaned).strip()
    return re.sub(r"\s+", " ", cleaned)


def _looks_like_complete_unpunctuated_sentence(text: str) -> bool:
    """True when a non-truncated bullet is a finished sentence that merely omitted a period."""
    if len(text) < 20 or len(text.split()) < 5:
        return False
    if text.count("(") != text.count(")"):
        return False
    if text[-1] in ",:;-(\"'":
        return False
    last_word = text.split()[-1].rstrip(".,!?\"')").casefold()
    return last_word not in _DANGLING_END_WORDS


def analyze_llm_output(
    raw_text: str,
    *,
    truncated: bool = False,
    source_texts: Iterable[str | None] = (),
    missing_skills: dict[str, list[str]] | Iterable[str] | None = None,
    related_skills: dict[str, list[str]] | None = None,
    already_kept: Iterable[str] = (),
    anchor_terms: Iterable[str] = (),
    job_terms: Iterable[str] = (),
    name_tokens: Iterable[str] = (),
    evidence_text: str | None = None,
) -> LlmOutputAnalysis:
    """Strip reasoning, then keep only complete, concise, original, honest recommendations and count each rejection.

    ``already_kept`` holds recommendations accepted from an earlier attempt: repeats or near repeats of
    them count as duplicates, and only the remaining slots up to MAX_RECOMMENDATIONS are filled.

    ``anchor_terms`` are job requirements and resume evidence (skill names, "portfolio", soft-skill
    phrases). When given, a line that names none of them is generic advice and is rejected.

    ``job_terms`` are the subset that come from the job description. When given, a line that only
    names resume skills the job does not ask for is off target, and a line whose main job term is
    already the main term of a kept recommendation is a duplicate.

    ``name_tokens`` is the job seeker's name: advice that uses it, or third-person wording, is rejected.
    ``evidence_text`` (the resume) is where any number or percentage in a recommendation must come from.
    """
    analysis = LlmOutputAnalysis()
    kept_before = [item for item in already_kept if item]
    slots = max(0, MAX_RECOMMENDATIONS - len(kept_before))
    if not raw_text or not raw_text.strip():
        return analysis

    # Remove closed and unclosed <think>/<thinking> reasoning blocks.
    without_think = _strip_reasoning_blocks(raw_text)
    if not without_think:
        return analysis

    candidates: list[str] = []
    for raw_line in without_think.splitlines():
        cleaned = _clean_candidate_line(raw_line)
        if cleaned:
            candidates.append(cleaned)

    analysis.candidate_count = len(candidates)
    dropped: Counter[str] = Counter()

    # If generation stopped at the token limit, the trailing line is unfinished unless it is a complete sentence.
    if truncated and candidates and not _is_complete_sentence(candidates[-1]):
        candidates.pop()
        dropped["incomplete"] += 1

    # Normalize non-truncated bullet lines that are complete sentences missing only a trailing period.
    candidates = [
        item + "." if (not _TERMINAL_PUNCT_RE.search(item) and _looks_like_complete_unpunctuated_sentence(item)) else item
        for item in candidates
    ]

    # Small models sometimes repeat lines from the prompt; those are not recommendations.
    normalized_sources = [_normalize_for_echo_check(text) for text in source_texts if text and text.strip()]
    missing_flat = flatten_skills(missing_skills)
    related = related_skills or {}

    seen = [_normalize_for_echo_check(item) for item in kept_before]
    # One learning recommendation per skill: a second "Learn Redis ..." line adds nothing new.
    learned = {skill for skill in map(_learned_skill, kept_before) if skill}
    anchors = [_skill_pattern(term) for term in dict.fromkeys(t for t in anchor_terms if t and t.strip())]
    job_patterns = {
        term.casefold(): _skill_pattern(term) for term in dict.fromkeys(t for t in job_terms if t and t.strip())
    }
    names = [token for token in name_tokens if token]
    focuses = {focus for focus in (_primary_focus(item, job_patterns) for item in kept_before) if focus}
    for candidate in candidates:
        reason = _drop_reason(candidate)
        if reason is None and normalized_sources and _is_echo_of_source(candidate, normalized_sources):
            reason = "echo"
        if reason is None and _INSTRUCTION_ECHO_RE.search(candidate):
            reason = "instruction_echo"
        if reason is None and (_THIRD_PERSON_RE.search(candidate) or _names_person(candidate, names)):
            reason = "third_person"
        if reason is None and _is_too_long(candidate):
            reason = "too_long"
        if reason is None and _VAGUE_RE.search(candidate):
            reason = "vague"
        if reason is None and ("?" in candidate or _QUESTION_START_RE.match(candidate)):
            reason = "question"
        if reason is None and _implies_missing_experience(candidate, missing_flat, related):
            reason = "implies_missing_experience"
        if reason is None and evidence_text is not None and _invents_metric(candidate, evidence_text):
            reason = "invented_detail"
        if reason is None and anchors and not any(pattern.search(candidate) for pattern in anchors):
            reason = "ungrounded"
        focus = _primary_focus(candidate, job_patterns)
        if reason is None and job_patterns and focus is None:
            # Grounded in the resume, but about nothing this job asks for.
            reason = "off_target"
        if reason is None and seen and _is_echo_of_source(candidate, seen):
            reason = "duplicate"
        if reason is None and _learned_skill(candidate) in learned:
            reason = "duplicate"
        if reason is None and focus is not None and focus in focuses:
            reason = "duplicate"
        if reason is not None:
            dropped[reason] += 1
            continue
        if len(analysis.recommendations) >= slots:
            continue
        if focus is not None:
            focuses.add(focus)
        seen.append(_normalize_for_echo_check(candidate))
        if _learned_skill(candidate):
            learned.add(_learned_skill(candidate))
        analysis.recommendations.append(candidate)

    analysis.dropped = dict(dropped)
    return analysis


def _primary_focus(text: str, job_patterns: dict[str, re.Pattern[str]]) -> str | None:
    """The job term a recommendation is mainly about: the first one it names, or None."""
    first: tuple[int, int, str] | None = None
    for term, pattern in job_patterns.items():
        match = pattern.search(text)
        # Earliest mention wins; for the same start, the longer term ("case studies" over "case").
        if match and (first is None or (match.start(), -len(term)) < first[:2]):
            first = (match.start(), -len(term), term)
    if first is None:
        return None
    return _FOCUS_ALIASES.get(first[2], first[2])


# Terms that name the same requirement count as one focus.
_FOCUS_ALIASES = {"case study": "portfolio", "case studies": "portfolio"}


def _clean_llm_output(
    raw_text: str,
    *,
    truncated: bool = False,
    source_texts: Iterable[str | None] = (),
    missing_skills: dict[str, list[str]] | Iterable[str] | None = None,
    related_skills: dict[str, list[str]] | None = None,
) -> list[str]:
    """Return only the validated recommendations (see analyze_llm_output)."""
    return analyze_llm_output(
        raw_text,
        truncated=truncated,
        source_texts=source_texts,
        missing_skills=missing_skills,
        related_skills=related_skills,
    ).recommendations


def describe_dropped(dropped: dict[str, int]) -> str:
    return ", ".join(
        f"{count} {DROP_REASON_LABELS.get(reason, reason)}" for reason, count in sorted(dropped.items()) if count
    )


def _format_related(related_skills: dict[str, list[str]] | None) -> str:
    if not related_skills:
        return "None"
    return "\n".join(f"- {missing}: related evidence {', '.join(items)}" for missing, items in related_skills.items())


def _pick_gap_focus(
    missing_flat: list[str],
    related_skills: dict[str, list[str]] | None,
    gaps: dict[str, list[str]] | None = None,
) -> str | None:
    """The one missing skill the gap bullet is about.

    Must-have skills come before nice-to-have ones, and skills with no related evidence on the
    resume come first within each group.
    """
    if not missing_flat:
        return None
    related = related_skills or {}
    mandatory = {label.casefold() for label in (gaps or {}).get("missing_mandatory", [])}
    ordered = sorted(
        missing_flat,
        key=lambda skill: (bool(mandatory) and skill.casefold() not in mandatory, bool(related.get(skill))),
    )
    return ordered[0]


def _format_labels(labels: list[str]) -> str:
    return ", ".join(labels) if labels else "None"


def _build_prompt(
    resume_text: str,
    job_description: str,
    matched_skills: dict[str, list[str]] | Iterable[str] | None,
    missing_skills: dict[str, list[str]] | Iterable[str] | None,
    match_score: float | None,
    semantic_score: float | None,
    overall_score: float | None,
    related_skills: dict[str, list[str]] | None = None,
    requirements: dict | None = None,
    name_tokens: Iterable[str] = (),
) -> str:
    gaps = requirement_gaps(requirements)
    role_title = (requirements or {}).get("role_title")
    design_role = (requirements or {}).get("role_family") == "design"
    matched_flat = flatten_skills(matched_skills)
    missing_flat = flatten_skills(missing_skills)
    matched_text = ", ".join(matched_flat) if matched_flat else "None"
    missing_text = ", ".join(missing_flat) if missing_flat else "None"
    gap_focus = _pick_gap_focus(missing_flat, related_skills, gaps)
    portfolio_missing = "Portfolio" in gaps["missing_mandatory"] + gaps["missing_nice_to_have"]

    gap_rule = (
        f"- Bullet 2: start with 'Learn {gap_focus}' and name one small, specific project you could build with it. "
        f"You do not have {gap_focus} yet, so never imply that you do.\n"
        if gap_focus
        else "- Bullet 2: start with 'Build a design portfolio' with two case studies showing your design process "
        "(research, wireframes, prototypes, testing). You do not have a design portfolio yet.\n"
        if portfolio_missing and design_role
        else "- Bullet 2: start with 'Build a portfolio' turning two resume projects into case studies. "
        "You do not have a portfolio yet.\n"
        if portfolio_missing
        else "- Bullet 2: suggest one concrete project or metric deepening a skill you already show.\n"
    )
    first_met = matched_flat[0] if matched_flat else None
    second_met = matched_flat[1] if len(matched_flat) > 1 else None
    bullet1_rule = (
        f"- Bullet 1: tailor your {first_met} project or experience to this role with concrete action.\n"
        if first_met
        else "- Bullet 1: tailor one specific skill or project from your resume to this role.\n"
    )
    bullet3_rule = (
        f"- Bullet 3: reword your resume summary around {second_met} using only skills from SHOWS (never mention skills in does NOT show).\n"
        if second_met
        else "- Bullet 3: reword your resume summary or project descriptions for this role, using only skills you already show.\n"
    )
    related_block = (
        f"- Related resume evidence (partial evidence only):\n{_format_related(related_skills)}\n"
        if related_skills
        else ""
    )
    requirement_lines: list[str] = []
    if requirements:
        if gaps["missing_mandatory"]:
            requirement_lines.append(
                f"- Must-have requirements the resume does NOT show: {_format_labels(gaps['missing_mandatory'])}"
            )
        if gaps["missing_nice_to_have"]:
            requirement_lines.append(
                f"- Nice-to-have requirements the resume does NOT show: {_format_labels(gaps['missing_nice_to_have'])}"
            )
        if gaps["unverified_mandatory"]:
            requirement_lines.append(
                "- Must-haves that cannot be verified from the resume (never claim them): "
                f"{_format_labels(gaps['unverified_mandatory'])}"
            )
    requirement_block = ("\n".join(requirement_lines) + "\n") if requirement_lines else ""
    role_line = (
        f"- Target role: {role_title}. Keep every bullet relevant to this role.\n"
        if role_title
        else ""
    )
    return (
        "You are a career coach writing to the job seeker as 'you' "
        "(never use 'I', 'he', 'she', 'they', and never use their name).\n"
        "FACTS (do not contradict):\n"
        f"{role_line}"
        f"- Skills the resume SHOWS (job requirements already met): {matched_text}\n"
        f"- Job skills the resume does NOT show ({len(missing_flat)}): {missing_text}\n"
        f"{related_block}"
        f"{requirement_block}\n"
        "RULES:\n"
        "- Each bullet is one or two short sentences, at most 35 words, ending with a period.\n"
        "- Start every bullet with an imperative verb (never start with 'How', 'What', or 'Why').\n"
        f"{bullet1_rule}"
        f"{gap_rule}"
        f"{bullet3_rule}"
        "- Each bullet must focus on a different requirement. No generic advice. Never invent numbers, copy input text, "
        "or use 'highlight', 'emphasize', 'showcase', or 'leverage' with a skill from does NOT show.\n"
        "Output ONLY the 3 bullets, each starting with '- ', with no intro or closing text.\n\n"
        f"Resume excerpt:\n{_hide_name(redact_contact_info(resume_text), name_tokens).strip()[:MAX_RESUME_CHARS]}\n\n"
        f"Job description excerpt:\n{redact_contact_info(job_description).strip()[:MAX_JOB_CHARS]}\n"
    )


def _read_positive_int_env(name: str, default: int) -> int:
    try:
        value = int(os.getenv(name, str(default)))
        return value if value > 0 else default
    except ValueError:
        return default


def resolve_ollama_base_url() -> str | None:
    """Resolve the configured Ollama endpoint, or None when disabled/unconfigured in production."""
    raw = os.getenv("OLLAMA_BASE_URL")
    if raw is None:
        return None if is_production_env() else DEFAULT_OLLAMA_BASE_URL
    cleaned = raw.strip().rstrip("/")
    if cleaned.lower() in {"", "none", "off", "disabled", "false"}:
        return None
    return cleaned


def is_ollama_configured() -> bool:
    """True when a valid HTTP(S) Ollama endpoint is configured for this environment."""
    url = resolve_ollama_base_url()
    return bool(url and url.startswith(("http://", "https://")))


def generate_recommendations(
    resume_text: str | None,
    job_description: str | None,
    matched_skills: dict[str, list[str]] | Iterable[str] | None = None,
    missing_skills: dict[str, list[str]] | Iterable[str] | None = None,
    match_score: float | None = None,
    semantic_score: float | None = None,
    overall_score: float | None = None,
    related_skills: dict[str, list[str]] | None = None,
    requirements: dict | None = None,
) -> RecommendationResult:
    """Generate personalized recommendations using the configured Ollama API and model."""
    base_url = resolve_ollama_base_url()
    model = os.getenv("OLLAMA_MODEL", DEFAULT_OLLAMA_MODEL).strip() or DEFAULT_OLLAMA_MODEL
    keep_alive = os.getenv("OLLAMA_KEEP_ALIVE", DEFAULT_OLLAMA_KEEP_ALIVE)
    num_ctx = _read_positive_int_env("OLLAMA_NUM_CTX", DEFAULT_OLLAMA_NUM_CTX)
    num_predict = _read_positive_int_env("OLLAMA_NUM_PREDICT", DEFAULT_OLLAMA_NUM_PREDICT)
    think = os.getenv("OLLAMA_THINK", str(DEFAULT_OLLAMA_THINK)).strip().lower() not in {"0", "false", "no", "off"}
    try:
        timeout = float(os.getenv("OLLAMA_TIMEOUT_SECONDS", str(DEFAULT_OLLAMA_TIMEOUT)))
    except ValueError:
        timeout = DEFAULT_OLLAMA_TIMEOUT

    if not resume_text or not resume_text.strip() or not job_description or not job_description.strip():
        return RecommendationResult(
            recommendations=[],
            available=False,
            status="skipped",
            message="Provide both a resume and a job description to generate LLM recommendations.",
            model=model,
        )

    if not base_url:
        return RecommendationResult(
            recommendations=[],
            available=False,
            status="unavailable",
            message="AI recommendations are unavailable because no Ollama service is configured (OLLAMA_BASE_URL is not set).",
            model=model,
        )

    if not base_url.startswith(("http://", "https://")):
        return RecommendationResult(
            recommendations=[],
            available=False,
            status="unavailable",
            message="AI recommendations are unavailable because OLLAMA_BASE_URL is invalid.",
            model=model,
        )

    name_tokens = candidate_name_tokens(resume_text)
    prompt = _build_prompt(
        name_tokens=name_tokens,
        resume_text=resume_text,
        job_description=job_description,
        matched_skills=matched_skills,
        missing_skills=missing_skills,
        match_score=match_score,
        semantic_score=semantic_score,
        overall_score=overall_score,
        related_skills=related_skills,
        requirements=requirements,
    )
    anchor_terms = _anchor_terms(resume_text, matched_skills, missing_skills, related_skills, requirements)
    job_terms = _job_terms(job_description, matched_skills, missing_skills, related_skills, requirements)
    honesty_missing = _honesty_missing(missing_skills, requirements)

    max_attempts = _read_positive_int_env("OLLAMA_MAX_ATTEMPTS", DEFAULT_OLLAMA_MAX_ATTEMPTS)
    # The prompt's own instructions are a source too: restating them is not advice.
    source_texts = (resume_text, job_description, prompt.split("Resume excerpt:", 1)[0])

    def failure(status: str, message: str) -> RecommendationResult:
        return RecommendationResult(recommendations=[], available=False, status=status, message=message, model=model)

    kept: list[str] = []
    dropped: Counter[str] = Counter()
    attempts = 0
    any_text = False
    reasoning_only = False
    last_done_reason = ""
    start = time.perf_counter()

    # Each attempt is a real model generation. Attempts stop once 3 recommendations pass the checks,
    # after max_attempts, or when the shared time budget runs low. Nothing is ever filled in.
    while len(kept) < MAX_RECOMMENDATIONS and attempts < max_attempts:
        remaining = timeout - (time.perf_counter() - start)
        if attempts and remaining < MIN_RETRY_SECONDS:
            break
        temperature = RETRY_TEMPERATURES[min(attempts, len(RETRY_TEMPERATURES) - 1)]
        attempts += 1
        try:
            data = _post_generate(
                base_url,
                {
                    "model": model,
                    "prompt": _retry_prompt(prompt, kept),
                    "stream": False,
                    "think": think,
                    "keep_alive": keep_alive,
                    "options": {"temperature": temperature, "num_ctx": num_ctx, "num_predict": num_predict},
                },
                timeout=remaining if attempts > 1 else timeout,
            )
        except urllib.error.HTTPError as exc:
            if kept:
                logger.warning("LLM retry %d failed with HTTP %s; keeping %d recommendation(s)", attempts, exc.code, len(kept))
                break
            error_body = ""
            try:
                error_body = exc.read().decode("utf-8", errors="replace")
            except Exception:
                pass
            if exc.code == 404 or "not found" in error_body.lower():
                logger.warning("LLM generation failed in %.2fs: model %s missing", time.perf_counter() - start, model)
                return failure(
                    "model_missing",
                    f"Local Ollama model '{model}' was not found. Run 'ollama pull {model}' to enable AI recommendations.",
                )
            logger.warning("LLM generation failed in %.2fs: HTTP %s", time.perf_counter() - start, exc.code)
            return failure("unavailable", f"Ollama returned HTTP {exc.code} while generating recommendations.")
        except (TimeoutError, socket.timeout):
            logger.warning("LLM generation timed out after %.2fs (timeout=%.1fs)", time.perf_counter() - start, timeout)
            if kept:
                break
            return failure("timeout", "Local Ollama request timed out before recommendations could be generated.")
        except (urllib.error.URLError, OSError, json.JSONDecodeError, ValueError) as exc:
            logger.warning("LLM generation unavailable after %.2fs: %s", time.perf_counter() - start, exc)
            if kept:
                break
            return failure(
                "unavailable",
                f"Ollama AI service is unavailable at {base_url}. Ensure Ollama is running and reachable to enable AI recommendations.",
            )

        if not isinstance(data, dict):
            if kept:
                break
            return failure("unavailable", "Local Ollama returned an unexpected response format.")

        raw_response = str(
            data.get("response")
            or ((data.get("message") or {}).get("content") if isinstance(data.get("message"), dict) else "")
            or ""
        )
        last_done_reason = str(data.get("done_reason") or "").lower()
        truncated = last_done_reason == "length"
        if raw_response.strip():
            any_text = True
        elif truncated and str(data.get("thinking") or "").strip():
            reasoning_only = True
            logger.warning("LLM attempt %d spent its whole token budget (num_predict=%d) on reasoning", attempts, num_predict)

        output = analyze_llm_output(
            raw_response,
            truncated=truncated,
            source_texts=source_texts,
            missing_skills=honesty_missing,
            related_skills=related_skills,
            already_kept=kept,
            anchor_terms=anchor_terms,
            job_terms=job_terms,
            name_tokens=name_tokens,
            evidence_text=resume_text,
        )
        kept.extend(output.recommendations)
        dropped.update(output.dropped)
        logger.info(
            "LLM attempt %d (temperature=%.1f): %d candidate line(s), %d kept, total %d, dropped=%s",
            attempts,
            temperature,
            output.candidate_count,
            len(output.recommendations),
            len(kept),
            output.dropped,
        )

    elapsed = time.perf_counter() - start
    discarded = describe_dropped(dict(dropped))
    attempt_note = f" across {attempts} attempts" if attempts > 1 else ""

    if not kept:
        if reasoning_only and not any_text:
            return failure(
                "incomplete",
                "Local Ollama returned an incomplete response: the model used its whole token budget on reasoning "
                "before writing recommendations. Try again or raise OLLAMA_NUM_PREDICT.",
            )
        status = "incomplete" if any_text else "unavailable"
        logger.warning(
            "LLM generation produced no complete items in %.2fs (status=%s, done_reason=%s, attempts=%d)",
            elapsed,
            status,
            last_done_reason,
            attempts,
        )
        if status == "unavailable":
            return failure(status, "Local Ollama returned an empty recommendation response.")
        return failure(
            status,
            "Local Ollama returned an incomplete response: no recommendation passed quality checks"
            + attempt_note
            + (f" (discarded: {discarded})" if discarded else "")
            + ". Try analyzing again.",
        )

    logger.info(
        "LLM generation completed in %.2fs (model=%s, keep_alive=%s, num_predict=%d, attempts=%d, items=%d)",
        elapsed,
        model,
        keep_alive,
        num_predict,
        attempts,
        len(kept),
    )
    partial_message = None
    if len(kept) < MAX_RECOMMENDATIONS:
        partial_message = (
            f"The local model produced {len(kept)} of {MAX_RECOMMENDATIONS} recommendations that passed quality checks"
            + attempt_note
            + (f"; discarded: {discarded}" if discarded else "")
            + ". Missing recommendations are not filled in automatically."
        )
    return RecommendationResult(
        recommendations=kept[:MAX_RECOMMENDATIONS],
        available=True,
        status="available",
        message=partial_message,
        model=model,
    )


def _anchor_terms(
    resume_text: str,
    matched_skills,
    missing_skills,
    related_skills: dict[str, list[str]] | None,
    requirements: dict | None,
) -> list[str]:
    """Terms a grounded recommendation names: job requirements or evidence from the resume."""
    terms = flatten_skills(extract_skills(resume_text).skills)
    terms += flatten_skills(matched_skills) + flatten_skills(missing_skills)
    for missing, evidence in (related_skills or {}).items():
        terms += [missing, *evidence]
    for item in (requirements or {}).get("items", []):
        kind, label = item.get("kind"), item.get("label", "")
        if kind == "skill":
            terms.append(label)
        elif kind == "portfolio":
            terms += ["portfolio", "case study", "case studies"]
        elif kind == "experience":
            terms.append("experience")
        elif kind == "soft_skill":
            terms += [label, *SOFT_SKILL_CATALOG.get(label, ())]
        elif kind == "domain":
            terms += [label, *DOMAIN_CATALOG.get(label, ())]
    return terms


def _job_terms(
    job_description: str | None,
    matched_skills,
    missing_skills,
    related_skills: dict[str, list[str]] | None,
    requirements: dict | None,
) -> list[str]:
    """Terms that come from the job description: a relevant recommendation names at least one.

    Resume skills the job does not ask for are left out, as is the bare word "experience",
    which would make any line look relevant.
    """
    terms = flatten_skills(extract_skills(job_description or "").skills)
    terms += flatten_skills(matched_skills) + flatten_skills(missing_skills)
    for missing, evidence in (related_skills or {}).items():
        terms += [missing, *evidence]
    for item in (requirements or {}).get("items", []):
        kind, label = item.get("kind"), item.get("label", "")
        if kind == "skill":
            terms.append(label)
        elif kind == "portfolio":
            terms += ["portfolio", "case study", "case studies"]
        elif kind == "soft_skill":
            terms += [label, *SOFT_SKILL_CATALOG.get(label, ())]
        elif kind == "domain":
            terms += [label, *DOMAIN_CATALOG.get(label, ())]
    return terms


def _retry_prompt(prompt: str, kept: list[str]) -> str:
    """On a retry, tell the model what is already written so it covers other requirements."""
    if not kept:
        return prompt
    done = "\n".join(f"- {item}" for item in kept)
    note = (
        f"Already written (do not repeat them or their main skill or requirement):\n{done}\n"
        f"Write {MAX_RECOMMENDATIONS} new bullets about other requirements from the FACTS.\n\n"
    )
    return prompt.replace("Resume excerpt:", note + "Resume excerpt:", 1)


def _honesty_missing(missing_skills, requirements: dict | None) -> list[str]:
    """Missing skills plus a missing portfolio: advice may say to build them, never that you have them."""
    missing = flatten_skills(missing_skills)
    gaps = requirement_gaps(requirements)
    if "Portfolio" in gaps["missing_mandatory"] + gaps["missing_nice_to_have"]:
        missing.append("portfolio")
    return missing


def _post_generate(base_url: str, body: dict, *, timeout: float) -> object:
    """POST one non-streaming generation to Ollama and return the decoded JSON body."""
    request = urllib.request.Request(
        f"{base_url}/api/generate",
        data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json", "Accept": "application/json"},
        method="POST",
    )
    with _ollama_lock:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            raw_body = response.read().decode("utf-8", errors="replace")
    return json.loads(raw_body)
