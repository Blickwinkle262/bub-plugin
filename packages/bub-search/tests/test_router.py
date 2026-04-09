from __future__ import annotations

import pytest

from bub_search.models import SearchHit, SearchReport, SearchWarning
from bub_search.router import build_search_trace, parse_search_option, resolve_provider_selection
from bub_search.settings import SearchSettings


def test_parse_search_option_keeps_comma_order() -> None:
    assert parse_search_option("google,exa,tavily", "auto") == ["google", "exa", "tavily"]


def test_parse_search_option_falls_back_to_default() -> None:
    assert parse_search_option(None, "all") == ["all"]


def test_resolve_auto_picks_first_configured_provider() -> None:
    settings = SearchSettings(
        option="auto",
        parallel_if_multikey=False,
        exa_api_key="exa-key",
        tavily_api_key="tavily-key",
    )

    selection = resolve_provider_selection(["auto"], settings)
    assert selection.providers_selected == ["exa"]


def test_resolve_auto_enables_parallel_for_multikey() -> None:
    settings = SearchSettings(
        option="auto",
        parallel_if_multikey=True,
        min_parallel_providers=2,
        exa_api_key="exa-key",
        tavily_api_key="tavily-key",
        ollama_api_key="ollama-key",
    )

    selection = resolve_provider_selection(["auto"], settings)
    assert selection.mode == "auto_parallel"
    assert selection.providers_selected == ["exa", "tavily", "ollama"]


def test_resolve_all_uses_all_configured_and_reports_missing() -> None:
    settings = SearchSettings(
        option="all",
        tavily_api_key="tavily-key",
        ollama_api_key="ollama-key",
    )

    selection = resolve_provider_selection(["all"], settings)
    assert selection.providers_selected == ["tavily", "ollama"]
    assert [item.provider for item in selection.warnings] == ["exa", "google"]


def test_resolve_rejects_all_combined_with_others() -> None:
    settings = SearchSettings(option="auto")
    with pytest.raises(ValueError, match="cannot be combined"):
        resolve_provider_selection(["all", "exa"], settings)


def test_resolve_rejects_unknown_provider() -> None:
    settings = SearchSettings(option="auto")
    with pytest.raises(ValueError, match="unknown search provider"):
        resolve_provider_selection(["bing"], settings)


def test_build_search_trace_keeps_provider_top_five() -> None:
    report = SearchReport(
        query="q",
        max_results=5,
        search_option="exa",
        providers_requested=["exa"],
        providers_used=["exa"],
        results={
            "exa": [
                SearchHit(provider="exa", title=f"title-{idx}", url=f"https://example.com/{idx}", snippet="")
                for idx in range(1, 7)
            ]
        },
    )
    report.summary_status = "ok"
    report.summary_text = "summary"
    report.summary_keywords = ["k1", "k2"]
    report.persistence_run_id = 9

    trace = build_search_trace(report)

    provider_top = trace["provider_top"]
    assert isinstance(provider_top, dict)
    exa_rows = provider_top["exa"]
    assert len(exa_rows) == 5
    assert exa_rows[0]["title"] == "title-1"
    assert exa_rows[-1]["title"] == "title-5"
    assert trace["summary_status"] == "ok"
    assert trace["summary_text"] == "summary"
    assert trace["summary_keywords"] == ["k1", "k2"]
    assert trace["persistence_run_id"] == 9


def test_build_search_trace_merges_provider_warnings() -> None:
    report = SearchReport(
        query="q",
        max_results=5,
        search_option="exa",
        providers_requested=["exa"],
        providers_used=["exa"],
        warnings=[
            SearchWarning(provider="exa", message="timeout"),
            SearchWarning(provider="exa", message="retry failed"),
        ],
    )
    trace = build_search_trace(report)
    errors = trace["provider_errors"]
    assert isinstance(errors, dict)
    assert errors["exa"] == "timeout | retry failed"
