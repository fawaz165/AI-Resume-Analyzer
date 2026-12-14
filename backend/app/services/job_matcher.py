from dataclasses import dataclass, field
import logging
import os
from pathlib import Path
import threading
import time
from typing import Any

from app.services.related_skills import find_related_evidence
from app.services.requirement_extractor import evaluate_requirements
from app.services.skill_extractor import extract_skills

logger = logging.getLogger("resumeai.timing")

SEMANTIC_MODEL_NAME = "all-MiniLM-L6-v2"
HF_MODEL_REPO = "sentence-transformers/all-MiniLM-L6-v2"
DEFAULT_MAX_SEQ_LENGTH = 256
DEFAULT_ENCODE_BATCH_SIZE = 8
DEFAULT_CHUNK_WORDS = 160
DEFAULT_CHUNK_OVERLAP = 30
BACKEND_DIR = Path(__file__).resolve().parents[2]
DEFAULT_ONNX_CACHE_DIR = BACKEND_DIR / ".onnx-cache" / SEMANTIC_MODEL_NAME

_ONNX_VARIANT_FILES = {
    "fp32": "onnx/model.onnx",
    "int8": "onnx/model_quint8_avx2.onnx",
}

# Kept None at import time so lazy loading avoids loading model weights until needed
# and tests can monkeypatch this attribute with a lightweight embedding test double.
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


def get_onnx_cache_dir() -> Path:
    """Return directory storing cached ONNX weights and tokenizer.json for MiniLM."""
    configured = os.getenv("ONNX_MODEL_DIR", "").strip()
    if configured:
        return Path(configured)
    return DEFAULT_ONNX_CACHE_DIR


def get_onnx_variant() -> str:
    """Return configured ONNX weight variant ('fp32' default, or 'int8')."""
    variant = os.getenv("SEMANTIC_ONNX_VARIANT", "fp32").strip().lower()
    return variant if variant in _ONNX_VARIANT_FILES else "fp32"


def ensure_onnx_model_files(
    cache_dir: Path | None = None,
    variant: str | None = None,
    local_files_only: bool = False,
) -> tuple[Path, Path]:
    """Resolve local tokenizer.json and ONNX weights, downloading from Hugging Face only if missing."""
    model_dir = cache_dir or get_onnx_cache_dir()
    selected_variant = variant if variant in _ONNX_VARIANT_FILES else get_onnx_variant()
    onnx_relpath = _ONNX_VARIANT_FILES[selected_variant]

    tokenizer_path = model_dir / "tokenizer.json"
    onnx_path = model_dir / onnx_relpath
    if tokenizer_path.is_file() and tokenizer_path.stat().st_size > 0 and onnx_path.is_file() and onnx_path.stat().st_size > 0:
        return tokenizer_path, onnx_path

    if local_files_only:
        raise FileNotFoundError(f"ONNX model cache missing in {model_dir}")

    from huggingface_hub import hf_hub_download

    model_dir.mkdir(parents=True, exist_ok=True)
    for relpath in ("tokenizer.json", onnx_relpath):
        target = model_dir / relpath
        if not target.is_file() or target.stat().st_size == 0:
            hf_hub_download(
                repo_id=HF_MODEL_REPO,
                filename=relpath,
                local_dir=str(model_dir),
            )
    return tokenizer_path, onnx_path


