from contextlib import contextmanager
from datetime import datetime, timezone
import json
import logging
import os
from pathlib import Path
import posixpath
import re
import sqlite3
import threading
from typing import Any, Iterator
import uuid

from app.config import get_database_url, history_enabled, is_production_env

logger = logging.getLogger("resumeai.database")

BACKEND_DIR = Path(__file__).resolve().parents[2]
DEFAULT_DB_PATH = BACKEND_DIR / "data" / "resumeai.db"

_CONTROL_CHARS_RE = re.compile(r"[\x00-\x1f\x7f]")

_POSTGRES_SCHEMA_LOCK = threading.Lock()
_POSTGRES_INITIALIZED_URLS: set[str] = set()

_SQLITE_USERS_TABLE_DDL = """
CREATE TABLE IF NOT EXISTS users (
    id TEXT PRIMARY KEY,
    email TEXT NOT NULL UNIQUE,
    full_name TEXT,
    password_hash TEXT NOT NULL,
    created_at TEXT NOT NULL
)
"""

_POSTGRES_USERS_TABLE_DDL = """
CREATE TABLE IF NOT EXISTS users (
    id TEXT PRIMARY KEY,
    email TEXT NOT NULL UNIQUE,
    full_name TEXT,
    password_hash TEXT NOT NULL,
    created_at TEXT NOT NULL
)
"""

CREATE_USERS_EMAIL_INDEX_SQL = """
CREATE UNIQUE INDEX IF NOT EXISTS idx_users_email
ON users (email)
"""

_SQLITE_TABLE_DDL = """
CREATE TABLE IF NOT EXISTS analysis_history (
    id TEXT PRIMARY KEY,
    user_id TEXT,
    created_at TEXT NOT NULL,
    filename TEXT NOT NULL,
    total_pages INTEGER NOT NULL DEFAULT 0,
    character_count INTEGER NOT NULL DEFAULT 0,
    skills_json TEXT NOT NULL DEFAULT '{}',
    skill_count INTEGER NOT NULL DEFAULT 0,
    match_score REAL,
    semantic_score REAL,
    overall_score REAL,
    semantic_status TEXT NOT NULL DEFAULT 'skipped',
    matched_skills_json TEXT NOT NULL DEFAULT '{}',
    missing_skills_json TEXT NOT NULL DEFAULT '{}',
    job_skills_json TEXT NOT NULL DEFAULT '{}',
    matched_skill_count INTEGER NOT NULL DEFAULT 0,
    missing_skill_count INTEGER NOT NULL DEFAULT 0,
    job_skill_count INTEGER NOT NULL DEFAULT 0,
    related_skills_json TEXT NOT NULL DEFAULT '{}',
    recommendations_json TEXT NOT NULL DEFAULT '[]',
    recommendations_available INTEGER NOT NULL DEFAULT 0,
    recommendations_status TEXT NOT NULL DEFAULT 'skipped',
    recommendations_message TEXT,
    recommendation_model TEXT
)
"""

_POSTGRES_TABLE_DDL = """
CREATE TABLE IF NOT EXISTS analysis_history (
    id TEXT PRIMARY KEY,
    user_id TEXT,
    created_at TEXT NOT NULL,
    filename TEXT NOT NULL,
    total_pages INTEGER NOT NULL DEFAULT 0,
    character_count INTEGER NOT NULL DEFAULT 0,
    skills_json TEXT NOT NULL DEFAULT '{}',
    skill_count INTEGER NOT NULL DEFAULT 0,
    match_score DOUBLE PRECISION,
    semantic_score DOUBLE PRECISION,
    overall_score DOUBLE PRECISION,
    semantic_status TEXT NOT NULL DEFAULT 'skipped',
    matched_skills_json TEXT NOT NULL DEFAULT '{}',
    missing_skills_json TEXT NOT NULL DEFAULT '{}',
    job_skills_json TEXT NOT NULL DEFAULT '{}',
    matched_skill_count INTEGER NOT NULL DEFAULT 0,
    missing_skill_count INTEGER NOT NULL DEFAULT 0,
    job_skill_count INTEGER NOT NULL DEFAULT 0,
    related_skills_json TEXT NOT NULL DEFAULT '{}',
    recommendations_json TEXT NOT NULL DEFAULT '[]',
    recommendations_available INTEGER NOT NULL DEFAULT 0,
    recommendations_status TEXT NOT NULL DEFAULT 'skipped',
    recommendations_message TEXT,
    recommendation_model TEXT
)
"""

