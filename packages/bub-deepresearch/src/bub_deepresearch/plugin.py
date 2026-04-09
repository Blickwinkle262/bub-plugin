from __future__ import annotations

from pathlib import Path
from typing import Any

from bub import hookimpl
from bub.types import Envelope, State

from bub_deepresearch.orchestrator import DeepResearchService


class DeepResearchPlugin:
    def __init__(self) -> None:
        from bub_deepresearch import tools  # noqa: F401

    @hookimpl
    def load_state(self, message: Envelope, session_id: str) -> State:
        return {"_deepresearch_traces": []}

    @hookimpl
    async def run_model(self, prompt: str | list[dict], session_id: str, state: State) -> str | None:
        raw_text = _prompt_text(prompt)
        extracted_query = _extract_deepresearch_query(raw_text)
        if extracted_query is None:
            return None

        workspace = _workspace_from_state(state)
        service = DeepResearchService(workspace)
        execution = await service.run(extracted_query, session_id=session_id)
        _append_trace(state, execution.run_id)
        return execution.report

    @hookimpl
    def register_cli_commands(self, app: Any) -> None:
        from bub_deepresearch.cli import register_cli_commands

        register_cli_commands(app)


def _prompt_text(prompt: str | list[dict]) -> str:
    if isinstance(prompt, str):
        return prompt.strip()
    if not isinstance(prompt, list):
        return ""

    chunks: list[str] = []
    for item in prompt:
        if not isinstance(item, dict):
            continue
        content_type = str(item.get("type") or "").casefold()
        if content_type == "text":
            text = item.get("text")
            if isinstance(text, str):
                chunks.append(text)
                continue
        text_fallback = item.get("content")
        if isinstance(text_fallback, str):
            chunks.append(text_fallback)

    return "\n".join(chunks).strip()


def _extract_deepresearch_query(text: str) -> str | None:
    compact = text.strip()
    if not compact:
        return None

    lowered = compact.casefold()
    prefixes = (
        ("deep research", len("deep research")),
        ("深度调研", len("深度调研")),
    )
    for prefix, size in prefixes:
        if lowered.startswith(prefix):
            remainder = compact[size:].lstrip(" :：,，;；-—\n\t")
            return remainder or "请给出调研主题"

    return None


def _workspace_from_state(state: State) -> Path:
    workspace = state.get("_runtime_workspace")
    if isinstance(workspace, str) and workspace.strip():
        return Path(workspace).resolve()
    return Path.cwd().resolve()


def _append_trace(state: State, run_id: int) -> None:
    traces = state.get("_deepresearch_traces")
    if isinstance(traces, list):
        traces.append({"run_id": run_id})
        return
    state["_deepresearch_traces"] = [{"run_id": run_id}]


main = DeepResearchPlugin()
