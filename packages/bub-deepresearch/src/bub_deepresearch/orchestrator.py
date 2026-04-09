from __future__ import annotations

from pathlib import Path

from bub_deepresearch.kb import inspect_kb_directory, search_local_kb
from bub_deepresearch.models import DeepResearchExecution, FindingRecord, ModeResolution, ResearchMode, SourceRecord
from bub_deepresearch.persistence import DeepResearchStore
from bub_deepresearch.settings import (
    DeepResearchSettings,
    SettingsOverrides,
    resolve_workspace_relative_path,
    save_workspace_settings,
)
from bub_deepresearch.web_tree import WebTreeConfig, run_web_tree_research


class DeepResearchService:
    def __init__(self, workspace: Path) -> None:
        self.workspace = workspace.resolve()

    def load_settings(self, *, overrides: SettingsOverrides | None = None) -> DeepResearchSettings:
        return DeepResearchSettings.load(self.workspace, overrides=overrides)

    def set_kb_path(self, kb_path: str) -> Path:
        resolve_workspace_relative_path(self.workspace, kb_path)
        current = self.load_settings()
        updated = DeepResearchSettings(
            kb_path=kb_path,
            mode=current.mode,
            web_depth=current.web_depth,
            web_breadth=current.web_breadth,
            web_concurrency=current.web_concurrency,
            max_results_per_query=current.max_results_per_query,
            db_path=current.db_path,
        )
        return save_workspace_settings(self.workspace, updated)

    def kb_status(self) -> dict[str, object]:
        settings = self.load_settings()
        kb_path = settings.kb_abs_path(self.workspace)
        status = inspect_kb_directory(kb_path)
        return {
            "workspace": str(self.workspace),
            "kb_path": str(kb_path),
            "exists": status.exists,
            "is_dir": status.is_dir,
            "non_empty": status.non_empty,
            "file_count": status.file_count,
            "supported_file_count": status.supported_file_count,
        }

    async def run(
        self,
        query: str,
        *,
        session_id: str = "",
        overrides: SettingsOverrides | None = None,
    ) -> DeepResearchExecution:
        cleaned_query = query.strip()
        if not cleaned_query:
            raise ValueError("query cannot be empty")

        settings = self.load_settings(overrides=overrides)
        kb_path = settings.kb_abs_path(self.workspace)
        kb_status = inspect_kb_directory(kb_path)
        mode_resolution = _resolve_mode(configured_mode=settings.mode, kb_non_empty=kb_status.supported_file_count > 0)

        store = DeepResearchStore(settings.db_abs_path(self.workspace))
        run_id = store.start_run(
            session_id=session_id,
            query=cleaned_query,
            mode=mode_resolution.mode,
            kb_path=str(kb_path),
            fallback_reason=mode_resolution.fallback_reason,
            depth=settings.web_depth,
            breadth=settings.web_breadth,
            concurrency=settings.web_concurrency,
        )

        all_sources: list[SourceRecord] = []
        all_findings: list[FindingRecord] = []

        try:
            if mode_resolution.mode in {"local", "hybrid"}:
                local_node_id = store.add_node(
                    run_id=run_id,
                    parent_node_id=None,
                    level=1,
                    node_query=f"{cleaned_query} [local]",
                )
                local_sources = search_local_kb(
                    cleaned_query,
                    kb_path,
                    max_results=max(4, settings.max_results_per_query),
                )
                local_findings = _local_findings(local_sources)
                for source in local_sources:
                    store.add_source(run_id=run_id, node_id=local_node_id, source=source)
                    all_sources.append(source)
                for finding in local_findings:
                    store.add_finding(run_id=run_id, node_id=local_node_id, finding=finding)
                    all_findings.append(finding)

            if mode_resolution.mode in {"web", "hybrid"}:
                web_output = await run_web_tree_research(
                    query=cleaned_query,
                    config=WebTreeConfig(
                        depth=settings.web_depth,
                        breadth=settings.web_breadth,
                        concurrency=settings.web_concurrency,
                        max_results_per_query=settings.max_results_per_query,
                    ),
                    store=store,
                    run_id=run_id,
                )
                all_sources.extend(web_output.sources)
                all_findings.extend(web_output.findings)

            report = _render_report(
                query=cleaned_query,
                mode=mode_resolution.mode,
                fallback_reason=mode_resolution.fallback_reason,
                run_id=run_id,
                findings=all_findings,
                sources=all_sources,
            )
            store.finish_run(run_id, status="completed")
            return DeepResearchExecution(
                run_id=run_id,
                query=cleaned_query,
                mode=mode_resolution.mode,
                fallback_reason=mode_resolution.fallback_reason,
                report=report,
                sources=all_sources,
                findings=all_findings,
            )
        except Exception as exc:
            store.finish_run(run_id, status="failed", error=str(exc))
            raise


def _resolve_mode(*, configured_mode: ResearchMode, kb_non_empty: bool) -> ModeResolution:
    if configured_mode == "web":
        return ModeResolution(mode="web", fallback_reason=None)

    if configured_mode == "local":
        if kb_non_empty:
            return ModeResolution(mode="local", fallback_reason=None)
        return ModeResolution(mode="web", fallback_reason="kb_missing_or_empty")

    if configured_mode == "hybrid":
        if kb_non_empty:
            return ModeResolution(mode="hybrid", fallback_reason=None)
        return ModeResolution(mode="web", fallback_reason="kb_missing_or_empty")

    if kb_non_empty:
        return ModeResolution(mode="local", fallback_reason=None)
    return ModeResolution(mode="web", fallback_reason="kb_missing_or_empty")


def _local_findings(sources: list[SourceRecord]) -> list[FindingRecord]:
    findings: list[FindingRecord] = []
    for source in sources[:8]:
        snippet = source.snippet.strip()
        if not snippet:
            continue
        findings.append(FindingRecord(claim=_trim(snippet, 220), confidence=0.78))
    return findings


def _render_report(
    *,
    query: str,
    mode: str,
    fallback_reason: str | None,
    run_id: int,
    findings: list[FindingRecord],
    sources: list[SourceRecord],
) -> str:
    lines = ["# Deep Research Result", "", f"- run_id: {run_id}", f"- mode: {mode}", f"- query: {query}"]
    if fallback_reason:
        lines.append(f"- fallback_reason: {fallback_reason}")

    lines.extend(["", "## Findings"])
    if findings:
        for index, finding in enumerate(findings[:12], start=1):
            lines.append(f"{index}. {finding.claim}")
    else:
        lines.append("(no findings)")

    lines.extend(["", "## Sources"])
    if sources:
        for index, source in enumerate(sources[:20], start=1):
            target = source.url or source.file_path or "-"
            lines.append(f"{index}. [{source.source_type}] {source.title} -> {target}")
    else:
        lines.append("(no sources)")

    return "\n".join(lines)


def _trim(text: str, limit: int) -> str:
    compact = " ".join(text.split())
    if len(compact) <= limit:
        return compact
    return compact[: limit - 3] + "..."
