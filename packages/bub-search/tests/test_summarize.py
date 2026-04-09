from __future__ import annotations

from types import SimpleNamespace

import bub_search.summarize as summarize_module
from bub_search.settings import SearchSettings


def test_resolve_runtime_config_falls_back_to_bub_defaults(monkeypatch) -> None:
    monkeypatch.setattr(
        summarize_module,
        "_load_agent_settings",
        lambda: SimpleNamespace(
            model="openai:gpt-4o-mini",
            api_key="fallback-key",
            api_base="https://fallback.example/v1",
            api_format="messages",
        ),
    )

    settings = SearchSettings(
        summarize_enabled=True,
        summarize_api_key=None,
        summarize_model=None,
        summarize_api_base=None,
    )

    runtime = summarize_module._resolve_runtime_config(settings)

    assert runtime is not None
    assert runtime.model == "openai:gpt-4o-mini"
    assert runtime.api_key == "fallback-key"
    assert runtime.api_base == "https://fallback.example/v1"
    assert runtime.api_format == "messages"


def test_extract_completion_text_supports_responses_format() -> None:
    payload = {
        "output": [
            {
                "content": [
                    {"type": "output_text", "text": "summary from responses"},
                ]
            }
        ]
    }

    text = summarize_module._extract_completion_text(payload, api_format="responses")

    assert text == "summary from responses"
