"""Assistant service: a bounded tool-calling loop over the shared LLM client.

Follows the ASAAS assistant pattern:

- the model reads through tools, never the database; each tool wraps the same
  use case as the deterministic path with the same checks;
- writes are proposals the user confirms through the normal endpoint (this
  project's read tools never mutate; cleaning stays on ``/clean/confirm``);
- tools are filtered by role on the server before the model sees them;
- few model steps: reads in one step run concurrently, MAX_STEPS bounds the loop;
- a short system prompt plus a reminder right before the last message;
- budgets: last 8 messages, 1,500 chars per message, 5 tool steps, 8 s per
  tool call, 40 s per turn;
- ``events`` streams status/text while working and ends with one ``done``
  event; ``ask`` collects the same generator for whole-reply callers.
"""

from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import AsyncIterator, Awaitable, Callable
from dataclasses import dataclass
from typing import Any, Literal

from pydantic import BaseModel, Field, ValidationError

from modules.llm.citations import cited_numbers
from modules.llm.client import LLMClient

logger = logging.getLogger(__name__)

MAX_STEPS = 5
HISTORY_LIMIT = 8
TOOL_SECONDS = 8
TURN_SECONDS = 40  # the whole turn: every model step and tool call
REMINDER = "أجب عن آخر رسالة فقط. خذ كل اسم ورقم من نتائج الأدوات في هذه الجولة، ولا تذكر رقمًا لم يرد في نتيجة أداة."


class AssistantMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(max_length=1500)


class AskRequest(BaseModel):
    messages: list[AssistantMessage] = Field(min_length=1, max_length=40)


class AskResponse(BaseModel):
    reply: str
    attachments: list[dict[str, Any]] = []


@dataclass
class Tool:
    name: str
    description: str
    parameters: type[BaseModel]
    run: Callable[[Any, Any], Awaitable[dict[str, Any]]]  # (user, args) -> trimmed result
    writes: bool = False  # write tools only validate and return a proposal
    roles: set[str] | None = None  # None: every user; otherwise only these roles are offered it
    status: str = "جارٍ قراءة بياناتك…"  # shown while the tool runs, in the product's language

    def spec(self) -> dict[str, Any]:
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": self.parameters.model_json_schema(),
            },
        }


