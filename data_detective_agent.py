"""
ASAAS Data Detective Agent (data_detective_agent.py)
====================================================
Agentic Orchestrator with Stateful Memory, Tool Routing, Sandboxed Python
Execution fallback, and Reliability & Anti-Hallucination Verification Layer.
"""

from __future__ import annotations

import json
import logging
import re
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field
from starlette.concurrency import run_in_threadpool

from config import get_settings
from modules.detective.ports import LLMProviderPort
from modules.detective.schemas import CleanProposal
from modules.llm.client import LLMClient
from modules.sandbox.executor import run_sandboxed_python
from modules.tools.data_engine import (
    check_quality,
    clean_data,
    explore_data,
    generate_chart_spec,
    summarize_numeric,
)

logger = logging.getLogger(__name__)
ROUTING_PROMPT = Path(__file__).with_name("prompts") / "detective_system.md"
AGGREGATES = {
    "sum": ("مجموع", "إجمالي", "اجمالي", "sum", "total"),
    "mean": ("متوسط", "mean", "average"),
    "min": ("أقل", "اقل", "أدنى", "min", "minimum"),
    "max": ("أعلى", "اعلى", "أكبر", "max", "maximum"),
}
AGGREGATE_LABELS = {"sum": "مجموع", "mean": "متوسط", "min": "أدنى قيمة في", "max": "أعلى قيمة في"}
AGGREGATE_WORDS = {word: operation for operation, words in AGGREGATES.items() for word in words}
AGGREGATE_REQUEST = re.compile(
    r"(?:(?:كم|احسب|ما|ما هو|ما هي|what is the|calculate)\s+)?"
    rf"({'|'.join(AGGREGATE_WORDS)})\s+(?:(?:عمود|of)\s+)?(.+?)\s*[؟?!.]*",
    re.IGNORECASE,
)


class AgentVerificationResult(BaseModel):
    verified: bool
    mutation_confirmed: bool = False
    diff_summary: str | None = None
    evidence_tool: str
    error: str | None = None


class AgentResponse(BaseModel):
    reply: str
    tool_used: str
    verification: AgentVerificationResult
    table_preview: list[dict[str, Any]] = Field(default_factory=list)
    chart_spec: dict[str, Any] | None = None
    recommendations: list[str] = Field(default_factory=list)
    can_undo: bool = False
    download_links: dict[str, str] = Field(default_factory=dict)
    dataset_rows: int | None = None
    proposal: CleanProposal | None = None


class ToolRoute(BaseModel):
    model_config = ConfigDict(extra="forbid")
    tool: Literal["explore_data", "check_quality", "generate_chart_spec", "unsupported"]


class ExecutionVerifier:
    """Anti-hallucination & execution verification gate."""

    @staticmethod
    def verify(tool_name: str, tool_result: dict[str, Any]) -> AgentVerificationResult:
        if not tool_result.get("success"):
            return AgentVerificationResult(
                verified=False,
                mutation_confirmed=False,
                evidence_tool=tool_name,
                error=tool_result.get("error", "Tool execution failed"),
            )

        if tool_name == "clean_data":
            diff = tool_result.get("diff_summary")
            if not diff:
                return AgentVerificationResult(
                    verified=False,
                    mutation_confirmed=False,
                    evidence_tool=tool_name,
                    error="Mutation missing diff_summary confirmation.",
                )
            return AgentVerificationResult(
                verified=True,
                mutation_confirmed=tool_result["changed"],
                diff_summary=diff,
                evidence_tool=tool_name,
            )

        return AgentVerificationResult(
            verified=True,
            mutation_confirmed=False,
            evidence_tool=tool_name,
        )


