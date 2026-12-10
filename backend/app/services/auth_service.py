"""Password hashing, signed bearer tokens, and FastAPI authentication dependencies."""
import base64
import hashlib
import hmac
import json
import re
import secrets
import time
from typing import Any

from fastapi import Header, HTTPException
from starlette.concurrency import run_in_threadpool

from app.config import get_auth_secret_key, get_auth_token_ttl_seconds
from app.database import HistoryDatabaseError, get_user_by_id

_SCRYPT_N = 2**14
_SCRYPT_R = 8
_SCRYPT_P = 1
_SCRYPT_DKLEN = 32
_EMAIL_RE = re.compile(r"^[^@\s<>()\[\],;:]+@[^@\s<>()\[\],;:]+\.[^@\s<>()\[\],;:]+$")
_CONTROL_CHARS_RE = re.compile(r"[\x00-\x1f\x7f]")

# Precomputed dummy hash used when an account is not found so login timing stays uniform.
_DUMMY_SALT = b"resumeai-timing!"
_DUMMY_DIGEST = hashlib.scrypt(
    b"dummy-password-for-timing",
    salt=_DUMMY_SALT,
    n=_SCRYPT_N,
    r=_SCRYPT_R,
    p=_SCRYPT_P,
    dklen=_SCRYPT_DKLEN,
)


class AuthConfigError(RuntimeError):
    """Raised when AUTH_SECRET_KEY is missing or too weak in production."""


class AuthTokenError(ValueError):
    """Raised when a bearer token is malformed, expired, or fails signature verification."""


class AuthValidationError(ValueError):
    """Raised when registration or login credentials fail validation."""


def normalize_email(raw_email: str | None) -> str:
    cleaned = (raw_email or "").strip().lower()
    if not cleaned or len(cleaned) > 254 or not _EMAIL_RE.match(cleaned):
        raise AuthValidationError("Enter a valid email address.")
    return cleaned


def validate_password(password: str | None) -> str:
    if not isinstance(password, str) or not password.strip():
        raise AuthValidationError("Password is required.")
    if len(password) < 8:
        raise AuthValidationError("Password must be at least 8 characters long.")
    if len(password) > 128:
        raise AuthValidationError("Password must be 128 characters or fewer.")
    return password


def sanitize_full_name(raw_name: str | None) -> str | None:
    if raw_name is None:
        return None
    cleaned = _CONTROL_CHARS_RE.sub("", raw_name).strip()
    if not cleaned:
        return None
    return cleaned[:100]


def hash_password(password: str) -> str:
    """Hash a password with scrypt and a fresh 16-byte CSPRNG salt."""
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt,
        n=_SCRYPT_N,
        r=_SCRYPT_R,
        p=_SCRYPT_P,
        dklen=_SCRYPT_DKLEN,
    )
    salt_b64 = base64.urlsafe_b64encode(salt).decode("ascii")
    digest_b64 = base64.urlsafe_b64encode(digest).decode("ascii")
    return f"scrypt${_SCRYPT_N}${_SCRYPT_R}${_SCRYPT_P}${salt_b64}${digest_b64}"


def verify_password(password: str, stored_hash: str) -> bool:
    """Constant-time scrypt password verification."""
    try:
        scheme, n_str, r_str, p_str, salt_b64, digest_b64 = stored_hash.split("$")
        if scheme != "scrypt":
            return False
        n, r, p = int(n_str), int(r_str), int(p_str)
        salt = base64.urlsafe_b64decode(salt_b64.encode("ascii"))
        expected = base64.urlsafe_b64decode(digest_b64.encode("ascii"))
    except (ValueError, TypeError):
        return False

    derived = hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt,
        n=n,
        r=r,
        p=p,
        dklen=len(expected),
    )
    return hmac.compare_digest(derived, expected)


def verify_dummy_password(password: str) -> None:
    """Run scrypt work when an email is unknown to equalize login latency."""
    derived = hashlib.scrypt(
        (password or "").encode("utf-8"),
        salt=_DUMMY_SALT,
        n=_SCRYPT_N,
        r=_SCRYPT_R,
        p=_SCRYPT_P,
        dklen=_SCRYPT_DKLEN,
    )
    hmac.compare_digest(derived, _DUMMY_DIGEST)


def _b64url_encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _b64url_decode(segment: str) -> bytes:
    padding = "=" * (-len(segment) % 4)
    return base64.urlsafe_b64decode((segment + padding).encode("ascii"))


