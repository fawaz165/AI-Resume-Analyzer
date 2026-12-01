import os

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.routes.health import router as health_router
from app.routes.resumes import router as resumes_router

app = FastAPI(
    title="AI Resume Analyzer API",
    description="Resume parsing foundation for the ResumeAI application.",
    version="1.0.0",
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
