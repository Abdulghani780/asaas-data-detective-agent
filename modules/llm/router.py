"""Thin FastAPI router for LLM provider connection endpoints.

The provider runtime state is owned by the shared ``LLMClient`` instance held
by the detective agent, so each request resolves the service around
``detective_service.agent.llm``. This keeps ``/llm/connect`` and
``/llm/select-model`` affecting the same client the agent uses for chat.
"""

from __future__ import annotations

from fastapi import APIRouter

from modules.detective.service import detective_service
from modules.llm.schemas import (
    LLMConnectRequest,
    LLMSelectModelRequest,
    LLMStatusResponse,
)
from modules.llm.service import LLMService

router = APIRouter(prefix="/api/v1/llm", tags=["LLM Provider"])


def _llm_service() -> LLMService:
    return LLMService(detective_service.agent.llm)


@router.get("/status", response_model=LLMStatusResponse)
async def get_llm_status() -> LLMStatusResponse:
    return LLMStatusResponse(**_llm_service().get_status())


@router.post("/connect", response_model=LLMStatusResponse)
async def connect_llm(req: LLMConnectRequest) -> LLMStatusResponse:
    res = await _llm_service().connect(
        base_url=req.base_url,
        api_key=req.api_key,
        preferred_model=req.preferred_model,
    )
    return LLMStatusResponse(**res)


@router.post("/select-model", response_model=LLMStatusResponse)
async def select_llm_model(req: LLMSelectModelRequest) -> LLMStatusResponse:
    return LLMStatusResponse(**_llm_service().select_model(req.model_name))