CREATE_CREATED_AT_INDEX_SQL = """
CREATE INDEX IF NOT EXISTS idx_analysis_history_created_at
ON analysis_history (created_at DESC)
"""

CREATE_USER_CREATED_INDEX_SQL = """
CREATE INDEX IF NOT EXISTS idx_analysis_history_user_created
ON analysis_history (user_id, created_at DESC)
"""

_INSERT_COLUMNS = (
    "id, user_id, created_at, filename, total_pages, character_count, skills_json, skill_count, "
    "match_score, semantic_score, overall_score, semantic_status, matched_skills_json, "
    "missing_skills_json, job_skills_json, matched_skill_count, missing_skill_count, "
    "job_skill_count, related_skills_json, recommendations_json, recommendations_available, "
    "recommendations_status, recommendations_message, recommendation_model"
)

_LIST_COLUMNS = (
    "id, created_at, filename, total_pages, character_count, skill_count, match_score, "
    "semantic_score, overall_score, semantic_status, matched_skills_json, missing_skills_json, "
    "matched_skill_count, missing_skill_count, job_skill_count, recommendations_json, "
    "recommendations_available, recommendations_status"
)

_DETAIL_COLUMNS = _INSERT_COLUMNS

_INSIGHTS_COLUMNS = (
    "created_at, match_score, semantic_score, overall_score, skills_json, matched_skills_json, "
    "missing_skills_json, job_skills_json, matched_skill_count, job_skill_count"
)

# Columns added after the first release; created on older databases without touching existing rows.
_MIGRATION_COLUMNS = {
    "related_skills_json": "TEXT NOT NULL DEFAULT '{}'",
    "user_id": "TEXT",
}


class HistoryDatabaseError(RuntimeError):
    """Raised when database persistence or retrieval fails."""


class UserAlreadyExistsError(ValueError):
    """Raised when attempting to register an email address that already exists."""


def get_db_path() -> Path:
    """Resolve the SQLite database path, defaulting to backend/data/resumeai.db."""
    override = os.getenv("RESUMEAI_DB_PATH", "").strip()
    if override:
        return Path(override)
    return DEFAULT_DB_PATH


def _resolve_target(db_path: Path | None = None) -> tuple[str, Path | str]:
    """Return ('sqlite', Path) or ('postgresql', database_url)."""
    if db_path is not None:
        return "sqlite", db_path
    database_url = get_database_url()
    if database_url:
        if not database_url.startswith("postgresql://"):
            logger.error("Unsupported DATABASE_URL scheme; expected postgresql:// or postgres://.")
            raise HistoryDatabaseError("Unsupported DATABASE_URL scheme; expected PostgreSQL connection URL.")
        return "postgresql", database_url
    return "sqlite", get_db_path()


def get_database_backend(db_path: Path | None = None) -> str:
    """Return the active database backend name ('postgresql' or 'sqlite') without exposing credentials."""
    try:
        backend, _ = _resolve_target(db_path)
        return backend
    except HistoryDatabaseError:
        return "postgresql" if get_database_url() else "sqlite"


def is_persistent_database_configured(db_path: Path | None = None) -> bool:
    """True when production persistence does not rely on a container-ephemeral SQLite path."""
    if db_path is not None:
        return True
    if get_database_url():
        return True
    if not is_production_env():
        return True
    return bool(os.getenv("RESUMEAI_DB_PATH", "").strip())


def _sanitize_filename(filename: str | None) -> str:
    raw = (filename or "resume.pdf").replace("\\", "/")
    base = posixpath.basename(raw)
    cleaned = _CONTROL_CHARS_RE.sub("", base).strip()
    return (cleaned[:255] if cleaned else "resume.pdf")


def _loads_json(raw: str | None, default: Any) -> Any:
    if not raw:
        return default
    try:
        return json.loads(raw)
    except (ValueError, TypeError):
        return default


def _sql_for(backend: str, template: str) -> str:
    placeholder = "%s" if backend == "postgresql" else "?"
    tiebreaker = "id DESC" if backend == "postgresql" else "rowid DESC"
    return template.format(p=placeholder, tie=tiebreaker)


