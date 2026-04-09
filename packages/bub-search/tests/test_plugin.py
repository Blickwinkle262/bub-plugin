from __future__ import annotations

from bub_search.plugin import SearchPlugin


def test_render_outbound_returns_empty_without_traces() -> None:
    plugin = SearchPlugin()
    result = plugin.render_outbound(
        message={"channel": "telegram", "chat_id": "42"},
        session_id="telegram:42",
        state={},
        model_output="ok",
    )
    assert result == []


def test_render_outbound_emits_summary_and_clears_state() -> None:
    plugin = SearchPlugin()
    state = {
        "_search_traces": [
            {
                "query": "latest ai safety",
                "providers": ["exa", "tavily", "ollama"],
                "total_hits": 9,
                "dedup_hits": 6,
                "provider_top": {
                    "exa": [
                        {
                            "title": "AI Safety Report",
                            "url": "https://example.com/ai-safety",
                            "snippet": "A survey of recent developments.",
                        },
                        {
                            "title": "Safety Signals",
                            "url": "https://example.com/safety-signals",
                            "snippet": "Signal quality",
                        },
                        {
                            "title": "Alignment Notes",
                            "url": "https://example.com/alignment-notes",
                            "snippet": "Alignment notes",
                        },
                        {
                            "title": "Guardrails Paper",
                            "url": "https://example.com/guardrails",
                            "snippet": "Guardrails",
                        },
                        {
                            "title": "Incident Retrospective",
                            "url": "https://example.com/incident-retro",
                            "snippet": "Retrospective",
                        },
                        {
                            "title": "Should Not Appear",
                            "url": "https://example.com/overflow",
                            "snippet": "overflow",
                        }
                    ],
                    "tavily": [],
                    "ollama": [
                        {
                            "title": "Ollama Safety Digest",
                            "url": "https://example.com/ollama-safety",
                            "snippet": "Digest from ollama provider.",
                        },
                        {
                            "title": "Risk Controls Overview",
                            "url": "https://example.com/risk-controls",
                            "snippet": "Risk control checklist.",
                        },
                    ],
                },
                "provider_errors": {"tavily": "timeout"},
                "summary_status": "ok",
                "summary_text": "Most sources focus on operational guardrails and incident handling.",
                "summary_keywords": ["guardrails", "incident response", "alignment"],
                "persistence_run_id": 42,
                "top": [
                    {
                        "title": "AI Safety Report",
                        "url": "https://example.com/ai-safety",
                        "snippet": "A survey of recent developments.",
                        "sources": ["exa", "tavily"],
                    }
                ],
                "warnings": ["[tavily] timeout"],
            }
        ]
    }
    outbounds = plugin.render_outbound(
        message={"channel": "telegram", "chat_id": "42"},
        session_id="telegram:42",
        state=state,
        model_output="ok",
    )

    assert len(outbounds) == 1
    content = outbounds[0].content
    assert "[search.summary]" in content
    assert "providers=exa,tavily,ollama" in content
    assert "exa: 1. AI Safety Report" in content
    assert "5. Incident Retrospective" in content
    assert "Should Not Appear" not in content
    assert "tavily: error: timeout" in content
    assert "ollama: 1. Ollama Safety Digest | 2. Risk Controls Overview" in content
    assert "summary: Most sources focus on operational guardrails" in content
    assert "keywords: guardrails, incident response, alignment" in content
    assert "run_id: 42" in content
    assert state["_search_traces"] == []


def test_render_outbound_uses_legacy_warning_and_top_fields() -> None:
    plugin = SearchPlugin()
    state = {
        "_search_traces": [
            {
                "query": "legacy trace",
                "providers": ["exa", "tavily"],
                "total_hits": 1,
                "dedup_hits": 1,
                "top": [
                    {
                        "title": "Legacy Exa Row",
                        "url": "https://example.com/legacy",
                        "snippet": "legacy snippet",
                        "sources": ["exa"],
                    }
                ],
                "warnings": ["[tavily] timeout"],
            }
        ]
    }

    outbounds = plugin.render_outbound(
        message={"channel": "telegram", "chat_id": "42"},
        session_id="telegram:42",
        state=state,
        model_output="ok",
    )

    content = outbounds[0].content
    assert "exa: 1. Legacy Exa Row" in content
    assert "tavily: error: timeout" in content
