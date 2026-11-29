from fastapi import APIRouter

router = APIRouter(tags=["health"])


@router.get("/", summary="Backend status")
async def root() -> dict[str, str]:
    return {"message": "AI Resume Analyzer Backend is running"}


@router.get("/api/health", summary="Health check")
async def health() -> dict[str, str]:
    return {
        "status": "healthy",
        "application": "AI Resume Analyzer",
        "version": "1.0.0",
    }
