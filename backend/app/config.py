"""Environment-driven runtime settings shared by the FastAPI app.

Every value is read at call time so tests and deployments can change them
through environment variables without code changes.
"""
import os
import secrets

LOCAL_DEV_ORIGINS = ("http://127.0.0.1:5173", "http://localhost:5173")
DEFAULT_MAX_JOB_DESCRIPTION_CHARS = 10000
DEFAULT_AUTH_TOKEN_TTL_SECONDS = 7 * 24 * 60 * 60
MIN_PRODUCTION_AUTH_SECRET_CHARS = 32

_FALSE_VALUES = {"0", "false", "no", "off"}
_EPHEMERAL_DEV_AUTH_SECRET = secrets.token_urlsafe(48)


def is_production_env() -> bool:
    """True when running in a hosted cloud environment rather than local dev/tests."""
    if os.getenv("PYTEST_CURRENT_TEST"):
        return False
    env_name = os.getenv("RESUMEAI_ENV", "").strip().lower()
    if env_name in {"production", "prod"}:
        return True
    if env_name in {"development", "dev", "local", "test"}:
        return False
    return any(
        bool(os.getenv(var, "").strip())
        for var in (
            "K_SERVICE",
            "K_REVISION",
            "CLOUD_RUN_JOB",
            "RENDER",
            "RENDER_SERVICE_ID",
            "RAILWAY_ENVIRONMENT",
            "FLY_APP_NAME",
        )
    )


def has_explicit_cors_origins() -> bool:
    """True when CORS_ORIGINS or FRONTEND_ORIGIN is explicitly configured."""
    return bool(os.getenv("CORS_ORIGINS", "").strip() or os.getenv("FRONTEND_ORIGIN", "").strip())


def get_database_url() -> str | None:
    """Return normalized PostgreSQL DATABASE_URL when configured, else None."""
    raw = os.getenv("DATABASE_URL", "").strip()
    if not raw:
        return None
    if raw.startswith("postgres://"):
        return "postgresql://" + raw[len("postgres://"):]
    if raw.startswith("postgresql+psycopg://"):
        return "postgresql://" + raw[len("postgresql+psycopg://"):]
    return raw


def get_auth_secret_key() -> str | None:
    """Return the HMAC signing secret for user session tokens.

    In production, AUTH_SECRET_KEY must be explicitly set and at least 32 characters long;
    otherwise returns None so authentication fails closed rather than using a weak/default secret.
    In local development and automated tests, falls back to an ephemeral per-process CSPRNG secret.
    """
    configured = os.getenv("AUTH_SECRET_KEY", "").strip()
    if configured:
        if is_production_env() and len(configured) < MIN_PRODUCTION_AUTH_SECRET_CHARS:
            return None
        return configured
    if is_production_env():
        return None
    return _EPHEMERAL_DEV_AUTH_SECRET


def is_auth_configured() -> bool:
    """True when a valid authentication signing secret is available."""
    return get_auth_secret_key() is not None


def get_auth_token_ttl_seconds() -> int:
    """Lifetime of issued bearer tokens in seconds."""
    try:
        value = int(os.getenv("AUTH_TOKEN_TTL_SECONDS", str(DEFAULT_AUTH_TOKEN_TTL_SECONDS)))
    except ValueError:
        return DEFAULT_AUTH_TOKEN_TTL_SECONDS
    return value if value > 0 else DEFAULT_AUTH_TOKEN_TTL_SECONDS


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
