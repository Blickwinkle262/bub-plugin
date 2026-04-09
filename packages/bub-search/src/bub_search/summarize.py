from __future__ import annotations

import asyncio
import json
from dataclasses import dataclass, field
from typing import Any

import aiohttp
from bub.builtin.settings import AgentSettings

from bub_search.models import SearchReport
from bub_search.settings import DEFAULT_SUMMARIZE_API_BASE, SearchSettings


@dataclass(frozen=True)
class SummaryResult:
    status: str
    text: str = ""
    keywords: list[str] = field(default_factory=list)
    model: str | None = None
    error: str | None = None


@dataclass(frozen=True)
class SummaryRuntimeConfig:
    api_key: str
    api_base: str
    model: str
    api_format: str


async def summarize_search_report(report: SearchReport, settings: SearchSettings) -> SummaryResult:
    ready, reason = settings.summarize_ready()
    if not ready:
        return SummaryResult(status="disabled", error=reason)

    runtime = _resolve_runtime_config(settings)
    if runtime is None:
        return SummaryResult(
            status="disabled",
            error=(
                "missing summarize configuration: set BUB_SEARCH_SUMMARIZE_* "
                "or fallback BUB_MODEL/BUB_API_KEY/BUB_API_BASE"
            ),
        )

    payload = {
        "query": report.query,
        "providers": report.providers_used,
        "warnings": [warning.to_dict() for warning in report.warnings],
        "results": {
            provider: [item.to_dict() for item in rows]
            for provider, rows in report.results.items()
        },
        "aggregated": [item.to_dict() for item in report.aggregated],
    }

    endpoint = _build_endpoint(runtime)
    messages = [
        {
            "role": "system",
            "content": (
                "You summarize search results for downstream LLM usage. "
                "Keep concise and factual."
            ),
        },
        {
            "role": "user",
            "content": (
                "Summarize this search result set and extract keywords. "
                "Return JSON with fields: summary (string), keywords (string[]).\n\n"
                f"{json.dumps(payload, ensure_ascii=False)}"
            ),
        },
    ]

    request_payload = _build_request_payload(runtime=runtime, messages=messages, max_tokens=settings.summarize_max_tokens)
    headers = {
        "Authorization": f"Bearer {runtime.api_key}",
        "Content-Type": "application/json",
    }

    timeout = aiohttp.ClientTimeout(total=settings.summarize_timeout_seconds)
    try:
        async with aiohttp.ClientSession(timeout=timeout) as session:
            async with session.post(endpoint, headers=headers, json=request_payload) as response:
                body = await response.text()
                if response.status >= 400:
                    snippet = body.strip()[:280]
                    return SummaryResult(
                        status="error",
                        model=runtime.model,
                        error=f"HTTP {response.status}: {snippet}",
                    )
    except TimeoutError:
        return SummaryResult(status="timeout", model=runtime.model, error="summarize request timed out")
    except asyncio.TimeoutError:
        return SummaryResult(status="timeout", model=runtime.model, error="summarize request timed out")
    except aiohttp.ClientError as exc:
        return SummaryResult(status="error", model=runtime.model, error=f"HTTP error: {exc!s}")

    try:
        parsed = json.loads(body)
    except json.JSONDecodeError as exc:
        return SummaryResult(
            status="error",
            model=runtime.model,
            error=f"invalid summarize response JSON: {exc!s}",
        )

    text = _extract_completion_text(parsed, api_format=runtime.api_format)
    if not text:
        return SummaryResult(status="error", model=runtime.model, error="empty summarize response")

    if settings.summarize_require_json:
        data = _coerce_json_payload(text)
        if data is None:
            return SummaryResult(
                status="error",
                model=runtime.model,
                error="summarize response is not valid JSON",
            )
        summary = str(data.get("summary") or "").strip()
        keywords = _normalize_keywords(data.get("keywords"))
        if summary:
            return SummaryResult(status="ok", text=summary, keywords=keywords, model=runtime.model)
        return SummaryResult(
            status="error",
            model=runtime.model,
            error="summarize JSON does not contain 'summary'",
        )

    data = _coerce_json_payload(text)
    if isinstance(data, dict):
        summary = str(data.get("summary") or "").strip()
        if summary:
            return SummaryResult(
                status="ok",
                text=summary,
                keywords=_normalize_keywords(data.get("keywords")),
                model=runtime.model,
            )

    return SummaryResult(status="ok", text=text.strip(), model=runtime.model)


def apply_summary_result(report: SearchReport, result: SummaryResult) -> None:
    report.summary_status = result.status
    report.summary_model = result.model
    report.summary_text = result.text
    report.summary_keywords = list(result.keywords)
    report.summary_error = result.error


def _extract_completion_text(payload: dict[str, Any], *, api_format: str) -> str:
    if api_format == "completion":
        return _extract_text_from_completions(payload)
    if api_format == "responses":
        return _extract_text_from_responses(payload)
    return _extract_text_from_messages(payload)


