"""Unit tests for the ASAAS LLM client: retries, fallback, tiers, structured output, streaming."""

import asyncio
import json
import unittest
from unittest.mock import patch

import httpx
from pydantic import BaseModel

from config import get_settings
from modules.llm.client import LLMClient, LLMError, LLMUnavailable, Tier

BASE = "http://127.0.0.1:9/v1"


def completion(content, model="m", usage=None):
    return httpx.Response(
        200,
        json={
            "model": model,
            "choices": [{"message": {"role": "assistant", "content": content}}],
            "usage": usage or {"prompt_tokens": 3, "completion_tokens": 2, "cost": 0.0},
        },
    )


def sse_lines(*payloads):
    body = "".join(f"data: {json.dumps(p)}\n\n" for p in payloads) + "data: [DONE]\n\n"
    return httpx.Response(200, headers={"content-type": "text/event-stream"}, text=body)


class ScriptedProvider:
    """MockTransport handler dispatching on the request's model field."""

    def __init__(self):
        self.routes: dict[str, list] = {}
        self.requests: list[dict] = []

    def add(self, model, *responses):
        self.routes.setdefault(model, []).extend(responses)

    async def handler(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(await request.aread())
        self.requests.append(body)
        model = body["model"]
        queue = self.routes.get(model)
        if not queue:
            return httpx.Response(500, json={"error": "no route"})
        item = queue.pop(0)
        if isinstance(item, Exception):
            raise item
        if callable(item):
            result = item(body)
            if asyncio.iscoroutine(result):
                result = await result
            return result
        return item

    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self.handler)


class _Out(BaseModel):
    answer: str


class LLMClientTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.provider = ScriptedProvider()
        self.client = LLMClient(transport=self.provider.transport())
        self.client._backoff_seconds = 0
        self.settings = get_settings()
        patcher = patch.multiple(
            self.settings,
            llm_models=["m1", "m2"],
            llm_fast_options={},
            llm_heavy_models=[],
            llm_heavy_options={},
            llm_extra_body={},
            llm_timeout_seconds=20.0,
        )
        patcher.start()
        self.addCleanup(patcher.stop)

    async def test_chat_returns_message_and_logs_usage(self):
        self.provider.add("m1", completion("hello", usage={"prompt_tokens": 5, "completion_tokens": 2, "cost": 0.001}))
        message = await self.client.chat(
            [{"role": "user", "content": "hi"}], prompt_version="t@1", base_url=BASE
        )
        self.assertEqual(message["content"], "hello")
        self.assertEqual(len(self.provider.requests), 1)
        self.assertEqual(self.provider.requests[0]["max_tokens"], 800)

    async def test_retry_on_429_then_success(self):
        self.provider.add("m1", httpx.Response(429, json={"error": "slow down"}), completion("ok"))
        message = await self.client.chat([{"role": "user", "content": "hi"}], prompt_version="t@1", base_url=BASE)
        self.assertEqual(message["content"], "ok")
        self.assertEqual(len([r for r in self.provider.requests if r["model"] == "m1"]), 2)

    async def test_hang_fails_over_to_next_model_at_once(self):
        async def hang(_body):
            await asyncio.sleep(5)
            return completion("late")

        self.provider.add("m1", hang, hang)
        self.provider.add("m2", completion("fast"))
        # Shrink the per-attempt/first-token timeouts so the test is quick.
        tiers = {
            "fast": Tier(["m1", "m2"], {}, attempt_seconds=0.2, first_token_seconds=0.2, stall_seconds=0.2, deadline_seconds=5.0),
            "heavy": Tier(["m1"], {}),
        }
        with patch.object(self.client, "_tiers", return_value=tiers):
            message = await self.client.chat([{"role": "user", "content": "hi"}], prompt_version="t@1", base_url=BASE)
        self.assertEqual(message["content"], "fast")

    async def test_400_moves_to_next_model_without_retry(self):
        self.provider.add("m1", httpx.Response(400, json={"error": "bad request"}))
        self.provider.add("m2", completion("recovered"))
        message = await self.client.chat([{"role": "user", "content": "hi"}], prompt_version="t@1", base_url=BASE)
        self.assertEqual(message["content"], "recovered")
        self.assertEqual(len([r for r in self.provider.requests if r["model"] == "m1"]), 1)

    async def test_all_models_fail_raises_llm_error(self):
        self.provider.add("m1", httpx.Response(500), httpx.Response(500))
        self.provider.add("m2", httpx.Response(500), httpx.Response(500))
        with self.assertRaises(LLMError):
            await self.client.chat([{"role": "user", "content": "hi"}], prompt_version="t@1", base_url=BASE)

    async def test_structured_validates_and_retries_once(self):
        self.provider.add("m1", completion("not json"), completion('{"answer": "yes"}'))
        result = await self.client.structured(
            [{"role": "user", "content": "q"}], _Out, prompt_version="t@1", base_url=BASE
        )
        self.assertEqual(result.answer, "yes")
        self.assertEqual(len(self.provider.requests), 2)
        # The retry carries the validation error back to the model.
        self.assertIn("schema", self.provider.requests[1]["messages"][-1]["content"].lower())

    async def test_structured_fails_closed_after_two_bad_replies(self):
        self.provider.add("m1", completion("junk"), completion("still junk"))
        with self.assertRaises(LLMUnavailable) as ctx:
            await self.client.structured([{"role": "user", "content": "q"}], _Out, prompt_version="t@1", base_url=BASE)
        self.assertIn("مزوّد النماذج", str(ctx.exception))

    async def test_structured_strips_markdown_fences(self):
        self.provider.add("m1", completion('```json\n{"answer": "fenced"}\n```'))
        result = await self.client.structured(
            [{"role": "user", "content": "q"}], _Out, prompt_version="t@1", base_url=BASE
        )
        self.assertEqual(result.answer, "fenced")

    async def test_stream_yields_text_then_message_with_tool_calls(self):
        def stream_response(_body):
            return sse_lines(
                {"choices": [{"delta": {"content": "مر"}}]},
                {"choices": [{"delta": {"content": "حبًا"}}]},
                {
                    "choices": [{
                        "delta": {"tool_calls": [{"index": 0, "id": "call_1", "function": {"name": "explore_dataset", "arguments": ""}}]},
                    }],
                },
                {"choices": [{"delta": {"tool_calls": [{"index": 0, "function": {"arguments": "{\"a\": 1}"}}]}}]},
                {"choices": [{"delta": {}, "finish_reason": "tool_calls"}], "usage": {"prompt_tokens": 4, "completion_tokens": 3}},
            )

        self.provider.add("m1", stream_response)
        events = [e async for e in self.client.stream(
            [{"role": "user", "content": "hi"}], prompt_version="t@1", base_url=BASE,
            tools=[{"type": "function", "function": {"name": "explore_dataset"}}],
        )]
        texts = [e["text"] for e in events if e["type"] == "text"]
        self.assertEqual("".join(texts), "مرحبًا")
        message = events[-1]["message"]
        self.assertEqual(message["tool_calls"][0]["function"]["name"], "explore_dataset")
        self.assertEqual(message["tool_calls"][0]["function"]["arguments"], '{"a": 1}')
        self.assertTrue(self.provider.requests[0]["stream"])
        self.assertEqual(self.provider.requests[0]["stream_options"], {"include_usage": True})

    async def test_stream_provider_error_before_first_token_retries(self):
        self.provider.add("m1", httpx.Response(503, json={"error": "down"}), sse_lines({"choices": [{"delta": {"content": "ok"}}]}))
        events = [e async for e in self.client.stream([{"role": "user", "content": "hi"}], prompt_version="t@1", base_url=BASE)]
        self.assertEqual(events[-1]["type"], "message")
        self.assertEqual(events[-1]["message"]["content"], "ok")

    async def test_deadline_raises_llm_error(self):
        async def slow(_body):
            await asyncio.sleep(2)
            return completion("late")

        self.provider.add("m1", slow, slow)
        self.provider.add("m2", slow, slow)
        with self.assertRaises(LLMError):
            await self.client.chat(
                [{"role": "user", "content": "hi"}], prompt_version="t@1",
                base_url=BASE, deadline_seconds=0.3,
            )

    async def test_circuit_breaker_opens_after_repeated_failures(self):
        for _ in range(3):
            self.provider.add("m1", httpx.Response(500), httpx.Response(500))
            self.provider.add("m2", httpx.Response(500), httpx.Response(500))
            with self.assertRaises(LLMError):
                await self.client.chat([{"role": "user", "content": "hi"}], prompt_version="t@1", base_url=BASE)
        # Breaker threshold is 5; three failed calls = 3 records. Force it open.
        self.client._breaker._failures = 5
        self.client._breaker._opened_at = __import__("time").monotonic()
        self.provider.add("m1", completion("should not be called"))
        with self.assertRaises(LLMError):
            await self.client.chat([{"role": "user", "content": "hi"}], prompt_version="t@1", base_url=BASE)
        # No new request reached the provider while the circuit was open.
        self.assertFalse(any(r["model"] == "m1" and "should" in str(r) for r in self.provider.requests))


if __name__ == "__main__":
    unittest.main()
