"""Clean Architecture Ports (abstract interfaces) for Data Detective."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Protocol, TypeVar

from pydantic import BaseModel

T = TypeVar("T", bound=BaseModel)


class LLMProviderPort(Protocol):
    """Port for OpenAI-compatible LLM providers."""

    def is_configured(self, override_api_key: str | None = None) -> bool: ...

    def get_status(self) -> dict[str, Any]: ...

    async def connect_and_list_models(
        self,
        base_url: str,
        api_key: str = "",
        preferred_model: str | None = None,
    ) -> dict[str, Any]: ...

    def select_model(self, model_name: str) -> dict[str, Any]: ...

    async def structured(
        self,
        messages: list[dict[str, str]],
        schema: type[T],
        *,
        prompt_version: str,
        tier: str = "fast",
        max_tokens: int = 300,
        temperature: float = 0.0,
        model: str | None = None,
        api_key: str | None = None,
        base_url: str | None = None,
        **options: Any,
    ) -> T: ...

    async def chat_completion(
        self,
        messages: list[dict[str, str]],
        model: str | None = None,
        api_key: str | None = None,
        base_url: str | None = None,
        temperature: float = 0.2,
        prompt_version: str | None = None,
        max_tokens: int | None = None,
        **options: Any,
    ) -> dict[str, Any]: ...


class ReportExporterPort(Protocol):
    """Port for exporting datasets into branded report files."""

    def export_report(self, dataset_path: str, export_dir: Path, session_id: str, fmt: str) -> Path: ...
