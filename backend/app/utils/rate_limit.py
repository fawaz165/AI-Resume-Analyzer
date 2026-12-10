"""In-memory sliding-window rate limiter for auth, resume analysis, and history endpoints."""
from collections import deque
import math
import os
import threading
import time

from fastapi import HTTPException, Request

_DEFAULT_WINDOW_SECONDS = 60
_DEFAULT_LIMITS = {
    "auth": ("RATE_LIMIT_AUTH_MAX", 15),
    "parse": ("RATE_LIMIT_PARSE_MAX", 10),
    "history": ("RATE_LIMIT_HISTORY_MAX", 60),
}

_MAX_TRACKED_KEYS = 4096
_lock = threading.Lock()
_buckets: dict[str, deque[float]] = {}


def reset_rate_limits() -> None:
    """Clear all recorded rate-limit timestamps (for tests)."""
    with _lock:
        _buckets.clear()


def _read_int_env(name: str, default: int) -> int:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    try:
        return int(raw.strip())
    except ValueError:
        return default


def _window_seconds() -> int:
    value = _read_int_env("RATE_LIMIT_WINDOW_SECONDS", _DEFAULT_WINDOW_SECONDS)
    return value if value > 0 else _DEFAULT_WINDOW_SECONDS


def _limit_for_scope(scope: str) -> int:
    env_name, default = _DEFAULT_LIMITS.get(scope, ("RATE_LIMIT_HISTORY_MAX", 60))
    return _read_int_env(env_name, default)


def _client_key(request: Request, *, scope: str, user_id: str | None = None) -> str:
    if user_id and scope != "auth":
        return f"{scope}:user:{user_id}"
    client_host = request.client.host if request.client and request.client.host else "unknown"
    return f"{scope}:ip:{client_host}"


def enforce_rate_limit(
    request: Request,
    *,
    scope: str,
    user_id: str | None = None,
) -> None:
    """Enforce a per-client sliding-window rate limit, raising HTTP 429 when exceeded."""
    limit = _limit_for_scope(scope)
    if limit <= 0:
        return

    window = _window_seconds()
    key = _client_key(request, scope=scope, user_id=user_id)
    now = time.monotonic()
    cutoff = now - window

    with _lock:
        if len(_buckets) >= _MAX_TRACKED_KEYS and key not in _buckets:
            stale_keys = [k for k, q in _buckets.items() if not q or q[-1] <= cutoff]
            for stale_key in stale_keys:
                _buckets.pop(stale_key, None)
            if len(_buckets) >= _MAX_TRACKED_KEYS:
                _buckets.clear()

        timestamps = _buckets.setdefault(key, deque())
        while timestamps and timestamps[0] <= cutoff:
            timestamps.popleft()

        if len(timestamps) >= limit:
            retry_after = max(1, math.ceil(window - (now - timestamps[0])))
            raise HTTPException(
                status_code=429,
                detail="Too many requests. Please wait a moment and try again.",
                headers={"Retry-After": str(retry_after)},
            )

        timestamps.append(now)