def create_access_token(*, user_id: str, email: str, full_name: str | None = None) -> tuple[str, int]:
    """Create an HMAC-SHA256 signed JWT bearer token and return (token, ttl_seconds)."""
    secret = get_auth_secret_key()
    if not secret:
        raise AuthConfigError("Authentication is not configured on this server.")

    ttl = get_auth_token_ttl_seconds()
    now = int(time.time())
    header = _b64url_encode(json.dumps({"alg": "HS256", "typ": "JWT"}, separators=(",", ":")).encode("utf-8"))
    payload = _b64url_encode(
        json.dumps(
            {
                "sub": user_id,
                "email": email,
                "name": full_name or "",
                "iat": now,
                "exp": now + ttl,
                "jti": secrets.token_hex(8),
            },
            separators=(",", ":"),
        ).encode("utf-8")
    )
    signing_input = f"{header}.{payload}"
    signature = hmac.new(secret.encode("utf-8"), signing_input.encode("ascii"), hashlib.sha256).digest()
    return f"{signing_input}.{_b64url_encode(signature)}", ttl


def decode_access_token(token: str) -> dict[str, Any]:
    """Verify signature and expiration of a bearer token and return its claims."""
    secret = get_auth_secret_key()
    if not secret:
        raise AuthConfigError("Authentication is not configured on this server.")

    parts = (token or "").strip().split(".")
    if len(parts) != 3 or not all(parts):
        raise AuthTokenError("Invalid authentication token format.")

    header_b64, payload_b64, sig_b64 = parts
    signing_input = f"{header_b64}.{payload_b64}"
    expected_sig = hmac.new(secret.encode("utf-8"), signing_input.encode("ascii"), hashlib.sha256).digest()
    try:
        provided_sig = _b64url_decode(sig_b64)
        header = json.loads(_b64url_decode(header_b64).decode("utf-8"))
        claims = json.loads(_b64url_decode(payload_b64).decode("utf-8"))
    except (ValueError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise AuthTokenError("Invalid authentication token encoding.") from exc

    if not hmac.compare_digest(provided_sig, expected_sig):
        raise AuthTokenError("Invalid authentication token signature.")
    if not isinstance(header, dict) or header.get("alg") != "HS256":
        raise AuthTokenError("Unsupported authentication token algorithm.")
    if not isinstance(claims, dict):
        raise AuthTokenError("Invalid authentication token claims.")

    sub = claims.get("sub")
    exp = claims.get("exp")
    if not isinstance(sub, str) or not sub.strip():
        raise AuthTokenError("Authentication token missing subject.")
    if not isinstance(exp, (int, float)) or int(time.time()) >= int(exp):
        raise AuthTokenError("Authentication token has expired.")

    return claims


def _extract_bearer_token(authorization: str | None) -> str | None:
    if authorization is None:
        return None
    stripped = authorization.strip()
    if not stripped:
        return None
    scheme, _, token = stripped.partition(" ")
    if scheme.lower() != "bearer" or not token.strip():
        raise AuthTokenError("Authorization header must use Bearer <token>.")
    return token.strip()


async def _resolve_user_from_token(token: str) -> dict[str, Any]:
    try:
        claims = decode_access_token(token)
    except AuthConfigError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except AuthTokenError as exc:
        raise HTTPException(
            status_code=401,
            detail=str(exc),
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc

    try:
        user = await run_in_threadpool(get_user_by_id, claims["sub"])
    except HistoryDatabaseError as exc:
        raise HTTPException(status_code=500, detail="Unable to verify user session.") from exc

    if user is None:
        raise HTTPException(
            status_code=401,
            detail="User account not found for this session.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return user


async def get_current_user(
    authorization: str | None = Header(default=None),
) -> dict[str, Any]:
    """Require a valid authenticated user from the Authorization Bearer header."""
    try:
        token = _extract_bearer_token(authorization)
    except AuthTokenError as exc:
        raise HTTPException(
            status_code=401,
            detail=str(exc),
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc

    if not token:
        raise HTTPException(
            status_code=401,
            detail="Authentication required. Sign in to continue.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return await _resolve_user_from_token(token)


async def get_optional_current_user(
    authorization: str | None = Header(default=None),
) -> dict[str, Any] | None:
    """Return the authenticated user if Bearer token is supplied, or None if anonymous.

    If an Authorization header IS supplied and invalid/expired, fails closed with 401.
    """
    try:
        token = _extract_bearer_token(authorization)
    except AuthTokenError as exc:
        raise HTTPException(
            status_code=401,
            detail=str(exc),
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc

    if not token:
        return None
    return await _resolve_user_from_token(token)
