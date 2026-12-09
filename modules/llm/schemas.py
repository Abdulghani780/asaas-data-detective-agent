"""Pydantic schemas for the LLM provider API boundary."""

from __future__ import annotations

from pydantic import BaseModel, Field


class LLMConnectRequest(BaseModel):
    base_url: str = Field(min_length=7, max_length=500)
    api_key: str = Field(default="", max_length=500)
    preferred_model: str | None = None


class LLMSelectModelRequest(BaseModel):
    model_name: str = Field(min_length=1, max_length=200)


class LLMStatusResponse(BaseModel):
    connected: bool
    base_url: str
    active_model: str
    models: list[str] = Field(default_factory=list)
