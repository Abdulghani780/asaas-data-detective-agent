"""Application settings loaded from environment variables."""

from functools import lru_cache
from typing import Any

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_name: str = "ASAAS Data Detective Agent"
    app_version: str = "1.0.0"
    database_path: str = "data/app.db"
    upload_dir: str = "data/uploads"
    export_dir: str = "data/exports"
    app_allowed_hosts: list[str] = ["127.0.0.1", "localhost", "::1", "testserver"]

    # LLM Provider settings (OpenRouter / OpenAI-compatible)
    llm_base_url: str = "https://openrouter.ai/api/v1"
    llm_api_key: str = ""
    llm_model_fast: str = "openrouter/free"
    llm_timeout_seconds: float = 45.0  # whole-call deadline for the fast tier
    llm_max_tokens: int = 1200         # hard cap on max_tokens for every call

    # Model tiers (ASAAS AI): fast = anything a user waits on, heavy = background work.
    # llm_models is a JSON list, e.g. LLM_MODELS='["provider/fast", "provider/fallback"]'.
    llm_models: list[str] = []
    # Provider options applied to every fast-tier call. Reasoning is off by default
    # for OpenRouter; set LLM_FAST_OPTIONS='{}' for providers that reject the field.
    llm_fast_options: dict[str, Any] = {"reasoning": {"effort": "none"}}
    llm_heavy_models: list[str] = []   # empty: heavy tier reuses the fast models
    llm_heavy_options: dict[str, Any] = {}
    # Provider-wide options merged into every request last (privacy flags etc.).
    # OpenRouter data collection is denied automatically; set {} for providers
    # that reject unknown top-level fields.
    llm_extra_body: dict[str, Any] = {}

    # Sandbox limits
    sandbox_timeout_seconds: float = 10.0
    max_history_messages: int = 20


@lru_cache
def get_settings() -> Settings:
    return Settings()
