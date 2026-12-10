from contextlib import asynccontextmanager
import logging
import os
import threading

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware

from app.config import (
    get_cors_origins,
    has_explicit_cors_origins,
    history_enabled,
    is_auth_configured,
    is_production_env,
)
from app.database import (
    HistoryDatabaseError,
    get_database_backend,
    init_db,
    is_persistent_database_configured,
)
from app.routes.auth import router as auth_router
from app.routes.health import router as health_router
from app.routes.history import router as history_router
from app.routes.resumes import router as resumes_router
from app.services.job_matcher import preload_embedding_model
from app.services.recommendation_service import is_ollama_configured

if not logging.getLogger().handlers:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )
logging.getLogger("resumeai.timing").setLevel(logging.INFO)
logging.getLogger("resumeai.startup").setLevel(logging.INFO)

_allowed_cors_origins = get_cors_origins()


@asynccontextmanager
async def lifespan(app_instance: FastAPI):
    startup_logger = logging.getLogger("resumeai.startup")
    db_logger = logging.getLogger("resumeai.database")
    is_history_enabled = history_enabled()
    db_backend = get_database_backend()
    persistent_db = is_persistent_database_configured()
    ollama_ready = is_ollama_configured()
    auth_ready = is_auth_configured()

    app_instance.state.startup_db_error = None

    startup_logger.info(
        "ResumeAI startup config: allowed_origins=%s, history=%s, auth_configured=%s, db_backend=%s, persistent_db=%s, ollama_configured=%s",
        ", ".join(_allowed_cors_origins) if _allowed_cors_origins else "<none>",
        "enabled" if is_history_enabled else "disabled",
        auth_ready,
        db_backend,
        persistent_db,
        ollama_ready,
    )

    if is_production_env() and not auth_ready:
        startup_logger.error(
            "AUTH_SECRET_KEY is missing or shorter than 32 characters in production; "
            "authentication endpoints will reject requests until configured."
        )

    if is_production_env() and not has_explicit_cors_origins():
        startup_logger.warning(
            "CORS_ORIGINS is not set in a production environment; browser requests from external frontends will be blocked."
        )
    if "*" in _allowed_cors_origins:
        startup_logger.warning("CORS_ORIGINS contains wildcard '*'; configure exact frontend origins instead.")

    if is_history_enabled:
        if not persistent_db:
            db_logger.warning(
                "HISTORY_ENABLED=true in a cloud environment without DATABASE_URL or custom RESUMEAI_DB_PATH; "
                "local SQLite storage may be ephemeral across restarts or redeployments."
            )
        try:
            init_db()
        except HistoryDatabaseError as exc:
            app_instance.state.startup_db_error = str(exc)
            db_logger.error("History database startup init failed: %s", exc)
    else:
        db_logger.info("Analysis history is disabled (HISTORY_ENABLED=false).")

    if not ollama_ready:
        startup_logger.info(
            "Ollama AI service is not configured (OLLAMA_BASE_URL unset/empty); "
            "skill matching and semantic scoring remain active while LLM recommendations return unavailable."
        )

    # Warm up the local embedding model in the background so /api/health stays instant
    # and the first resume analysis does not pay a cold-load penalty.
    if not os.getenv("PYTEST_CURRENT_TEST") and os.getenv("DISABLE_MODEL_PRELOAD") != "1":
        threading.Thread(target=preload_embedding_model, daemon=True).start()
    yield


app = FastAPI(
    title="AI Resume Analyzer API",
    description="Resume parsing foundation for the ResumeAI application.",
    version="1.0.0",
    lifespan=lifespan,
)


@app.middleware("http")
async def add_api_security_headers(request: Request, call_next):
    response = await call_next(request)
    if request.url.path.startswith("/api/"):
        response.headers.setdefault("Cache-Control", "no-store")
        response.headers.setdefault("Pragma", "no-cache")
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
    return response


# Origins come from CORS_ORIGINS / FRONTEND_ORIGIN (comma-separated); see app/config.py.
# Authentication uses explicit Bearer Authorization headers (no cookies), so credentials stay disabled.
app.add_middleware(
    CORSMiddleware,
    allow_origins=_allowed_cors_origins,
    allow_credentials=False,
    allow_methods=["GET", "POST", "DELETE", "OPTIONS"],
    allow_headers=["Accept", "Content-Type", "Cache-Control", "Authorization"],
)

app.include_router(health_router)
app.include_router(auth_router)
app.include_router(resumes_router)
app.include_router(history_router)
