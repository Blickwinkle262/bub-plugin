from __future__ import annotations

import asyncio
import json
from dataclasses import dataclass, field
from typing import Any

import aiohttp

from bub_search.models import SearchReport
from bub_search.settings import SearchSettings


@dataclass(frozen=True)
class SummaryResult:
    status: str
    text: str = ""
    keywords: list[str] = field(default_factory=list)
    model: str | None = None
    error: str | None = None


async def summarize_search_report(report: SearchReport, settings: SearchSettings) -> SummaryResult:
    ready, reason = settings.summarize_ready()
    if not ready:
        return SummaryResult(status="disabled", error=reason)

    if not settings.summarize_api_key or not settings.summarize_model:
        return SummaryResult(status="disabled", error="missing summarize configuration")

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

    endpoint = settings.summarize_api_base.rstrip("/") + "/chat/completions"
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

    request_payload = {
        "model": settings.summarize_model,
        "messages": messages,
        "max_tokens": settings.summarize_max_tokens,
        "temperature": 0,
    }
    headers = {
        "Authorization": f"Bearer {settings.summarize_api_key}",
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
                        model=settings.summarize_model,
                        error=f"HTTP {response.status}: {snippet}",
                    )
    except TimeoutError:
        return SummaryResult(status="timeout", model=settings.summarize_model, error="summarize request timed out")
    except asyncio.TimeoutError:
        return SummaryResult(status="timeout", model=settings.summarize_model, error="summarize request timed out")
    except aiohttp.ClientError as exc:
        return SummaryResult(status="error", model=settings.summarize_model, error=f"HTTP error: {exc!s}")

    try:
        parsed = json.loads(body)
    except json.JSONDecodeError as exc:
        return SummaryResult(
            status="error",
            model=settings.summarize_model,
            error=f"invalid summarize response JSON: {exc!s}",
        )

    text = _extract_completion_text(parsed)
    if not text:
        return SummaryResult(status="error", model=settings.summarize_model, error="empty summarize response")

    if settings.summarize_require_json:
        data = _coerce_json_payload(text)
        if data is None:
            return SummaryResult(
                status="error",
                model=settings.summarize_model,
                error="summarize response is not valid JSON",
            )
        summary = str(data.get("summary") or "").strip()
        keywords = _normalize_keywords(data.get("keywords"))
        if summary:
            return SummaryResult(status="ok", text=summary, keywords=keywords, model=settings.summarize_model)
        return SummaryResult(
            status="error",
            model=settings.summarize_model,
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
                model=settings.summarize_model,
            )

    return SummaryResult(status="ok", text=text.strip(), model=settings.summarize_model)


def apply_summary_result(report: SearchReport, result: SummaryResult) -> None:
    report.summary_status = result.status
    report.summary_model = result.model
    report.summary_text = result.text
    report.summary_keywords = list(result.keywords)
    report.summary_error = result.error


def _extract_completion_text(payload: dict[str, Any]) -> str:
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

