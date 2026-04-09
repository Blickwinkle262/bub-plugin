from __future__ import annotations

from typing import Any

from bub import hookimpl
from bub.channels.message import ChannelMessage
from bub.envelope import field_of
from bub.types import Envelope, State


class SearchPlugin:
    def __init__(self) -> None:
        from bub_search import tools  # noqa: F401

    @hookimpl
    def load_state(self, message: Envelope, session_id: str) -> State:
        return {"_search_traces": []}

    @hookimpl
    def render_outbound(
        self,
        message: Envelope,
        session_id: str,
        state: State,
        model_output: str,
    ) -> list[Envelope]:
        traces = state.get("_search_traces")
        if not isinstance(traces, list) or not traces:
            return []

        summary = _render_search_summary(traces)
        state["_search_traces"] = []
        outbound = ChannelMessage(
            session_id=session_id,
            channel=field_of(message, "channel", "default"),
            chat_id=field_of(message, "chat_id", "default"),
            content=summary,
            output_channel=field_of(message, "output_channel", "default"),
            kind=field_of(message, "kind", "normal"),
        )
        return [outbound]


def _render_search_summary(raw_traces: list[object]) -> str:
    traces = [trace for trace in raw_traces if isinstance(trace, dict)]
    if not traces:
        return "[search.summary]\n(no valid traces)"

    lines = ["[search.summary]"]
    for idx, trace in enumerate(traces, start=1):
        query = str(trace.get("query") or "")
        providers = trace.get("providers")
        provider_text = ",".join(providers) if isinstance(providers, list) and providers else "-"
        total_hits = int(trace.get("total_hits") or 0)
        dedup_hits = int(trace.get("dedup_hits") or 0)
        lines.append(f"{idx}) query={query}")
        lines.append(f"   providers={provider_text} hits={total_hits} dedup={dedup_hits}")

        provider_list = [provider for provider in providers if isinstance(provider, str)] if isinstance(providers, list) else []
        for provider in provider_list:
            titles = _provider_titles(trace, provider)
            if titles:
                compact = " | ".join(
                    f"{rank}. {_trim(title, 70)}" for rank, title in enumerate(titles[:5], start=1)
                )
                lines.append(f"   {provider}: {compact}")
                continue

            error = _provider_error(trace, provider)
            if error:
                lines.append(f"   {provider}: error: {_trim(error, 120)}")
                continue

            lines.append(f"   {provider}:")

        summary_text = str(trace.get("summary_text") or "").strip()
        if summary_text:
            lines.append(f"   summary: {_trim(summary_text, 160)}")

        keywords = trace.get("summary_keywords")
        if isinstance(keywords, list) and keywords:
            keyword_text = ", ".join(str(item).strip() for item in keywords if str(item).strip())
            if keyword_text:
                lines.append(f"   keywords: {_trim(keyword_text, 160)}")

        summary_status = str(trace.get("summary_status") or "")
        summary_error = str(trace.get("summary_error") or "").strip()
        if summary_status and summary_status != "ok" and summary_error:
            lines.append(f"   summarize_error: {_trim(summary_error, 120)}")

        run_id = trace.get("persistence_run_id")
        if isinstance(run_id, int):
            lines.append(f"   run_id: {run_id}")

    return "\n".join(lines)


def _provider_titles(trace: dict[str, Any], provider: str) -> list[str]:
    provider_top = trace.get("provider_top")
    if isinstance(provider_top, dict):
        rows = provider_top.get(provider)
        if isinstance(rows, list):
            return [str(item.get("title") or "(untitled)") for item in rows if isinstance(item, dict)]

    # Legacy fallback: derive titles from aggregated top rows by source.
    top = trace.get("top")
    if not isinstance(top, list):
        return []
    titles: list[str] = []
    for item in top:
        if not isinstance(item, dict):
            continue
        sources = item.get("sources")
        if isinstance(sources, list) and provider in sources:
            titles.append(str(item.get("title") or "(untitled)"))
            if len(titles) >= 5:
                break
    return titles


def _provider_error(trace: dict[str, Any], provider: str) -> str:
    provider_errors = trace.get("provider_errors")
    if isinstance(provider_errors, dict):
        value = provider_errors.get(provider)
        if isinstance(value, str) and value.strip():
            return value.strip()

    # Legacy fallback: parse warning lines such as "[tavily] timeout".
    warnings = trace.get("warnings")
    if not isinstance(warnings, list):
        return ""
    marker = f"[{provider}]"
    matched: list[str] = []
    for warning in warnings:
        if not isinstance(warning, str):
            continue
        if warning.startswith(marker):
            matched.append(warning[len(marker) :].strip())
    return " | ".join(matched)


def _trim(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    return text[: limit - 3] + "..."


main = SearchPlugin()
