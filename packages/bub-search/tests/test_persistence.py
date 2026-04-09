from __future__ import annotations

import json
import sqlite3

from bub_search.models import SearchHit, SearchReport, SearchWarning
from bub_search.persistence import persist_search_report
from bub_search.settings import SearchSettings


def test_persist_search_report_writes_run_hits_and_warnings(tmp_path) -> None:
    db_path = tmp_path / "search.sqlite3"
    settings = SearchSettings(
        persistence_enabled=True,
        persistence_db_path=str(db_path),
        summarize_enabled=False,
    )
    report = SearchReport(
        query="deep research",
        max_results=5,
        search_option="exa,tavily",
        providers_requested=["exa", "tavily"],
        providers_used=["exa", "tavily"],
        results={
            "exa": [
                SearchHit(provider="exa", title="A", url="https://exa/a", snippet="sa"),
                SearchHit(provider="exa", title="B", url="https://exa/b", snippet="sb"),
            ],
            "tavily": [
                SearchHit(provider="tavily", title="C", url="https://tavily/c", snippet="sc"),
            ],
        },
        warnings=[SearchWarning(provider="tavily", message="rate limited")],
    )
    report.summary_status = "ok"
    report.summary_model = "gpt-test"
    report.summary_text = "summary"
    report.summary_keywords = ["k1", "k2"]

    persisted = persist_search_report(report, settings=settings, session_id="telegram:42")

    assert persisted.error is None
    assert persisted.run_id is not None
    assert persisted.db_path == str(db_path)

    with sqlite3.connect(db_path) as connection:
        run = connection.execute(
            "SELECT session_id, query, summary_status, summary_model, summary_keywords FROM search_runs WHERE id = ?",
            (persisted.run_id,),
        ).fetchone()
        assert run is not None
        assert run[0] == "telegram:42"
        assert run[1] == "deep research"
        assert run[2] == "ok"
        assert run[3] == "gpt-test"
        assert json.loads(run[4]) == ["k1", "k2"]

        hit_count = connection.execute(
            "SELECT COUNT(1) FROM search_hits WHERE run_id = ?",
            (persisted.run_id,),
        ).fetchone()
        assert hit_count is not None
        assert hit_count[0] == 3

        warning_count = connection.execute(
            "SELECT COUNT(1) FROM search_warnings WHERE run_id = ?",
            (persisted.run_id,),
        ).fetchone()
        assert warning_count is not None
        assert warning_count[0] == 1

