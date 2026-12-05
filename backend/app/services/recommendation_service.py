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

logger = logging.getLogger("resumeai.timing")

DEFAULT_OLLAMA_BASE_URL = "http://127.0.0.1:11434"
DEFAULT_OLLAMA_MODEL = "deepseek-r1:1.5b"
DEFAULT_OLLAMA_KEEP_ALIVE = "30m"
DEFAULT_OLLAMA_TIMEOUT = 150.0
DEFAULT_OLLAMA_NUM_CTX = 4096
DEFAULT_OLLAMA_NUM_PREDICT = 512
MAX_RESUME_CHARS = 3500
MAX_JOB_CHARS = 2500
MAX_RECOMMENDATIONS = 3

# Serialize live Ollama requests so concurrent retries cannot pile up on Ollama's runner slot.
_ollama_lock = threading.Lock()

_TERMINAL_PUNCT_RE = re.compile(r'[.!?]["\'\)\]]*$')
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


def _clean_llm_output(raw_text: str, *, truncated: bool = False) -> list[str]:
    """Strip reasoning tags, discard unfinished fragments, and return complete recommendations."""
    if not raw_text or not raw_text.strip():
        return []

    # Remove closed <think>...</think> reasoning blocks, and strip any unclosed trailing <think> block.
    without_think = re.sub(r"<think>.*?</think>", "", raw_text, flags=re.DOTALL | re.IGNORECASE)
    without_think = re.sub(r"<think>.*$", "", without_think, flags=re.DOTALL | re.IGNORECASE).strip()
    if not without_think:
        return []

    candidates: list[str] = []
    for raw_line in without_think.splitlines():
        line = raw_line.strip()
        if not line or set(line) <= {"-", "*", "_", "="}:
            continue
        cleaned = re.sub(r"^(?:[-*•]+|\d+[.)])\s*", "", line).strip()
        cleaned = cleaned.replace("**", "").replace("`", "").strip()
        cleaned = re.sub(r"\s+", " ", cleaned)
        if not cleaned:
            continue
        candidates.append(cleaned)

    # If Ollama reported generation stopped due to token limit, discard the trailing candidate
    # unless it cleanly ends with terminal punctuation and balanced delimiters.
    if truncated and candidates and not _is_complete_sentence(candidates[-1]):
        candidates.pop()

    items: list[str] = []
    seen: set[str] = set()
    for candidate in candidates:
        if not _is_complete_sentence(candidate):
            continue
        dedupe_key = candidate.casefold()
        if dedupe_key in seen:
            continue
        seen.add(dedupe_key)
        items.append(candidate)
        if len(items) >= MAX_RECOMMENDATIONS:
            break

    return items


def _build_prompt(
    resume_text: str,
    job_description: str,
    matched_skills: dict[str, list[str]] | Iterable[str] | None,
    missing_skills: dict[str, list[str]] | Iterable[str] | None,
    match_score: float | None,
    semantic_score: float | None,
    overall_score: float | None,
) -> str:
    matched_text = format_skills_by_category(matched_skills)
    missing_text = format_skills_by_category(missing_skills)
    missing_flat = flatten_skills(missing_skills)

    return (
        "You are an expert technical career advisor speaking directly to the candidate (use 'you' and imperative verbs, never third-person 'his'/'her'/'their').\n"
        "Write exactly 3 concise, complete, specific, and actionable recommendations based strictly on the resume and job description below.\n"
        "Strict rules:\n"
        "1. Output ONLY 3 bullet lines starting with '- ', with no intro, numbering, or closing text.\n"
        "2. Each bullet must be a single complete sentence (12 to 24 words) ending with a period.\n"
        "3. Never stop mid-sentence or claim the candidate already has any skill listed under 'Missing job skills'.\n"
        "4. Ground Bullet 1 in existing matched resume skills/projects, Bullet 2 in addressing missing job skills honestly, and Bullet 3 in tailoring resume wording to the target role.\n\n"
        f"Scores: exact_match={match_score if match_score is not None else 'N/A'}, "
        f"semantic_similarity={semantic_score if semantic_score is not None else 'N/A'}, "
        f"overall={overall_score if overall_score is not None else 'N/A'}\n\n"
        f"Candidate's matched resume skills:\n{matched_text}\n\n"
        f"Missing job skills NOT found in resume ({len(missing_flat)}):\n{missing_text}\n\n"
        f"Resume excerpt:\n{resume_text.strip()[:MAX_RESUME_CHARS]}\n\n"
        f"Job description excerpt:\n{job_description.strip()[:MAX_JOB_CHARS]}\n"
    )


def _read_positive_int_env(name: str, default: int) -> int:
    try:
        value = int(os.getenv(name, str(default)))
        return value if value > 0 else default
    except ValueError:
        return default


