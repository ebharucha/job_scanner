"""Environment-driven configuration."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    search_provider: str = "auto"
    tavily_api_key: str = ""
    serper_api_key: str = ""
    brave_api_key: str = ""
    greenhouse_companies: str = ""
    lever_companies: str = ""

    llm_base_url: str = "https://api.openai.com/v1"
    llm_model: str = "gpt-5.6-luna"
    llm_api_key: str = ""
    llm_timeout_seconds: int = 120

    search_timeout_seconds: int = 20
    max_results_per_query: int = 10
    max_postings_to_verify: int = 60

    database_path: str = "./data/internships.db"
    app_host: str = "127.0.0.1"
    app_port: int = 8000

    @property
    def db_path(self) -> Path:
        path = Path(self.database_path)
        if not path.is_absolute():
            path = Path.cwd() / path
        return path

    @property
    def chat_completions_url(self) -> str:
        base = self.llm_base_url.rstrip("/")
        if base.endswith("/chat/completions"):
            return base
        return f"{base}/chat/completions"

    @property
    def enabled_providers(self) -> list[str]:
        requested = self.search_provider.strip().lower()
        available = {
            "tavily": bool(self.tavily_api_key.strip()),
            "serper": bool(self.serper_api_key.strip()),
            "brave": bool(self.brave_api_key.strip()),
            "boards": bool(
                self.greenhouse_companies.strip() or self.lever_companies.strip()
            ),
        }
        if requested == "auto":
            return [name for name, ok in available.items() if ok]
        if requested in available:
            return [requested] if available[requested] else []
        return []


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
