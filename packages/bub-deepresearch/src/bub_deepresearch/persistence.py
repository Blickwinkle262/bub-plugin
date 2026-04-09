from __future__ import annotations

import sqlite3
from datetime import UTC, datetime
from pathlib import Path

from bub_deepresearch.models import FindingRecord, RunStatus, SourceRecord


class DeepResearchStore:
    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._ensure_schema()

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.db_path)
        connection.row_factory = sqlite3.Row
        return connection

    def _ensure_schema(self) -> None:
        with self._connect() as connection:
            connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS dr_runs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_id TEXT,
                    query TEXT NOT NULL,
                    mode TEXT NOT NULL,
                    kb_path TEXT,
                    fallback_reason TEXT,
                    depth INTEGER,
                    breadth INTEGER,
                    concurrency INTEGER,
                    status TEXT NOT NULL,
                    started_at TEXT NOT NULL,
                    finished_at TEXT,
                    error TEXT
                );

                CREATE TABLE IF NOT EXISTS dr_nodes (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    run_id INTEGER NOT NULL,
                    parent_node_id INTEGER,
                    level INTEGER NOT NULL,
                    node_query TEXT NOT NULL,
                    FOREIGN KEY(run_id) REFERENCES dr_runs(id)
                );

                CREATE TABLE IF NOT EXISTS dr_sources (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    run_id INTEGER NOT NULL,
                    node_id INTEGER,
                    source_type TEXT NOT NULL,
                    provider TEXT,
                    title TEXT,
                    url TEXT,
                    file_path TEXT,
                    snippet TEXT,
                    score REAL,
                    FOREIGN KEY(run_id) REFERENCES dr_runs(id)
                );

                CREATE TABLE IF NOT EXISTS dr_findings (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    run_id INTEGER NOT NULL,
                    node_id INTEGER,
                    claim TEXT NOT NULL,
                    confidence REAL,
                    FOREIGN KEY(run_id) REFERENCES dr_runs(id)
                );
                """
            )

    def start_run(
        self,
        *,
        session_id: str,
        query: str,
        mode: str,
        kb_path: str,
        fallback_reason: str | None,
        depth: int,
        breadth: int,
        concurrency: int,
    ) -> int:
        started_at = _utc_now()
        with self._connect() as connection:
            cursor = connection.execute(
                """
                INSERT INTO dr_runs (
                    session_id, query, mode, kb_path, fallback_reason,
                    depth, breadth, concurrency, status, started_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    session_id,
                    query,
                    mode,
                    kb_path,
                    fallback_reason,
                    depth,
                    breadth,
                    concurrency,
                    "running",
                    started_at,
                ),
            )
            return int(cursor.lastrowid)

    def finish_run(self, run_id: int, *, status: RunStatus, error: str | None = None) -> None:
        with self._connect() as connection:
            connection.execute(
                """
                UPDATE dr_runs
                SET status = ?, finished_at = ?, error = ?
                WHERE id = ?
                """,
                (status, _utc_now(), error, run_id),
            )

    def add_node(self, *, run_id: int, parent_node_id: int | None, level: int, node_query: str) -> int:
        with self._connect() as connection:
            cursor = connection.execute(
                """
                INSERT INTO dr_nodes (run_id, parent_node_id, level, node_query)
                VALUES (?, ?, ?, ?)
                """,
                (run_id, parent_node_id, level, node_query),
            )
            return int(cursor.lastrowid)

    def add_source(self, *, run_id: int, node_id: int | None, source: SourceRecord) -> None:
        with self._connect() as connection:
            connection.execute(
                """
                INSERT INTO dr_sources (
                    run_id, node_id, source_type, provider, title,
                    url, file_path, snippet, score
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    run_id,
                    node_id,
                    source.source_type,
                    source.provider,
                    source.title,
                    source.url,
                    source.file_path,
                    source.snippet,
                    source.score,
                ),
            )

    def add_finding(self, *, run_id: int, node_id: int | None, finding: FindingRecord) -> None:
        with self._connect() as connection:
            connection.execute(
                """
                INSERT INTO dr_findings (run_id, node_id, claim, confidence)
                VALUES (?, ?, ?, ?)
                """,
                (run_id, node_id, finding.claim, finding.confidence),
            )

    def last_run(self) -> sqlite3.Row | None:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT * FROM dr_runs ORDER BY id DESC LIMIT 1"
            ).fetchone()
            return row


def _utc_now() -> str:
    return datetime.now(UTC).isoformat()
