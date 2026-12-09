"""Service layer for LLM provider connection management.

Wraps the shared ``LLMClient`` and translates provider/transport failures
into domain errors. HTTP status mapping happens in the router layer via the
exception handlers registered in ``main.py``.
"""

from __future__ import annotations

import logging
from typing import Any

import httpx

from modules.llm.client import LLMClient

logger = logging.getLogger(__name__)


class LLMServiceError(Exception):
    """Base domain error for LLM provider operations."""

    status_code = 400

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


class LLMProviderRejectedError(LLMServiceError):
    """The provider rejected the connection request (bad URL or key)."""


class LLMProviderUnreachableError(LLMServiceError):
    """The provider could not be reached at all."""

    status_code = 502


class LLMService:
    """Business rules for connecting to and selecting LLM provider models."""

    def __init__(self, client: LLMClient | None = None) -> None:
        self.client = client or LLMClient()

    def get_status(self) -> dict[str, Any]:
        return self.client.get_status()

    async def connect(
        self,
        base_url: str,
        api_key: str = "",
        preferred_model: str | None = None,
    ) -> dict[str, Any]:
        try:
            result = await self.client.connect_and_list_models(
                base_url=base_url,
                api_key=api_key,
                preferred_model=preferred_model,
            )
        except httpx.HTTPStatusError as exc:
            raise LLMProviderRejectedError(
                "رفض المزوّد الاتصال. تحقّق من الرابط ومفتاح API."
            ) from exc
        except httpx.HTTPError as exc:
            raise LLMProviderUnreachableError(
                "تعذر الوصول إلى خادم مزوّد النماذج. تحقّق من الرابط وحاول مرة أخرى."
            ) from exc
        except ValueError as exc:
            raise LLMServiceError(str(exc)) from exc
        logger.info("LLM provider connection established via service")
        return result

    def select_model(self, model_name: str) -> dict[str, Any]:
        try:
            return self.client.select_model(model_name)
        except ValueError as exc:
            raise LLMServiceError(str(exc)) from exc
