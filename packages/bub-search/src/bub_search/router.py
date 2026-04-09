from __future__ import annotations

import asyncio
import json
from dataclasses import dataclass
from typing import Iterable

import aiohttp

from bub_search.models import (
    PROVIDER_PRIORITY,
    SUPPORTED_PROVIDERS,
    AggregatedHit,
    ProviderName,
    SearchHit,
    SearchReport,
    SearchWarning,
)
from bub_search.providers import ProviderSearchError, run_provider_search
from bub_search.settings import SearchSettings


@dataclass(frozen=True)
class ProviderSelection:
    mode: str
    providers_requested: list[ProviderName]
    providers_selected: list[ProviderName]
    warnings: list[SearchWarning]


def parse_search_option(raw_option: str | None, default_option: str) -> list[str]:
    raw = (raw_option or default_option or "auto").strip().casefold()
    if not raw:
        return ["auto"]
    tokens = [token.strip().casefold() for token in raw.split(",") if token.strip()]
    return tokens or ["auto"]


def _validate_tokens(tokens: list[str]) -> None:
    allowed = set(SUPPORTED_PROVIDERS) | {"auto", "all"}
    unknown = [token for token in tokens if token not in allowed]
    if unknown:
        joined = ", ".join(sorted(set(unknown)))
        raise ValueError(f"unknown search provider(s): {joined}")
    if "all" in tokens and len(tokens) > 1:
        raise ValueError("search_option 'all' cannot be combined with other options")
    if "auto" in tokens and len(tokens) > 1:
        raise ValueError("search_option 'auto' cannot be combined with other options")


def resolve_provider_selection(tokens: list[str], settings: SearchSettings) -> ProviderSelection:
    _validate_tokens(tokens)

    if tokens == ["all"]:
        requested = list(SUPPORTED_PROVIDERS)
        mode = "all"
    elif tokens == ["auto"]:
        requested = list(PROVIDER_PRIORITY)
        mode = "auto"
    else:
        requested = [provider for provider in tokens if provider in SUPPORTED_PROVIDERS]
        mode = "list"

    selected: list[ProviderName] = []
    warnings: list[SearchWarning] = []
    for provider in requested:
        ready, reason = settings.provider_ready(provider)
        if ready:
            selected.append(provider)
        elif reason:
            warnings.append(SearchWarning(provider=provider, message=reason))

    if mode == "auto" and selected:
        if settings.parallel_if_multikey and len(selected) >= settings.min_parallel_providers:
            return ProviderSelection(
                mode="auto_parallel",
                providers_requested=requested,
                providers_selected=selected,
                warnings=warnings,
            )
        return ProviderSelection(
            mode=mode,
            providers_requested=requested,
            providers_selected=[selected[0]],
            warnings=warnings,
        )

    return ProviderSelection(
        mode=mode,
        providers_requested=requested,
        providers_selected=selected,
        warnings=warnings,
    )


def _normalize_url(url: str) -> str:
    return url.rstrip("/").casefold()


def aggregate_hits(results: dict[ProviderName, list[SearchHit]]) -> list[AggregatedHit]:
    indexed: dict[str, AggregatedHit] = {}
    ordered_keys: list[str] = []
    for provider in SUPPORTED_PROVIDERS:
        for hit in results.get(provider, []):
            key = _normalize_url(hit.url) if hit.url else hit.title.casefold()
            if key not in indexed:
                ordered_keys.append(key)
                indexed[key] = AggregatedHit(
                    title=hit.title,
                    url=hit.url,
                    snippet=hit.snippet,
                    sources=[hit.provider],
                )
                continue
            entry = indexed[key]
            if hit.provider not in entry.sources:
                entry.sources.append(hit.provider)
            if not entry.snippet and hit.snippet:
                entry.snippet = hit.snippet

    return [indexed[key] for key in ordered_keys]


async def run_search(
    *,
    query: str,
    max_results: int | None = None,
    search_option: str | None = None,
    settings: SearchSettings | None = None,
) -> SearchReport:
    text = query.strip()
    if not text:
        raise ValueError("query cannot be empty")

    runtime_settings = settings or SearchSettings()
    limit = max_results if max_results is not None else runtime_settings.max_results
    if limit <= 0:
        raise ValueError("max_results must be > 0")

    tokens = parse_search_option(search_option, runtime_settings.option)
    selection = resolve_provider_selection(tokens, runtime_settings)
    option_label = ",".join(tokens)
    report = SearchReport(
        query=text,
        max_results=limit,
        search_option=option_label,
        providers_requested=selection.providers_requested,
        providers_used=selection.providers_selected,
        warnings=list(selection.warnings),
    )

    if not selection.providers_selected:
        report.warnings.append(
            SearchWarning(
                provider="router",
                message="no configured providers available; run web.search.providers for details",
            )
        )
        return report

    timeout = aiohttp.ClientTimeout(total=runtime_settings.timeout_seconds)
    async with aiohttp.ClientSession(timeout=timeout) as session:
        tasks = [
            run_provider_search(
                session,
                provider=provider,
                settings=runtime_settings,
                query=text,
                max_results=limit,
            )
            for provider in selection.providers_selected
        ]
        task_results = await asyncio.gather(*tasks, return_exceptions=True)

    for provider, result in zip(selection.providers_selected, task_results, strict=True):
        if isinstance(result, Exception):
            message = str(result) or "provider execution failed"
            if isinstance(result, ProviderSearchError):
                report.warnings.append(SearchWarning(provider=provider, message=message))
            else:
                report.warnings.append(SearchWarning(provider=provider, message=f"unexpected error: {message}"))
            continue
        report.results[provider] = result

    report.aggregated = aggregate_hits(report.results)
    return report


