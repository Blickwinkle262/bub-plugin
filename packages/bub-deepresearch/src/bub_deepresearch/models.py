from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

ResearchMode = Literal["auto", "local", "web", "hybrid"]
ResolvedMode = Literal["local", "web", "hybrid"]
RunStatus = Literal["running", "completed", "failed"]
SourceType = Literal["local", "web"]


@dataclass(frozen=True)
class SourceRecord:
    source_type: SourceType
    provider: str
    title: str
    url: str = ""
    file_path: str = ""
    snippet: str = ""
    score: float = 0.0

    def to_dict(self) -> dict[str, object]:
        return {
            "source_type": self.source_type,
            "provider": self.provider,
            "title": self.title,
            "url": self.url,
            "file_path": self.file_path,
            "snippet": self.snippet,
            "score": self.score,
        }


@dataclass(frozen=True)
class FindingRecord:
    claim: str
    confidence: float = 0.5

    def to_dict(self) -> dict[str, object]:
        return {
            "claim": self.claim,
            "confidence": self.confidence,
        }


@dataclass
class DeepResearchExecution:
    run_id: int
    query: str
    mode: ResolvedMode
    fallback_reason: str | None
    report: str
    sources: list[SourceRecord] = field(default_factory=list)
    findings: list[FindingRecord] = field(default_factory=list)


@dataclass(frozen=True)
class ModeResolution:
    mode: ResolvedMode
    fallback_reason: str | None
