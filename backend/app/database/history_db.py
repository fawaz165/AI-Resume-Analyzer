from datetime import datetime, timezone
import json
import logging
import os
from pathlib import Path
import sqlite3
from typing import Any
import uuid

logger = logging.getLogger("resumeai.database")

BACKEND_DIR = Path(__file__).resolve().parents[2]
DEFAULT_DB_PATH = BACKEND_DIR / "data" / "resumeai.db"

CREATE_ANALYSIS_HISTORY_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS analysis_history (
    id TEXT PRIMARY KEY,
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

CREATE_CREATED_AT_INDEX_SQL = """
CREATE INDEX IF NOT EXISTS idx_analysis_history_created_at
ON analysis_history (created_at DESC)
"""

INSERT_ANALYSIS_SQL = """
INSERT INTO analysis_history (
    id,
    created_at,
    filename,
    total_pages,
    character_count,
    skills_json,
    skill_count,
    match_score,
    semantic_score,
    overall_score,
    semantic_status,
    matched_skills_json,
    missing_skills_json,
    job_skills_json,
    matched_skill_count,
    missing_skill_count,
    job_skill_count,
    related_skills_json,
    recommendations_json,
    recommendations_available,
    recommendations_status,
    recommendations_message,
    recommendation_model
) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
"""

LIST_ANALYSIS_SQL = """
SELECT
    id,
    created_at,
    filename,
    total_pages,
    character_count,
    skill_count,
    match_score,
    semantic_score,
    overall_score,
    semantic_status,
    matched_skills_json,
    missing_skills_json,
    matched_skill_count,
    missing_skill_count,
    job_skill_count,
    recommendations_json,
    recommendations_available,
    recommendations_status
FROM analysis_history
ORDER BY created_at DESC, rowid DESC
LIMIT ? OFFSET ?
"""

COUNT_ANALYSIS_SQL = "SELECT COUNT(*) FROM analysis_history"

GET_ANALYSIS_BY_ID_SQL = """
SELECT
    id,
    created_at,
    filename,
    total_pages,
    character_count,
    skills_json,
    skill_count,
    match_score,
    semantic_score,
    overall_score,
    semantic_status,
    matched_skills_json,
    missing_skills_json,
    job_skills_json,
    matched_skill_count,
    missing_skill_count,
    job_skill_count,
    related_skills_json,
    recommendations_json,
    recommendations_available,
    recommendations_status,
    recommendations_message,
    recommendation_model
FROM analysis_history
WHERE id = ?
"""

DELETE_ANALYSIS_BY_ID_SQL = "DELETE FROM analysis_history WHERE id = ?"


class HistoryDatabaseError(RuntimeError):
    """Raised when SQLite persistence or retrieval fails."""


def get_db_path() -> Path:
    """Resolve the SQLite database path, defaulting to backend/data/resumeai.db."""
    override = os.getenv("RESUMEAI_DB_PATH", "").strip()
    if override:
        return Path(override)
    return DEFAULT_DB_PATH


def _connect(db_path: Path | None = None) -> sqlite3.Connection:
    resolved_path = db_path or get_db_path()
    try:
        resolved_path.parent.mkdir(parents=True, exist_ok=True)
        connection = sqlite3.connect(resolved_path, timeout=10.0)
        connection.row_factory = sqlite3.Row
        return connection
    except (OSError, sqlite3.Error) as exc:
        logger.error("Failed to open SQLite database at %s: %s", resolved_path, exc)
        raise HistoryDatabaseError("Unable to open analysis history database.") from exc


def _loads_json(raw: str | None, default: Any) -> Any:
    if not raw:
        return default
    try:
        return json.loads(raw)
    except (ValueError, TypeError):
        return default


# Columns added after the first release; created on older databases without touching existing rows.
_MIGRATION_COLUMNS = {
    "related_skills_json": "TEXT NOT NULL DEFAULT '{}'",
}


def _ensure_schema(connection: sqlite3.Connection) -> None:
    connection.execute(CREATE_ANALYSIS_HISTORY_TABLE_SQL)
    connection.execute(CREATE_CREATED_AT_INDEX_SQL)
    existing = {row[1] for row in connection.execute("PRAGMA table_info(analysis_history)")}
    for column, definition in _MIGRATION_COLUMNS.items():
        if column not in existing:
            connection.execute(f"ALTER TABLE analysis_history ADD COLUMN {column} {definition}")


def init_db(db_path: Path | None = None) -> Path:
    """Create the database file and analysis_history table if they do not exist."""
    resolved_path = db_path or get_db_path()
    connection = _connect(resolved_path)
    try:
        with connection:
            _ensure_schema(connection)
        return resolved_path
    except sqlite3.Error as exc:
        logger.error("Failed to initialize analysis_history schema: %s", exc)
        raise HistoryDatabaseError("Unable to initialize analysis history schema.") from exc
    finally:
        connection.close()


def _row_to_summary(row: sqlite3.Row) -> dict[str, Any]:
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


def _row_to_detail(row: sqlite3.Row) -> dict[str, Any]:
    skills = _loads_json(row["skills_json"], {})
    matched_skills = _loads_json(row["matched_skills_json"], {})
    missing_skills = _loads_json(row["missing_skills_json"], {})
    job_skills = _loads_json(row["job_skills_json"], {})
    related_skills = _loads_json(row["related_skills_json"], {})
    recommendations = _loads_json(row["recommendations_json"], [])

    return {
        "id": row["id"],
        "analysis_id": row["id"],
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
    """Persist structured analysis metadata without storing raw PDF, resume text, or JD text."""
    record_id = analysis_id or str(uuid.uuid4())
    timestamp = created_at or datetime.now(timezone.utc).isoformat()
    safe_filename = os.path.basename(filename or "resume.pdf") or "resume.pdf"

    connection = _connect(db_path)
    try:
        with connection:
            _ensure_schema(connection)
            connection.execute(
                INSERT_ANALYSIS_SQL,
                (
                    record_id,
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
    except sqlite3.Error as exc:
        logger.error("Failed to save analysis record %s: %s", record_id, exc)
        raise HistoryDatabaseError("Unable to save analysis history record.") from exc
    finally:
        connection.close()


def list_analysis_records(
    *,
    limit: int = 50,
    offset: int = 0,
    db_path: Path | None = None,
) -> tuple[list[dict[str, Any]], int]:
    """Return paginated analysis history summaries ordered newest first along with total count."""
    connection = _connect(db_path)
    try:
        with connection:
            _ensure_schema(connection)
        rows = connection.execute(LIST_ANALYSIS_SQL, (limit, offset)).fetchall()
        total_row = connection.execute(COUNT_ANALYSIS_SQL).fetchone()
        total = int(total_row[0]) if total_row else 0
        return ([_row_to_summary(row) for row in rows], total)
    except sqlite3.Error as exc:
        logger.error("Failed to list analysis history records: %s", exc)
        raise HistoryDatabaseError("Unable to load analysis history records.") from exc
    finally:
        connection.close()


def get_analysis_record(
    analysis_id: str,
    *,
    db_path: Path | None = None,
) -> dict[str, Any] | None:
    """Retrieve a single analysis history record by unique ID, or None if not found."""
    cleaned_id = (analysis_id or "").strip()
    if not cleaned_id:
        return None

    connection = _connect(db_path)
    try:
        with connection:
            _ensure_schema(connection)
        row = connection.execute(GET_ANALYSIS_BY_ID_SQL, (cleaned_id,)).fetchone()
        return _row_to_detail(row) if row is not None else None
    except sqlite3.Error as exc:
        logger.error("Failed to retrieve analysis record %s: %s", cleaned_id, exc)
        raise HistoryDatabaseError("Unable to retrieve analysis history record.") from exc
    finally:
        connection.close()


def delete_analysis_record(
    analysis_id: str,
    *,
    db_path: Path | None = None,
) -> bool:
    """Delete an analysis history record by ID. Returns True if a row was deleted."""
    cleaned_id = (analysis_id or "").strip()
    if not cleaned_id:
        return False

    connection = _connect(db_path)
    try:
        with connection:
            _ensure_schema(connection)
            cursor = connection.execute(DELETE_ANALYSIS_BY_ID_SQL, (cleaned_id,))
            return cursor.rowcount > 0
    except sqlite3.Error as exc:
        logger.error("Failed to delete analysis record %s: %s", cleaned_id, exc)
        raise HistoryDatabaseError("Unable to delete analysis history record.") from exc
    finally:
        connection.close()


INSIGHTS_SOURCE_SQL = """
SELECT
    created_at,
    match_score,
    semantic_score,
    overall_score,
    skills_json,
    matched_skills_json,
    missing_skills_json,
    job_skills_json,
    matched_skill_count,
    job_skill_count
FROM analysis_history
ORDER BY created_at DESC, rowid DESC
LIMIT ?
"""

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

    ``rows`` are dicts with the INSIGHTS_SOURCE_SQL columns, JSON columns already decoded.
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


def get_history_insights(*, limit: int = 200, db_path: Path | None = None) -> dict[str, Any]:
    """Aggregate the most recent ``limit`` saved analyses for the Career Insights page."""
    connection = _connect(db_path)
    try:
        with connection:
            _ensure_schema(connection)
        rows = connection.execute(INSIGHTS_SOURCE_SQL, (limit,)).fetchall()
    except sqlite3.Error as exc:
        logger.error("Failed to load analysis history insights: %s", exc)
        raise HistoryDatabaseError("Unable to load analysis history insights.") from exc
    finally:
        connection.close()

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
