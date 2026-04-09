from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

ProviderName = Literal["exa", "tavily", "google", "ollama"]

SUPPORTED_PROVIDERS: tuple[ProviderName, ...] = ("exa", "tavily", "google", "ollama")
PROVIDER_PRIORITY: tuple[ProviderName, ...] = ("exa", "tavily", "google", "ollama")


@dataclass(frozen=True)
class SearchHit:
    provider: ProviderName
    title: str
    url: str
    snippet: str

    def to_dict(self) -> dict[str, str]:
        return {
            "provider": self.provider,
            "title": self.title,
            "url": self.url,
            "snippet": self.snippet,
        }


@dataclass(frozen=True)
class SearchWarning:
    provider: str
    message: str

    def to_dict(self) -> dict[str, str]:
        return {"provider": self.provider, "message": self.message}


@dataclass
class AggregatedHit:
    title: str
    url: str
    snippet: str
    sources: list[ProviderName]

    def to_dict(self) -> dict[str, object]:
        return {
            "title": self.title,
            "url": self.url,
            "snippet": self.snippet,
            "sources": list(self.sources),
        }


@dataclass
class SearchReport:
    query: str
    max_results: int
    search_option: str
    providers_requested: list[ProviderName] = field(default_factory=list)
    providers_used: list[ProviderName] = field(default_factory=list)
    warnings: list[SearchWarning] = field(default_factory=list)
    results: dict[ProviderName, list[SearchHit]] = field(default_factory=dict)
    aggregated: list[AggregatedHit] = field(default_factory=list)
    summary_status: str = "disabled"
    summary_model: str | None = None
    summary_text: str = ""
    summary_keywords: list[str] = field(default_factory=list)
    summary_error: str | None = None
    persistence_run_id: int | None = None
    persistence_db_path: str | None = None

    def to_dict(self) -> dict[str, object]:
        return {
            "query": self.query,
            "max_results": self.max_results,
            "search_option": self.search_option,
            "providers_requested": list(self.providers_requested),
            "providers_used": list(self.providers_used),
            "warnings": [warning.to_dict() for warning in self.warnings],
            "results": {
                provider: [item.to_dict() for item in items]
                for provider, items in self.results.items()
            },
            "aggregated": [item.to_dict() for item in self.aggregated],
            "summary": {
                "status": self.summary_status,
                "model": self.summary_model,
                "text": self.summary_text,
                "keywords": list(self.summary_keywords),
                "error": self.summary_error,
            },
            "persistence": {
                "run_id": self.persistence_run_id,
                "db_path": self.persistence_db_path,
            },
        }
