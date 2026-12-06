"""Environment-driven runtime settings shared by the FastAPI app.

Every value is read at call time so tests and deployments can change them
through environment variables without code changes.
"""
import os

LOCAL_DEV_ORIGINS = ("http://127.0.0.1:5173", "http://localhost:5173")
DEFAULT_MAX_JOB_DESCRIPTION_CHARS = 10000

_FALSE_VALUES = {"0", "false", "no", "off"}


def _split_origins(raw: str) -> list[str]:
    origins: list[str] = []
    for item in raw.split(","):
        origin = item.strip().rstrip("/")
        if origin and origin not in origins:
            origins.append(origin)
    return origins


def get_cors_origins() -> list[str]:
    """Allowed browser origins.

    ``CORS_ORIGINS`` (comma-separated) takes precedence, then the older
    ``FRONTEND_ORIGIN`` (also comma-separated). When neither is set, only the
    local Vite dev server origins are allowed. When one is set, the localhost
    origins are not added automatically, so production allows only the
    configured frontend.
    """
    configured = os.getenv("CORS_ORIGINS", "").strip() or os.getenv("FRONTEND_ORIGIN", "").strip()
    if configured:
        return _split_origins(configured)
    return list(LOCAL_DEV_ORIGINS)


def history_enabled() -> bool:
    """Whether analyses are saved to SQLite and the /api/history endpoints are served."""
    return os.getenv("HISTORY_ENABLED", "true").strip().lower() not in _FALSE_VALUES


def max_job_description_chars() -> int:
    """Upper bound for the job_description form field accepted by the API."""
    try:
        value = int(os.getenv("MAX_JOB_DESCRIPTION_CHARS", str(DEFAULT_MAX_JOB_DESCRIPTION_CHARS)))
    except ValueError:
        return DEFAULT_MAX_JOB_DESCRIPTION_CHARS
    return value if value > 0 else DEFAULT_MAX_JOB_DESCRIPTION_CHARS
