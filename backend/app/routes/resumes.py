import asyncio
from collections import OrderedDict
import hashlib
import logging
import time

from typing import Any

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from app.config import history_enabled, max_job_description_chars
from app.database import HistoryDatabaseError, save_analysis_record
from app.services.auth_service import get_optional_current_user
from app.services.job_matcher import match_resume_to_job
from app.services.recommendation_service import RecommendationResult, generate_recommendations
from app.services.resume_parser import ResumeParseError, parse_resume_pdf
from app.services.skill_extractor import extract_skills
from app.utils.rate_limit import enforce_rate_limit

logger = logging.getLogger("resumeai.timing")

router = APIRouter(prefix="/api/resumes", tags=["resumes"])

# Bounded in-memory deduplication & short-TTL cache to avoid duplicate AI inference on retries.
_CACHE_TTL_SECONDS = 600.0
_CACHE_MAX_ENTRIES = 8
_inflight_analyses: dict[str, asyncio.Future] = {}
_analysis_cache: OrderedDict[str, tuple[float, dict]] = OrderedDict()
# Response fields that quote the job description; history stores summaries only.
_NOT_SAVED_TO_HISTORY = frozenset({"requirements"})


class ResumeParseResponse(BaseModel):
    success: bool = True
    analysis_id: str | None = None
    created_at: str | None = None
    filename: str
    total_pages: int
    character_count: int
    extracted_text: str
    skills: dict[str, list[str]] = Field(default_factory=dict)
    skill_count: int = 0
    match_score: float | None = None
    semantic_score: float | None = None
    overall_score: float | None = None
    semantic_status: str = "skipped"
    matched_skills: dict[str, list[str]] = Field(default_factory=dict)
    missing_skills: dict[str, list[str]] = Field(default_factory=dict)
    matched_skill_count: int = 0
    missing_skill_count: int = 0
    job_skills: dict[str, list[str]] = Field(default_factory=dict)
    job_skill_count: int = 0
    # Missing job skill -> related resume evidence. Shown separately; never counted in match_score.
    related_skills: dict[str, list[str]] = Field(default_factory=dict)
    # Job-description requirements with priority and status; see requirement_extractor.evaluate_requirements.
    # Returned to the user only: it quotes job-description lines, so it is never written to history.
    requirements: dict = Field(default_factory=dict)
    extraction_warnings: list[str] = Field(default_factory=list)
    ocr_used: bool = False
    recommendations: list[str] = Field(default_factory=list)
    recommendations_available: bool = False
    recommendations_status: str = "skipped"
    recommendations_message: str | None = None
    recommendation_model: str | None = None
    message: str = "Resume text extracted successfully."


def reset_analysis_cache() -> None:
    """Clear in-memory analysis cache and in-flight entries (for tests)."""
    _analysis_cache.clear()
    _inflight_analyses.clear()


def _build_analysis_key(
    extracted_text: str,
    job_description: str | None,
    user_id: str | None = None,
) -> str:
    normalized_jd = (job_description or "").strip()
    digest = hashlib.sha256()
    digest.update((user_id or "").encode("utf-8", errors="ignore"))
    digest.update(b"\x00")
    digest.update(extracted_text.encode("utf-8", errors="ignore"))
    digest.update(b"\x00")
    digest.update(normalized_jd.encode("utf-8", errors="ignore"))
    return digest.hexdigest()


def _get_cached_analysis(key: str) -> dict | None:
    entry = _analysis_cache.get(key)
    if entry is None:
        return None
    cached_at, payload = entry
    if (time.monotonic() - cached_at) > _CACHE_TTL_SECONDS:
        _analysis_cache.pop(key, None)
        return None
    _analysis_cache.move_to_end(key)
    return payload


def _store_cached_analysis(key: str, payload: dict) -> None:
    _analysis_cache[key] = (time.monotonic(), payload)
    _analysis_cache.move_to_end(key)
    while len(_analysis_cache) > _CACHE_MAX_ENTRIES:
        _analysis_cache.popitem(last=False)


