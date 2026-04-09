from __future__ import annotations

import json
import sqlite3
import threading
import uuid
from datetime import UTC, datetime
from pathlib import Path

from bub_schedule_sqlite.migrations import run_migrations
from bub_schedule_sqlite.models import JobStatus, RunStatus, ScheduleJob, ScheduleRun


def _now() -> datetime:
    return datetime.now(UTC)


def _to_iso(value: datetime | None) -> str | None:
    if value is None:
        return None
    return value.astimezone(UTC).isoformat()


def _from_iso(value: str | None) -> datetime | None:
    if not value:
        return None
    return datetime.fromisoformat(value)


def _trim(value: str | None, max_chars: int = 4000) -> str | None:
    if value is None:
        return None
    if len(value) <= max_chars:
        return value
    return value[: max_chars - 3] + "..."


class ScheduleStore:
    def __init__(self, db_path: str | Path) -> None:
        self.db_path = Path(db_path)
        self._lock = threading.RLock()
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as conn:
            run_migrations(conn)
            conn.commit()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        return conn

    def _row_to_job(self, row: sqlite3.Row) -> ScheduleJob:
        return ScheduleJob(
            id=str(row["id"]),
            session_id=str(row["session_id"]),
            message=str(row["message"]),
            workspace=row["workspace"],
            trigger_type=row["trigger_type"],
            trigger_payload=json.loads(str(row["trigger_payload"])),
            timezone=str(row["timezone"]),
            status=row["status"],
            next_run_time=_from_iso(row["next_run_time"]),
            coalesce=bool(row["coalesce"]),
            max_instances=int(row["max_instances"]),
            misfire_grace_seconds=row["misfire_grace_seconds"],
            created_at=_from_iso(row["created_at"]) or _now(),
            updated_at=_from_iso(row["updated_at"]) or _now(),
            last_run_at=_from_iso(row["last_run_at"]),
            last_status=row["last_status"],
            last_output=row["last_output"],
            last_error=row["last_error"],
            run_count=int(row["run_count"]),
            success_count=int(row["success_count"]),
            fail_count=int(row["fail_count"]),
        )

    def _row_to_run(self, row: sqlite3.Row) -> ScheduleRun:
        return ScheduleRun(
            run_id=str(row["run_id"]),
            job_id=str(row["job_id"]),
            scheduled_at=_from_iso(row["scheduled_at"]),
            started_at=_from_iso(row["started_at"]) or _now(),
            finished_at=_from_iso(row["finished_at"]),
            status=row["status"],
            output=row["output"],
            error=row["error"],
            duration_ms=row["duration_ms"],
            trace_id=row["trace_id"],
        )

    def create_job(self, job: ScheduleJob) -> None:
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO schedule_jobs (
                    id, session_id, message, workspace, trigger_type, trigger_payload,
                    timezone, status, next_run_time, coalesce, max_instances,
                    misfire_grace_seconds, created_at, updated_at,
                    last_run_at, last_status, last_output, last_error,
                    run_count, success_count, fail_count
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    job.id,
                    job.session_id,
                    job.message,
                    job.workspace,
                    job.trigger_type,
                    json.dumps(job.trigger_payload, ensure_ascii=False),
                    job.timezone,
                    job.status,
                    _to_iso(job.next_run_time),
                    int(job.coalesce),
                    job.max_instances,
                    job.misfire_grace_seconds,
                    _to_iso(job.created_at),
                    _to_iso(job.updated_at),
                    _to_iso(job.last_run_at),
                    job.last_status,
                    _trim(job.last_output),
                    _trim(job.last_error),
                    job.run_count,
                    job.success_count,
                    job.fail_count,
                ),
            )
            conn.commit()

    def get_job(self, job_id: str) -> ScheduleJob | None:
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT * FROM schedule_jobs WHERE id = ?", (job_id,)).fetchone()
            if row is None:
                return None
            return self._row_to_job(row)

    def list_jobs(self, *, session_id: str | None = None, statuses: list[JobStatus] | None = None) -> list[ScheduleJob]:
        with self._lock, self._connect() as conn:
            clauses: list[str] = []
            params: list[object] = []
            if session_id is not None:
                clauses.append("session_id = ?")
                params.append(session_id)
            if statuses:
                placeholders = ",".join("?" for _ in statuses)
                clauses.append(f"status IN ({placeholders})")
                params.extend(statuses)
            where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
            rows = conn.execute(
                f"""
                SELECT * FROM schedule_jobs
                {where_sql}
                ORDER BY
                    CASE WHEN next_run_time IS NULL THEN 1 ELSE 0 END,
                    next_run_time ASC,
                    created_at DESC
                """,
                tuple(params),
            ).fetchall()
            return [self._row_to_job(row) for row in rows]

    def set_status(self, job_id: str, status: JobStatus, *, next_run_time: datetime | None = None) -> None:
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                UPDATE schedule_jobs
                SET status = ?, next_run_time = ?, updated_at = ?
                WHERE id = ?
                """,
                (status, _to_iso(next_run_time), _to_iso(_now()), job_id),
            )
            conn.commit()

    def set_projection(self, job_id: str, next_run_time: datetime | None) -> None:
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                UPDATE schedule_jobs
                SET next_run_time = ?, updated_at = ?
                WHERE id = ?
                """,
                (_to_iso(next_run_time), _to_iso(_now()), job_id),
            )
            conn.commit()

    def set_error(self, job_id: str, error: str) -> None:
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                UPDATE schedule_jobs
                SET status = 'error', last_error = ?, updated_at = ?
                WHERE id = ?
                """,
                (_trim(error), _to_iso(_now()), job_id),
            )
            conn.commit()

    def remove_job(self, job_id: str) -> bool:
        with self._lock, self._connect() as conn:
            result = conn.execute(
                """
                UPDATE schedule_jobs
                SET status = 'cancelled', next_run_time = NULL, updated_at = ?
                WHERE id = ? AND status != 'cancelled'
                """,
                (_to_iso(_now()), job_id),
            )
            conn.commit()
            return result.rowcount > 0

    def insert_run(
        self,
        *,
        job_id: str,
        status: RunStatus,
        scheduled_at: datetime | None,
        started_at: datetime,
        finished_at: datetime,
        output: str | None,
        error: str | None,
        duration_ms: int | None,
        trace_id: str | None = None,
        next_run_time: datetime | None = None,
        mark_completed: bool = False,
    ) -> None:
        run_id = uuid.uuid4().hex
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT trigger_type, status FROM schedule_jobs WHERE id = ?", (job_id,)).fetchone()
            if row is None:
                return

            current_status = row["status"]
            next_status = current_status
            if current_status not in {"cancelled", "paused"} and mark_completed:
                next_status = "completed"

            conn.execute(
                """
                INSERT INTO schedule_job_runs (
                    run_id, job_id, scheduled_at, started_at, finished_at,
                    status, output, error, duration_ms, trace_id
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    run_id,
                    job_id,
                    _to_iso(scheduled_at),
                    _to_iso(started_at),
                    _to_iso(finished_at),
                    status,
                    _trim(output),
                    _trim(error),
                    duration_ms,
                    trace_id,
                ),
            )

            success_delta = 1 if status == "success" else 0
            fail_delta = 1 if status != "success" else 0
            conn.execute(
                """
                UPDATE schedule_jobs
                SET
                    status = ?,
                    next_run_time = ?,
                    updated_at = ?,
                    last_run_at = ?,
                    last_status = ?,
                    last_output = ?,
                    last_error = ?,
                    run_count = run_count + 1,
                    success_count = success_count + ?,
                    fail_count = fail_count + ?
                WHERE id = ?
                """,
                (
                    next_status,
                    _to_iso(next_run_time),
                    _to_iso(_now()),
                    _to_iso(finished_at),
                    status,
                    _trim(output),
                    _trim(error),
                    success_delta,
                    fail_delta,
                    job_id,
                ),
            )
            conn.commit()

    def last_run(self, job_id: str) -> ScheduleRun | None:
        with self._lock, self._connect() as conn:
            row = conn.execute(
                """
                SELECT * FROM schedule_job_runs
                WHERE job_id = ?
                ORDER BY started_at DESC
                LIMIT 1
                """,
                (job_id,),
            ).fetchone()
            if row is None:
                return None
            return self._row_to_run(row)

    def history(self, job_id: str, limit: int = 20) -> list[ScheduleRun]:
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                """
                SELECT * FROM schedule_job_runs
                WHERE job_id = ?
                ORDER BY started_at DESC
                LIMIT ?
                """,
                (job_id, limit),
            ).fetchall()
            return [self._row_to_run(row) for row in rows]
