from contextlib import asynccontextmanager
import logging
import os
import threading

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import get_cors_origins, history_enabled
from app.database import HistoryDatabaseError, init_db
from app.routes.health import router as health_router
from app.routes.history import router as history_router
from app.routes.resumes import router as resumes_router
from app.services.job_matcher import preload_embedding_model

if not logging.getLogger().handlers:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )
logging.getLogger("resumeai.timing").setLevel(logging.INFO)
logging.getLogger("resumeai.startup").setLevel(logging.INFO)

_allowed_cors_origins = get_cors_origins()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    is_history_enabled = history_enabled()
    logging.getLogger("resumeai.startup").info(
        "ResumeAI startup config: allowed_origins=%s, history=%s",
        ", ".join(_allowed_cors_origins) if _allowed_cors_origins else "<none>",
        "enabled" if is_history_enabled else "disabled",
    )
    if is_history_enabled:
        try:
            init_db()
        except HistoryDatabaseError as exc:
            logging.getLogger("resumeai.database").warning("History database startup init failed: %s", exc)
    else:
        logging.getLogger("resumeai.database").info("Analysis history is disabled (HISTORY_ENABLED=false).")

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

# Origins come from CORS_ORIGINS / FRONTEND_ORIGIN (comma-separated); see app/config.py.
# The API uses no cookies or auth headers, so credentials are not allowed cross-origin.
app.add_middleware(
    CORSMiddleware,
    allow_origins=_allowed_cors_origins,
    allow_credentials=False,
    allow_methods=["GET", "POST", "DELETE", "OPTIONS"],
    allow_headers=["Accept", "Content-Type", "ngrok-skip-browser-warning"],
)

app.include_router(health_router)
app.include_router(resumes_router)
app.include_router(history_router)