async def _run_ai_pipeline(
    extracted_text: str,
    job_description: str | None,
    request: Request,
) -> dict:
    skill_start = time.perf_counter()
    extracted_skills = extract_skills(extracted_text)
    skill_elapsed = time.perf_counter() - skill_start

    match_start = time.perf_counter()
    job_match = await run_in_threadpool(
        match_resume_to_job,
        extracted_skills.skills,
        job_description,
        extracted_text,
    )
    match_elapsed = time.perf_counter() - match_start

    if await request.is_disconnected():
        logger.warning("Client disconnected after semantic matching; skipping Ollama call.")
        llm_result = RecommendationResult(
            recommendations=[],
            available=False,
            status="skipped",
            message="Request disconnected before LLM recommendations ran.",
        )
        llm_elapsed = 0.0
    else:
        llm_start = time.perf_counter()
        try:
            llm_result = await run_in_threadpool(
                generate_recommendations,
                resume_text=extracted_text,
                job_description=job_description,
                matched_skills=job_match.matched_skills,
                missing_skills=job_match.missing_skills,
                match_score=job_match.match_score,
                semantic_score=job_match.semantic_score,
                overall_score=job_match.overall_score,
                related_skills=job_match.related_skills,
                requirements=job_match.requirements,
            )
        except Exception as exc:
            logger.warning("Unexpected LLM recommendation failure: %s", exc)
            llm_result = RecommendationResult(
                recommendations=[],
                available=False,
                status="unavailable",
                message="AI recommendations are temporarily unavailable.",
            )
        llm_elapsed = time.perf_counter() - llm_start

    logger.info(
        "AI pipeline timings: skills=%.3fs, matching=%.2fs, llm=%.2fs (status=%s)",
        skill_elapsed,
        match_elapsed,
        llm_elapsed,
        llm_result.status,
    )

    return {
        "skills": extracted_skills.skills,
        "skill_count": extracted_skills.skill_count,
        "match_score": job_match.match_score,
        "semantic_score": job_match.semantic_score,
        "overall_score": job_match.overall_score,
        "semantic_status": job_match.semantic_status,
        "matched_skills": job_match.matched_skills,
        "missing_skills": job_match.missing_skills,
        "matched_skill_count": job_match.matched_skill_count,
        "missing_skill_count": job_match.missing_skill_count,
        "job_skills": job_match.job_skills,
        "job_skill_count": job_match.job_skill_count,
        "related_skills": job_match.related_skills,
        "requirements": job_match.requirements,
        "recommendations": llm_result.recommendations,
        "recommendations_available": llm_result.available,
        "recommendations_status": llm_result.status,
        "recommendations_message": llm_result.message,
        "recommendation_model": llm_result.model,
    }


@router.post(
    "/parse",
    response_model=ResumeParseResponse,
    summary="Extract text, technical skills, semantic match, and LLM recommendations from a PDF resume",
)
async def parse_resume(
    request: Request,
    file: UploadFile = File(...),
    job_description: str | None = Form(default=None),
    current_user: dict[str, Any] | None = Depends(get_optional_current_user),
) -> ResumeParseResponse:
    total_start = time.perf_counter()
    user_id = current_user["id"] if current_user is not None else None
    enforce_rate_limit(request, scope="parse", user_id=user_id)
    max_jd_chars = max_job_description_chars()
    if job_description is not None and len(job_description) > max_jd_chars:
        await file.close()
        raise HTTPException(
            status_code=422,
            detail=f"The job description exceeds the {max_jd_chars:,}-character limit.",
        )
    try:
        pdf_start = time.perf_counter()
        parsed = await parse_resume_pdf(file)
        pdf_elapsed = time.perf_counter() - pdf_start
        logger.info(
            "PDF extraction completed in %.3fs (pages=%d, chars=%d)",
            pdf_elapsed,
            parsed.total_pages,
            parsed.character_count,
        )

        cache_key = _build_analysis_key(parsed.extracted_text, job_description, user_id=user_id)
        cached = _get_cached_analysis(cache_key)
        if cached is not None:
            logger.info(
                "Reusing cached analysis result (total=%.3fs) to avoid duplicate inference.",
                time.perf_counter() - total_start,
            )
            analysis = cached
        elif cache_key in _inflight_analyses:
            logger.info("Coalescing duplicate concurrent analysis request onto in-flight inference.")
            analysis = await asyncio.shield(_inflight_analyses[cache_key])
        else:
            loop = asyncio.get_running_loop()
            future: asyncio.Future = loop.create_future()
            _inflight_analyses[cache_key] = future
            try:
                analysis = await _run_ai_pipeline(parsed.extracted_text, job_description, request)
                if not history_enabled() or user_id is None:
                    analysis = {**analysis, "analysis_id": None, "created_at": None}
                else:
                    try:
                        saved_meta = await run_in_threadpool(
                            save_analysis_record,
                            user_id=user_id,
                            filename=parsed.filename,
                            total_pages=parsed.total_pages,
                            character_count=parsed.character_count,
                            **{key: value for key, value in analysis.items() if key not in _NOT_SAVED_TO_HISTORY},
                        )
                        analysis = {**analysis, **saved_meta}
                    except HistoryDatabaseError as exc:
                        logger.warning("Skipping history persistence due to database error: %s", exc)
                        analysis = {**analysis, "analysis_id": None, "created_at": None}

                # Cache completed runs (skip caching transient LLM timeouts/unavailable runs or failed DB saves).
                has_jd = bool(job_description and job_description.strip())
                should_persist = history_enabled() and user_id is not None
                history_ok = (not should_persist) or (analysis.get("analysis_id") is not None)
                if history_ok and (not has_jd or analysis["recommendations_status"] in ("available", "skipped")):
                    _store_cached_analysis(cache_key, analysis)
                future.set_result(analysis)
            except Exception as exc:
                if not future.done():
                    future.set_exception(exc)
                raise
            finally:
                _inflight_analyses.pop(cache_key, None)

        logger.info("Total /api/resumes/parse request completed in %.2fs", time.perf_counter() - total_start)
        return ResumeParseResponse(
            filename=parsed.filename,
            total_pages=parsed.total_pages,
            character_count=parsed.character_count,
            extracted_text=parsed.extracted_text,
            extraction_warnings=parsed.extraction_warnings,
            ocr_used=parsed.ocr_used,
            **analysis,
        )
    except ResumeParseError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    finally:
        await file.close()