def _connect_sqlite(db_path: Path) -> sqlite3.Connection:
    try:
        db_path.parent.mkdir(parents=True, exist_ok=True)
        connection = sqlite3.connect(db_path, timeout=10.0)
        connection.row_factory = sqlite3.Row
        return connection
    except (OSError, sqlite3.Error) as exc:
        logger.error("Failed to open SQLite database at %s: %s", db_path, exc)
        raise HistoryDatabaseError("Unable to open analysis history database.") from exc


def _import_psycopg():
    try:
        import psycopg
        from psycopg.rows import dict_row

        return psycopg, dict_row
    except ImportError as exc:
        logger.error("PostgreSQL driver (psycopg) is not installed.")
        raise HistoryDatabaseError("PostgreSQL support requires psycopg to be installed.") from exc


def _connect_postgres(database_url: str):
    psycopg, dict_row = _import_psycopg()
    try:
        return psycopg.connect(database_url, row_factory=dict_row, connect_timeout=10)
    except Exception as exc:
        logger.error("Failed to connect to PostgreSQL analysis history database: %s", exc.__class__.__name__)
        raise HistoryDatabaseError("Unable to connect to analysis history database.") from exc


def _ensure_sqlite_schema(connection: sqlite3.Connection) -> None:
    connection.execute(_SQLITE_USERS_TABLE_DDL)
    connection.execute(CREATE_USERS_EMAIL_INDEX_SQL)
    connection.execute(_SQLITE_TABLE_DDL)
    connection.execute(CREATE_CREATED_AT_INDEX_SQL)
    existing = {row[1] for row in connection.execute("PRAGMA table_info(analysis_history)")}
    for column, definition in _MIGRATION_COLUMNS.items():
        if column not in existing:
            connection.execute(f"ALTER TABLE analysis_history ADD COLUMN {column} {definition}")
    connection.execute(CREATE_USER_CREATED_INDEX_SQL)


def _ensure_postgres_schema(connection: Any, database_url: str, *, force: bool = False) -> None:
    if not force and database_url in _POSTGRES_INITIALIZED_URLS:
        return
    with _POSTGRES_SCHEMA_LOCK:
        if not force and database_url in _POSTGRES_INITIALIZED_URLS:
            return
        with connection.cursor() as cursor:
            cursor.execute(_POSTGRES_USERS_TABLE_DDL)
            cursor.execute(CREATE_USERS_EMAIL_INDEX_SQL)
            cursor.execute(_POSTGRES_TABLE_DDL)
            cursor.execute(CREATE_CREATED_AT_INDEX_SQL)
            cursor.execute(
                "SELECT column_name FROM information_schema.columns "
                "WHERE table_schema = current_schema() AND table_name = %s",
                ("analysis_history",),
            )
            existing = {row["column_name"] for row in cursor.fetchall()}
            for column, definition in _MIGRATION_COLUMNS.items():
                if column not in existing:
                    cursor.execute(
                        f"ALTER TABLE analysis_history ADD COLUMN IF NOT EXISTS {column} {definition}"
                    )
            cursor.execute(CREATE_USER_CREATED_INDEX_SQL)
        _POSTGRES_INITIALIZED_URLS.add(database_url)


@contextmanager
def _db_session(
    db_path: Path | None = None,
    *,
    ensure_schema: bool = True,
    force_schema: bool = False,
) -> Iterator[tuple[str, Any]]:
    backend, target = _resolve_target(db_path)
    if backend == "sqlite":
        assert isinstance(target, Path)
        connection = _connect_sqlite(target)
        try:
            with connection:
                if ensure_schema:
                    _ensure_sqlite_schema(connection)
                yield backend, connection
        except sqlite3.IntegrityError as exc:
            raise UserAlreadyExistsError("An account with this email address already exists.") from exc
        except sqlite3.Error as exc:
            logger.error("SQLite operation failed: %s", exc)
            raise HistoryDatabaseError("Unable to access analysis history database.") from exc
        finally:
            connection.close()
        return

    assert isinstance(target, str)
    connection = _connect_postgres(target)
    try:
        with connection:
            if ensure_schema:
                _ensure_postgres_schema(connection, target, force=force_schema)
            yield backend, connection
    except UserAlreadyExistsError:
        raise
    except HistoryDatabaseError:
        raise
    except Exception as exc:
        if exc.__class__.__name__ in {"UniqueViolation", "IntegrityError"} or "unique" in str(exc).lower():
            raise UserAlreadyExistsError("An account with this email address already exists.") from exc
        _POSTGRES_INITIALIZED_URLS.discard(target)
        logger.error("PostgreSQL operation failed: %s", exc.__class__.__name__)
        raise HistoryDatabaseError("Unable to access analysis history database.") from exc
    finally:
        connection.close()


