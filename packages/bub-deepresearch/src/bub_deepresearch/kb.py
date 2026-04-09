from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from bub_deepresearch.models import SourceRecord

SUPPORTED_EXTENSIONS = {
    ".txt",
    ".md",
    ".rst",
    ".json",
    ".yaml",
    ".yml",
    ".csv",
    ".log",
    ".py",
    ".js",
    ".ts",
    ".html",
    ".htm",
    ".xml",
}

MAX_SCAN_FILES = 300
MAX_FILE_BYTES = 200_000


@dataclass(frozen=True)
class KBStatus:
    exists: bool
    is_dir: bool
    non_empty: bool
    file_count: int
    supported_file_count: int


def inspect_kb_directory(path: Path) -> KBStatus:
    if not path.exists():
        return KBStatus(exists=False, is_dir=False, non_empty=False, file_count=0, supported_file_count=0)
    if not path.is_dir():
        return KBStatus(exists=True, is_dir=False, non_empty=False, file_count=0, supported_file_count=0)

    file_count = 0
    supported = 0
    for item in path.rglob("*"):
        if not item.is_file():
            continue
        file_count += 1
        if item.suffix.casefold() in SUPPORTED_EXTENSIONS:
            supported += 1

    return KBStatus(
        exists=True,
        is_dir=True,
        non_empty=file_count > 0,
        file_count=file_count,
        supported_file_count=supported,
    )


def search_local_kb(query: str, kb_path: Path, *, max_results: int) -> list[SourceRecord]:
    ranked: list[tuple[float, SourceRecord]] = []
    files_scanned = 0
    for file_path in kb_path.rglob("*"):
        if files_scanned >= MAX_SCAN_FILES:
            break
        if not file_path.is_file():
            continue
        if file_path.suffix.casefold() not in SUPPORTED_EXTENSIONS:
            continue
        files_scanned += 1
        text = _read_text_file(file_path)
        if not text:
            continue

        score, snippet = _score_text_against_query(query, text)
        if score <= 0:
            continue

        ranked.append(
            (
                score,
                SourceRecord(
                    source_type="local",
                    provider="workspace-kb",
                    title=file_path.name,
                    file_path=str(file_path),
                    snippet=snippet,
                    score=score,
                ),
            )
        )

    ranked.sort(key=lambda item: item[0], reverse=True)
    return [item[1] for item in ranked[:max(1, max_results)]]


def _read_text_file(path: Path) -> str:
    try:
        raw = path.read_bytes()[:MAX_FILE_BYTES]
    except Exception:
        return ""
    return raw.decode("utf-8", errors="ignore")


def _score_text_against_query(query: str, text: str) -> tuple[float, str]:
    text_lower = text.casefold()
    terms = _tokenize(query)
    if not terms:
        terms = [query.casefold().strip()]

    total = 0.0
    first_match = -1
    for term in terms:
        if not term:
            continue
        count = text_lower.count(term)
        if count <= 0:
            continue
        total += float(count)
        match_index = text_lower.find(term)
        if first_match < 0 or (match_index >= 0 and match_index < first_match):
            first_match = match_index

    if total <= 0:
        return 0.0, ""

    snippet = _extract_snippet(text, first_match)
    return total, snippet


def _tokenize(text: str) -> list[str]:
    return [token for token in re.findall(r"[\w\u4e00-\u9fff]+", text.casefold()) if len(token) >= 2]


def _extract_snippet(text: str, match_index: int, radius: int = 180) -> str:
    if match_index < 0:
        return _normalize_ws(text[: radius * 2])
    start = max(0, match_index - radius)
    end = min(len(text), match_index + radius)
    return _normalize_ws(text[start:end])


def _normalize_ws(text: str) -> str:
    return " ".join(text.split())
