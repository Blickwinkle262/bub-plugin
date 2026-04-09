from __future__ import annotations

from datetime import UTC, datetime, timedelta

from apscheduler.events import EVENT_JOB_ERROR, EVENT_JOB_EXECUTED, EVENT_JOB_MISSED
import pytest

pytest.importorskip("apscheduler")

from bub_schedule_sqlite.models import ScheduleAddInput
from bub_schedule_sqlite.scheduler import ScheduleRuntime, _to_cron_from_daily
from bub_schedule_sqlite.store import ScheduleStore


class _FakeApsJob:
    def __init__(self, next_run_time: datetime | None) -> None:
        self.next_run_time = next_run_time


class _FakeExecEvent:
    def __init__(
        self,
        *,
        code: int,
        job_id: str,
        scheduled_run_time: datetime | None,
        retval: object = None,
        exception: Exception | None = None,
    ) -> None:
        self.code = code
        self.job_id = job_id
        self.scheduled_run_time = scheduled_run_time
        self.retval = retval
        self.exception = exception


def _make_runtime(tmp_path) -> tuple[ScheduleRuntime, ScheduleStore]:
    store = ScheduleStore(tmp_path / "jobs.sqlite3")
    runtime = ScheduleRuntime(store, default_timezone="UTC")
    return runtime, store


def test_daily_shortcut_converts_to_cron() -> None:
    assert _to_cron_from_daily("09:30") == "30 9 * * *"


def test_create_job_stores_date_job_without_running_scheduler(tmp_path) -> None:
    runtime, store = _make_runtime(tmp_path)
    params = ScheduleAddInput(after_seconds=10, message="once")

    job = runtime.create_job(input_data=params, session_id="telegram:1", workspace="/srv/bub")

    loaded = store.get_job(job.id)
    assert loaded is not None
    assert loaded.trigger_type == "date"
    assert loaded.status == "active"
    assert loaded.next_run_time is not None


def test_create_job_with_daily_at_uses_cron_payload(tmp_path) -> None:
    runtime, store = _make_runtime(tmp_path)
    params = ScheduleAddInput(daily_at="08:15", timezone="Asia/Shanghai", message="daily")

    job = runtime.create_job(input_data=params, session_id="telegram:2")

    loaded = store.get_job(job.id)
    assert loaded is not None
    assert loaded.trigger_type == "cron"
    assert loaded.trigger_payload["cron"] == "15 8 * * *"
    assert loaded.timezone == "Asia/Shanghai"


def test_restore_jobs_registers_active_and_paused(monkeypatch, tmp_path) -> None:
    runtime, store = _make_runtime(tmp_path)
    active = runtime.create_job(
        input_data=ScheduleAddInput(interval_seconds=60, message="active"),
        session_id="telegram:1",
    )
    paused = runtime.create_job(
        input_data=ScheduleAddInput(interval_seconds=120, message="paused"),
        session_id="telegram:1",
    )
    store.set_status(paused.id, "paused", next_run_time=None)

    registered: list[str] = []
    paused_calls: list[str] = []

    monkeypatch.setattr(runtime, "_register_job", lambda job: registered.append(job.id))
    monkeypatch.setattr(runtime.scheduler, "pause_job", lambda job_id: paused_calls.append(job_id))

    runtime._restore_jobs()

    assert active.id in registered
    assert paused.id in registered
    assert paused.id in paused_calls


def test_on_job_event_success_writes_run_and_summary(monkeypatch, tmp_path) -> None:
    runtime, store = _make_runtime(tmp_path)
    job = runtime.create_job(
        input_data=ScheduleAddInput(after_seconds=30, message="run"),
        session_id="telegram:3",
    )

    next_run = datetime.now(UTC) + timedelta(hours=1)
    monkeypatch.setattr(runtime.scheduler, "get_job", lambda job_id: _FakeApsJob(next_run))
    event = _FakeExecEvent(
        code=EVENT_JOB_EXECUTED,
        job_id=job.id,
        scheduled_run_time=datetime.now(UTC),
        retval="ok",
    )

    runtime._on_job_event(event)  # type: ignore[arg-type]

    loaded = store.get_job(job.id)
    assert loaded is not None
    assert loaded.run_count == 1
    assert loaded.last_status == "success"
    assert loaded.last_output == "ok"
    assert loaded.next_run_time is not None


def test_on_job_event_failed_marks_completed_when_no_next_job(monkeypatch, tmp_path) -> None:
    runtime, store = _make_runtime(tmp_path)
    job = runtime.create_job(
        input_data=ScheduleAddInput(after_seconds=30, message="run"),
        session_id="telegram:4",
    )

    monkeypatch.setattr(runtime.scheduler, "get_job", lambda job_id: None)
    event = _FakeExecEvent(
        code=EVENT_JOB_ERROR,
        job_id=job.id,
        scheduled_run_time=datetime.now(UTC),
        exception=RuntimeError("boom"),
    )

    runtime._on_job_event(event)  # type: ignore[arg-type]

    loaded = store.get_job(job.id)
    assert loaded is not None
    assert loaded.status == "completed"
    assert loaded.last_status == "failed"
    assert loaded.fail_count == 1


def test_on_job_event_missed_records_missed_status(monkeypatch, tmp_path) -> None:
    runtime, store = _make_runtime(tmp_path)
    job = runtime.create_job(
        input_data=ScheduleAddInput(interval_seconds=60, message="run"),
        session_id="telegram:5",
    )

    monkeypatch.setattr(runtime.scheduler, "get_job", lambda job_id: _FakeApsJob(datetime.now(UTC) + timedelta(minutes=5)))
    event = _FakeExecEvent(
        code=EVENT_JOB_MISSED,
        job_id=job.id,
        scheduled_run_time=datetime.now(UTC),
    )

    runtime._on_job_event(event)  # type: ignore[arg-type]

    last = store.last_run(job.id)
    assert last is not None
    assert last.status == "missed"