class DataDetectiveAgent:
    """Main AI Agent Orchestrator for data exploration, cleaning, charting, and sandboxed analysis."""

    def __init__(self, llm: LLMProviderPort | None = None) -> None:
        self.settings = get_settings()
        self.llm: LLMProviderPort = llm or LLMClient()
        version, self.routing_prompt = ROUTING_PROMPT.read_text(encoding="utf-8").split("\n", 1)
        self.prompt_version = version.removeprefix("<!-- version: ").removesuffix(" -->")

    @staticmethod
    def _search_matching_rows(dataset_path: str, query: str) -> list[dict[str, Any]]:
        from modules.tools.data_engine import load_df
        df = load_df(dataset_path)
        tokens = [t.strip() for t in re.split(r"\s+", query) if len(t.strip()) >= 2]
        if not tokens:
            return []
        str_df = df.astype(str)
        mask = str_df.apply(lambda col: col.str.contains("|".join(re.escape(t) for t in tokens), case=False, na=False)).any(axis=1)
        matched = df[mask].head(10)
        return matched.fillna("").to_dict(orient="records")

    def _select_tool(self, user_message: str) -> tuple[str | None, str | None]:
        code = re.search(r"```python\s+(.*?)```", user_message, re.IGNORECASE | re.DOTALL)
        if code:
            return "sandbox_python", code[1].strip()

        msg = re.sub(r"[\u0640\u064b-\u065f]", "", user_message.lower()).strip()
        if re.match(r"(?:من فضلك |يرجى )?(?:نظف\b|clean\b|احذف (?:الصفوف )?المكرر|أزل (?:الصفوف )?المكرر)", msg):
            return "clean_data", None
        if any(k in msg for k in ("بايثون", "python", "كود")):
            return "sandbox_python", None
        if any(k in msg for k in ("رسم", "بياني", "chart", "plot", "مخطط")):
            return "generate_chart_spec", None
        if any(k in msg for k in ("جودة", "فحص", "quality", "missing", "مفقود", "مكرر", "ناقص", "duplicate", "مشاكل")):
            return "check_quality", None
        if any(k in msg for k in ("استكشف", "استكشاف", "معاينة", "اعرض البيانات", "صفوف", "أعمدة", "explore", "preview")):
            return "explore_data", None
        return None, None

    async def _route_with_model(
        self, user_message: str, model_name: str | None, api_key: str | None,
    ) -> str | None:
        result = await self.llm.structured(
            [
                {"role": "system", "content": self.routing_prompt},
                {"role": "user", "content": user_message[:1500]},
            ],
            ToolRoute, model=model_name, api_key=api_key, prompt_version=self.prompt_version,
        )
        return result.tool if result.tool != "unsupported" else None

    async def run_turn(
        self,
        session_id: str,
        user_message: str,
        dataset_path: str | None,
        history: list[dict[str, str]],
        model_name: str | None = None,
        api_key: str | None = None,
        *,
        confirmed_output: Path | None = None,
    ) -> tuple[AgentResponse, dict[str, Any]]:
        """Execute one verified agent turn grounded in real tool outputs."""
        if not dataset_path or not Path(dataset_path).exists():
            if self.llm.is_configured(api_key):
                sys_prompt = (
                    "أنت المساعد الذكي في شركة أساس للذكاء الاصطناعي (محقق البيانات). "
                    "أجب عن أي سؤال عام للمستخدم بوضوح ودقة واحترافية، وإذا سألك عن تحليل ملف بيانات، "
                    "ذكّره بلطف برفع ملف CSV أو Excel لتحليله بأرقام موثّقة."
                )
                msgs = [{"role": "system", "content": sys_prompt}]
                for h in history[-6:]:
                    if h.get("role") in {"user", "assistant"}:
                        msgs.append({"role": h["role"], "content": str(h.get("content", ""))[:1500]})
                msgs.append({"role": "user", "content": user_message[:2500]})
                res = await self.llm.chat_completion(msgs, model=model_name, api_key=api_key)
                return (
                    AgentResponse(
                        reply=res["content"],
                        tool_used="general_chat",
                        verification=AgentVerificationResult(verified=True, evidence_tool="general_chat"),
                    ),
                    {},
                )
            ver = AgentVerificationResult(
                verified=False,
                evidence_tool="none",
                error="No dataset uploaded for this session.",
            )
            return (
                AgentResponse(
                    reply="يرجى رفع ملف بيانات (CSV أو Excel) أو ربط مزوّد نماذج أولاً لأتمكن من الإجابة والتحليل.",
                    tool_used="none",
                    verification=ver,
                ),
                {},
            )

        plain = user_message.strip().rstrip(".!؟?").lower()
        if plain in {"السلام عليكم", "مرحبا", "أهلًا", "أهلا", "شكرا", "شكرًا", "hi", "hello", "thanks"}:
            return AgentResponse(
                reply="يمكنني مساعدتك في معاينة ملفك وفحص جودته وحساب القيم منه.", tool_used="none",
                verification=AgentVerificationResult(verified=False, evidence_tool="none"),
            ), {}

        tool_name, extracted_code = self._select_tool(user_message)
        aggregate = AGGREGATE_REQUEST.fullmatch(user_message.strip()) if tool_name is None else None
        if aggregate:
            tool_name = "summarize_numeric"
        if tool_name is None and plain == "وكم عددها":
            previous = next((entry["content"] for entry in reversed(history) if entry["role"] == "user"), "")
            previous_tool, _ = self._select_tool(previous)
            if previous_tool in {"explore_data", "check_quality"}:
                tool_name = previous_tool
        if tool_name is None and self.llm.is_configured(api_key):
            tool_name = await self._route_with_model(user_message, model_name, api_key)
        if tool_name == "clean_data" and confirmed_output is None:
            return AgentResponse(
                reply="التنظيف المقترح يزيل الصفوف الفارغة والمكررة ويملأ القيم الرقمية المفقودة بوسيط العمود. راجع الاقتراح ثم أكّد التنفيذ.",
                tool_used="propose_clean",
                verification=AgentVerificationResult(verified=False, evidence_tool="propose_clean"),
            ), {}
        if tool_name is None:
            if self.llm.is_configured(api_key):
                exp = await run_in_threadpool(explore_data, dataset_path)
                qual = await run_in_threadpool(check_quality, dataset_path)
                matched_rows = await run_in_threadpool(self._search_matching_rows, dataset_path, user_message)
                context_blob = json.dumps(
                    {
                        "rows": exp.get("rows"),
                        "columns": exp.get("columns"),
                        "column_names": exp.get("column_names"),
                        "dtypes": exp.get("dtypes"),
                        "matched_rows": matched_rows,
                        "sample_rows": exp.get("preview", [])[:6],
                        "quality": {
                            "duplicate_rows": qual.get("duplicate_rows"),
                            "total_missing_cells": qual.get("total_missing_cells"),
                            "missing_by_column": qual.get("missing_by_column"),
                        },
                    },
                    ensure_ascii=False,
                    default=str,
                )[:4500]
                sys_prompt = (
                    "أنت محقق البيانات الذكي من شركة أساس للذكاء الاصطناعي. "
                    "أجب عن سؤال المستخدم بدقة ووضوح سواء كان سؤالاً عاماً أو استفساراً عن الملف المرفوع. "
                    "إذا ذكرت أي رقم عن الملف المرفوع، التزم فقط بالأرقام الموجودة في ملخص البيانات المرفق ولا تخترع أرقاماً."
                )
                msgs = [{"role": "system", "content": sys_prompt}]
                for h in history[-6:]:
                    if h.get("role") in {"user", "assistant"}:
                        msgs.append({"role": h["role"], "content": str(h.get("content", ""))[:1500]})
                msgs.append({
                    "role": "user",
                    "content": f"سؤال المستخدم: {user_message}\n\nملخص الملف الحالي:\n{context_blob}",
                })
                res = await self.llm.chat_completion(msgs, model=model_name, api_key=api_key)
                return (
                    AgentResponse(
                        reply=res["content"],
                        tool_used="llm_qa",
                        verification=AgentVerificationResult(verified=True, evidence_tool="explore_data"),
                    ),
                    {},
                )
            return AgentResponse(
                reply="لم أجد أداة تنفّذ هذا الطلب. يمكنك طلب معاينة البيانات أو فحص الجودة أو رسم تلقائي، أو ربط مزوّد نماذج للمحادثة المفتوحة.",
                tool_used="none",
                verification=AgentVerificationResult(verified=False, evidence_tool="none"),
            ), {}

        snapshot_dir = Path(self.settings.upload_dir) / "snapshots" / session_id
        table_preview: list[dict[str, Any]] = []
        chart_spec: dict[str, Any] | None = None
        recommendations: list[str] = []
        audit_record: dict[str, Any] = {}

        if tool_name == "explore_data":
            raw = await run_in_threadpool(explore_data, dataset_path)
            table_preview = raw.get("preview", [])
        elif tool_name == "check_quality":
            raw = await run_in_threadpool(check_quality, dataset_path)
            if raw.get("duplicate_rows", 0) > 0:
                recommendations.append(f"إزالة {raw['duplicate_rows']} صفاً مكرراً.")
            if raw.get("total_missing_cells", 0) > 0:
                recommendations.append(f"معالجة {raw['total_missing_cells']} خلية مفقودة.")
        elif tool_name == "clean_data":
            raw = await run_in_threadpool(clean_data, dataset_path, snapshot_dir, output_path=confirmed_output)
            if raw["changed"]:
                audit_record = {
                    "action_type": "mutation",
                    "tool_name": tool_name,
                    "success": 1,
                    "diff_summary": raw["diff_summary"],
                    "snapshot_path": raw["snapshot_path"],
                }
        elif tool_name == "generate_chart_spec":
            raw = await run_in_threadpool(generate_chart_spec, dataset_path)
            chart_spec = raw
        elif aggregate:
            raw = await run_in_threadpool(summarize_numeric, dataset_path, aggregate[2], AGGREGATE_WORDS[aggregate[1].casefold()])
        elif tool_name == "sandbox_python":
            raw = await run_in_threadpool(run_sandboxed_python, extracted_code, dataset_path) if extracted_code else {
                "success": False, "error": "أدرج كود بايثون داخل كتلة python وحدّد الناتج في result.",
            }
        else:
            raw = await run_in_threadpool(explore_data, dataset_path)

        ver = ExecutionVerifier.verify(tool_name, raw)

        if not ver.verified:
            return (
                AgentResponse(
                    reply=f"تعذّر التحقق من تنفيذ الأداة ({tool_name}): {ver.error}",
                    tool_used=tool_name,
                    verification=ver,
                ),
                audit_record,
            )

        reply = self._format_grounded_reply(tool_name, raw, ver)

        links = {
            "csv": f"/api/v1/sessions/{session_id}/export/csv",
            "excel": f"/api/v1/sessions/{session_id}/export/excel",
            "pdf": f"/api/v1/sessions/{session_id}/export/pdf",
        }

        return (
            AgentResponse(
                reply=reply,
                tool_used=tool_name,
                verification=ver,
                table_preview=table_preview,
                chart_spec=chart_spec,
                recommendations=recommendations,
                can_undo=ver.mutation_confirmed,
                download_links=links,
            ),
            audit_record,
        )

    @staticmethod
    def _format_grounded_reply(tool_name: str, tool_result: dict[str, Any], ver: AgentVerificationResult) -> str:
        if tool_name == "clean_data":
            return f"اكتمل تنظيف الملف.\n{ver.diff_summary}" if ver.mutation_confirmed else "لم يحتج الملف إلى تغييرات."
        if tool_name == "check_quality":
            return (
                f"نتائج فحص الجودة الفعلية:\n"
                f"- إجمالي الصفوف: {tool_result['total_rows']}\n"
                f"- الصفوف المكررة: {tool_result['duplicate_rows']}\n"
                f"- الخلايا المفقودة: {tool_result['total_missing_cells']}"
            )
        if tool_name == "generate_chart_spec":
            return f"يعرض الرسم «{tool_result['y_column']}» حسب «{tool_result['x_column'] or 'رقم الصف'}»."
        if tool_name == "summarize_numeric":
            operation = AGGREGATE_LABELS[tool_result["operation"]]
            return f"{operation} «{tool_result['column']}» يساوي {tool_result['value']}. عدد القيم المستخدمة {tool_result['count']}."
        if tool_name == "sandbox_python":
            return f"تم تنفيذ كود التحليل في البيئة المعزولة بنجاح:\n{json.dumps(tool_result.get('result'), ensure_ascii=False, default=str)}"
        return (
            f"تم استكشاف البيانات بنجاح:\n"
            f"- عدد الصفوف: {tool_result['rows']} | عدد الأعمدة: {tool_result['columns']}\n"
            f"- الأعمدة: {', '.join(tool_result['column_names'])}"
        )