class _OnnxMiniLMEmbedder:
    """CPU-lightweight ONNX Runtime + tokenizers implementation of all-MiniLM-L6-v2."""

    def __init__(self, model_name: str = SEMANTIC_MODEL_NAME, local_files_only: bool = True) -> None:
        import onnxruntime as ort
        from tokenizers import Tokenizer

        self.model_name = model_name
        tokenizer_path, onnx_path = ensure_onnx_model_files(local_files_only=local_files_only)

        self._tokenizer = Tokenizer.from_file(str(tokenizer_path))
        self._tokenizer.enable_truncation(max_length=DEFAULT_MAX_SEQ_LENGTH)
        self._tokenizer.enable_padding(pad_id=0, pad_token="[PAD]")

        opts = ort.SessionOptions()
        opts.intra_op_num_threads = 1
        opts.inter_op_num_threads = 1
        opts.enable_cpu_mem_arena = True
        opts.enable_mem_pattern = True
        self._session = ort.InferenceSession(
            str(onnx_path),
            sess_options=opts,
            providers=["CPUExecutionProvider"],
        )
        self._input_names = {inp.name for inp in self._session.get_inputs()}

    def encode(self, chunks: list[str] | tuple[str, ...]) -> Any:
        import numpy as np

        items = list(chunks)
        if not items:
            return np.empty((0, 384), dtype=np.float32)

        batch_vectors: list[Any] = []
        for start in range(0, len(items), DEFAULT_ENCODE_BATCH_SIZE):
            batch = items[start : start + DEFAULT_ENCODE_BATCH_SIZE]
            encodings = self._tokenizer.encode_batch(batch)
            input_ids = np.array([enc.ids for enc in encodings], dtype=np.int64)
            attention_mask = np.array([enc.attention_mask for enc in encodings], dtype=np.int64)
            feeds: dict[str, Any] = {
                "input_ids": input_ids,
                "attention_mask": attention_mask,
            }
            if "token_type_ids" in self._input_names:
                feeds["token_type_ids"] = np.array([enc.type_ids for enc in encodings], dtype=np.int64)

            token_embeddings = self._session.run(None, feeds)[0]
            mask_expanded = attention_mask[:, :, None].astype(np.float32)
            summed = (token_embeddings * mask_expanded).sum(axis=1)
            counts = np.clip(mask_expanded.sum(axis=1), a_min=1e-9, a_max=None)
            pooled = summed / counts
            norms = np.linalg.norm(pooled, axis=1, keepdims=True)
            batch_vectors.append(pooled / np.clip(norms, a_min=1e-12, a_max=None))

        return batch_vectors[0] if len(batch_vectors) == 1 else np.vstack(batch_vectors)


def _instantiate_embedding_model(cls: Any) -> Any:
    """Load cached local model first to avoid HuggingFace Hub round-trips, downloading only if absent."""
    try:
        return cls(SEMANTIC_MODEL_NAME, local_files_only=True)
    except TypeError:
        # Support simplified test doubles that only accept model_name.
        return cls(SEMANTIC_MODEL_NAME)
    except Exception:
        logger.info("Local cache miss for %s; downloading/loading model once.", SEMANTIC_MODEL_NAME)
        try:
            return cls(SEMANTIC_MODEL_NAME, local_files_only=False)
        except TypeError:
            return cls(SEMANTIC_MODEL_NAME)


def _get_embedding_model() -> Any:
    global _embedding_model
    if _embedding_model is not None:
        return _embedding_model
    with _model_lock:
        if _embedding_model is None:
            start = time.perf_counter()
            cls = SentenceTransformer if SentenceTransformer is not None else _OnnxMiniLMEmbedder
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


def _cosine_similarity(vec_a: Any, vec_b: Any, np: Any) -> float:
    norm_a = float(np.linalg.norm(vec_a))
    norm_b = float(np.linalg.norm(vec_b))
    if norm_a == 0.0 or norm_b == 0.0:
        return 0.0
    return float(np.dot(vec_a.ravel(), vec_b.ravel()) / (norm_a * norm_b))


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
        # Complete lazy model initialization under _model_lock before importing numpy/running inference
        # so cold-start requests wait cleanly for single-instance initialization.
        model = _get_embedding_model()
        import numpy as np

        encode_start = time.perf_counter()
        resume_vec = _mean_normalized_embedding(model, resume_chunks, np)
        job_vec = _mean_normalized_embedding(model, job_chunks, np)
        if resume_vec is None or job_vec is None:
            return None, "unavailable"

        similarity = _cosine_similarity(resume_vec, job_vec, np)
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
