from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from apscheduler.jobstores.base import JobLookupError
from apscheduler.events import EVENT_JOB_ERROR, EVENT_JOB_EXECUTED, EVENT_JOB_MISSED, JobExecutionEvent
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.date import DateTrigger
from apscheduler.triggers.interval import IntervalTrigger

from bub_schedule_sqlite.jobs import run_scheduled_job
from bub_schedule_sqlite.models import JobStatus, RunStatus, ScheduleAddInput, ScheduleJob, ScheduleRun
from bub_schedule_sqlite.store import ScheduleStore


def _now() -> datetime:
    return datetime.now(UTC)


def _safe_timezone(name: str) -> ZoneInfo:
    try:
        return ZoneInfo(name)
    except Exception:
        return ZoneInfo("UTC")


def _to_cron_from_daily(daily_at: str) -> str:
    hour, minute = daily_at.split(":", 1)
    return f"{int(minute)} {int(hour)} * * *"


class ScheduleRuntime:
    def __init__(self, store: ScheduleStore, default_timezone: str = "UTC") -> None:
        self.store = store
        self.default_timezone = default_timezone
        self.scheduler = AsyncIOScheduler(timezone=_safe_timezone(default_timezone))
        self.scheduler.add_listener(
            self._on_job_event,
            EVENT_JOB_EXECUTED | EVENT_JOB_ERROR | EVENT_JOB_MISSED,
        )
        self._started = False

    def start(self) -> None:
        if self._started:
            return
        self.scheduler.start()
        self._restore_jobs()
        self._started = True

    def shutdown(self) -> None:
        if not self._started:
            return
        self.scheduler.shutdown(wait=False)
        self._started = False

    def create_job(self, *, input_data: ScheduleAddInput, session_id: str, workspace: str | None = None) -> ScheduleJob:
        timezone = input_data.timezone or self.default_timezone
        trigger_type, trigger_payload, predicted_next_run = self._build_creation_payload(input_data, timezone)
        now = _now()
        job = ScheduleJob(
            id=uuid.uuid4().hex[:8],
            session_id=session_id,
            message=input_data.message,
            workspace=workspace,
            trigger_type=trigger_type,
            trigger_payload=trigger_payload,
            timezone=timezone,
            status="active",
            next_run_time=predicted_next_run,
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
        self.store.create_job(job)
        try:
            self._register_job(job)
        except Exception as exc:
            self.store.set_error(job.id, f"register failed: {exc}")
            raise
        saved = self.store.get_job(job.id)
        if saved is None:
            return job
        return saved

    def list_jobs(self, *, session_id: str, include_completed: bool = False) -> list[ScheduleJob]:
        statuses: list[JobStatus] = ["active", "paused"]
        if include_completed:
            statuses.append("completed")
        return self.store.list_jobs(session_id=session_id, statuses=statuses)

    def remove_job(self, job_id: str) -> bool:
        removed = self.store.remove_job(job_id)
        try:
            self.scheduler.remove_job(job_id, jobstore="default")
        except JobLookupError:
            pass
        return removed

    def pause_job(self, job_id: str) -> bool:
        job = self.store.get_job(job_id)
        if job is None:
            return False
        try:
            self.scheduler.pause_job(job_id)
        except JobLookupError:
            pass
        self.store.set_status(job_id, "paused", next_run_time=None)
        return True

    def resume_job(self, job_id: str) -> bool:
        job = self.store.get_job(job_id)
        if job is None:
            return False
        try:
            self.scheduler.resume_job(job_id)
        except JobLookupError:
            return False
        aps_job = self.scheduler.get_job(job_id)
        next_run_time = getattr(aps_job, "next_run_time", None) if aps_job is not None else None
        self.store.set_status(job_id, "active", next_run_time=next_run_time)
        return True

    def last_run(self, job_id: str) -> ScheduleRun | None:
        return self.store.last_run(job_id)

    def history(self, job_id: str, limit: int = 20) -> list[ScheduleRun]:
        return self.store.history(job_id, limit)

    def _restore_jobs(self) -> None:
        jobs = self.store.list_jobs(statuses=["active", "paused"])
        for job in jobs:
            try:
                self._register_job(job)
                if job.status == "paused":
                    self.scheduler.pause_job(job.id)
            except Exception as exc:
                self.store.set_error(job.id, f"restore failed: {exc}")

    def _register_job(self, job: ScheduleJob) -> None:
        if not self.scheduler.running:
            return
        trigger = self._trigger_from_job(job)
        self.scheduler.add_job(
            run_scheduled_job,
            trigger=trigger,
            id=job.id,
            replace_existing=True,
            kwargs={
                "job_id": job.id,
                "message": job.message,
                "session_id": job.session_id,
                "workspace": job.workspace,
            },
            coalesce=job.coalesce,
            max_instances=job.max_instances,
            misfire_grace_time=job.misfire_grace_seconds,
        )
        aps_job = self.scheduler.get_job(job.id)
        next_run_time = getattr(aps_job, "next_run_time", None) if aps_job is not None else None
        self.store.set_projection(job.id, next_run_time)

    def _build_creation_payload(
        self,
        input_data: ScheduleAddInput,
        timezone: str,
    ) -> tuple[str, dict[str, str | int], datetime | None]:
        tz = _safe_timezone(timezone)
        now = datetime.now(tz)
        if input_data.after_seconds is not None:
            run_date = now + timedelta(seconds=input_data.after_seconds)
            trigger = DateTrigger(run_date=run_date)
            next_run = trigger.get_next_fire_time(None, now)
            return "date", {"run_date": run_date.astimezone(UTC).isoformat()}, next_run
        if input_data.interval_seconds is not None:
            trigger = IntervalTrigger(seconds=input_data.interval_seconds, timezone=tz)
            next_run = trigger.get_next_fire_time(None, now)
            return "interval", {"seconds": input_data.interval_seconds}, next_run

        cron_expr = input_data.cron
        if cron_expr is None and input_data.daily_at is not None:
            cron_expr = _to_cron_from_daily(input_data.daily_at)
        if cron_expr is None:
            raise RuntimeError("invalid schedule mode")
        trigger = CronTrigger.from_crontab(cron_expr, timezone=tz)
        next_run = trigger.get_next_fire_time(None, now)
        return "cron", {"cron": cron_expr}, next_run

    def _trigger_from_job(self, job: ScheduleJob):
        tz = _safe_timezone(job.timezone)
        if job.trigger_type == "date":
            run_date_raw = str(job.trigger_payload["run_date"])
            run_date = datetime.fromisoformat(run_date_raw)
            return DateTrigger(run_date=run_date)
        if job.trigger_type == "interval":
            seconds = int(job.trigger_payload["seconds"])
            return IntervalTrigger(seconds=seconds, timezone=tz)
        if job.trigger_type == "cron":
            cron = str(job.trigger_payload["cron"])
            return CronTrigger.from_crontab(cron, timezone=tz)
        raise RuntimeError(f"unsupported trigger type: {job.trigger_type}")

    def _on_job_event(self, event: JobExecutionEvent) -> None:
        status: RunStatus = "success"
        output: str | None = None
        error: str | None = None

        if event.code == EVENT_JOB_MISSED:
            status = "missed"
            error = "job missed schedule window"
        elif event.code == EVENT_JOB_ERROR:
            status = "failed"
            error = str(event.exception) if event.exception else "job failed"
        else:
            output = str(event.retval) if event.retval is not None else ""

        finished_at = _now()
        scheduled_at = event.scheduled_run_time
        started_at = scheduled_at or finished_at
        duration_ms = int((finished_at - started_at).total_seconds() * 1000)

        aps_job = self.scheduler.get_job(event.job_id)
        next_run = getattr(aps_job, "next_run_time", None) if aps_job is not None else None
        mark_completed = aps_job is None

        self.store.insert_run(
            job_id=event.job_id,
            status=status,
            scheduled_at=scheduled_at,
            started_at=started_at,
            finished_at=finished_at,
            output=output,
            error=error,
            duration_ms=duration_ms,
            next_run_time=next_run,
            mark_completed=mark_completed,
        )
