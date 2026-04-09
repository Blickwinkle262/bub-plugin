from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from bub_search.models import SearchReport
from bub_search.settings import SearchSettings


@dataclass(frozen=True)
class PersistenceResult:
    run_id: int | None = None
    db_path: str | None = None
    error: str | None = None


def persist_search_report(
    report: SearchReport,
    *,
    settings: SearchSettings,
    session_id: str | None,
) -> PersistenceResult:
    if not settings.persistence_enabled:
        return PersistenceResult()

    path = Path(settings.persistence_db_path).expanduser()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with sqlite3.connect(path) as connection:
            connection.execute("PRAGMA journal_mode=WAL")
            connection.execute("PRAGMA foreign_keys=ON")
            _ensure_schema(connection)
            run_id = _insert_run(connection, report=report, session_id=session_id)
            _insert_hits(connection, run_id=run_id, report=report)
            _insert_warnings(connection, run_id=run_id, report=report)
            connection.commit()
        return PersistenceResult(run_id=run_id, db_path=str(path))
    except Exception as exc:
        return PersistenceResult(db_path=str(path), error=f"persistence failed: {exc!s}")


def _ensure_schema(connection: sqlite3.Connection) -> None:
    connection.executescript(
        """
        CREATE TABLE IF NOT EXISTS search_runs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            created_at TEXT NOT NULL,
            session_id TEXT,
            query TEXT NOT NULL,
            search_option TEXT NOT NULL,
            max_results INTEGER NOT NULL,
            providers_requested TEXT NOT NULL,
            providers_used TEXT NOT NULL,
            total_hits INTEGER NOT NULL,
            dedup_hits INTEGER NOT NULL,
            status TEXT NOT NULL,
            summary_status TEXT NOT NULL,
            summary_model TEXT,
            summary_text TEXT,
            summary_keywords TEXT NOT NULL,
            summary_error TEXT
        );

        CREATE TABLE IF NOT EXISTS search_hits (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            run_id INTEGER NOT NULL,
            provider TEXT NOT NULL,
            rank INTEGER NOT NULL,
            title TEXT NOT NULL,
            url TEXT NOT NULL,
            snippet TEXT,
            raw_json TEXT NOT NULL,
            FOREIGN KEY(run_id) REFERENCES search_runs(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS search_warnings (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            run_id INTEGER NOT NULL,
            provider TEXT NOT NULL,
            message TEXT NOT NULL,
            FOREIGN KEY(run_id) REFERENCES search_runs(id) ON DELETE CASCADE
        );
        """
    )


def _insert_run(connection: sqlite3.Connection, *, report: SearchReport, session_id: str | None) -> int:
    total_hits = sum(len(rows) for rows in report.results.values())
    status = "ok"
    if report.warnings and total_hits > 0:
        status = "partial"
    elif report.warnings and total_hits == 0:
        status = "error"

    cursor = connection.execute(
        """
        INSERT INTO search_runs(
            created_at,
            session_id,
            query,
            search_option,
            max_results,
            providers_requested,
            providers_used,
            total_hits,
            dedup_hits,
            status,
            summary_status,
            summary_model,
            summary_text,
            summary_keywords,
            summary_error
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            datetime.now(UTC).isoformat(),
            session_id,
            report.query,
            report.search_option,
            report.max_results,
            json.dumps(report.providers_requested, ensure_ascii=False),
            json.dumps(report.providers_used, ensure_ascii=False),
            total_hits,
            len(report.aggregated),
            status,
            report.summary_status,
            report.summary_model,
            report.summary_text,
            json.dumps(report.summary_keywords, ensure_ascii=False),
            report.summary_error,
        ),
    )
    run_id = cursor.lastrowid
    if not isinstance(run_id, int):
        raise RuntimeError("failed to allocate run id")
    return run_id


def _insert_hits(connection: sqlite3.Connection, *, run_id: int, report: SearchReport) -> None:
    rows: list[tuple[int, str, int, str, str, str, str]] = []
    for provider in report.providers_used:
        for rank, hit in enumerate(report.results.get(provider, []), start=1):
            raw_json = json.dumps(hit.to_dict(), ensure_ascii=False)
            rows.append(
                (
                    run_id,
                    provider,
                    rank,
                    hit.title,
                    hit.url,
                    hit.snippet,
                    raw_json,
                )
            )

    connection.executemany(
        """
        INSERT INTO search_hits(
            run_id,
            provider,
            rank,
            title,
            url,
            snippet,
            raw_json
        ) VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        rows,
    )


def _insert_warnings(connection: sqlite3.Connection, *, run_id: int, report: SearchReport) -> None:
    rows = [(run_id, warning.provider, warning.message) for warning in report.warnings]
    connection.executemany(
        """
        INSERT INTO search_warnings(run_id, provider, message)
        VALUES (?, ?, ?)
        """,
        rows,
    )

