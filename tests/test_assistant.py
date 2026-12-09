"""Unit tests for the assistant tool-calling loop with a scripted fake LLM."""

import tempfile
import unittest
from collections import deque
from pathlib import Path

from pydantic import BaseModel

from modules.assistant.service import AskRequest, AssistantService, Tool
from modules.detective.assistant_tools import DatasetContext, build_tools, needs_lookup


class FakeLLM:
    """Streams canned event lists, one per call, and records the options it saw."""

    def __init__(self, scripts):
        self._scripts = deque(scripts)
        self.calls: list[dict] = []

    async def stream(self, messages, **options):
        self.calls.append({"messages": messages, "options": options})
        for event in self._scripts.popleft():
            yield event


def text_event(text):
    return {"type": "text", "text": text}


def tool_call_event(name, arguments="{}", call_id="call_1"):
    return {
        "type": "message",
        "message": {
            "role": "assistant",
            "content": None,
            "tool_calls": [{"id": call_id, "type": "function", "function": {"name": name, "arguments": arguments}}],
        },
    }


def answer_event(text):
    return {"type": "message", "message": {"role": "assistant", "content": text}}


class _Args(BaseModel):
    pass


async def _noop(_user, _args):
    return {"ok": True}


class AssistantServiceTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self._tmp = self.enterContext(tempfile.TemporaryDirectory())
        csv_path = Path(self._tmp) / "data.csv"
        csv_path.write_text("name,dept,salary\nAli,AI,1000\nAli,AI,1000\nSara,RND,\n", encoding="utf-8")
        self.ctx = DatasetContext(session_id="t", dataset_path=str(csv_path), user_id="u1")
        self.tools = build_tools(self.ctx)
        self.system = "system prompt"

    def service(self, llm, tools=None, gate=None):
        return AssistantService(llm, tools if tools is not None else self.tools, self.system, "test@1", needs_lookup=gate)

    def request(self, text):
        return AskRequest(messages=[{"role": "user", "content": text}])

    async def collect(self, service, request):
        events = [e async for e in service.events(self.ctx, request)]
        done = events[-1]
        reply = "".join(e["text"] for e in events if e["type"] == "text")
        return reply, done, events

    async def test_greeting_takes_one_call_no_tool(self):
        llm = FakeLLM([[text_event("أهلًا"), answer_event("أهلًا")]])
        reply, done, _ = await self.collect(self.service(llm, gate=needs_lookup), self.request("السلام عليكم"))
        self.assertEqual(reply, "أهلًا")
        self.assertEqual(done["status"], "answered")
        self.assertEqual(done["steps"], 0)
        self.assertEqual(done["tools_used"], [])
        self.assertEqual(len(llm.calls), 1)
        # No data words -> the tool_choice gate did not force a lookup.
        self.assertNotEqual(llm.calls[0]["options"].get("tool_choice"), "required")

    async def test_data_question_forces_tool_then_answers(self):
        llm = FakeLLM([
            [tool_call_event("explore_dataset")],
            [text_event("الملف فيه "), text_event("4 صفوف"), answer_event("الملف فيه 4 صفوف")],
        ])
        reply, done, _ = await self.collect(self.service(llm, gate=needs_lookup), self.request("استكشف البيانات"))
        self.assertEqual(done["tools_used"], ["explore_dataset"])
        self.assertEqual(done["steps"], 1)
        self.assertEqual(done["status"], "answered")
        # The real tool ran against the temp CSV and its result reached the model.
        tool_msg = llm.calls[1]["messages"][-1]
        self.assertEqual(tool_msg["role"], "tool")
        self.assertIn('"rows": 3', tool_msg["content"])
        # The gate forced the first step to use a tool.
        self.assertEqual(llm.calls[0]["options"].get("tool_choice"), "required")

    async def test_tool_arguments_validated(self):
        llm = FakeLLM([
            [tool_call_event("summarize_column", '{"column": "salary", "operation": "sum"}')],
            [text_event("المجموع "), answer_event("المجموع 4000")],
        ])
        reply, done, _ = await self.collect(self.service(llm, gate=needs_lookup), self.request("كم مجموع salary؟"))
        self.assertEqual(done["tools_used"], ["summarize_column"])
        tool_msg = llm.calls[1]["messages"][-1]
        self.assertIn('"value": 2000', tool_msg["content"])

    async def test_invalid_tool_arguments_return_error_to_model(self):
        llm = FakeLLM([
            [tool_call_event("summarize_column", "not-json")],
            [answer_event("تعذّر حساب ذلك.")],
        ])
        reply, done, _ = await self.collect(self.service(llm), self.request("أي شيء"))
        self.assertEqual(done["status"], "answered")
        tool_msg = llm.calls[1]["messages"][-1]
        self.assertIn('"error"', tool_msg["content"])

    async def test_unknown_tool_is_refused(self):
        llm = FakeLLM([
            [tool_call_event("drop_database", "{}")],
            [answer_event("لا أستطيع ذلك.")],
        ])
        reply, done, _ = await self.collect(self.service(llm), self.request("احذف كل شيء"))
        self.assertEqual(done["status"], "answered")
        tool_msg = llm.calls[1]["messages"][-1]
        self.assertIn("not available", tool_msg["content"])

    async def test_write_tool_produces_proposal_attachment(self):
        async def propose(_user, _args):
            return {"title": "تنظيف مقترح", "rows": 3}

        write_tool = Tool("propose_clean", "propose", _Args, propose, writes=True)
        llm = FakeLLM([
            [tool_call_event("propose_clean")],
            [answer_event("راجِع الاقتراح وأكّده.")],
        ])
        reply, done, _ = await self.collect(
            self.service(llm, tools=[write_tool]), self.request("نظف")
        )
        self.assertEqual(len(done["attachments"]), 1)
        self.assertEqual(done["attachments"][0]["type"], "proposal")
        self.assertEqual(done["attachments"][0]["tool"], "propose_clean")

    async def test_role_filtered_tools_not_offered(self):
        secret = Tool("admin_only", "secret", _Args, _noop, roles={"admin"})
        llm = FakeLLM([[answer_event("لا توجد أدوات خاصة.")]])
        await self.collect(self.service(llm, tools=[secret]), self.request("مرحبا"))
        offered = [t["function"]["name"] for t in llm.calls[0]["options"].get("tools", [])]
        self.assertNotIn("admin_only", offered)
        # With an admin role the tool is offered.
        self.ctx.role = "admin"
        llm2 = FakeLLM([[answer_event("ok")]])
        await self.collect(self.service(llm2, tools=[secret]), self.request("مرحبا"))
        offered2 = [t["function"]["name"] for t in llm2.calls[0]["options"]["tools"]]
        self.assertIn("admin_only", offered2)

    async def test_step_limit_stops_loop_with_incomplete(self):
        scripts = [[tool_call_event("explore_dataset", call_id=f"c{i}")] for i in range(5)]
        llm = FakeLLM(scripts)
        reply, done, _ = await self.collect(self.service(llm), self.request("استكشف"))
        self.assertEqual(done["status"], "incomplete")
        self.assertEqual(done["steps"], 5)
        self.assertIn("لم أستطع", reply)

    async def test_ask_collects_whole_reply(self):
        llm = FakeLLM([[text_event("جزء أول وجزء ثانٍ"), answer_event("جزء أول وجزء ثانٍ")]])
        response = await self.service(llm).ask(self.ctx, self.request("السلام عليكم"))
        self.assertEqual(response.reply, "جزء أول وجزء ثانٍ")
        self.assertEqual(response.attachments, [])


if __name__ == "__main__":
    unittest.main()
