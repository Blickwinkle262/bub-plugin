# bub-plugin

Plugin workspace for the `bub` ecosystem.

Repository: `https://github.com/Blickwinkle262/bub-plugin`

## Packages

| Package                                | Bub Plugin Entry Point | Description                                                             |
| -------------------------------------- | ---------------------- | ----------------------------------------------------------------------- |
| `packages/bub-search`                  | `search`               | Provides unified web search tools: `web.search`, `web.search.json`.    |
| `packages/bub-schedule-sqlite`         | `schedule-sqlite`      | Provides SQLite-backed scheduling channel/tools powered by APScheduler. |
| `packages/bub-deepresearch`            | `deepresearch`         | Provides auto deep research with workspace KB fallback and SQLite audit. |

## Prerequisites

- Python 3.12+
- `uv` (recommended)

## Usage

Install an individual package from git subdirectory:

```bash
uv pip install "git+https://github.com/Blickwinkle262/bub-plugin.git#subdirectory=packages/<package-name>"
```

Examples:

```bash
uv pip install "git+https://github.com/Blickwinkle262/bub-plugin.git#subdirectory=packages/bub-search"
uv pip install "git+https://github.com/Blickwinkle262/bub-plugin.git#subdirectory=packages/bub-schedule-sqlite"
uv pip install "git+https://github.com/Blickwinkle262/bub-plugin.git#subdirectory=packages/bub-deepresearch"
```

## Development Setup

Install all workspace dependencies:

```bash
uv sync
```
