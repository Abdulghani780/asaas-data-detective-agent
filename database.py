"""Async SQLite database wrapper with WAL mode and parameterized SQL."""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

import aiosqlite

from config import get_settings

logger = logging.getLogger(__name__)


class Database:
    _db_path: Path | None = None

    @classmethod
    async def init(cls) -> None:
        settings = get_settings()
        cls._db_path = Path(settings.database_path)
        cls._db_path.parent.mkdir(parents=True, exist_ok=True)
        Path(settings.upload_dir).mkdir(parents=True, exist_ok=True)
        Path(settings.export_dir).mkdir(parents=True, exist_ok=True)

        migrations = sorted((Path(__file__).parent / "migrations").glob("[0-9][0-9][0-9]_*.sql"))

        async with aiosqlite.connect(cls._db_path) as db:
            await db.execute("PRAGMA journal_mode=WAL;")
            await db.execute("PRAGMA foreign_keys=ON;")
            await db.execute("PRAGMA busy_timeout=5000;")
            async with db.execute("PRAGMA user_version") as cursor:
                version = (await cursor.fetchone())[0]
            for migration in migrations:
                next_version = int(migration.name.split("_", 1)[0])
                if next_version > version:
                    sql = migration.read_text(encoding="utf-8")
                    await db.executescript(f"BEGIN IMMEDIATE;\n{sql}\nPRAGMA user_version = {next_version};\nCOMMIT;")
        logger.info("Database initialized at %s", cls._db_path)

    @classmethod
    @asynccontextmanager
    async def transaction(cls):
        assert cls._db_path is not None
        async with aiosqlite.connect(cls._db_path) as db:
            await db.execute("PRAGMA foreign_keys=ON")
            await db.execute("BEGIN IMMEDIATE")
            yield db
            await db.commit()

    @classmethod
    async def execute(cls, query: str, params: tuple[Any, ...] = ()) -> int:
        assert cls._db_path is not None
        async with aiosqlite.connect(cls._db_path) as db:
            await db.execute("PRAGMA foreign_keys=ON;")
            cursor = await db.execute(query, params)
            await db.commit()
            return cursor.lastrowid or 0

    @classmethod
    async def fetch_one(cls, query: str, params: tuple[Any, ...] = ()) -> dict[str, Any] | None:
        assert cls._db_path is not None
        async with aiosqlite.connect(cls._db_path) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute(query, params) as cursor:
                row = await cursor.fetchone()
                return dict(row) if row else None

    @classmethod
    async def fetch_all(cls, query: str, params: tuple[Any, ...] = ()) -> list[dict[str, Any]]:
        assert cls._db_path is not None
        async with aiosqlite.connect(cls._db_path) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute(query, params) as cursor:
                rows = await cursor.fetchall()
                return [dict(r) for r in rows]