def _execute_query(connection: Any, backend: str, sql: str, params: tuple[Any, ...] = ()):
    if backend == "postgresql":
        cursor = connection.cursor()
        cursor.execute(sql, params)
        return cursor
    return connection.execute(sql, params)


def init_db(db_path: Path | None = None) -> Path | str:
    """Create the analysis_history table and run non-destructive migrations if needed."""
    backend, target = _resolve_target(db_path)
    with _db_session(db_path, ensure_schema=True, force_schema=True):
        pass
    return target if backend == "sqlite" else "postgresql"


def check_database_health(db_path: Path | None = None) -> dict[str, Any]:
    """Return non-secret database readiness metadata for /api/health without raising."""
    backend = get_database_backend(db_path)
    persistent = is_persistent_database_configured(db_path)
    if not history_enabled():
        return {
            "status": "disabled",
            "backend": backend,
            "persistent": persistent,
        }
    try:
        with _db_session(db_path, ensure_schema=True) as (resolved_backend, connection):
            cursor = _execute_query(connection, resolved_backend, "SELECT 1 AS ok")
            cursor.fetchone()
        return {
            "status": "connected",
            "backend": backend,
            "persistent": persistent,
        }
    except HistoryDatabaseError:
        return {
            "status": "error",
            "backend": backend,
            "persistent": persistent,
            "error": "Database connection failed. Check DATABASE_URL or RESUMEAI_DB_PATH.",
        }


def _row_to_user(row: Any, *, include_password_hash: bool = False) -> dict[str, Any]:
    data = {
        "id": row["id"],
        "email": row["email"],
        "full_name": row["full_name"],
        "created_at": row["created_at"],
    }
    if include_password_hash:
        data["password_hash"] = row["password_hash"]
    return data


def create_user(
    *,
    email: str,
    password_hash: str,
    full_name: str | None = None,
    user_id: str | None = None,
    db_path: Path | None = None,
) -> dict[str, Any]:
    """Create a new user account; raises UserAlreadyExistsError on duplicate email."""
    record_id = user_id or str(uuid.uuid4())
    timestamp = datetime.now(timezone.utc).isoformat()
    cleaned_email = (email or "").strip().lower()
    if not cleaned_email:
        raise ValueError("email is required")

    insert_template = (
        "INSERT INTO users (id, email, full_name, password_hash, created_at) "
        "VALUES ({p}, {p}, {p}, {p}, {p})"
    )
    with _db_session(db_path) as (backend, connection):
        _execute_query(
            connection,
            backend,
            _sql_for(backend, insert_template),
            (record_id, cleaned_email, full_name, password_hash, timestamp),
        )
    return {
        "id": record_id,
        "email": cleaned_email,
        "full_name": full_name,
        "created_at": timestamp,
    }


def get_user_by_email(
    email: str,
    *,
    db_path: Path | None = None,
) -> dict[str, Any] | None:
    cleaned_email = (email or "").strip().lower()
    if not cleaned_email:
        return None
    template = "SELECT id, email, full_name, password_hash, created_at FROM users WHERE email = {p}"
    with _db_session(db_path) as (backend, connection):
        row = _execute_query(
            connection,
            backend,
            _sql_for(backend, template),
            (cleaned_email,),
        ).fetchone()
        return _row_to_user(row, include_password_hash=True) if row is not None else None


def get_user_by_id(
    user_id: str,
    *,
    db_path: Path | None = None,
) -> dict[str, Any] | None:
    cleaned_id = (user_id or "").strip()
    if not cleaned_id:
        return None
    template = "SELECT id, email, full_name, created_at FROM users WHERE id = {p}"
    with _db_session(db_path) as (backend, connection):
        row = _execute_query(
            connection,
            backend,
            _sql_for(backend, template),
            (cleaned_id,),
        ).fetchone()
        return _row_to_user(row) if row is not None else None


