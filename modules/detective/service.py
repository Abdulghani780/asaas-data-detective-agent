"""Service layer orchestrating sessions, uploads, agent turns, undo, and exports.

This layer owns business rules and raises domain errors (``DetectiveError``
subclasses). Routers translate nothing themselves — ``main.py`` registers a
global handler that renders every ``DetectiveError`` as
``{"message": ...}`` with its ``status_code``.
"""

from __future__ import annotations

import logging
import time
import uuid
from asyncio import Lock
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any
from weakref import WeakValueDictionary
from zipfile import BadZipFile

from starlette.concurrency import run_in_threadpool
from xlrd import XLRDError

from config import get_settings
from data_detective_agent import AgentResponse, DataDetectiveAgent
from modules.assistant.service import AskRequest, AskResponse, AssistantService
from modules.detective.assistant_tools import DatasetContext, build_tools, needs_lookup
from modules.detective.repository import DetectiveRepository
from modules.detective.schemas import CleanProposal
from modules.llm.client import LLMError, UNAVAILABLE
from modules.llm.prompts import load_prompt
from modules.tools.data_engine import explore_data, load_df, save_df
from modules.tools.report_exporter import export_report

logger = logging.getLogger(__name__)

MAX_UPLOAD_BYTES = 25 * 1024 * 1024
ASSISTANT_PROMPTS = Path(__file__).parents[2] / "prompts"
ASSISTANT_HISTORY = 8
NO_DATASET_REPLY = "يرجى رفع ملف بيانات (CSV أو Excel) أولاً لأتمكن من فحصه وتحليله بدقة."


class DetectiveError(Exception):
    """Base domain error for detective operations; carries an HTTP status."""

    status_code = 400

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


class SessionNotFoundError(DetectiveError):
    status_code = 404


class InvalidUploadError(DetectiveError):
    """Unsupported file extension or malformed upload metadata."""


class UploadTooLargeError(DetectiveError):
    status_code = 413


class UnreadableDatasetError(DetectiveError):
    status_code = 422


class StaleCleanProposalError(DetectiveError):
    status_code = 409


class CleanVerificationError(DetectiveError):
    status_code = 409


class SnapshotNotFoundError(DetectiveError):
    status_code = 404


class ExportDatasetMissingError(DetectiveError):
    status_code = 404


class UnsupportedExportFormatError(DetectiveError):
    pass


def _validate_upload(content: bytes, suffix: str, dest_path: Path) -> dict[str, Any]:
    dest_path.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=dest_path.parent) as stage:
        candidate = Path(stage) / ("dataset" + suffix)
        candidate.write_bytes(content)
        if suffix == ".xls":
            converted = candidate.with_suffix(".xlsx")
            save_df(load_df(candidate), converted)
            candidate = converted
        info = explore_data(str(candidate))
        candidate.replace(dest_path)
    return info


