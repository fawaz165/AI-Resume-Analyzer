from contextlib import asynccontextmanager
import logging
import os
import threading

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.routes.health import router as health_router
from app.routes.resumes import router as resumes_router
from app.services.job_matcher import preload_embedding_model

if not logging.getLogger().handlers:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )
logging.getLogger("resumeai.timing").setLevel(logging.INFO)


@asynccontextmanager
async def lifespan(_app: FastAPI):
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

frontend_origin = os.getenv("FRONTEND_ORIGIN", "http://127.0.0.1:5173")
allowed_origins = list(dict.fromkeys([frontend_origin, "http://127.0.0.1:5173", "http://localhost:5173"]))
app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["*"],
)

app.include_router(health_router)
app.include_router(resumes_router)