def _row_to_summary(row: Any) -> dict[str, Any]:
    recommendations = _loads_json(row["recommendations_json"], [])
    if not isinstance(recommendations, list):
        recommendations = []
    matched_skills = _loads_json(row["matched_skills_json"], {})
    if not isinstance(matched_skills, dict):
        matched_skills = {}
    missing_skills = _loads_json(row["missing_skills_json"], {})
    if not isinstance(missing_skills, dict):
        missing_skills = {}

    return {
        "id": row["id"],
        "created_at": row["created_at"],
        "filename": row["filename"],
        "total_pages": int(row["total_pages"] or 0),
        "character_count": int(row["character_count"] or 0),
        "skill_count": int(row["skill_count"] or 0),
        "match_score": row["match_score"],
        "semantic_score": row["semantic_score"],
        "overall_score": row["overall_score"],
        "semantic_status": row["semantic_status"] or "skipped",
        "matched_skills": matched_skills,
        "missing_skills": missing_skills,
        "matched_skill_count": int(row["matched_skill_count"] or 0),
        "missing_skill_count": int(row["missing_skill_count"] or 0),
        "job_skill_count": int(row["job_skill_count"] or 0),
        "recommendations_available": bool(row["recommendations_available"]),
        "recommendations_count": len(recommendations),
        "recommendations_status": row["recommendations_status"] or "skipped",
    }


def _row_to_detail(row: Any) -> dict[str, Any]:
    skills = _loads_json(row["skills_json"], {})
    matched_skills = _loads_json(row["matched_skills_json"], {})
    missing_skills = _loads_json(row["missing_skills_json"], {})
    job_skills = _loads_json(row["job_skills_json"], {})
    related_skills = _loads_json(row["related_skills_json"], {})
    recommendations = _loads_json(row["recommendations_json"], [])

    return {
        "id": row["id"],
        "analysis_id": row["id"],
        "user_id": row["user_id"],
        "created_at": row["created_at"],
        "filename": row["filename"],
        "total_pages": int(row["total_pages"] or 0),
        "character_count": int(row["character_count"] or 0),
        "skills": skills if isinstance(skills, dict) else {},
        "skill_count": int(row["skill_count"] or 0),
        "match_score": row["match_score"],
        "semantic_score": row["semantic_score"],
        "overall_score": row["overall_score"],
        "semantic_status": row["semantic_status"] or "skipped",
        "matched_skills": matched_skills if isinstance(matched_skills, dict) else {},
        "missing_skills": missing_skills if isinstance(missing_skills, dict) else {},
        "job_skills": job_skills if isinstance(job_skills, dict) else {},
        "matched_skill_count": int(row["matched_skill_count"] or 0),
        "missing_skill_count": int(row["missing_skill_count"] or 0),
        "job_skill_count": int(row["job_skill_count"] or 0),
        "related_skills": related_skills if isinstance(related_skills, dict) else {},
        "recommendations": recommendations if isinstance(recommendations, list) else [],
        "recommendations_available": bool(row["recommendations_available"]),
        "recommendations_status": row["recommendations_status"] or "skipped",
        "recommendations_message": row["recommendations_message"],
        "recommendation_model": row["recommendation_model"],
    }


def save_analysis_record(
    *,
    user_id: str,
    filename: str,
    total_pages: int,
    character_count: int,
    skills: dict[str, list[str]],
    skill_count: int,
    match_score: float | None,
    semantic_score: float | None,
    overall_score: float | None,
    semantic_status: str,
    matched_skills: dict[str, list[str]],
    missing_skills: dict[str, list[str]],
    job_skills: dict[str, list[str]],
    matched_skill_count: int,
    missing_skill_count: int,
    job_skill_count: int,
    recommendations: list[str],
    related_skills: dict[str, list[str]] | None = None,
    recommendations_available: bool,
    recommendations_status: str,
    recommendations_message: str | None,
    recommendation_model: str | None,
    analysis_id: str | None = None,
    created_at: str | None = None,
    db_path: Path | None = None,
) -> dict[str, Any]:
    """Persist structured analysis metadata scoped to an authenticated user_id."""
    cleaned_user_id = (user_id or "").strip()
    if not cleaned_user_id:
        raise ValueError("user_id is required when saving analysis history.")

    record_id = analysis_id or str(uuid.uuid4())
    timestamp = created_at or datetime.now(timezone.utc).isoformat()
    safe_filename = _sanitize_filename(filename)

    placeholders = ", ".join(["{p}"] * 24)
    insert_template = f"INSERT INTO analysis_history ({_INSERT_COLUMNS}) VALUES ({placeholders})"

    with _db_session(db_path) as (backend, connection):
        _execute_query(
            connection,
            backend,
            _sql_for(backend, insert_template),
            (
                record_id,
                cleaned_user_id,
                timestamp,
                safe_filename,
                int(total_pages or 0),
                int(character_count or 0),
                json.dumps(skills or {}),
                int(skill_count or 0),
                match_score,
                semantic_score,
                overall_score,
                semantic_status or "skipped",
                json.dumps(matched_skills or {}),
                json.dumps(missing_skills or {}),
                json.dumps(job_skills or {}),
                int(matched_skill_count or 0),
                int(missing_skill_count or 0),
                int(job_skill_count or 0),
                json.dumps(related_skills or {}),
                json.dumps(recommendations or []),
                1 if recommendations_available else 0,
                recommendations_status or "skipped",
                recommendations_message,
                recommendation_model,
            ),
        )
    return {"analysis_id": record_id, "created_at": timestamp}


