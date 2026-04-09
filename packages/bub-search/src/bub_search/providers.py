from __future__ import annotations

import json
from typing import Any

import aiohttp

from bub_search.models import ProviderName, SearchHit
from bub_search.settings import SearchSettings

WEB_USER_AGENT = "bub-search/1.0"


class ProviderSearchError(RuntimeError):
    pass


def _trim_snippet(value: object, limit: int = 320) -> str:
    text = str(value or "").strip()
    if len(text) <= limit:
        return text
    return text[: limit - 3] + "..."


def _as_title(value: object) -> str:
    text = str(value or "").strip()
    return text or "(untitled)"


async def _request_json(
    session: aiohttp.ClientSession,
    method: str,
    url: str,
    *,
    headers: dict[str, str] | None = None,
    params: dict[str, Any] | None = None,
    payload: dict[str, Any] | None = None,
) -> dict[str, Any]:
    try:
        async with session.request(method, url, headers=headers, params=params, json=payload) as response:
            body = await response.text()
            if response.status >= 400:
                snippet = _trim_snippet(body, limit=280)
                raise ProviderSearchError(f"HTTP {response.status}: {snippet}")
    except aiohttp.ClientError as exc:
        raise ProviderSearchError(f"HTTP error: {exc!s}") from exc

    try:
        parsed = json.loads(body)
    except json.JSONDecodeError as exc:
        raise ProviderSearchError(f"invalid JSON response: {exc!s}") from exc

    if not isinstance(parsed, dict):
        raise ProviderSearchError("invalid response payload: expected object")
    return parsed


def _collect_hits(
    provider: ProviderName,
    rows: object,
    *,
    title_key: str,
    url_key: str,
    snippet_keys: tuple[str, ...],
    max_results: int,
) -> list[SearchHit]:
    if not isinstance(rows, list):
        return []

    hits: list[SearchHit] = []
    for item in rows:
        if not isinstance(item, dict):
            continue

        url = str(item.get(url_key) or "").strip()
        if not url:
            continue

        snippet = ""
        for key in snippet_keys:
            if item.get(key):
                snippet = _trim_snippet(item.get(key))
                break

        hits.append(
            SearchHit(
                provider=provider,
                title=_as_title(item.get(title_key)),
                url=url,
                snippet=snippet,
            )
        )
        if len(hits) >= max_results:
            break

    return hits


async def search_exa(
    session: aiohttp.ClientSession,
    *,
    settings: SearchSettings,
    query: str,
    max_results: int,
) -> list[SearchHit]:
    endpoint = settings.exa_api_base.rstrip("/") + "/search"
    payload = {"query": query, "numResults": max_results}
    headers = {
        "Content-Type": "application/json",
        "x-api-key": settings.exa_api_key or "",
        "User-Agent": WEB_USER_AGENT,
    }
    data = await _request_json(session, "POST", endpoint, headers=headers, payload=payload)
    return _collect_hits(
        "exa",
        data.get("results"),
        title_key="title",
        url_key="url",
        snippet_keys=("text", "snippet", "highlights"),
        max_results=max_results,
    )


async def search_tavily(
    session: aiohttp.ClientSession,
    *,
    settings: SearchSettings,
    query: str,
    max_results: int,
) -> list[SearchHit]:
    endpoint = settings.tavily_api_base.rstrip("/") + "/search"
    payload = {
        "api_key": settings.tavily_api_key,
        "query": query,
        "max_results": max_results,
    }
    headers = {
        "Content-Type": "application/json",
        "User-Agent": WEB_USER_AGENT,
    }
    data = await _request_json(session, "POST", endpoint, headers=headers, payload=payload)
    return _collect_hits(
        "tavily",
        data.get("results"),
        title_key="title",
        url_key="url",
        snippet_keys=("content", "snippet", "raw_content"),
        max_results=max_results,
    )


async def search_google(
    session: aiohttp.ClientSession,
    *,
    settings: SearchSettings,
    query: str,
    max_results: int,
) -> list[SearchHit]:
    params = {
        "key": settings.google_api_key,
        "cx": settings.google_engine_id,
        "q": query,
        "num": min(max_results, 10),
    }
    headers = {"User-Agent": WEB_USER_AGENT}
    data = await _request_json(session, "GET", settings.google_api_base, headers=headers, params=params)
    return _collect_hits(
        "google",
        data.get("items"),
        title_key="title",
        url_key="link",
        snippet_keys=("snippet",),
        max_results=max_results,
    )


async def search_ollama(
    session: aiohttp.ClientSession,
    *,
    settings: SearchSettings,
    query: str,
    max_results: int,
) -> list[SearchHit]:
    endpoint = settings.ollama_api_base.rstrip("/") + "/web_search"
    payload = {"query": query, "max_results": max_results}
    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {settings.ollama_api_key}",
        "User-Agent": WEB_USER_AGENT,
    }
    data = await _request_json(session, "POST", endpoint, headers=headers, payload=payload)
    return _collect_hits(
        "ollama",
        data.get("results"),
        title_key="title",
        url_key="url",
        snippet_keys=("content", "snippet", "text"),
        max_results=max_results,
    )


async def run_provider_search(
    session: aiohttp.ClientSession,
    *,
    provider: ProviderName,
    settings: SearchSettings,
    query: str,
    max_results: int,
) -> list[SearchHit]:
    match provider:
        case "exa":
            return await search_exa(session, settings=settings, query=query, max_results=max_results)
        case "tavily":
            return await search_tavily(session, settings=settings, query=query, max_results=max_results)
        case "google":
            return await search_google(session, settings=settings, query=query, max_results=max_results)
        case "ollama":
            return await search_ollama(session, settings=settings, query=query, max_results=max_results)

