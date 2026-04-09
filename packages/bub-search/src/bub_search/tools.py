from __future__ import annotations

from typing import Any

from bub import tool
from republic import ToolContext

from bub_search.models import SearchReport, SearchWarning
from bub_search.router import (
    build_search_trace,
    render_providers_status,
    render_search_json,
    render_summary_text,
    render_search_text,
    run_search,
)
from bub_search.persistence import persist_search_report
from bub_search.settings import SearchSettings
from bub_search.summarize import apply_summary_result, summarize_search_report


@tool(name="web.search", context=True)
async def web_search(
    query: str,
    max_results: int | None = None,
    search_option: str | None = None,
    *,
    context: ToolContext,
) -> str:
    """Search the web with multi-provider routing and grouped output."""
    settings = SearchSettings()
    try:
        report = await run_search(
            query=query,
            max_results=max_results,
            search_option=search_option,
            settings=settings,
        )
    except ValueError as exc:
        return f"error: {exc!s}"

    summary = await summarize_search_report(report, settings)
    apply_summary_result(report, summary)

    persistence = persist_search_report(
        report,
        settings=settings,
        session_id=_session_id_from_context(context),
    )
    if persistence.error:
        report.warnings.append(SearchWarning(provider="persistence", message=persistence.error))
    if persistence.run_id is not None:
        report.persistence_run_id = persistence.run_id
    if persistence.db_path:
        report.persistence_db_path = persistence.db_path

    _compact_warnings(report)
    _append_search_trace(context.state, build_search_trace(report))
    if report.summary_status == "ok" and report.summary_text.strip():
        return render_summary_text(report)
    return render_search_text(report)


@tool(name="web.search.json", context=True)
async def web_search_json(
    query: str,
    max_results: int | None = None,
    search_option: str | None = None,
    *,
    context: ToolContext,
) -> str:
    """Search the web and return JSON output for downstream processing."""
    settings = SearchSettings()
    try:
        report = await run_search(
            query=query,
            max_results=max_results,
            search_option=search_option,
            settings=settings,
        )
    except ValueError as exc:
        return f"error: {exc!s}"

    summary = await summarize_search_report(report, settings)
    apply_summary_result(report, summary)

    persistence = persist_search_report(
        report,
        settings=settings,
        session_id=_session_id_from_context(context),
    )
    if persistence.error:
        report.warnings.append(SearchWarning(provider="persistence", message=persistence.error))
    if persistence.run_id is not None:
        report.persistence_run_id = persistence.run_id
    if persistence.db_path:
        report.persistence_db_path = persistence.db_path

    _compact_warnings(report)
    _append_search_trace(context.state, build_search_trace(report))
    return render_search_json(report)


@tool(name="web.search.providers")
def web_search_providers() -> str:
    """Show provider readiness and default routing configuration."""
    settings = SearchSettings()
    return render_providers_status(settings)


def _append_search_trace(state: dict[str, Any], trace: dict[str, object]) -> None:
    existing = state.get("_search_traces")
    if isinstance(existing, list):
        existing.append(trace)
        return
    state["_search_traces"] = [trace]


def _session_id_from_context(context: ToolContext) -> str | None:
    value = context.state.get("session_id")
    if isinstance(value, str) and value.strip():
        return value
    return None


def _compact_warnings(report: SearchReport) -> None:
    deduped: list[SearchWarning] = []
    seen: set[tuple[str, str]] = set()
    for warning in report.warnings:
        key = (warning.provider, warning.message)
        if key in seen:
            continue
        seen.add(key)
        deduped.append(warning)
    report.warnings = deduped