def _render_hits(provider: ProviderName, hits: Iterable[SearchHit]) -> list[str]:
    lines = [f"## {provider}"]
    items = list(hits)
    if not items:
        lines.append("(no results)")
        return lines

    for idx, hit in enumerate(items, start=1):
        lines.append(f"{idx}. {hit.title}")
        lines.append(f"   {hit.url}")
        if hit.snippet:
            lines.append(f"   {hit.snippet}")
    return lines


def render_search_text(report: SearchReport) -> str:
    lines = [
        f"query: {report.query}",
        f"search_option: {report.search_option}",
        f"providers_requested: {','.join(report.providers_requested) if report.providers_requested else '-'}",
        f"providers_used: {','.join(report.providers_used) if report.providers_used else '-'}",
    ]

    if report.warnings:
        lines.append("warnings:")
        for warning in report.warnings:
            lines.append(f"- [{warning.provider}] {warning.message}")

    for provider in report.providers_used:
        lines.append("")
        lines.extend(_render_hits(provider, report.results.get(provider, [])))

    if report.aggregated:
        lines.append("")
        lines.append("## aggregated")
        for idx, item in enumerate(report.aggregated, start=1):
            lines.append(f"{idx}. {item.title}")
            lines.append(f"   {item.url}")
            lines.append(f"   sources: {', '.join(item.sources)}")
            if item.snippet:
                lines.append(f"   {item.snippet}")

    return "\n".join(lines)


def render_summary_text(report: SearchReport) -> str:
    lines = [
        f"query: {report.query}",
        f"search_option: {report.search_option}",
        f"providers_used: {','.join(report.providers_used) if report.providers_used else '-'}",
        f"summary: {report.summary_text.strip()}",
    ]
    if report.summary_keywords:
        lines.append(f"keywords: {', '.join(report.summary_keywords)}")

    if report.persistence_run_id is not None:
        lines.append(f"run_id: {report.persistence_run_id}")

    for provider in report.providers_used:
        lines.append("")
        lines.append(f"## {provider}")
        hits = report.results.get(provider, [])
        if hits:
            for idx, hit in enumerate(hits[:5], start=1):
                lines.append(f"{idx}. {hit.title}")
                lines.append(f"   {hit.url}")
            continue

        error = _provider_error(report, provider)
        if error:
            lines.append(f"error: {error}")

    return "\n".join(lines)


def render_search_json(report: SearchReport) -> str:
    return json.dumps(report.to_dict(), ensure_ascii=False, indent=2)


def render_providers_status(settings: SearchSettings) -> str:
    lines = [
        f"default_option: {settings.option}",
        f"parallel_if_multikey: {str(settings.parallel_if_multikey).lower()}",
        f"min_parallel_providers: {settings.min_parallel_providers}",
    ]
    for provider in SUPPORTED_PROVIDERS:
        ready, reason = settings.provider_ready(provider)
        if ready:
            lines.append(f"- {provider}: configured")
        else:
            lines.append(f"- {provider}: {reason}")
    return "\n".join(lines)


def build_search_trace(report: SearchReport) -> dict[str, object]:
    total_hits = sum(len(items) for items in report.results.values())
    top_items = report.aggregated[:5]
    provider_top: dict[str, list[dict[str, str]]] = {}
    for provider in report.providers_used:
        provider_top[provider] = [
            {
                "title": item.title,
                "url": item.url,
                "snippet": item.snippet,
            }
            for item in report.results.get(provider, [])[:5]
        ]

    provider_errors: dict[str, str] = {}
    for warning in report.warnings:
        provider = warning.provider
        if provider in provider_errors:
            provider_errors[provider] = f"{provider_errors[provider]} | {warning.message}"
            continue
        provider_errors[provider] = warning.message

    return {
        "query": report.query,
        "providers": list(report.providers_used),
        "total_hits": total_hits,
        "dedup_hits": len(report.aggregated),
        "summary_status": report.summary_status,
        "summary_text": report.summary_text,
        "summary_keywords": list(report.summary_keywords),
        "summary_error": report.summary_error,
        "summary_model": report.summary_model,
        "persistence_run_id": report.persistence_run_id,
        "provider_top": provider_top,
        "provider_errors": provider_errors,
        "top": [
            {
                "title": item.title,
                "url": item.url,
                "snippet": item.snippet,
                "sources": list(item.sources),
            }
            for item in top_items
        ],
        "warnings": [f"[{warning.provider}] {warning.message}" for warning in report.warnings],
    }


def _provider_error(report: SearchReport, provider: ProviderName) -> str:
    messages = [warning.message for warning in report.warnings if warning.provider == provider]
    return " | ".join(messages)