def list_analysis_records(
    *,
    user_id: str,
    limit: int = 50,
    offset: int = 0,
    db_path: Path | None = None,
) -> tuple[list[dict[str, Any]], int]:
    """Return paginated analysis history summaries owned by ``user_id``, newest first."""
    cleaned_user_id = (user_id or "").strip()
    if not cleaned_user_id:
        return ([], 0)

    list_template = (
        f"SELECT {_LIST_COLUMNS} FROM analysis_history "
        "WHERE user_id = {p} "
        "ORDER BY created_at DESC, {tie} LIMIT {p} OFFSET {p}"
    )
    count_template = "SELECT COUNT(*) AS total_count FROM analysis_history WHERE user_id = {p}"
    with _db_session(db_path) as (backend, connection):
        rows = _execute_query(
            connection,
            backend,
            _sql_for(backend, list_template),
            (cleaned_user_id, limit, offset),
        ).fetchall()
        total_row = _execute_query(
            connection,
            backend,
            _sql_for(backend, count_template),
            (cleaned_user_id,),
        ).fetchone()
        total = int(total_row["total_count"]) if total_row else 0
        return ([_row_to_summary(row) for row in rows], total)


def get_analysis_record(
    analysis_id: str,
    *,
    user_id: str,
    db_path: Path | None = None,
) -> dict[str, Any] | None:
    """Retrieve a single analysis history record owned by ``user_id``, or None."""
    cleaned_id = (analysis_id or "").strip()
    cleaned_user_id = (user_id or "").strip()
    if not cleaned_id or not cleaned_user_id:
        return None

    detail_template = f"SELECT {_DETAIL_COLUMNS} FROM analysis_history WHERE id = {{p}} AND user_id = {{p}}"
    with _db_session(db_path) as (backend, connection):
        row = _execute_query(
            connection,
            backend,
            _sql_for(backend, detail_template),
            (cleaned_id, cleaned_user_id),
        ).fetchone()
        return _row_to_detail(row) if row is not None else None


def delete_analysis_record(
    analysis_id: str,
    *,
    user_id: str,
    db_path: Path | None = None,
) -> bool:
    """Delete an analysis history record owned by ``user_id``. Returns True if deleted."""
    cleaned_id = (analysis_id or "").strip()
    cleaned_user_id = (user_id or "").strip()
    if not cleaned_id or not cleaned_user_id:
        return False

    with _db_session(db_path) as (backend, connection):
        cursor = _execute_query(
            connection,
            backend,
            _sql_for(backend, "DELETE FROM analysis_history WHERE id = {p} AND user_id = {p}"),
            (cleaned_id, cleaned_user_id),
        )
        return cursor.rowcount > 0


# Exact-match scores computed from fewer recognized job skills than this are flagged as low-confidence.
LOW_COVERAGE_THRESHOLD = 3


def _average(values: list[float]) -> dict[str, Any]:
    present = [float(v) for v in values if v is not None]
    return {
        "value": round(sum(present) / len(present), 1) if present else None,
        "count": len(present),
    }


