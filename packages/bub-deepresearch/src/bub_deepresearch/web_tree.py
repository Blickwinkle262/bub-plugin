from __future__ import annotations

import asyncio
import re
from dataclasses import dataclass, field

from bub_deepresearch.models import FindingRecord, SourceRecord
from bub_deepresearch.persistence import DeepResearchStore

MAX_TOTAL_NODES = 128


@dataclass(frozen=True)
class WebTreeConfig:
    depth: int
    breadth: int
    concurrency: int
    max_results_per_query: int


@dataclass
class WebTreeOutput:
    sources: list[SourceRecord] = field(default_factory=list)
    findings: list[FindingRecord] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


async def run_web_tree_research(
    *,
    query: str,
    config: WebTreeConfig,
    store: DeepResearchStore,
    run_id: int,
) -> WebTreeOutput:
    output = WebTreeOutput()
    seen_queries = {query.strip().casefold()}
    queue: list[tuple[int | None, int, str]] = [(None, 1, query.strip())]
    node_count = 0

    while queue:
        current_level = queue
        queue = []
        semaphore = asyncio.Semaphore(config.concurrency)

        async def process(item: tuple[int | None, int, str]) -> tuple[int, int, list[str]]:
            nonlocal node_count
            parent_node_id, level, node_query = item
            if node_count >= MAX_TOTAL_NODES:
                return -1, level, []

            async with semaphore:
                node_count += 1
                node_id = store.add_node(
                    run_id=run_id,
                    parent_node_id=parent_node_id,
                    level=level,
                    node_query=node_query,
                )

                sources, warning = await _search_web(node_query, max_results=config.max_results_per_query)
                if warning:
                    output.warnings.append(warning)

                for source in sources:
                    output.sources.append(source)
                    store.add_source(run_id=run_id, node_id=node_id, source=source)

                findings = _derive_findings(sources)
                for finding in findings:
                    output.findings.append(finding)
                    store.add_finding(run_id=run_id, node_id=node_id, finding=finding)

                if level >= config.depth:
                    return node_id, level, []

                follow_ups = _derive_followups(base_query=node_query, sources=sources, breadth=config.breadth)
                return node_id, level, follow_ups

        results = await asyncio.gather(*(process(item) for item in current_level))

        for node_id, level, follow_ups in results:
            if node_id < 0:
                continue
            next_level = level + 1
            for follow_up in follow_ups:
                normalized = follow_up.casefold()
                if normalized in seen_queries:
                    continue
                seen_queries.add(normalized)
                queue.append((node_id, next_level, follow_up))

    return output


async def _search_web(query: str, *, max_results: int) -> tuple[list[SourceRecord], str | None]:
    try:
        from bub_search.router import run_search
        from bub_search.settings import SearchSettings
    except Exception:
        return [], "web search unavailable: install/enable bub-search"

    try:
        report = await run_search(query=query, max_results=max_results, settings=SearchSettings())
    except Exception as exc:
        return [], f"web search error: {exc!s}"

    sources: list[SourceRecord] = []
    for item in report.aggregated:
        provider = ",".join(item.sources) if item.sources else "web"
        sources.append(
            SourceRecord(
                source_type="web",
                provider=provider,
                title=item.title,
                url=item.url,
                snippet=item.snippet,
                score=float(len(item.sources)),
            )
        )

    return sources, None


def _derive_followups(*, base_query: str, sources: list[SourceRecord], breadth: int) -> list[str]:
    follow_ups: list[str] = []
    for source in sources:
        aspect = _compact_aspect(source.title)
        if not aspect:
            continue
        follow_ups.append(f"{base_query} {aspect}")
        if len(follow_ups) >= max(1, breadth):
            break

    if not follow_ups:
        follow_ups.append(f"{base_query} latest developments")

    return _dedupe_keep_order(follow_ups)[: max(1, breadth)]


def _derive_findings(sources: list[SourceRecord]) -> list[FindingRecord]:
    findings: list[FindingRecord] = []
    for source in sources[:8]:
        snippet = source.snippet.strip()
        if not snippet:
            continue
        claim = _trim_text(snippet, 220)
        findings.append(FindingRecord(claim=claim, confidence=_confidence_from_score(source.score)))
    return findings


def _compact_aspect(title: str) -> str:
    tokens = re.findall(r"[\w\u4e00-\u9fff]+", title)
    if not tokens:
        return ""
    return " ".join(tokens[:8])


def _dedupe_keep_order(items: list[str]) -> list[str]:
    seen: set[str] = set()
    ordered: list[str] = []
    for item in items:
        key = item.casefold().strip()
        if not key or key in seen:
            continue
        seen.add(key)
        ordered.append(item)
    return ordered


def _trim_text(text: str, limit: int) -> str:
    compact = " ".join(text.split())
    if len(compact) <= limit:
        return compact
    return compact[: limit - 3] + "..."


def _confidence_from_score(score: float) -> float:
    if score >= 4:
        return 0.85
    if score >= 2:
        return 0.72
    return 0.6