def generate_recommendations(
    resume_text: str | None,
    job_description: str | None,
    matched_skills: dict[str, list[str]] | Iterable[str] | None = None,
    missing_skills: dict[str, list[str]] | Iterable[str] | None = None,
    match_score: float | None = None,
    semantic_score: float | None = None,
    overall_score: float | None = None,
) -> RecommendationResult:
    """Generate personalized recommendations using the local Ollama API and deepseek-r1:1.5b."""
    base_url = os.getenv("OLLAMA_BASE_URL", DEFAULT_OLLAMA_BASE_URL).rstrip("/")
    model = os.getenv("OLLAMA_MODEL", DEFAULT_OLLAMA_MODEL)
    keep_alive = os.getenv("OLLAMA_KEEP_ALIVE", DEFAULT_OLLAMA_KEEP_ALIVE)
    num_ctx = _read_positive_int_env("OLLAMA_NUM_CTX", DEFAULT_OLLAMA_NUM_CTX)
    num_predict = _read_positive_int_env("OLLAMA_NUM_PREDICT", DEFAULT_OLLAMA_NUM_PREDICT)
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

    prompt = _build_prompt(
        resume_text=resume_text,
        job_description=job_description,
        matched_skills=matched_skills,
        missing_skills=missing_skills,
        match_score=match_score,
        semantic_score=semantic_score,
        overall_score=overall_score,
    )

    payload = json.dumps(
        {
            "model": model,
            "prompt": prompt,
            "stream": False,
            "think": False,
            "keep_alive": keep_alive,
            "options": {
                "temperature": 0.3,
                "num_ctx": num_ctx,
                "num_predict": num_predict,
            },
        }
    ).encode("utf-8")

    request = urllib.request.Request(
        f"{base_url}/api/generate",
        data=payload,
        headers={"Content-Type": "application/json", "Accept": "application/json"},
        method="POST",
    )

    start = time.perf_counter()
    try:
        with _ollama_lock:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                raw_body = response.read().decode("utf-8", errors="replace")
        data = json.loads(raw_body)
    except urllib.error.HTTPError as exc:
        elapsed = time.perf_counter() - start
        error_body = ""
        try:
            error_body = exc.read().decode("utf-8", errors="replace")
        except Exception:
            pass
        if exc.code == 404 or "not found" in error_body.lower():
            logger.warning("LLM generation failed in %.2fs: model %s missing", elapsed, model)
            return RecommendationResult(
                recommendations=[],
                available=False,
                status="model_missing",
                message=f"Local Ollama model '{model}' was not found. Run 'ollama pull {model}' to enable AI recommendations.",
                model=model,
            )
        logger.warning("LLM generation failed in %.2fs: HTTP %s", elapsed, exc.code)
        return RecommendationResult(
            recommendations=[],
            available=False,
            status="unavailable",
            message=f"Ollama returned HTTP {exc.code} while generating recommendations.",
            model=model,
        )
    except (TimeoutError, socket.timeout):
        logger.warning("LLM generation timed out after %.2fs (timeout=%.1fs)", time.perf_counter() - start, timeout)
        return RecommendationResult(
            recommendations=[],
            available=False,
            status="timeout",
            message="Local Ollama request timed out before recommendations could be generated.",
            model=model,
        )
    except (urllib.error.URLError, OSError, json.JSONDecodeError) as exc:
        logger.warning("LLM generation unavailable after %.2fs: %s", time.perf_counter() - start, exc)
        return RecommendationResult(
            recommendations=[],
            available=False,
            status="unavailable",
            message=f"Local Ollama service is unavailable at {base_url}. Start Ollama to enable AI recommendations.",
            model=model,
        )

    if not isinstance(data, dict):
        return RecommendationResult(
            recommendations=[],
            available=False,
            status="unavailable",
            message="Local Ollama returned an unexpected response format.",
            model=model,
        )

    raw_response = str(data.get("response") or "")
    done_reason = str(data.get("done_reason") or "").lower()
    truncated = done_reason == "length"
    parsed = _clean_llm_output(raw_response, truncated=truncated)
    elapsed = time.perf_counter() - start

    if not parsed:
        status = "incomplete" if raw_response.strip() else "unavailable"
        message = (
            "Local Ollama returned an incomplete recommendation response. Try analyzing again."
            if status == "incomplete"
            else "Local Ollama returned an empty recommendation response."
        )
        logger.warning("LLM generation produced no complete items in %.2fs (status=%s, done_reason=%s)", elapsed, status, done_reason)
        return RecommendationResult(
            recommendations=[],
            available=False,
            status=status,
            message=message,
            model=model,
        )

    logger.info(
        "LLM generation completed in %.2fs (model=%s, keep_alive=%s, num_predict=%d, done_reason=%s, items=%d)",
        elapsed,
        model,
        keep_alive,
        num_predict,
        done_reason or "stop",
        len(parsed),
    )
    return RecommendationResult(
        recommendations=parsed,
        available=True,
        status="available",
        message=None,
        model=model,
    )
