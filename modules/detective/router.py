"""Thin FastAPI router for ASAAS Data Detective Agent.

HTTP concerns only: request validation, rate limiting, SSE framing, and file
upload reading. Business rules and persistence live in ``service.py`` /
``repository.py``; domain errors are rendered by the handlers in ``main.py``.
"""

from __future__ import annotations

import logging

from fastapi import APIRouter, File, HTTPException, Request, UploadFile, status
from fastapi.responses import FileResponse, StreamingResponse

from data_detective_agent import AgentResponse
from modules.assistant.service import AskResponse
from modules.detective.schemas import (
    ChatRequest,
    ConfirmCleanRequest,
    SessionCreateRequest,
    SessionResponse,
    UndoResponse,
    UploadResponse,
)
from modules.detective.service import MAX_UPLOAD_BYTES, DetectiveError, detective_service
from modules.llm.client import LLMError
from utils.rate_limit import RateLimiter
from utils.sse import SSE_HEADERS, sse

router = APIRouter(prefix="/api/v1/sessions", tags=["Data Detective Agent"])

# Kept as a module attribute so tests and callers can reach the shared service.
service = detective_service

logger = logging.getLogger(__name__)
chat_limiter = RateLimiter(limit=60, window_seconds=3600, message="بلغت حد طلبات المحادثة. حاول مرة أخرى لاحقًا.")
# Alias kept for tests that patch the sliding-window store directly.
chat_hits = chat_limiter.hits


def _check_chat_limit(request: Request) -> None:
    chat_limiter.check(request.client.host if request.client else "local")


def _sse(event: str, data: dict) -> str:
    return sse(event, data)


@router.post("", response_model=SessionResponse, status_code=status.HTTP_201_CREATED)
async def create_session(req: SessionCreateRequest) -> SessionResponse:
    row = await service.create_session(req.user_id)
    return SessionResponse(**row)


@router.post("/{session_id}/upload", response_model=UploadResponse)
async def upload_dataset(session_id: str, file: UploadFile = File(...)) -> UploadResponse:
    # Read at most one byte past the limit so oversized uploads are rejected
    # without buffering the whole file in memory.
    content = await file.read(MAX_UPLOAD_BYTES + 1)
    async with service.session_lock(session_id):
        res = await service.upload_dataset(session_id, file.filename or "dataset.csv", content)
    return UploadResponse(**res)


async def _run_chat(session_id: str, req: ChatRequest) -> AgentResponse:
    async with service.session_lock(session_id):
        return await service.chat(
            session_id=session_id,
            message=req.message,
            model_name=req.model_name,
            api_key=req.api_key,
        )


@router.post("/{session_id}/chat", response_model=AgentResponse)
async def chat_with_agent(session_id: str, req: ChatRequest, request: Request) -> AgentResponse:
    _check_chat_limit(request)
    try:
        return await _run_chat(session_id, req)
    except LLMError as exc:
        raise HTTPException(503, str(exc)) from exc


@router.post("/{session_id}/chat/stream", response_class=StreamingResponse)
async def stream_chat(session_id: str, req: ChatRequest, request: Request) -> StreamingResponse:
    await service.get_session(session_id)
    _check_chat_limit(request)

    async def events():
        yield _sse("status", {"text": "جارٍ تجهيز التحليل…"})
        try:
            result = await _run_chat(session_id, req)
            yield _sse("delta", {"text": result.reply})
            yield _sse("done", {
                "status": "answered" if result.verification.verified or result.proposal else "unverified",
                "attachments": [{"type": "analysis_result", "result": result.model_dump(mode="json")}],
                "sources": [],
            })
        except (DetectiveError, LLMError) as exc:
            yield _sse("error", {"message": str(exc), "retryable": True})
        except Exception as exc:
            logger.error("Analysis stream failed (%s)", type(exc).__name__)
            yield _sse("error", {"message": "تعذّر إكمال التحليل. حاول مرة أخرى.", "retryable": True})

    return StreamingResponse(events(), media_type="text/event-stream", headers=SSE_HEADERS)


# ---------------------------------------------------------------------------
# Assistant endpoints (LLM tool-calling conversation over the session dataset)
# ---------------------------------------------------------------------------


@router.post("/{session_id}/assistant", response_model=AskResponse)
async def assistant_chat(session_id: str, req: ChatRequest, request: Request) -> AskResponse:
    _check_chat_limit(request)
    try:
        async with service.session_lock(session_id):
            return await service.chat_assistant(
                session_id=session_id,
                message=req.message,
                model_name=req.model_name,
                api_key=req.api_key,
            )
    except LLMError as exc:
        raise HTTPException(503, str(exc)) from exc


@router.post("/{session_id}/assistant/stream")
async def assistant_stream(session_id: str, req: ChatRequest, request: Request) -> StreamingResponse:
    await service.get_session(session_id)
    _check_chat_limit(request)
    if not service.agent.llm.is_configured(req.api_key):
        raise HTTPException(503, "المزوّد غير متصل. اربط مزوّد نماذج من إعدادات المزود أولًا.")

    async def events():
        try:
            async with service.session_lock(session_id):
                async for event in service.assistant_events(
                    session_id=session_id,
                    message=req.message,
                    model_name=req.model_name,
                    api_key=req.api_key,
                ):
                    if event["type"] == "text":
                        yield _sse("delta", {"text": event["text"]})
                    elif event["type"] == "status":
                        yield _sse("status", {"text": event["text"]})
                    else:  # done: what the interface renders, not internal tool names
                        yield _sse("done", {key: event[key] for key in ("status", "attachments", "sources") if key in event})
        except LLMError as exc:
            yield _sse("error", {"message": str(exc), "retryable": True})
        except Exception as exc:
            logger.error("Assistant stream failed (%s)", type(exc).__name__)
            yield _sse("error", {"message": "تعذّر إكمال المحادثة. حاول مرة أخرى.", "retryable": True})

    return StreamingResponse(events(), media_type="text/event-stream", headers=SSE_HEADERS)


@router.post("/{session_id}/clean/confirm", response_model=AgentResponse)
async def confirm_clean(session_id: str, req: ConfirmCleanRequest) -> AgentResponse:
    async with service.session_lock(session_id):
        return await service.confirm_clean(session_id, req.proposal_id)


@router.post("/{session_id}/undo", response_model=UndoResponse)
async def undo_last_change(session_id: str) -> UndoResponse:
    async with service.session_lock(session_id):
        res = await service.undo(session_id)
    return UndoResponse(**res)


@router.get("/{session_id}/export/{fmt}")
async def export_session_file(session_id: str, fmt: str) -> FileResponse:
    async with service.session_lock(session_id):
        out_path = await service.export(session_id, fmt)
    return FileResponse(path=str(out_path), filename=out_path.name)
