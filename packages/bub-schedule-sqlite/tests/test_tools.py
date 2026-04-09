from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest

pytest.importorskip("bub")
pytest.importorskip("republic")

from republic import ToolContext

from bub_schedule_sqlite import tools as tools_module


def _run_tool(tool_obj, *args, **kwargs):
    return asyncio.run(tool_obj.run(*args, **kwargs))


def _ctx(state: dict) -> ToolContext:
    return ToolContext(tape=None, run_id="test-run", state=state)


class _FakeRuntime:
    def __init__(self) -> None:
        self.created: list[tuple[object, str, str | None]] = []
        self.removed: list[str] = []
        self.paused: list[str] = []
        self.resumed: list[str] = []

    def create_job(self, *, input_data: object, session_id: str, workspace: str | None = None):
        self.created.append((input_data, session_id, workspace))
        return SimpleNamespace(
            id="job123",
            status="active",
            next_run_time=datetime.now(UTC) + timedelta(minutes=1),
        )

    def list_jobs(self, *, session_id: str, include_completed: bool = False):
        now = datetime.now(UTC)
        return [
            SimpleNamespace(
                id="jobA",
                status="active",
                next_run_time=now,
                run_count=3,
                success_count=2,
                fail_count=1,
                message="ping",
            )
        ]

    def remove_job(self, job_id: str) -> bool:
        self.removed.append(job_id)
        return job_id != "missing"

    def pause_job(self, job_id: str) -> bool:
        self.paused.append(job_id)
        return job_id != "missing"

    def resume_job(self, job_id: str) -> bool:
        self.resumed.append(job_id)
        return job_id != "missing"

    def last_run(self, job_id: str):
        if job_id == "missing":
            return None
        now = datetime.now(UTC)
        return SimpleNamespace(
            job_id=job_id,
            run_id="run001",
            status="success",
            started_at=now,
            finished_at=now + timedelta(seconds=1),
            duration_ms=1000,
            output="ok",
            error=None,
        )

    def history(self, job_id: str, limit: int):
        if job_id == "missing":
            return []
        now = datetime.now(UTC)
        return [
            SimpleNamespace(
                started_at=now,
                status="success",
                duration_ms=120,
                output="done",
                error=None,
            )
            for _ in range(limit if limit < 2 else 2)
        ]


def test_schedule_add_uses_runtime_and_formats_output(monkeypatch) -> None:
    runtime = _FakeRuntime()
    monkeypatch.setattr(tools_module, "_ensure_runtime", lambda state: runtime)
    context = _ctx({"session_id": "telegram:42", "_runtime_workspace": "/srv/bub"})

    result = _run_tool(
        tools_module.schedule_add,
        after_seconds=10,
        message="hello",
        context=context,
    )

    assert "scheduled: job123" in result
    assert runtime.created
    _, session_id, workspace = runtime.created[0]
    assert session_id == "telegram:42"
    assert workspace == "/srv/bub"


def test_schedule_list_returns_lines(monkeypatch) -> None:
    runtime = _FakeRuntime()
    monkeypatch.setattr(tools_module, "_ensure_runtime", lambda state: runtime)
    context = _ctx({"session_id": "telegram:42"})

    result = _run_tool(tools_module.schedule_list, include_completed=False, context=context)

    assert "jobA" in result
    assert "status=active" in result
    assert "runs=3" in result


def test_schedule_remove_pause_resume_errors(monkeypatch) -> None:
    runtime = _FakeRuntime()
    monkeypatch.setattr(tools_module, "_ensure_runtime", lambda state: runtime)
    context = _ctx({"session_id": "telegram:42"})

    assert _run_tool(tools_module.schedule_remove, "ok", context=context) == "removed: ok"
    assert _run_tool(tools_module.schedule_pause, "ok", context=context) == "paused: ok"
    assert _run_tool(tools_module.schedule_resume, "ok", context=context) == "resumed: ok"

    with pytest.raises(RuntimeError, match="job not found"):
        _run_tool(tools_module.schedule_remove, "missing", context=context)
    with pytest.raises(RuntimeError, match="job not found"):
        _run_tool(tools_module.schedule_pause, "missing", context=context)
    with pytest.raises(RuntimeError, match="job not found"):
        _run_tool(tools_module.schedule_resume, "missing", context=context)


def test_schedule_last_returns_default_for_missing(monkeypatch) -> None:
    runtime = _FakeRuntime()
    monkeypatch.setattr(tools_module, "_ensure_runtime", lambda state: runtime)
    context = _ctx({"session_id": "telegram:42"})

    result = _run_tool(tools_module.schedule_last, "missing", context=context)
    assert result == "(no run record)"


def test_schedule_history_returns_rows_and_empty(monkeypatch) -> None:
    runtime = _FakeRuntime()
    monkeypatch.setattr(tools_module, "_ensure_runtime", lambda state: runtime)
    context = _ctx({"session_id": "telegram:42"})

    result = _run_tool(tools_module.schedule_history, job_id="jobA", limit=2, context=context)
    assert "status=success" in result

    empty = _run_tool(tools_module.schedule_history, job_id="missing", limit=2, context=context)
    assert empty == "(no run record)"