def aggregate_history_insights(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Summarize saved analyses: averages, category strength, recurring gaps and score trend.

    ``rows`` are dicts with the insights query columns, JSON columns already decoded.
    """
    ordered = sorted(rows, key=lambda r: r.get("created_at") or "")
    category_stats: dict[str, dict[str, Any]] = {}
    missing_counter: dict[str, dict[str, Any]] = {}
    total_matched = 0
    total_required = 0
    low_coverage = 0
    trend = []

    for row in ordered:
        matched_count = int(row.get("matched_skill_count") or 0)
        job_count = int(row.get("job_skill_count") or 0)
        total_matched += matched_count
        total_required += job_count
        if 0 < job_count < LOW_COVERAGE_THRESHOLD:
            low_coverage += 1

        for category, items in (row.get("skills") or {}).items():
            stats = category_stats.setdefault(category, {"matched": 0, "required": 0, "analyses": 0, "skills": {}})
            stats["analyses"] += 1
            for skill in items:
                stats["skills"][skill] = stats["skills"].get(skill, 0) + 1
        for category, items in (row.get("job_skills") or {}).items():
            category_stats.setdefault(category, {"matched": 0, "required": 0, "analyses": 0, "skills": {}})["required"] += len(items)
        for category, items in (row.get("matched_skills") or {}).items():
            category_stats.setdefault(category, {"matched": 0, "required": 0, "analyses": 0, "skills": {}})["matched"] += len(items)
        for category, items in (row.get("missing_skills") or {}).items():
            for skill in items:
                entry = missing_counter.setdefault(skill, {"skill": skill, "category": category, "count": 0})
                entry["count"] += 1

        trend.append({
            "created_at": row.get("created_at"),
            "overall_score": row.get("overall_score"),
            "match_score": row.get("match_score"),
            "semantic_score": row.get("semantic_score"),
            "matched_skill_count": matched_count,
            "job_skill_count": job_count,
            "low_coverage": 0 < job_count < LOW_COVERAGE_THRESHOLD,
        })

    categories = []
    for category, stats in category_stats.items():
        required = stats["required"]
        top_skills = sorted(stats["skills"].items(), key=lambda kv: (-kv[1], kv[0]))[:5]
        categories.append({
            "category": category,
            "matched": stats["matched"],
            "required": required,
            "coverage": round(stats["matched"] / required * 100, 1) if required else None,
            "resume_analyses": stats["analyses"],
            "top_skills": [skill for skill, _ in top_skills],
        })
    categories.sort(key=lambda c: (
        c["coverage"] is None,
        -(c["coverage"] or 0),
        -c["required"],
        -c["resume_analyses"],
        c["category"],
    ))

    total = len(ordered)
    recurring = sorted(missing_counter.values(), key=lambda e: (-e["count"], e["skill"]))
    for entry in recurring:
        entry["share"] = round(entry["count"] / total * 100, 1) if total else 0.0

    return {
        "total_analyses": total,
        "analyses_with_job_skills": sum(1 for r in ordered if int(r.get("job_skill_count") or 0) > 0),
        "low_coverage_analyses": low_coverage,
        "low_coverage_threshold": LOW_COVERAGE_THRESHOLD,
        "averages": {
            "overall_score": _average([r.get("overall_score") for r in ordered]),
            "match_score": _average([r.get("match_score") for r in ordered]),
            "semantic_score": _average([r.get("semantic_score") for r in ordered]),
        },
        "pooled_coverage": {
            "matched": total_matched,
            "required": total_required,
            "percent": round(total_matched / total_required * 100, 1) if total_required else None,
        },
        "categories": categories,
        "recurring_missing_skills": recurring[:15],
        "trend": trend,
    }


def get_history_insights(
    *,
    user_id: str,
    limit: int = 200,
    db_path: Path | None = None,
) -> dict[str, Any]:
    """Aggregate the most recent ``limit`` saved analyses owned by ``user_id``."""
    cleaned_user_id = (user_id or "").strip()
    if not cleaned_user_id:
        return aggregate_history_insights([])

    insights_template = (
        f"SELECT {_INSIGHTS_COLUMNS} FROM analysis_history "
        "WHERE user_id = {p} "
        "ORDER BY created_at DESC, {tie} LIMIT {p}"
    )
    with _db_session(db_path) as (backend, connection):
        rows = _execute_query(
            connection,
            backend,
            _sql_for(backend, insights_template),
            (cleaned_user_id, limit),
        ).fetchall()

    decoded = []
    for row in rows:
        record = dict(row)
        for column, key in (
            ("skills_json", "skills"),
            ("matched_skills_json", "matched_skills"),
            ("missing_skills_json", "missing_skills"),
            ("job_skills_json", "job_skills"),
        ):
            value = _loads_json(record.pop(column), {})
            record[key] = value if isinstance(value, dict) else {}
        decoded.append(record)
    return aggregate_history_insights(decoded)