def _extract_text_from_messages(payload: dict[str, Any]) -> str:
    choices = payload.get("choices")
    if not isinstance(choices, list) or not choices:
        return ""
    first = choices[0]
    if not isinstance(first, dict):
        return ""
    message = first.get("message")
    if not isinstance(message, dict):
        return ""
    content = message.get("content")
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        blocks: list[str] = []
        for item in content:
            if not isinstance(item, dict):
                continue
            text = item.get("text")
            if isinstance(text, str):
                blocks.append(text)
        return "\n".join(blocks)
    return ""


def _extract_text_from_completions(payload: dict[str, Any]) -> str:
    choices = payload.get("choices")
    if not isinstance(choices, list) or not choices:
        return ""
    first = choices[0]
    if not isinstance(first, dict):
        return ""
    text = first.get("text")
    if isinstance(text, str):
        return text
    return ""


def _extract_text_from_responses(payload: dict[str, Any]) -> str:
    output_text = payload.get("output_text")
    if isinstance(output_text, str) and output_text.strip():
        return output_text

    output = payload.get("output")
    if not isinstance(output, list):
        return ""

    chunks: list[str] = []
    for block in output:
        if not isinstance(block, dict):
            continue
        content = block.get("content")
        if not isinstance(content, list):
            continue
        for item in content:
            if not isinstance(item, dict):
                continue
            text = item.get("text")
            if isinstance(text, str) and text:
                chunks.append(text)
    return "\n".join(chunks)


def _resolve_runtime_config(settings: SearchSettings) -> SummaryRuntimeConfig | None:
    base_settings = _load_agent_settings()
    model = (settings.summarize_model or base_settings.model or "").strip()
    if not model:
        return None

    api_key = (settings.summarize_api_key or _resolve_provider_value(base_settings.api_key, model) or "").strip()
    if not api_key:
        return None

    api_base = (
        (settings.summarize_api_base or "").strip()
        or _resolve_provider_value(base_settings.api_base, model)
        or DEFAULT_SUMMARIZE_API_BASE
    )
    api_format = str(getattr(base_settings, "api_format", "messages") or "messages").strip().casefold()
    if api_format not in {"completion", "responses", "messages"}:
        api_format = "messages"

    return SummaryRuntimeConfig(
        api_key=api_key,
        api_base=api_base,
        model=model,
        api_format=api_format,
    )


def _load_agent_settings() -> AgentSettings:
    from_env = getattr(AgentSettings, "from_env", None)
    if callable(from_env):
        return from_env()
    return AgentSettings()


def _resolve_provider_value(raw: str | dict[str, str] | None, model: str) -> str | None:
    if isinstance(raw, str):
        return raw
    if not isinstance(raw, dict):
        return None
    provider = _provider_from_model(model)
    if provider and provider in raw:
        return raw[provider]
    return None


def _provider_from_model(model: str) -> str:
    if ":" not in model:
        return ""
    return model.split(":", 1)[0].strip().lower()


def _build_endpoint(runtime: SummaryRuntimeConfig) -> str:
    base = runtime.api_base.rstrip("/")
    if runtime.api_format == "completion":
        return base + "/completions"
    if runtime.api_format == "responses":
        return base + "/responses"
    return base + "/chat/completions"


def _build_request_payload(*, runtime: SummaryRuntimeConfig, messages: list[dict[str, str]], max_tokens: int) -> dict[str, Any]:
    if runtime.api_format == "completion":
        prompt = "\n\n".join(str(item.get("content") or "") for item in messages)
        return {
            "model": runtime.model,
            "prompt": prompt,
            "max_tokens": max_tokens,
            "temperature": 0,
        }

    if runtime.api_format == "responses":
        response_messages = []
        for item in messages:
            response_messages.append(
                {
                    "role": item.get("role"),
                    "content": [
                        {
                            "type": "input_text",
                            "text": str(item.get("content") or ""),
                        }
                    ],
                }
            )
        return {
            "model": runtime.model,
            "input": response_messages,
            "max_output_tokens": max_tokens,
            "temperature": 0,
        }

    return {
        "model": runtime.model,
        "messages": messages,
        "max_tokens": max_tokens,
        "temperature": 0,
    }


def _coerce_json_payload(text: str) -> dict[str, Any] | None:
    raw = text.strip()
    if not raw:
        return None

    for candidate in (raw, _strip_code_fence(raw)):
        try:
            parsed = json.loads(candidate)
        except json.JSONDecodeError:
            continue
        if isinstance(parsed, dict):
            return parsed
    return None


def _strip_code_fence(text: str) -> str:
    stripped = text.strip()
    if not stripped.startswith("```"):
        return stripped
    lines = stripped.splitlines()
    if len(lines) >= 2 and lines[-1].strip().startswith("```"):
        return "\n".join(lines[1:-1]).strip()
    return stripped


def _normalize_keywords(value: object) -> list[str]:
    if not isinstance(value, list):
        return []
    keywords: list[str] = []
    for item in value:
        text = str(item or "").strip()
        if text:
            keywords.append(text)
    return keywords
