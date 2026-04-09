from __future__ import annotations

from pathlib import Path

from bub import tool
from republic import ToolContext

from bub_deepresearch.orchestrator import DeepResearchService
from bub_deepresearch.settings import SettingsOverrides


@tool(name="deepresearch.run", context=True)
async def deepresearch_run(
    query: str,
    mode: str | None = None,
    depth: int | None = None,
    breadth: int | None = None,
    concurrency: int | None = None,
    *,
    context: ToolContext,
) -> str:
    """Run deep research with workspace KB fallback and audit trail."""
    workspace = _workspace_from_state(context.state)
    service = DeepResearchService(workspace)
    execution = await service.run(
        query,
        session_id=_session_id_from_state(context.state),
        overrides=SettingsOverrides(
            mode=mode,
            depth=depth,
            breadth=breadth,
            concurrency=concurrency,
        ),
    )
    _append_trace(context.state, execution.run_id)
    return execution.report


@tool(name="deepresearch.kb.status", context=True)
def deepresearch_kb_status(*, context: ToolContext) -> str:
    """Show workspace KB status for deep research."""
    workspace = _workspace_from_state(context.state)
    service = DeepResearchService(workspace)
    status = service.kb_status()
    return "\n".join(
        [
            f"workspace: {status['workspace']}",
            f"kb_path: {status['kb_path']}",
            f"exists: {status['exists']}",
            f"is_dir: {status['is_dir']}",
            f"non_empty: {status['non_empty']}",
            f"file_count: {status['file_count']}",
            f"supported_file_count: {status['supported_file_count']}",
        ]
    )


def _workspace_from_state(state: dict[str, object]) -> Path:
    workspace = state.get("_runtime_workspace")
    if isinstance(workspace, str) and workspace.strip():
        return Path(workspace).resolve()
    return Path.cwd().resolve()


def _session_id_from_state(state: dict[str, object]) -> str:
    value = state.get("session_id")
    if isinstance(value, str):
        return value
    return ""


def _append_trace(state: dict[str, object], run_id: int) -> None:
    trace = state.get("_deepresearch_traces")
    if not isinstance(trace, list):
        state["_deepresearch_traces"] = [run_id]
        return
    trace.append(run_id)
