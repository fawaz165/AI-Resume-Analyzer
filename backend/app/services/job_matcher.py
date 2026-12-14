from dataclasses import dataclass, field
import logging
import threading
import time
from typing import Any

from app.services.related_skills import find_related_evidence
from app.services.requirement_extractor import evaluate_requirements
from app.services.skill_extractor import extract_skills

logger = logging.getLogger("resumeai.timing")

SEMANTIC_MODEL_NAME = "all-MiniLM-L6-v2"
DEFAULT_CHUNK_WORDS = 160
DEFAULT_CHUNK_OVERLAP = 30

# Kept None at import time so lazy loading avoids downloading/loading weights until needed
# and tests can monkeypatch either this attribute or sentence_transformers.SentenceTransformer.
SentenceTransformer: Any = None
_embedding_model: Any = None
_model_lock = threading.Lock()


@dataclass(frozen=True)
class JobMatchResult:
    """Comparison of resume skills and text against job-description requirements."""

    match_score: float | None
    matched_skills: dict[str, list[str]]
    missing_skills: dict[str, list[str]]
    matched_skill_count: int
    missing_skill_count: int
    job_skills: dict[str, list[str]]
    job_skill_count: int
    semantic_score: float | None = None
    overall_score: float | None = None
    semantic_status: str = "skipped"
    semantic_model: str = SEMANTIC_MODEL_NAME
    # Missing job skill -> related resume evidence. Informational only; never affects match_score.
    related_skills: dict[str, list[str]] = field(default_factory=dict)
    # All job-description requirements (skills, experience, portfolio, soft skills, ...) with priority
    # (mandatory / nice_to_have) and status against the resume, plus unrecognized lines.
    requirements: dict = field(default_factory=dict)


def reset_embedding_model_cache() -> None:
    """Clear the cached embedding model instance (primarily for tests)."""
    global _embedding_model
    with _model_lock:
        _embedding_model = None


def _instantiate_embedding_model(cls: Any) -> Any:
    """Load cached local model first to avoid HuggingFace Hub round-trips, downloading only if absent."""
    try:
        return cls(SEMANTIC_MODEL_NAME, local_files_only=True)
    except TypeError:
        # Support simplified test doubles that only accept model_name.
        return cls(SEMANTIC_MODEL_NAME)
    except Exception:
        logger.info("Local cache miss for %s; downloading/loading model once.", SEMANTIC_MODEL_NAME)
        return cls(SEMANTIC_MODEL_NAME)


def _get_embedding_model() -> Any:
    global _embedding_model
    if _embedding_model is not None:
        return _embedding_model
    with _model_lock:
        if _embedding_model is None:
            start = time.perf_counter()
            cls = SentenceTransformer
            if cls is None:
                from sentence_transformers import SentenceTransformer as _SentenceTransformer

                cls = _SentenceTransformer
            _embedding_model = _instantiate_embedding_model(cls)
            logger.info(
                "Loaded embedding model %s in %.2fs",
                SEMANTIC_MODEL_NAME,
                time.perf_counter() - start,
            )
    return _embedding_model


def preload_embedding_model() -> None:
    """Background-safe warmup so all-MiniLM-L6-v2 is ready before the first request."""
    try:
        _get_embedding_model()
    except Exception as exc:
        logger.warning("Background preload of %s skipped: %s", SEMANTIC_MODEL_NAME, exc)


def chunk_text(
    text: str | None,
    max_words: int = DEFAULT_CHUNK_WORDS,
    overlap_words: int = DEFAULT_CHUNK_OVERLAP,
) -> list[str]:
    """Split long text into overlapping word chunks suitable for sentence-transformer inputs."""
    if not text or not text.strip():
        return []
    words = text.split()
    if len(words) <= max_words:
        return [" ".join(words)]

    step = max(1, max_words - overlap_words)
    chunks: list[str] = []
    for start in range(0, len(words), step):
        end = start + max_words
        chunks.append(" ".join(words[start:end]))
        if end >= len(words):
            break
    return chunks


