# bub-deepresearch

Deep research plugin for the `bub` ecosystem.

## What It Provides

- Auto trigger when user input starts with `深度调研` or `deep research`
- Workspace-local knowledge base (KB) directory selection
- Automatic fallback to web tree search when KB is missing/empty
- Tree-based web research controls (`depth`, `breadth`, `concurrency`)
- SQLite audit trail for runs, nodes, sources, and findings
- CLI commands under `bub deepresearch ...`

## Installation

```bash
uv pip install "git+https://github.com/Blickwinkle262/bub-plugin.git#subdirectory=packages/bub-deepresearch"
```

For local editable development:

```bash
uv pip install -e /absolute/path/to/bub-plugin/packages/bub-deepresearch
```

## Workspace Config

File: `.bub/deepresearch.toml`

```toml
[kb]
path = "knowledge-base"

[search]
mode = "auto"                  # auto | local | web | hybrid
web_depth = 2
web_breadth = 4
web_concurrency = 3
max_results_per_query = 6

[storage]
db_path = "deepresearch/deepresearch.sqlite3"
```

## CLI

```bash
bub deepresearch kb set knowledge-base
bub deepresearch kb status
bub deepresearch run "深度调研：RAG 在客服中的落地"
bub deepresearch run "deep research: open-source agent benchmarks" --mode web --depth 3 --breadth 5 --concurrency 4
```

## Tool Signatures

```text
deepresearch.run(query: str, mode: str | None = None, depth: int | None = None, breadth: int | None = None, concurrency: int | None = None) -> str
deepresearch.kb.status() -> str
```
