"""Tools the in-app assistant may call, bound to one session's dataset.

Each tool wraps the same deterministic function the agent's verified path
uses, with the same checks, and returns only the fields a chat answer needs.
All tools are read-only: cleaning stays a proposal confirmed through the
existing ``/clean/confirm`` endpoint, so the assistant can never mutate data.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from modules.assistant.service import Tool
from modules.sandbox.executor import run_sandboxed_python
from modules.tools.data_engine import (
    check_quality,
    explore_data,
    generate_chart_spec,
    summarize_numeric,
)


@dataclass
class DatasetContext:
    """What the assistant's tools need: the session and its current dataset."""

    session_id: str
    dataset_path: str
    user_id: str = "anonymous"
    role: str | None = None


class NoArgs(BaseModel):
    pass


class SummarizeArgs(BaseModel):
    column: str = Field(min_length=1, max_length=100)
    operation: Literal["sum", "mean", "min", "max"]


class ChartArgs(BaseModel):
    chart_type: Literal["auto", "bar", "line"] = "auto"


class CodeArgs(BaseModel):
    code: str = Field(min_length=1, max_length=4000)


async def _explore(ctx: DatasetContext, _args: NoArgs) -> dict:
    raw = await run_in_threadpool(explore_data, ctx.dataset_path)
    # Send the minimum: the preview and numeric summary answer most questions.
    return {
        "rows": raw["rows"],
        "columns": raw["columns"],
        "column_names": raw["column_names"],
        "preview": raw["preview"][:3],
        "numeric_summary": raw["numeric_summary"],
    }


async def _quality(ctx: DatasetContext, _args: NoArgs) -> dict:
    raw = await run_in_threadpool(check_quality, ctx.dataset_path)
    return {key: value for key, value in raw.items() if key != "success"}


async def _summarize(ctx: DatasetContext, args: SummarizeArgs) -> dict:
    return await run_in_threadpool(summarize_numeric, ctx.dataset_path, args.column, args.operation)


async def _chart(ctx: DatasetContext, args: ChartArgs) -> dict:
    return await run_in_threadpool(generate_chart_spec, ctx.dataset_path, args.chart_type)


async def _python(ctx: DatasetContext, args: CodeArgs) -> dict:
    return await run_in_threadpool(run_sandboxed_python, args.code, ctx.dataset_path)


TOOLS = [
    Tool(
        "explore_dataset",
        "Preview the uploaded dataset: row and column counts, column names, sample rows and numeric summaries.",
        NoArgs,
        _explore,
        status="جارٍ استكشاف بنية الملف…",
    ),
    Tool(
        "check_quality",
        "Check dataset quality: duplicate rows, missing values per column and totals.",
        NoArgs,
        _quality,
        status="جارٍ فحص جودة البيانات…",
    ),
    Tool(
        "summarize_column",
        "Compute sum, mean, min or max of one numeric column across the whole file.",
        SummarizeArgs,
        _summarize,
        status="جارٍ حساب القيمة…",
    ),
    Tool(
        "chart_spec",
        "Build a chart specification (labels and values) from the dataset for the chart view.",
        ChartArgs,
        _chart,
        status="جارٍ تجهيز بيانات الرسم…",
    ),
    Tool(
        "run_python",
        "Run a short pandas analysis on a copy of the dataset inside the sandbox. The code must set `result` to the answer.",
        CodeArgs,
        _python,
        status="جارٍ تنفيذ التحليل…",
    ),
]

# Words that mean "look something up in the file" — the data-intent gate that
# forces a tool call only for messages about the dataset's records.
DATA_WORDS = re.compile(
    r"بيانات|ملف|صف|صفوف|عمود|أعمدة|اعمدة|مجموع|إجمالي|عدد|كم |جودة|مكرر|مفقود|ناقص|رسم|مخطط|بياني|كشف|تحليل|حساب|"
    r"data|row|column|sum|count|chart|quality|missing|duplicate|average|total",
    re.IGNORECASE,
)


def needs_lookup(text: str) -> bool:
    return bool(DATA_WORDS.search(text))


def build_tools(ctx: DatasetContext) -> list[Tool]:
    """The same TOOLS list; kept a function so a future per-session or
    per-role filter has one place to live."""
    return list(TOOLS)