class DetectiveService:
    def __init__(self) -> None:
        self.settings = get_settings()
        self.agent = DataDetectiveAgent()
        self._session_locks: WeakValueDictionary[str, Lock] = WeakValueDictionary()

    def session_lock(self, session_id: str) -> Lock:
        return self._session_locks.setdefault(session_id, Lock())

    async def create_session(self, user_id: str) -> dict[str, Any]:
        session_id = uuid.uuid4().hex
        row = await DetectiveRepository.create_session(session_id, user_id)
        logger.info("Session created id=%s user_id=%s", session_id, user_id)
        return row

    async def get_session(self, session_id: str) -> dict[str, Any]:
        sess = await DetectiveRepository.get_session(session_id)
        if not sess:
            raise SessionNotFoundError("الجلسة غير موجودة.")
        return sess

    async def upload_dataset(self, session_id: str, filename: str, content: bytes) -> dict[str, Any]:
        await self.get_session(session_id)
        safe_name = Path((filename or "dataset.csv").replace("\\", "/")).name
        ext = Path(safe_name).suffix.lower()
        if ext not in {".csv", ".xlsx", ".xls"}:
            raise InvalidUploadError("صيغة الملف غير مدعومة. يرجى رفع ملف CSV أو Excel.")
        if len(content) > MAX_UPLOAD_BYTES:
            raise UploadTooLargeError("حجم الملف يتجاوز الحد الأقصى المسموح به (25 ميجابايت).")

        suffix = ".xlsx" if ext == ".xls" else ext
        dest_path = Path(self.settings.upload_dir) / session_id / (uuid.uuid4().hex + suffix)
        try:
            info = await run_in_threadpool(_validate_upload, content, ext, dest_path)
        except (ValueError, BadZipFile, XLRDError) as exc:
            raise UnreadableDatasetError(
                "تعذّرت قراءة الملف. تأكد من صحة تنسيق CSV أو Excel ثم أعد رفعه."
            ) from exc
        await DetectiveRepository.record_dataset_event(
            session_id, safe_name, str(dest_path), info["rows"], info["columns"], "upload", "upload_dataset",
        )
        logger.info(
            "Dataset uploaded session=%s file=%s rows=%d columns=%d",
            session_id, safe_name, info["rows"], info["columns"],
        )
        return {
            "session_id": session_id,
            "dataset_name": safe_name,
            "rows": info["rows"],
            "columns": info["columns"],
            "column_names": info["column_names"],
            "table_preview": info["preview"],
        }

    async def chat(
        self,
        session_id: str,
        message: str,
        model_name: str | None = None,
        api_key: str | None = None,
    ) -> AgentResponse:
        sess = await self.get_session(session_id)
        history = await DetectiveRepository.get_history(session_id, limit=self.settings.max_history_messages)

        await DetectiveRepository.add_message(session_id, "user", message)
        response, _ = await self.agent.run_turn(
            session_id=session_id,
            user_message=message,
            dataset_path=sess.get("dataset_path"),
            history=history,
            model_name=model_name,
            api_key=api_key,
        )

        if response.tool_used == "propose_clean":
            proposal_id = uuid.uuid4().hex
            await DetectiveRepository.save_clean_proposal(session_id, proposal_id, sess["updated_at"], time.time() + 600)
            response.proposal = CleanProposal(id=proposal_id, title="مراجعة تنظيف الملف", description=response.reply)
        response.can_undo = await DetectiveRepository.get_latest_snapshot(session_id) is not None

        await DetectiveRepository.add_message(
            session_id,
            "assistant",
            response.reply,
            metadata={"tool_used": response.tool_used, "verified": response.verification.verified},
        )
        logger.info(
            "Chat turn completed session=%s tool=%s verified=%s",
            session_id, response.tool_used, response.verification.verified,
        )
        return response

    # ------------------------------------------------------------------
    # Assistant (LLM tool-calling conversation)
    # ------------------------------------------------------------------

    def _assistant_service(self, ctx: DatasetContext) -> AssistantService:
        system_prompt, version = load_prompt(ASSISTANT_PROMPTS, "assistant_system")
        return AssistantService(
            self.agent.llm,
            build_tools(ctx),
            system_prompt,
            version,
            needs_lookup=needs_lookup,
        )

    async def _assistant_events(
        self,
        session_id: str,
        message: str,
        model_name: str | None,
        api_key: str | None,
    ):
        """Yields the assistant's status/text/done events and persists the turn."""
        sess = await self.get_session(session_id)
        history = await DetectiveRepository.get_history(session_id, limit=ASSISTANT_HISTORY)
        await DetectiveRepository.add_message(session_id, "user", message)

        dataset_path = sess.get("dataset_path")
        if not dataset_path:
            yield {"type": "text", "text": NO_DATASET_REPLY}
            yield {"type": "done", "status": "answered", "attachments": [], "sources": []}
            return
        if not self.agent.llm.is_configured(api_key):
            raise LLMError(UNAVAILABLE)

        ctx = DatasetContext(
            session_id=session_id,
            dataset_path=dataset_path,
            user_id=sess.get("user_id", "anonymous"),
        )
        assistant = self._assistant_service(ctx)
        prior = [
            {"role": m["role"], "content": m["content"][:1500]}
            for m in history
            if m["role"] in {"user", "assistant"}
        ][-(ASSISTANT_HISTORY - 1):]
        request = AskRequest(messages=[*prior, {"role": "user", "content": message[:1500]}])

        parts: list[str] = []
        done: dict[str, Any] | None = None
        async for event in assistant.events(ctx, request, model=model_name, api_key=api_key):
            if event["type"] == "text":
                parts.append(event["text"])
            elif event["type"] == "done":
                done = event
            yield event

        reply = "".join(parts)
        await DetectiveRepository.add_message(
            session_id,
            "assistant",
            reply,
            metadata={"assistant": True, "status": (done or {}).get("status")},
        )
        logger.info(
            "Assistant turn completed session=%s status=%s tools=%s",
            session_id, (done or {}).get("status"), (done or {}).get("tools_used"),
        )

    async def chat_assistant(
        self,
        session_id: str,
        message: str,
        model_name: str | None = None,
        api_key: str | None = None,
    ) -> AskResponse:
        """One whole assistant reply for callers that render whole replies."""
        parts: list[str] = []
        attachments: list[dict[str, Any]] = []
        async for event in self._assistant_events(session_id, message, model_name, api_key):
            if event["type"] == "text":
                parts.append(event["text"])
            elif event["type"] == "done":
                attachments = event["attachments"]
        return AskResponse(reply="".join(parts), attachments=attachments)

    async def assistant_events(
        self,
        session_id: str,
        message: str,
        model_name: str | None = None,
        api_key: str | None = None,
    ):
        """Streaming variant of ``chat_assistant`` for the SSE endpoint."""
        async for event in self._assistant_events(session_id, message, model_name, api_key):
            yield event

    async def confirm_clean(self, session_id: str, proposal_id: str) -> AgentResponse:
        sess = await self.get_session(session_id)
        proposal = await DetectiveRepository.get_clean_proposal(session_id, proposal_id)
        if proposal and proposal["result_json"] and proposal["applied_revision"] == sess["updated_at"]:
            return AgentResponse.model_validate_json(proposal["result_json"])
        if not proposal or proposal["expires_at"] < time.time() or proposal["dataset_revision"] != sess["updated_at"]:
            raise StaleCleanProposalError("انتهت صلاحية اقتراح التنظيف أو تغيّر الملف. اطلب اقتراحًا جديدًا.")

        source = Path(sess["dataset_path"])
        output = Path(self.settings.upload_dir) / session_id / (uuid.uuid4().hex + source.suffix)
        result, audit = await self.agent.run_turn(
            session_id, "نظف البيانات", str(source), [], confirmed_output=output,
        )
        if not result.verification.verified:
            raise CleanVerificationError("لم يكتمل تنظيف الملف. أعد رفع الملف ثم حاول مجددًا.")

        active = output if audit else source
        if audit:
            overview = await run_in_threadpool(explore_data, str(active))
            result.dataset_rows = overview["rows"]
            result.table_preview = overview["preview"]
        result.can_undo = bool(audit) or await DetectiveRepository.get_latest_snapshot(session_id) is not None
        await DetectiveRepository.record_dataset_event(
            session_id, sess["dataset_name"], str(active),
            result.dataset_rows if result.dataset_rows is not None else sess["row_count"], sess["col_count"],
            "mutation" if audit else "clean_checked", "clean_data", result.verification.diff_summary or "",
            audit.get("snapshot_path"), proposal_id, result.model_dump_json(),
        )
        logger.info("Clean confirmed session=%s proposal=%s applied=%s", session_id, proposal_id, bool(audit))
        return result

    async def undo(self, session_id: str) -> dict[str, Any]:
        sess = await self.get_session(session_id)
        snap = await DetectiveRepository.get_latest_snapshot(session_id)
        if not snap or not snap.get("snapshot_path") or not Path(snap["snapshot_path"]).exists():
            raise SnapshotNotFoundError("لا توجد نسخة احتياطية للتراجع إليها.")

        snapshot = snap["snapshot_path"]
        info = await run_in_threadpool(explore_data, snapshot)
        await DetectiveRepository.record_dataset_event(
            session_id, sess["dataset_name"], snapshot, info["rows"], info["columns"], "undo", "undo",
        )
        logger.info("Undo applied session=%s rows=%d", session_id, info["rows"])
        return {
            "success": True,
            "message": "استُعيدت البيانات التي سبقت آخر تنظيف.",
            "rows_restored": info["rows"],
            "table_preview": info["preview"],
        }

    async def export(self, session_id: str, fmt: str) -> Path:
        sess = await self.get_session(session_id)
        dataset_path = sess.get("dataset_path")
        if not dataset_path or not Path(dataset_path).exists():
            raise ExportDatasetMissingError("لا يوجد ملف بيانات متاح للتصدير.")
        try:
            out_path = await run_in_threadpool(export_report, dataset_path, Path(self.settings.export_dir), session_id, fmt)
        except ValueError as exc:
            raise UnsupportedExportFormatError(str(exc)) from exc
        logger.info("Export created session=%s format=%s path=%s", session_id, fmt, out_path)
        return out_path


detective_service = DetectiveService()