class AssistantService:
    def __init__(
        self,
        llm: LLMClient,
        tools: list[Tool],
        system_prompt: str,
        prompt_version: str,
        needs_lookup: Callable[[str], bool] | None = None,  # optional data-intent gate
        reminder: str = REMINDER,
    ) -> None:
        self._llm = llm
        self._tools = tools
        self._system = system_prompt
        self._version = prompt_version
        self._needs_lookup = needs_lookup
        self._reminder = reminder

    async def ask(
        self,
        user: Any,
        request: AskRequest,
        *,
        model: str | None = None,
        api_key: str | None = None,
    ) -> AskResponse:
        """One whole reply, for callers that render whole replies."""
        parts: list[str] = []
        attachments: list[dict[str, Any]] = []
        async for event in self.events(user, request, model=model, api_key=api_key):
            if event["type"] == "status":
                parts = []  # text written before a tool call is not part of the final answer
            elif event["type"] == "text":
                parts.append(event["text"])
            elif event["type"] == "done":
                attachments = event["attachments"]
        return AskResponse(reply="".join(parts), attachments=attachments)

    async def events(
        self,
        user: Any,
        request: AskRequest,
        *,
        model: str | None = None,
        api_key: str | None = None,
    ) -> AsyncIterator[dict[str, Any]]:
        """Yields {"type": "status" | "text", ...} while working, then one {"type": "done", ...}."""
        loop = asyncio.get_running_loop()
        turn_ends = loop.time() + TURN_SECONDS
        # Permissions are decided here, before the model sees anything.
        role = getattr(user, "role", None)
        allowed = {t.name: t for t in self._tools if t.roles is None or role in t.roles}
        options: dict[str, Any] = {"tools": [t.spec() for t in allowed.values()]} if allowed else {}
        history = [m.model_dump() for m in request.messages[-HISTORY_LIMIT:]]
        # Fixed system prompt first (a cacheable prefix), then history, then the
        # reminder right before the last message.
        messages: list[dict[str, Any]] = [
            {"role": "system", "content": self._system},
            *history[:-1],
            {"role": "system", "content": self._reminder},
            history[-1],
        ]
        force = bool(allowed) and self._needs_lookup is not None and self._needs_lookup(history[-1]["content"])
        attachments: list[dict[str, Any]] = []
        sources: list[dict[str, Any]] = []
        used: list[str] = []
        steps = 0

        while steps < MAX_STEPS and (left := turn_ends - loop.time()) > 0:
            if options:
                options["tool_choice"] = "required" if steps == 0 and force else "auto"
            message: dict[str, Any] = {}
            written: list[str] = []
            async for event in self._llm.stream(
                messages,
                prompt_version=self._version,
                max_tokens=500,
                deadline_seconds=left,
                model=model,
                api_key=api_key,
                **options,
            ):
                if event["type"] == "text":
                    written.append(event["text"])
                    yield event
                else:
                    message = event["message"]
            calls = message.get("tool_calls") or []
            if not calls:
                cited = cited_numbers("".join(written), len(sources))
                yield {
                    "type": "done",
                    "status": "unverified" if sources and not cited else "answered",
                    "attachments": attachments,
                    "sources": [{"n": n, "doc_id": sources[n - 1]["doc_id"], "title": sources[n - 1].get("title")} for n in cited],
                    "tools_used": used,
                    "steps": steps,
                }
                return

            messages.append({"role": "assistant", "content": message.get("content"), "tool_calls": calls})
            for label in dict.fromkeys(_status(allowed, call) for call in calls):
                yield {"type": "status", "text": label}
            results = await self._run_calls(user, allowed, calls, attachments)
            used += [call["function"]["name"] for call in calls]
            steps += 1
            for call, result in zip(calls, results):
                for source in result.get("sources", []):  # document hits (hybrid bots): number them
                    sources.append(source)
                    source["n"] = len(sources)
                messages.append({"role": "tool", "tool_call_id": call["id"], "content": json.dumps(result, ensure_ascii=False)})

        # Only reached after a tool step or when the turn's time ran out.
        logger.warning("assistant stopped steps=%s prompt=%s", steps, self._version)
        yield {"type": "text", "text": "لم أستطع إكمال هذا الطلب. أعد صياغته بشكل أقصر."}
        yield {"type": "done", "status": "incomplete", "attachments": attachments, "sources": [], "tools_used": used, "steps": steps}

    async def _run_calls(self, user: Any, allowed: dict[str, Tool], calls: list[dict], attachments: list) -> list[dict[str, Any]]:
        """Reads run concurrently; proposals run one at a time afterwards."""
        writes = [getattr(allowed.get(call["function"]["name"]), "writes", False) for call in calls]
        reads = [call for call, write in zip(calls, writes) if not write]
        read_results = iter(await asyncio.gather(*(self._run_tool(user, allowed, call, attachments) for call in reads)))
        return [
            await self._run_tool(user, allowed, call, attachments) if write else next(read_results)
            for call, write in zip(calls, writes)
        ]

    async def _run_tool(self, user: Any, allowed: dict[str, Tool], call: dict[str, Any], attachments: list) -> dict[str, Any]:
        name = call["function"]["name"]
        tool = allowed.get(name)
        if tool is None:  # the model asked for a tool this user does not have
            return {"error": f"Tool {name} is not available."}
        try:
            args = tool.parameters.model_validate_json(call["function"]["arguments"] or "{}")
        except ValidationError as error:
            return {"error": "Invalid arguments", "details": error.errors(include_url=False)}
        try:
            async with asyncio.timeout(TOOL_SECONDS):
                result = await tool.run(user, args)
        except TimeoutError:
            logger.warning("assistant tool timed out tool=%s", name)
            return {"error": "استغرقت الأداة وقتًا طويلًا. اطلب من المستخدم المحاولة لاحقًا."}
        except Exception:
            logger.exception("assistant tool failed tool=%s", name)
            return {"error": "فشلت الأداة. اطلب من المستخدم المحاولة لاحقًا."}
        if tool.writes:
            # A proposal card for the interface; the user confirms it through the
            # product's normal endpoint. The assistant itself cannot save anything.
            attachments.append({"type": "proposal", "tool": name, **result})
            return {"status": "proposal shown to the user; nothing has been saved"}
        return result


def _status(allowed: dict[str, Tool], call: dict[str, Any]) -> str:
    tool = allowed.get(call["function"]["name"])
    return tool.status if tool else Tool.status
