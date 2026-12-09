"""Repository layer for sessions, messages, and audit logs."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any

from database import Database


class DetectiveRepository:
    @staticmethod
    def _now() -> str:
        return datetime.now(timezone.utc).isoformat()

    @staticmethod
    async def create_session(session_id: str, user_id: str) -> dict[str, Any]:
        now = DetectiveRepository._now()
        await Database.execute(
            "INSERT INTO sessions (id, user_id, created_at, updated_at) VALUES (?, ?, ?, ?)",
            (session_id, user_id, now, now),
        )
        row = await Database.fetch_one("SELECT * FROM sessions WHERE id = ?", (session_id,))
        assert row is not None
        return row

    @staticmethod
    async def get_session(session_id: str) -> dict[str, Any] | None:
        return await Database.fetch_one("SELECT * FROM sessions WHERE id = ?", (session_id,))

    @staticmethod
    async def save_clean_proposal(session_id: str, proposal_id: str, revision: str, expires_at: float) -> None:
        await Database.execute(
            """INSERT INTO clean_proposals (session_id, id, dataset_revision, expires_at)
               VALUES (?, ?, ?, ?) ON CONFLICT(session_id) DO UPDATE SET
               id = excluded.id, dataset_revision = excluded.dataset_revision, expires_at = excluded.expires_at,
               applied_revision = NULL, result_json = NULL""",
            (session_id, proposal_id, revision, expires_at),
        )

    @staticmethod
    async def get_clean_proposal(session_id: str, proposal_id: str) -> dict[str, Any] | None:
        return await Database.fetch_one(
            "SELECT * FROM clean_proposals WHERE session_id = ? AND id = ?", (session_id, proposal_id),
        )

    @staticmethod
    async def record_dataset_event(
        session_id: str, name: str, path: str, rows: int, cols: int,
        action: str, tool: str, diff: str = "", snapshot: str | None = None,
        proposal_id: str | None = None, result_json: str | None = None,
    ) -> None:
        revision = DetectiveRepository._now()
        async with Database.transaction() as db:
            await db.execute(
                "UPDATE sessions SET dataset_name=?, dataset_path=?, row_count=?, col_count=?, updated_at=? WHERE id=?",
                (name, path, rows, cols, revision, session_id),
            )
            await db.execute(
                """INSERT INTO audit_logs (session_id, action_type, tool_name, success, diff_summary, snapshot_path, created_at)
                   VALUES (?, ?, ?, 1, ?, ?, ?)""",
                (session_id, action, tool, diff, snapshot, revision),
            )
            if proposal_id:
                await db.execute(
                    "UPDATE clean_proposals SET applied_revision=?, result_json=? WHERE session_id=? AND id=?",
                    (revision, result_json, session_id, proposal_id),
                )
                result = json.loads(result_json)
                await db.execute(
                    "INSERT INTO messages (session_id, role, content, metadata_json, created_at) VALUES (?, 'assistant', ?, ?, ?)",
                    (session_id, result["reply"], json.dumps({"tool_used": tool, "verified": True}), revision),
                )
            else:
                await db.execute("DELETE FROM clean_proposals WHERE session_id=?", (session_id,))

    @staticmethod
    async def add_message(session_id: str, role: str, content: str, metadata: dict[str, Any] | None = None) -> None:
        await Database.execute(
            "INSERT INTO messages (session_id, role, content, metadata_json, created_at) VALUES (?, ?, ?, ?, ?)",
            (session_id, role, content, json.dumps(metadata or {}, ensure_ascii=False), DetectiveRepository._now()),
        )

    @staticmethod
    async def get_history(session_id: str, limit: int = 20) -> list[dict[str, Any]]:
        rows = await Database.fetch_all(
            """SELECT role, content, created_at FROM messages WHERE session_id = ?
                 AND created_at >= COALESCE((SELECT MAX(created_at) FROM audit_logs
                                             WHERE session_id = ? AND action_type = 'upload'), '')
               ORDER BY id DESC LIMIT ?""",
            (session_id, session_id, limit),
        )
        return list(reversed(rows))

    @staticmethod
    async def get_latest_snapshot(session_id: str) -> dict[str, Any] | None:
        return await Database.fetch_one(
            """SELECT * FROM audit_logs
               WHERE session_id = ? AND action_type = 'mutation' AND snapshot_path IS NOT NULL
                 AND id > COALESCE((SELECT MAX(id) FROM audit_logs
                                    WHERE session_id = ? AND action_type IN ('upload', 'undo')), 0)
               ORDER BY id DESC LIMIT 1""",
            (session_id, session_id),
        )
