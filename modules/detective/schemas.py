"""Pydantic schemas for Data Detective API."""

from __future__ import annotations

from typing import Any
from pydantic import BaseModel, Field


class SessionCreateRequest(BaseModel):
    user_id: str = Field(default="anonymous", min_length=1, max_length=100)


class SessionResponse(BaseModel):
    id: str
    user_id: str
    dataset_name: str | None = None
    row_count: int = 0
    col_count: int = 0
    created_at: str


class UploadResponse(BaseModel):
    session_id: str
    dataset_name: str
    rows: int
    columns: int
    column_names: list[str]
    table_preview: list[dict[str, Any]] = Field(default_factory=list)


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=4000)
    model_name: str | None = None
    api_key: str | None = None


class CleanProposal(BaseModel):
    id: str
    title: str
    description: str


class ConfirmCleanRequest(BaseModel):
    proposal_id: str = Field(pattern=r"^[0-9a-f]{32}$")


class UndoResponse(BaseModel):
    success: bool
    message: str
    rows_restored: int
    table_preview: list[dict[str, Any]] = Field(default_factory=list)
