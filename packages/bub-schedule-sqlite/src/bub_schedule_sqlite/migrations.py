from __future__ import annotations

import sqlite3

SCHEMA_VERSION = 1


def run_migrations(conn: sqlite3.Connection) -> None:
    conn.execute("PRAGMA foreign_keys = ON")
    current = conn.execute("PRAGMA user_version").fetchone()
    current_version = int(current[0]) if current else 0
    if current_version >= SCHEMA_VERSION:
        return

    if current_version < 1:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS schedule_jobs (
                id TEXT PRIMARY KEY,
                session_id TEXT NOT NULL,
                message TEXT NOT NULL,
                workspace TEXT,
                trigger_type TEXT NOT NULL,
                trigger_payload TEXT NOT NULL,
                timezone TEXT NOT NULL,
                status TEXT NOT NULL,
                next_run_time TEXT,
                coalesce INTEGER NOT NULL DEFAULT 1,
                max_instances INTEGER NOT NULL DEFAULT 1,
                misfire_grace_seconds INTEGER,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                last_run_at TEXT,
                last_status TEXT,
                last_output TEXT,
                last_error TEXT,
                run_count INTEGER NOT NULL DEFAULT 0,
                success_count INTEGER NOT NULL DEFAULT 0,
                fail_count INTEGER NOT NULL DEFAULT 0
            );

            CREATE INDEX IF NOT EXISTS idx_schedule_jobs_session_status_next
            ON schedule_jobs(session_id, status, next_run_time);

            CREATE INDEX IF NOT EXISTS idx_schedule_jobs_status_next
            ON schedule_jobs(status, next_run_time);

            CREATE TABLE IF NOT EXISTS schedule_job_runs (
                run_id TEXT PRIMARY KEY,
                job_id TEXT NOT NULL,
                scheduled_at TEXT,
                started_at TEXT NOT NULL,
                finished_at TEXT,
                status TEXT NOT NULL,
                output TEXT,
                error TEXT,
                duration_ms INTEGER,
                trace_id TEXT,
                FOREIGN KEY (job_id) REFERENCES schedule_jobs(id)
            );

            CREATE INDEX IF NOT EXISTS idx_schedule_job_runs_job_started
            ON schedule_job_runs(job_id, started_at DESC);
            """
        )

    conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")

