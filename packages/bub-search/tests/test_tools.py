from __future__ import annotations

import asyncio

from republic import ToolContext

import bub_search.tools as tools_module
from bub_search.models import SearchHit, SearchReport
from bub_search.persistence import PersistenceResult
from bub_search.summarize import SummaryResult


def _sample_report() -> SearchReport:
    return SearchReport(
        query="q",
        max_results=5,
        search_option="exa",
        providers_requested=["exa"],
        providers_used=["exa"],
        results={
            "exa": [
                SearchHit(provider="exa", title="A", url="https://exa/a", snippet="snippet A"),
                SearchHit(provider="exa", title="B", url="https://exa/b", snippet="snippet B"),
            ]
        },
    )


def test_web_search_uses_summary_text_when_summarize_succeeds(monkeypatch) -> None:
    async def fake_run_search(*, query, max_results, search_option, settings):
        return _sample_report()

    async def fake_summarize(report, settings):
        return SummaryResult(status="ok", text="short summary", keywords=["k1", "k2"], model="sum-model")

    def fake_persist(report, *, settings, session_id):
        return PersistenceResult(run_id=11, db_path="/tmp/search.sqlite3")

    monkeypatch.setattr(tools_module, "run_search", fake_run_search)
    monkeypatch.setattr(tools_module, "summarize_search_report", fake_summarize)
    monkeypatch.setattr(tools_module, "persist_search_report", fake_persist)

    context = ToolContext(tape="tape", run_id="run", state={"session_id": "telegram:1"})
    output = asyncio.run(tools_module.web_search.handler("q", None, None, context=context))

    assert "summary: short summary" in output
    assert "keywords: k1, k2" in output
    assert "run_id: 11" in output
    assert "## exa" in output


def test_web_search_falls_back_to_full_text_when_summarize_fails(monkeypatch) -> None:
    async def fake_run_search(*, query, max_results, search_option, settings):
        return _sample_report()

    async def fake_summarize(report, settings):
        return SummaryResult(status="timeout", text="", keywords=[], model="sum-model", error="timeout")

    def fake_persist(report, *, settings, session_id):
        return PersistenceResult(run_id=12, db_path="/tmp/search.sqlite3")

    monkeypatch.setattr(tools_module, "run_search", fake_run_search)
    monkeypatch.setattr(tools_module, "summarize_search_report", fake_summarize)
    monkeypatch.setattr(tools_module, "persist_search_report", fake_persist)

    context = ToolContext(tape="tape", run_id="run", state={"session_id": "telegram:1"})
    output = asyncio.run(tools_module.web_search.handler("q", None, None, context=context))

    assert "query: q" in output
    assert "search_option: exa" in output
    assert "## exa" in output
    assert "snippet A" in output

