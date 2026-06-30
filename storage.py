"""SQLite storage layer for Provenance Guard.

Three tables:
  - submissions: one row per submitted text. Holds signal scores,
    combined confidence, attribution label, and current status
    (classified / under_review).
  - appeals: one row per appeal. Linked back to submissions by content_id.
  - audit_log: append-only event stream. Every classification and every
    appeal writes one structured entry so GET /log can reconstruct the history.

Connection handling: each function opens a short-lived connection using the
configured DB_PATH. This avoids Flask-threading issues with shared sqlite
connections and keeps the module trivially testable.
"""
from __future__ import annotations

import json
import sqlite3
import uuid
from datetime import datetime, timezone
from typing import Any, Iterable

import config


def _connect() -> sqlite3.Connection:
    conn = sqlite3.connect(config.DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db() -> None:
    """Create the schema if it does not already exist. Safe to call repeatedly."""
    with _connect() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS submissions (
                content_id      TEXT PRIMARY KEY,
                creator_id      TEXT NOT NULL,
                text            TEXT NOT NULL,
                attribution     TEXT NOT NULL,
                confidence      REAL NOT NULL,
                llm_score       REAL,
                stylometric_score REAL,
                metrics_json    TEXT,
                label_text      TEXT NOT NULL,
                status          TEXT NOT NULL DEFAULT 'classified',
                created_at      TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS appeals (
                appeal_id       TEXT PRIMARY KEY,
                content_id      TEXT NOT NULL,
                creator_reasoning TEXT NOT NULL,
                status          TEXT NOT NULL DEFAULT 'under_review',
                created_at      TEXT NOT NULL,
                FOREIGN KEY (content_id) REFERENCES submissions(content_id)
            );

            CREATE TABLE IF NOT EXISTS audit_log (
                id              INTEGER PRIMARY KEY AUTOINCREMENT,
                content_id      TEXT NOT NULL,
                creator_id      TEXT,
                timestamp       TEXT NOT NULL,
                action          TEXT NOT NULL,
                attribution     TEXT,
                confidence      REAL,
                llm_score       REAL,
                stylometric_score REAL,
                status          TEXT,
                appeal_reasoning TEXT
            );
            """
        )


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def insert_submission(
    *,
    creator_id: str,
    text: str,
    attribution: str,
    confidence: float,
    llm_score: float | None,
    stylometric_score: float | None,
    metrics: dict[str, Any] | None,
    label_text: str,
) -> str:
    """Insert a new submission row and return its generated content_id."""
    content_id = uuid.uuid4().hex
    created_at = _now_iso()
    metrics_json = json.dumps(metrics) if metrics is not None else None
    with _connect() as conn:
        conn.execute(
            """
            INSERT INTO submissions
                (content_id, creator_id, text, attribution, confidence,
                 llm_score, stylometric_score, metrics_json, label_text,
                 status, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'classified', ?)
            """,
            (
                content_id,
                creator_id,
                text,
                attribution,
                confidence,
                llm_score,
                stylometric_score,
                metrics_json,
                label_text,
                created_at,
            ),
        )
    return content_id


def insert_audit_entry(
    *,
    content_id: str,
    creator_id: str | None,
    action: str,
    attribution: str | None = None,
    confidence: float | None = None,
    llm_score: float | None = None,
    stylometric_score: float | None = None,
    status: str | None = None,
    appeal_reasoning: str | None = None,
) -> int:
    """Append a structured entry to the audit log; returns the new row id."""
    timestamp = _now_iso()
    with _connect() as conn:
        cur = conn.execute(
            """
            INSERT INTO audit_log
                (content_id, creator_id, timestamp, action, attribution,
                 confidence, llm_score, stylometric_score, status,
                 appeal_reasoning)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                content_id,
                creator_id,
                timestamp,
                action,
                attribution,
                confidence,
                llm_score,
                stylometric_score,
                status,
                appeal_reasoning,
            ),
        )
        return cur.lastrowid


def insert_appeal(*, content_id: str, creator_reasoning: str) -> str:
    """Insert an appeal row and flip the submission's status to under_review.

    Returns the new appeal_id. Caller is responsible for writing the audit
    log entry so that the storage layer stays single-purpose.
    """
    appeal_id = uuid.uuid4().hex
    created_at = _now_iso()
    with _connect() as conn:
        # Make sure the submission exists first.
        row = conn.execute(
            "SELECT content_id FROM submissions WHERE content_id = ?",
            (content_id,),
        ).fetchone()
        if row is None:
            raise KeyError(f"content_id not found: {content_id}")

        conn.execute(
            """
            INSERT INTO appeals
                (appeal_id, content_id, creator_reasoning, status, created_at)
            VALUES (?, ?, ?, 'under_review', ?)
            """,
            (appeal_id, content_id, creator_reasoning, created_at),
        )
        conn.execute(
            "UPDATE submissions SET status = 'under_review' WHERE content_id = ?",
            (content_id,),
        )
    return appeal_id


def get_submission(content_id: str) -> dict[str, Any] | None:
    """Return one submission row as a dict, or None if not present."""
    with _connect() as conn:
        row = conn.execute(
            "SELECT * FROM submissions WHERE content_id = ?",
            (content_id,),
        ).fetchone()
    if row is None:
        return None
    return dict(row)


def get_recent_log(limit: int = config.LOG_DEFAULT_LIMIT) -> list[dict[str, Any]]:
    """Return the most recent audit_log entries, newest first."""
    with _connect() as conn:
        rows = conn.execute(
            "SELECT * FROM audit_log ORDER BY id DESC LIMIT ?",
            (limit,),
        ).fetchall()
    return [dict(r) for r in rows]