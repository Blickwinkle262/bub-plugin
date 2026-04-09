from __future__ import annotations

from datetime import UTC, datetime, timedelta

from bub_schedule_sqlite.models import ScheduleJob
from bub_schedule_sqlite.store import ScheduleStore


def _now() -> datetime:
    return datetime.now(UTC)


def _sample_job(*, job_id: str = "job001", session_id: str = "telegram:100") -> ScheduleJob:
    now = _now()
    return ScheduleJob(
        id=job_id,
        session_id=session_id,
        message="daily check",
        workspace="/tmp/work",
        trigger_type="cron",
        trigger_payload={"cron": "0 9 * * *"},
        timezone="UTC",
        status="active",
        next_run_time=now + timedelta(minutes=5),
        coalesce=True,
        max_instances=1,
        misfire_grace_seconds=None,
        created_at=now,
        updated_at=now,
        last_run_at=None,
        last_status=None,
        last_output=None,
        last_error=None,
        run_count=0,
        success_count=0,
        fail_count=0,
    )


def test_store_initializes_schema_and_is_idempotent(tmp_path) -> None:
    db_path = tmp_path / "jobs.sqlite3"

    store = ScheduleStore(db_path)
    assert db_path.exists()

    # second initialization should not fail and should keep schema valid
    store2 = ScheduleStore(db_path)
    assert store2.list_jobs() == []


def test_create_get_and_list_jobs(tmp_path) -> None:
    store = ScheduleStore(tmp_path / "jobs.sqlite3")
    job1 = _sample_job(job_id="job_a", session_id="telegram:1")
    job2 = _sample_job(job_id="job_b", session_id="telegram:2")

    store.create_job(job1)
    store.create_job(job2)

    loaded = store.get_job("job_a")
    assert loaded is not None
    assert loaded.id == "job_a"
    assert loaded.session_id == "telegram:1"

    session_jobs = store.list_jobs(session_id="telegram:1", statuses=["active"])
    assert [job.id for job in session_jobs] == ["job_a"]


def test_remove_job_marks_cancelled(tmp_path) -> None:
    store = ScheduleStore(tmp_path / "jobs.sqlite3")
    job = _sample_job(job_id="job_rm")
    store.create_job(job)

    assert store.remove_job("job_rm") is True
    loaded = store.get_job("job_rm")
    assert loaded is not None
    assert loaded.status == "cancelled"
    assert loaded.next_run_time is None


def test_insert_run_updates_summary_counters_for_success(tmp_path) -> None:
    store = ScheduleStore(tmp_path / "jobs.sqlite3")
    now = _now()
    job = _sample_job(job_id="job_ok")
    store.create_job(job)

    store.insert_run(
        job_id="job_ok",
        status="success",
        scheduled_at=now,
        started_at=now,
        finished_at=now + timedelta(seconds=2),
        output="done",
        error=None,
        duration_ms=2000,
        next_run_time=now + timedelta(days=1),
    )

    loaded = store.get_job("job_ok")
    assert loaded is not None
    assert loaded.last_status == "success"
    assert loaded.run_count == 1
    assert loaded.success_count == 1
    assert loaded.fail_count == 0

    last = store.last_run("job_ok")
    assert last is not None
    assert last.status == "success"
    assert last.output == "done"


def test_insert_run_updates_summary_counters_for_failure(tmp_path) -> None:
    store = ScheduleStore(tmp_path / "jobs.sqlite3")
    now = _now()
    job = _sample_job(job_id="job_fail")
    store.create_job(job)

    store.insert_run(
        job_id="job_fail",
        status="failed",
        scheduled_at=now,
        started_at=now,
        finished_at=now + timedelta(seconds=1),
        output=None,
        error="boom",
        duration_ms=1000,
        next_run_time=None,
        mark_completed=True,
    )

    loaded = store.get_job("job_fail")
    assert loaded is not None
    assert loaded.last_status == "failed"
    assert loaded.run_count == 1
    assert loaded.success_count == 0
    assert loaded.fail_count == 1
    assert loaded.status == "completed"

    history = store.history("job_fail", limit=10)
    assert len(history) == 1
    assert history[0].error == "boom"


def test_set_status_and_projection(tmp_path) -> None:
    store = ScheduleStore(tmp_path / "jobs.sqlite3")
    now = _now()
    job = _sample_job(job_id="job_state")
    store.create_job(job)

    store.set_status("job_state", "paused", next_run_time=None)
    loaded = store.get_job("job_state")
    assert loaded is not None
    assert loaded.status == "paused"
    assert loaded.next_run_time is None

    next_run = now + timedelta(hours=2)
    store.set_projection("job_state", next_run)
    loaded2 = store.get_job("job_state")
    assert loaded2 is not None
    assert loaded2.next_run_time is not None