def _mean_normalized_embedding(model: Any, chunks: list[str], np: Any) -> Any:
    encoded = model.encode(chunks)
    matrix = np.asarray(encoded, dtype=float)
    if matrix.ndim == 1:
        matrix = matrix.reshape(1, -1)
    if matrix.size == 0 or matrix.shape[0] == 0:
        return None

    norms = np.linalg.norm(matrix, axis=1, keepdims=True)
    safe_norms = np.where(norms == 0, 1.0, norms)
    normalized_chunks = matrix / safe_norms
    pooled = normalized_chunks.mean(axis=0, keepdims=True)
    if float(np.linalg.norm(pooled)) == 0.0:
        return None
    return pooled


def compute_semantic_similarity(
    resume_text: str | None,
    job_description: str | None,
) -> tuple[float | None, str]:
    """Compute chunked cosine similarity (0-100) using cached all-MiniLM-L6-v2."""
    resume_chunks = chunk_text(resume_text)
    job_chunks = chunk_text(job_description)
    if not resume_chunks or not job_chunks:
        return None, "skipped"

    total_start = time.perf_counter()
    try:
        # Complete lazy model initialization under _model_lock before importing sklearn
        # so cold-start requests cannot race with sentence_transformers' internal imports.
        model = _get_embedding_model()
        import numpy as np
        from sklearn.metrics.pairwise import cosine_similarity

        encode_start = time.perf_counter()
        resume_vec = _mean_normalized_embedding(model, resume_chunks, np)
        job_vec = _mean_normalized_embedding(model, job_chunks, np)
        if resume_vec is None or job_vec is None:
            return None, "unavailable"

        similarity = float(cosine_similarity(resume_vec, job_vec)[0][0])
        clamped = max(0.0, min(1.0, similarity))
        score = round(clamped * 100, 1)
        logger.info(
            "Semantic matching completed in %.2fs (encode=%.2fs, resume_chunks=%d, job_chunks=%d, score=%.1f)",
            time.perf_counter() - total_start,
            time.perf_counter() - encode_start,
            len(resume_chunks),
            len(job_chunks),
            score,
        )
        return score, "available"
    except Exception as exc:
        logger.warning(
            "Semantic matching unavailable after %.2fs: %s",
            time.perf_counter() - total_start,
            exc,
        )
        return None, "unavailable"


def match_resume_to_job(
    resume_skills: dict[str, list[str]],
    job_description: str | None,
    resume_text: str | None = None,
) -> JobMatchResult:
    """Compare resume skills and text with job-description requirements."""
    job_extracted = extract_skills(job_description)
    semantic_score, semantic_status = compute_semantic_similarity(resume_text, job_description)
    requirements = evaluate_requirements(job_description, resume_text, resume_skills) if job_description else {}

    if job_extracted.skill_count == 0:
        return JobMatchResult(
            match_score=None,
            matched_skills={},
            missing_skills={},
            matched_skill_count=0,
            missing_skill_count=0,
            job_skills={},
            job_skill_count=0,
            semantic_score=semantic_score,
            overall_score=None,
            semantic_status=semantic_status,
            requirements=requirements,
        )

    resume_skill_lookup = {
        skill.casefold()
        for category_skills in resume_skills.values()
        for skill in category_skills
    }

    matched_by_category: dict[str, list[str]] = {}
    missing_by_category: dict[str, list[str]] = {}
    matched_count = 0
    missing_count = 0

    for category, required_skills in job_extracted.skills.items():
        matched_items: list[str] = []
        missing_items: list[str] = []
        for skill in required_skills:
            if skill.casefold() in resume_skill_lookup:
                matched_items.append(skill)
                matched_count += 1
            else:
                missing_items.append(skill)
                missing_count += 1

        if matched_items:
            matched_by_category[category] = matched_items
        if missing_items:
            missing_by_category[category] = missing_items

    match_score = round((matched_count / job_extracted.skill_count) * 100, 1)
    overall_score = (
        round((0.4 * match_score) + (0.6 * semantic_score), 1)
        if semantic_score is not None
        else None
    )

    return JobMatchResult(
        match_score=match_score,
        matched_skills=matched_by_category,
        missing_skills=missing_by_category,
        matched_skill_count=matched_count,
        missing_skill_count=missing_count,
        job_skills=job_extracted.skills,
        job_skill_count=job_extracted.skill_count,
        semantic_score=semantic_score,
        overall_score=overall_score,
        semantic_status=semantic_status,
        related_skills=find_related_evidence(missing_by_category, resume_skills),
        requirements=requirements,
    )
