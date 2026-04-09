from __future__ import annotations

from datetime import datetime

from bub import tool
from pydantic import BaseModel, Field
from republic import ToolContext

from bub_schedule_sqlite.models import ScheduleAddInput, ScheduleHistoryInput
from bub_schedule_sqlite.scheduler import ScheduleRuntime


def _ensure_runtime(state: dict) -> ScheduleRuntime:
    runtime = state.get("schedule_runtime")
    if runtime is None:
        raise RuntimeError("schedule runtime missing; is schedule-sqlite plugin loaded?")
    if not isinstance(runtime, ScheduleRuntime):
        raise RuntimeError("invalid schedule runtime object in state")
    return runtime


class ScheduleListInput(BaseModel):
    include_completed: bool = Field(False, description="Whether to include completed jobs")


@tool(name="schedule.add", context=True, model=ScheduleAddInput)
def schedule_add(params: ScheduleAddInput, context: ToolContext) -> str:
    """Add a scheduled reminder job."""
    runtime = _ensure_runtime(context.state)
    session_id = str(context.state.get("session_id", ""))
    workspace = context.state.get("_runtime_workspace")
    job = runtime.create_job(
        input_data=params,
        session_id=session_id,
        workspace=str(workspace) if workspace else None,
    )
    next_run = "-"
    if isinstance(job.next_run_time, datetime):
        next_run = job.next_run_time.isoformat()
    return f"scheduled: {job.id} status={job.status} next={next_run}"


@tool(name="schedule.list", context=True, model=ScheduleListInput)
def schedule_list(params: ScheduleListInput, context: ToolContext) -> str:
    """List scheduled jobs in current session."""
    runtime = _ensure_runtime(context.state)
    session_id = str(context.state.get("session_id", ""))
    jobs = runtime.list_jobs(session_id=session_id, include_completed=params.include_completed)
    if not jobs:
        return "(no scheduled jobs)"

    rows: list[str] = []
    for job in jobs:
        next_run = job.next_run_time.isoformat() if isinstance(job.next_run_time, datetime) else "-"
        rows.append(
            f"{job.id} status={job.status} next={next_run} runs={job.run_count} ok={job.success_count} fail={job.fail_count} msg={job.message}"
        )
    return "\n".join(rows)


@tool(name="schedule.remove", context=True)
def schedule_remove(job_id: str, context: ToolContext) -> str:
    """Cancel one scheduled job by id."""
    runtime = _ensure_runtime(context.state)
    removed = runtime.remove_job(job_id)
    if not removed:
        raise RuntimeError(f"job not found: {job_id}")
    return f"removed: {job_id}"


@tool(name="schedule.pause", context=True)
def schedule_pause(job_id: str, context: ToolContext) -> str:
    """Pause one scheduled job by id."""
    runtime = _ensure_runtime(context.state)
    success = runtime.pause_job(job_id)
    if not success:
        raise RuntimeError(f"job not found: {job_id}")
    return f"paused: {job_id}"


@tool(name="schedule.resume", context=True)
def schedule_resume(job_id: str, context: ToolContext) -> str:
    """Resume one paused scheduled job by id."""
    runtime = _ensure_runtime(context.state)
    success = runtime.resume_job(job_id)
    if not success:
        raise RuntimeError(f"job not found: {job_id}")
    return f"resumed: {job_id}"


@tool(name="schedule.last", context=True)
def schedule_last(job_id: str, context: ToolContext) -> str:
    """Show last run result for one job."""
    runtime = _ensure_runtime(context.state)
    run = runtime.last_run(job_id)
    if run is None:
        return "(no run record)"
    return (
        f"job={run.job_id} run={run.run_id} status={run.status} "
        f"started={run.started_at.isoformat()} finished={run.finished_at.isoformat() if run.finished_at else '-'} "
        f"duration_ms={run.duration_ms if run.duration_ms is not None else '-'} "
        f"output={run.output or '-'} error={run.error or '-'}"
    )


@tool(name="schedule.history", context=True, model=ScheduleHistoryInput)
def schedule_history(params: ScheduleHistoryInput, context: ToolContext) -> str:
    """Show recent run history for one job."""
    runtime = _ensure_runtime(context.state)
    runs = runtime.history(params.job_id, params.limit)
    if not runs:
        return "(no run record)"
    lines: list[str] = []
    for run in runs:
        lines.append(
            f"{run.started_at.isoformat()} status={run.status} duration_ms={run.duration_ms if run.duration_ms is not None else '-'} "
            f"output={run.output or '-'} error={run.error or '-'}"
        )
    return "\n".join(lines)
