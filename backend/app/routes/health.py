import os
from typing import Any

from fastapi import APIRouter
from starlette.concurrency import run_in_threadpool

from app.config import history_enabled, is_auth_configured
from app.database import check_database_health
from app.services.recommendation_service import DEFAULT_OLLAMA_MODEL, is_ollama_configured

router = APIRouter(tags=["health"])


@router.get("/", summary="Backend status")
async def root() -> dict[str, str]:
    return {"message": "AI Resume Analyzer Backend is running"}


@router.get("/api/health", summary="Health check")
async def health() -> dict[str, Any]:
    is_history = history_enabled()
    auth_ready = is_auth_configured()
    db_health = await run_in_threadpool(check_database_health)
    degraded = (is_history and db_health.get("status") == "error") or not auth_ready
    overall_status = "degraded" if degraded else "healthy"
    model_name = os.getenv("OLLAMA_MODEL", DEFAULT_OLLAMA_MODEL).strip() or DEFAULT_OLLAMA_MODEL
    return {
        "status": overall_status,
        "application": "AI Resume Analyzer",
        "version": "1.0.0",
        "history_enabled": is_history,
        "auth": {
            "configured": auth_ready,
        },
        "database": db_health,
        "recommendations": {
            "configured": is_ollama_configured(),
            "model": model_name,
        },
    }
