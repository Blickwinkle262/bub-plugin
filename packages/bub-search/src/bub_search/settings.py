from __future__ import annotations

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

from bub_search.models import ProviderName

DEFAULT_EXA_API_BASE = "https://api.exa.ai"
DEFAULT_TAVILY_API_BASE = "https://api.tavily.com"
DEFAULT_GOOGLE_API_BASE = "https://www.googleapis.com/customsearch/v1"
DEFAULT_OLLAMA_API_BASE = "https://ollama.com/api"
DEFAULT_SUMMARIZE_API_BASE = "https://api.openai.com/v1"


class SearchSettings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="BUB_SEARCH_", extra="ignore", env_file=".env")

    option: str = Field(default="auto")
    max_results: int = Field(default=5, ge=1, le=20)
    timeout_seconds: int = Field(default=20, ge=1, le=120)
    parallel_if_multikey: bool = Field(default=True)
    min_parallel_providers: int = Field(default=2, ge=1, le=4)

    summarize_enabled: bool = Field(default=True)
    summarize_api_key: str | None = None
    summarize_api_base: str = DEFAULT_SUMMARIZE_API_BASE
    summarize_model: str | None = None
    summarize_timeout_seconds: int = Field(default=20, ge=1, le=120)
    summarize_max_tokens: int = Field(default=600, ge=64, le=4096)
    summarize_require_json: bool = Field(default=False)

    persistence_enabled: bool = Field(default=True)
    persistence_db_path: str = Field(default="search/search.sqlite3")

    exa_api_key: str | None = None
    exa_api_base: str = DEFAULT_EXA_API_BASE

    tavily_api_key: str | None = None
    tavily_api_base: str = DEFAULT_TAVILY_API_BASE

    google_api_key: str | None = None
    google_engine_id: str | None = None
    google_api_base: str = DEFAULT_GOOGLE_API_BASE

    ollama_api_key: str | None = None
    ollama_api_base: str = DEFAULT_OLLAMA_API_BASE

    def provider_ready(self, provider: ProviderName) -> tuple[bool, str | None]:
        match provider:
            case "exa":
                if self.exa_api_key:
                    return True, None
                return False, "missing BUB_SEARCH_EXA_API_KEY"
            case "tavily":
                if self.tavily_api_key:
                    return True, None
                return False, "missing BUB_SEARCH_TAVILY_API_KEY"
            case "google":
                if not self.google_api_key and not self.google_engine_id:
                    return False, "missing BUB_SEARCH_GOOGLE_API_KEY and BUB_SEARCH_GOOGLE_ENGINE_ID"
                if not self.google_api_key:
                    return False, "missing BUB_SEARCH_GOOGLE_API_KEY"
                if not self.google_engine_id:
                    return False, "missing BUB_SEARCH_GOOGLE_ENGINE_ID"
                return True, None
            case "ollama":
                if self.ollama_api_key:
                    return True, None
                return False, "missing BUB_SEARCH_OLLAMA_API_KEY"

    def summarize_ready(self) -> tuple[bool, str | None]:
        if not self.summarize_enabled:
            return False, "disabled"
        if not self.summarize_api_key:
            return False, "missing BUB_SEARCH_SUMMARIZE_API_KEY"
        if not self.summarize_model:
            return False, "missing BUB_SEARCH_SUMMARIZE_MODEL"
        return True, None
