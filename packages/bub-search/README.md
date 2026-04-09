# bub-search

Unified multi-provider web search tools for `bub`.

## What It Provides

- `web.search`: human-readable multi-provider search output
- `web.search.json`: structured JSON search output
- `web.search.providers`: provider configuration diagnostics

Providers supported:

- Exa
- Tavily
- Google Custom Search
- Ollama Web Search

## Installation

```bash
uv pip install "git+https://github.com/Blickwinkle262/bub-plugin.git#subdirectory=packages/bub-search"
```

For local editable development:

```bash
uv pip install -e /absolute/path/to/bub-plugin/packages/bub-search
```

## Environment Variables

All env variables use `BUB_SEARCH_` prefix.

### Routing

- `BUB_SEARCH_OPTION` (default: `auto`)
  - `auto`: pick first configured provider by priority (`exa > tavily > google > ollama`)
  - `all`: run all configured providers
  - comma-separated list: e.g. `exa,tavily,google`
- `BUB_SEARCH_MAX_RESULTS` (default: `5`)
- `BUB_SEARCH_TIMEOUT_SECONDS` (default: `20`)

### Provider Credentials

- `BUB_SEARCH_EXA_API_KEY`
- `BUB_SEARCH_TAVILY_API_KEY`
- `BUB_SEARCH_GOOGLE_API_KEY`
- `BUB_SEARCH_GOOGLE_ENGINE_ID`
- `BUB_SEARCH_OLLAMA_API_KEY`

### Provider API Base (Optional)

- `BUB_SEARCH_EXA_API_BASE` (default: `https://api.exa.ai`)
- `BUB_SEARCH_TAVILY_API_BASE` (default: `https://api.tavily.com`)
- `BUB_SEARCH_GOOGLE_API_BASE` (default: `https://www.googleapis.com/customsearch/v1`)
- `BUB_SEARCH_OLLAMA_API_BASE` (default: `https://ollama.com/api`)

### Summarize (Optional but Recommended)

- `BUB_SEARCH_SUMMARIZE_ENABLED` (default: `true`)
- `BUB_SEARCH_SUMMARIZE_API_KEY`
- `BUB_SEARCH_SUMMARIZE_MODEL`
- `BUB_SEARCH_SUMMARIZE_API_BASE` (optional)
- `BUB_SEARCH_SUMMARIZE_TIMEOUT_SECONDS` (default: `20`)
- `BUB_SEARCH_SUMMARIZE_MAX_TOKENS` (default: `600`)
- `BUB_SEARCH_SUMMARIZE_REQUIRE_JSON` (default: `false`)

If summarize-specific variables are omitted, `bub-search` falls back to Bub runtime defaults:

- `BUB_MODEL`
- `BUB_API_KEY`
- `BUB_API_BASE`
- `BUB_API_FORMAT` (`completion` | `messages` | `responses`)

When both summarize-specific and Bub-default values are set, summarize-specific values take precedence.

When summarize succeeds, `web.search` returns a concise summary output.
When summarize fails or times out, `web.search` falls back to full search text output.

### Persistence (SQLite)

- `BUB_SEARCH_PERSISTENCE_ENABLED` (default: `true`)
- `BUB_SEARCH_PERSISTENCE_DB_PATH` (default: `search/search.sqlite3`)

Each search run stores session/query metadata, per-provider hits, warnings, and summarize fields for audit/review.

## Tool Signatures

```text
web.search(query: str, max_results: int | None = None, search_option: str | None = None) -> str
web.search.json(query: str, max_results: int | None = None, search_option: str | None = None) -> str
web.search.providers() -> str
```

## `search_option` Examples

```bash
# default route from env
,web.search query="agent benchmark"

# query all configured providers
,web.search query="deep research workflow" search_option=all

# explicit multi-provider order
,web.search query="rust async framework" search_option=google,exa
```

`all` and explicit list modes output results grouped by provider and an aggregated deduplicated section.
