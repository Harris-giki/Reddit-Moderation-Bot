"""Audit logging — SQLite-backed persistent audit trail for every scan."""

from __future__ import annotations

import json
from pathlib import Path

import aiosqlite

from reddit_moderator.logger import get_logger
from reddit_moderator.models.schemas import AuditRecord

log = get_logger(__name__)

_CREATE_TABLE = """
CREATE TABLE IF NOT EXISTS audit_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    post_id TEXT NOT NULL,
    author TEXT NOT NULL,
    subreddit TEXT NOT NULL,
    timestamp TEXT NOT NULL,
    media_url TEXT,
    ai_provider TEXT,
    ai_scores TEXT,
    verdict TEXT NOT NULL,
    action_taken TEXT,
    error TEXT,
    processing_time_ms REAL,
    created_at DATETIME DEFAULT CURRENT_TIMESTAMP
);
"""

_CREATE_INDEX = """
CREATE INDEX IF NOT EXISTS idx_audit_post_id ON audit_log(post_id);
"""


class AuditStore:
    """Async SQLite audit logger."""

    def __init__(self, db_path: str) -> None:
        self._db_path = db_path
        self._db: aiosqlite.Connection | None = None

    async def initialize(self) -> None:
        Path(self._db_path).parent.mkdir(parents=True, exist_ok=True)
        self._db = await aiosqlite.connect(self._db_path)
        await self._db.execute(_CREATE_TABLE)
        await self._db.execute(_CREATE_INDEX)
        await self._db.commit()
        log.info("audit.initialized", db_path=self._db_path)

    async def log_record(self, record: AuditRecord) -> None:
        assert self._db is not None, "Call initialize() first"
        await self._db.execute(
            """
            INSERT INTO audit_log
                (post_id, author, subreddit, timestamp, media_url,
                 ai_provider, ai_scores, verdict, action_taken, error, processing_time_ms)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                record.post_id,
                record.author,
                record.subreddit,
                record.timestamp.isoformat(),
                record.media_url,
                record.ai_provider,
                json.dumps(record.ai_scores),
                record.verdict.value,
                record.action_taken,
                record.error,
                record.processing_time_ms,
            ),
        )
        await self._db.commit()

    async def get_by_post_id(self, post_id: str) -> list[dict]:
        assert self._db is not None
        cursor = await self._db.execute(
            "SELECT * FROM audit_log WHERE post_id = ? ORDER BY created_at DESC",
            (post_id,),
        )
        columns = [desc[0] for desc in cursor.description]
        rows = await cursor.fetchall()
        return [dict(zip(columns, row)) for row in rows]

    async def is_already_processed(self, post_id: str) -> bool:
        assert self._db is not None
        cursor = await self._db.execute(
            "SELECT COUNT(*) FROM audit_log WHERE post_id = ?",
            (post_id,),
        )
        row = await cursor.fetchone()
        return (row[0] if row else 0) > 0

    async def close(self) -> None:
        if self._db:
            await self._db.close()
