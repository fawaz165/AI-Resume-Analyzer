from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from app.config import history_enabled
from app.database import (
    HistoryDatabaseError,
    delete_analysis_record,
    get_analysis_record,
    get_history_insights,
    list_analysis_records,
)
from app.services.auth_service import get_current_user
from app.utils.rate_limit import enforce_rate_limit

HISTORY_DISABLED_DETAIL = "Analysis history is disabled on this server."


def require_history_enabled() -> None:
    """Block every history endpoint when HISTORY_ENABLED=false."""
    if not history_enabled():
        raise HTTPException(status_code=403, detail=HISTORY_DISABLED_DETAIL)


router = APIRouter(
    prefix="/api/history",
    tags=["history"],
    dependencies=[Depends(require_history_enabled), Depends(get_current_user)],
)


class HistorySummaryItem(BaseModel):
    id: str
    created_at: str
    filename: str
    total_pages: int = 0
    character_count: int = 0
    skill_count: int = 0
    match_score: float | None = None
    semantic_score: float | None = None
    overall_score: float | None = None
    semantic_status: str = "skipped"
    matched_skills: dict[str, list[str]] = Field(default_factory=dict)
    missing_skills: dict[str, list[str]] = Field(default_factory=dict)
    matched_skill_count: int = 0
    missing_skill_count: int = 0
    job_skill_count: int = 0
    recommendations_available: bool = False
    recommendations_count: int = 0
    recommendations_status: str = "skipped"


class HistoryListResponse(BaseModel):
    items: list[HistorySummaryItem] = Field(default_factory=list)
    total: int = 0


class HistoryRecordResponse(BaseModel):
    id: str
    analysis_id: str
    created_at: str
    filename: str
    total_pages: int = 0
    character_count: int = 0
    skills: dict[str, list[str]] = Field(default_factory=dict)
    skill_count: int = 0
    match_score: float | None = None
    semantic_score: float | None = None
    overall_score: float | None = None
    semantic_status: str = "skipped"
    matched_skills: dict[str, list[str]] = Field(default_factory=dict)
    missing_skills: dict[str, list[str]] = Field(default_factory=dict)
    job_skills: dict[str, list[str]] = Field(default_factory=dict)
    matched_skill_count: int = 0
    missing_skill_count: int = 0
    job_skill_count: int = 0
    related_skills: dict[str, list[str]] = Field(default_factory=dict)
    recommendations: list[str] = Field(default_factory=list)
    recommendations_available: bool = False
    recommendations_status: str = "skipped"
    recommendations_message: str | None = None
    recommendation_model: str | None = None


class HistoryDeleteResponse(BaseModel):
    success: bool = True
    deleted_id: str
    message: str = "Analysis record deleted."


@router.get(
    "",
    response_model=HistoryListResponse,
    summary="List saved resume analysis history records for the authenticated user",
)
async def get_history_list(
    request: Request,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0, le=10000),
    current_user: dict[str, Any] = Depends(get_current_user),
) -> HistoryListResponse:
    enforce_rate_limit(request, scope="history", user_id=current_user["id"])
    try:
        items, total = await run_in_threadpool(
            list_analysis_records,
            user_id=current_user["id"],
            limit=limit,
            offset=offset,
        )
        return HistoryListResponse(items=items, total=total)
    except HistoryDatabaseError as exc:
        raise HTTPException(status_code=500, detail="Unable to access analysis history database.") from exc


@router.get(
    "/insights",
    summary="Aggregate saved analyses into career insights for the authenticated user",
)
async def get_career_insights(
    request: Request,
    limit: int = Query(default=200, ge=1, le=500),
    current_user: dict[str, Any] = Depends(get_current_user),
) -> dict:
    # Declared before /{analysis_id} so "insights" is not treated as a record ID.
    enforce_rate_limit(request, scope="history", user_id=current_user["id"])
    try:
        return await run_in_threadpool(get_history_insights, user_id=current_user["id"], limit=limit)
    except HistoryDatabaseError as exc:
        raise HTTPException(status_code=500, detail="Unable to access analysis history database.") from exc


@router.get(
    "/{analysis_id}",
    response_model=HistoryRecordResponse,
    summary="Retrieve a single saved analysis record owned by the authenticated user",
)
async def get_history_detail(
    request: Request,
    analysis_id: str,
    current_user: dict[str, Any] = Depends(get_current_user),
) -> HistoryRecordResponse:
    enforce_rate_limit(request, scope="history", user_id=current_user["id"])
    cleaned_id = (analysis_id or "").strip()
    if not cleaned_id or len(cleaned_id) > 64:
        raise HTTPException(status_code=404, detail="Analysis record not found.")

    try:
        record = await run_in_threadpool(
            get_analysis_record,
            cleaned_id,
            user_id=current_user["id"],
        )
    except HistoryDatabaseError as exc:
        raise HTTPException(status_code=500, detail="Unable to access analysis history database.") from exc

    if record is None:
        raise HTTPException(status_code=404, detail="Analysis record not found.")
    return HistoryRecordResponse(**record)


@router.delete(
    "/{analysis_id}",
    response_model=HistoryDeleteResponse,
    summary="Delete a saved analysis record owned by the authenticated user",
)
async def remove_history_record(
    request: Request,
    analysis_id: str,
    current_user: dict[str, Any] = Depends(get_current_user),
) -> HistoryDeleteResponse:
    enforce_rate_limit(request, scope="history", user_id=current_user["id"])
    cleaned_id = (analysis_id or "").strip()
    if not cleaned_id or len(cleaned_id) > 64:
        raise HTTPException(status_code=404, detail="Analysis record not found.")

    try:
        deleted = await run_in_threadpool(
            delete_analysis_record,
            cleaned_id,
            user_id=current_user["id"],
        )
    except HistoryDatabaseError as exc:
        raise HTTPException(status_code=500, detail="Unable to access analysis history database.") from exc

    if not deleted:
        raise HTTPException(status_code=404, detail="Analysis record not found.")
    return HistoryDeleteResponse(deleted_id=cleaned_id)
