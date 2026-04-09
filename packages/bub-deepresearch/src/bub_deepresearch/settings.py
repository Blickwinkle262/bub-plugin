from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass
from pathlib import Path

from bub_deepresearch.models import ResearchMode

VALID_MODES: set[str] = {"auto", "local", "web", "hybrid"}
CONFIG_RELATIVE_PATH = Path(".bub/deepresearch.toml")


@dataclass(frozen=True)
class SettingsOverrides:
    mode: str | None = None
    depth: int | None = None
    breadth: int | None = None
    concurrency: int | None = None
    kb_path: str | None = None


@dataclass(frozen=True)
class DeepResearchSettings:
    kb_path: str = "knowledge-base"
    mode: ResearchMode = "auto"
    web_depth: int = 2
    web_breadth: int = 4
    web_concurrency: int = 3
    max_results_per_query: int = 6
    db_path: str = "deepresearch/deepresearch.sqlite3"

    @classmethod
    def load(
        cls,
        workspace: Path,
        *,
        overrides: SettingsOverrides | None = None,
    ) -> "DeepResearchSettings":
        config_path = workspace / CONFIG_RELATIVE_PATH
        payload: dict[str, object] = {}
        if config_path.exists():
            payload = _read_toml(config_path)

        kb_path = _read_nested_str(payload, "kb", "path") or cls.kb_path
        mode = (_read_nested_str(payload, "search", "mode") or cls.mode).strip().casefold()
        web_depth = _read_nested_int(payload, "search", "web_depth") or cls.web_depth
        web_breadth = _read_nested_int(payload, "search", "web_breadth") or cls.web_breadth
        web_concurrency = _read_nested_int(payload, "search", "web_concurrency") or cls.web_concurrency
        max_results_per_query = (
            _read_nested_int(payload, "search", "max_results_per_query") or cls.max_results_per_query
        )
        db_path = _read_nested_str(payload, "storage", "db_path") or cls.db_path

        env_mode = os.getenv("BUB_DEEPRESEARCH_MODE")
        env_depth = os.getenv("BUB_DEEPRESEARCH_WEB_DEPTH")
        env_breadth = os.getenv("BUB_DEEPRESEARCH_WEB_BREADTH")
        env_concurrency = os.getenv("BUB_DEEPRESEARCH_WEB_CONCURRENCY")
        env_kb_path = os.getenv("BUB_DEEPRESEARCH_KB_PATH")
        env_db_path = os.getenv("BUB_DEEPRESEARCH_DB_PATH")
        env_max_results = os.getenv("BUB_DEEPRESEARCH_MAX_RESULTS_PER_QUERY")

        if env_mode:
            mode = env_mode.strip().casefold()
        if env_depth and env_depth.isdigit():
            web_depth = int(env_depth)
        if env_breadth and env_breadth.isdigit():
            web_breadth = int(env_breadth)
        if env_concurrency and env_concurrency.isdigit():
            web_concurrency = int(env_concurrency)
        if env_max_results and env_max_results.isdigit():
            max_results_per_query = int(env_max_results)
        if env_kb_path:
            kb_path = env_kb_path.strip()
        if env_db_path:
            db_path = env_db_path.strip()

        if overrides is not None:
            if overrides.mode:
                mode = overrides.mode.strip().casefold()
            if overrides.depth is not None:
                web_depth = overrides.depth
            if overrides.breadth is not None:
                web_breadth = overrides.breadth
            if overrides.concurrency is not None:
                web_concurrency = overrides.concurrency
            if overrides.kb_path:
                kb_path = overrides.kb_path.strip()

        normalized_mode = mode if mode in VALID_MODES else "auto"

        return cls(
            kb_path=kb_path or cls.kb_path,
            mode=normalized_mode,  # type: ignore[arg-type]
            web_depth=max(1, web_depth),
            web_breadth=max(1, web_breadth),
            web_concurrency=max(1, web_concurrency),
            max_results_per_query=max(1, max_results_per_query),
            db_path=db_path or cls.db_path,
        )

    def kb_abs_path(self, workspace: Path) -> Path:
        return resolve_workspace_relative_path(workspace, self.kb_path)

    def db_abs_path(self, workspace: Path) -> Path:
        return resolve_workspace_relative_path(workspace, self.db_path)

    def to_toml_text(self) -> str:
        return "\n".join(
            [
                "[kb]",
                f'path = "{self.kb_path}"',
                "",
                "[search]",
                f'mode = "{self.mode}"',
                f"web_depth = {self.web_depth}",
                f"web_breadth = {self.web_breadth}",
                f"web_concurrency = {self.web_concurrency}",
                f"max_results_per_query = {self.max_results_per_query}",
                "",
                "[storage]",
                f'db_path = "{self.db_path}"',
                "",
            ]
        )


def save_workspace_settings(workspace: Path, settings: DeepResearchSettings) -> Path:
    target = workspace / CONFIG_RELATIVE_PATH
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(settings.to_toml_text(), encoding="utf-8")
    return target


def resolve_workspace_relative_path(workspace: Path, raw_path: str) -> Path:
    workspace_abs = workspace.resolve()
    candidate = (workspace_abs / raw_path).resolve()
    try:
        candidate.relative_to(workspace_abs)
    except ValueError as exc:
        raise ValueError(f"path must stay inside workspace: {raw_path}") from exc
    return candidate


def _read_toml(path: Path) -> dict[str, object]:
    try:
        return tomllib.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _read_nested_str(payload: dict[str, object], section: str, key: str) -> str | None:
    section_data = payload.get(section)
    if not isinstance(section_data, dict):
        return None
    value = section_data.get(key)
    return value if isinstance(value, str) else None


def _read_nested_int(payload: dict[str, object], section: str, key: str) -> int | None:
    section_data = payload.get(section)
    if not isinstance(section_data, dict):
        return None
    value = section_data.get(key)
    return value if isinstance(value, int) else None
