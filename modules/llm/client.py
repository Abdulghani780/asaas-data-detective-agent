"""Shared LLM provider client following the ASAAS AI Foundation.

This is the only module that talks to the model provider (any
OpenAI-compatible endpoint, OpenRouter by default). It owns:

- model tiers: ``fast`` for anything a user waits on (reasoning off/low via
  tier options), ``heavy`` for background work;
- a time limit per attempt and an overall deadline per call, so retries and
  model fallback never add up to minutes;
- fail-over to the next model as soon as one hangs, and bounded retries with
  backoff on rate limits, server errors and network failures;
- no retry on a 400-class error (a bad request fails again), but a move to
  the next model, which may support the option that failed;
- streaming with the same retries and fallback until the first token, and a
  limit on silence after it;
- a simple circuit breaker so a dead provider is not hammered by every call;
- one log line per call with model, prompt version, latency, time to first
  token, tokens, cached tokens and cost;
- ``LLMError`` when nothing worked, so callers show a retryable message
  instead of inventing an answer.

Runtime provider configuration (``connect_and_list_models`` /
``select_model``) is preserved: an explicitly connected provider overrides
the settings for base URL, API key and active model.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import time
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, TypeVar

import httpx
from pydantic import BaseModel, ValidationError

from config import get_settings

logger = logging.getLogger(__name__)
StructuredResult = TypeVar("StructuredResult", bound=BaseModel)

RETRYABLE_STATUS = {408, 409, 425, 429, 500, 502, 503, 504}
UNAVAILABLE = "تعذّر الوصول إلى مزوّد النماذج. حاول مجددًا أو استخدم أدوات التحليل المحلية."
UNPARSEABLE = "تعذّر فهم جواب مزوّد النماذج. حاول مجددًا أو اختر أداة تحليل مباشرةً."

# Provider-specific request options that only some endpoints understand.
# They are dropped for providers that would reject them (local servers like
# Ollama, or any non-OpenRouter host) so a default fast-tier "reasoning off"
# never breaks a self-hosted provider.
_PROVIDER_OPTIONS = {"reasoning", "reasoning_effort"}


class LLMError(Exception):
    """No usable answer: callers show a retryable message, never a made-up one."""


class LLMUnavailable(LLMError):
    """Provider-side failure. Kept for the detective router's 503 mapping."""


class _StreamFailed(Exception):
    """The provider reported an error inside a stream."""


class _CircuitBreaker:
    """Opens after repeated failures so a dead provider fails fast."""

    def __init__(self, threshold: int = 5, cooldown_seconds: float = 30.0) -> None:
        self._threshold = threshold
        self._cooldown = cooldown_seconds
        self._failures = 0
        self._opened_at: float | None = None

    def allow(self) -> bool:
        if self._opened_at is None:
            return True
        if time.monotonic() - self._opened_at >= self._cooldown:
            self._opened_at = None
            self._failures = 0
            return True
        return False

    def record(self, ok: bool) -> None:
        if ok:
            self._failures = 0
            self._opened_at = None
            return
        self._failures += 1
        if self._failures >= self._threshold:
            logger.warning("llm circuit breaker opened after %d failures", self._failures)
            self._opened_at = time.monotonic()


@dataclass
class Tier:
    """The models for one kind of work, preferred first, and how long the user may wait."""

    models: list[str]
    options: dict[str, Any] = field(default_factory=dict)  # provider options, e.g. reasoning effort
    attempt_seconds: float = 12.0  # one whole non-streamed attempt on one model
    first_token_seconds: float = 6.0  # streaming: a model that has not started by then is stuck
    stall_seconds: float = 10.0  # streaming: the longest silence allowed once the answer started
    deadline_seconds: float = 25.0  # the whole call, across retries and fallbacks


def _is_local(url: httpx.URL) -> bool:
    return url.host in {"localhost", "127.0.0.1", "::1"}


def _provider_url(value: str) -> httpx.URL:
    try:
        url = httpx.URL(value)
    except httpx.InvalidURL:
        raise ValueError("رابط مزوّد النماذج غير صالح.") from None
    if not url.host or url.userinfo or url.query or url.fragment:
        raise ValueError("استخدم رابطًا مباشرًا لمزوّد النماذج دون بيانات اعتماد في الرابط.")
    if url.scheme != "https" and not (url.scheme == "http" and _is_local(url)):
        raise ValueError("استخدم HTTPS للمزوّد الخارجي أو رابط HTTP على الجهاز نفسه.")
    return url


class LLMClient:
    """Single OpenAI-compatible provider boundary using httpx."""

    RUNTIME_STORE = Path("data/llm_runtime.json")

    def __init__(
        self,
        transport: httpx.AsyncBaseTransport | None = None,
        runtime_store: Path | None = None,
    ) -> None:
        self.settings = get_settings()
        self.runtime_base_url: str | None = None
        self.runtime_api_key: str | None = None
        self.runtime_model: str | None = None
        self.runtime_models: list[str] = []
        self._transport = transport
        self._runtime_store = runtime_store or (None if os.environ.get("PYTEST_CURRENT_TEST") else self.RUNTIME_STORE)
        self._clients: dict[str, httpx.AsyncClient] = {}
        self._attempts_per_model = 2
        self._backoff_seconds = 0.5
        self._stream_usage = True
        self._breaker = _CircuitBreaker()
        if transport is None and self._runtime_store is not None:
            self._load_runtime_store()

    def _load_runtime_store(self) -> None:
        try:
            if not self._runtime_store or not self._runtime_store.is_file():
                return
            data = json.loads(self._runtime_store.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                self.runtime_base_url = data.get("base_url") or None
                self.runtime_api_key = data.get("api_key") or None
                self.runtime_model = data.get("active_model") or None
                models = data.get("models")
                if isinstance(models, list):
                    self.runtime_models = [str(m) for m in models if m]
        except Exception as exc:
            logger.warning("Failed to load runtime LLM config: %s", exc)

    def _save_runtime_store(self) -> None:
        if self._transport is not None or self._runtime_store is None:
            return
        try:
            self._runtime_store.parent.mkdir(parents=True, exist_ok=True)
            payload = {
                "base_url": self.runtime_base_url,
                "api_key": self.runtime_api_key,
                "active_model": self.runtime_model,
                "models": self.runtime_models,
            }
            self._runtime_store.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        except Exception as exc:
            logger.warning("Failed to persist runtime LLM config: %s", exc)

    # ------------------------------------------------------------------
    # Configuration resolution
    # ------------------------------------------------------------------

    def _effective_base_url(self, override_base_url: str | None = None) -> str:
        raw = (override_base_url or self.runtime_base_url or self.settings.llm_base_url).strip()
        return raw.rstrip("/")

    def _effective_api_key(self, override_api_key: str | None = None) -> str:
        active = self.runtime_api_key if self.runtime_api_key is not None else self.settings.llm_api_key
        return (override_api_key if override_api_key is not None else active).strip()

    def _effective_model(self, override_model: str | None = None) -> str:
        return (override_model or self.runtime_model or self.settings.llm_model_fast).strip()

    def _tiers(self) -> dict[str, Tier]:
        s = self.settings
        fast_models = list(s.llm_models) or [s.llm_model_fast]
        heavy_models = list(s.llm_heavy_models) or fast_models
        return {
            "fast": Tier(
                fast_models,
                dict(s.llm_fast_options),
                attempt_seconds=45.0,
                first_token_seconds=25.0,
                stall_seconds=25.0,
                deadline_seconds=max(45.0, s.llm_timeout_seconds),
            ),
            "heavy": Tier(
                heavy_models,
                dict(s.llm_heavy_options),
                attempt_seconds=60.0,
                first_token_seconds=30.0,
                stall_seconds=30.0,
                deadline_seconds=120.0,
            ),
        }

    def _models_for(self, tier: str, override_model: str | None) -> list[str]:
        if override_model and override_model.strip():
            return [override_model.strip()]
        if self.runtime_model:
            return [self.runtime_model]
        models = self._tiers()[tier].models
        return [m for m in models if m] or [self.settings.llm_model_fast]

    def _connection(self, override_base_url: str | None, override_api_key: str | None) -> tuple[str, str, httpx.URL]:
        base = self._effective_base_url(override_base_url)
        key = self._effective_api_key(override_api_key)
        return base, key, _provider_url(base)

    def is_configured(self, override_api_key: str | None = None) -> bool:
        key = self._effective_api_key(override_api_key)
        base = self._effective_base_url()
        # Local servers (e.g. Ollama) can work without a key when explicitly connected
        if self.runtime_base_url and _is_local(httpx.URL(base)):
            return True
        return bool(key)

    def get_status(self) -> dict[str, Any]:
        return {
            "connected": self.is_configured(),
            "base_url": self._effective_base_url(),
            "active_model": self._effective_model(),
            "models": list(self.runtime_models),
        }

    # ------------------------------------------------------------------
    # Provider connection management (runtime overrides)
    # ------------------------------------------------------------------

    async def connect_and_list_models(
        self,
        base_url: str,
        api_key: str = "",
        preferred_model: str | None = None,
    ) -> dict[str, Any]:
        clean_url = str(_provider_url(base_url.strip())).rstrip("/")

        clean_key = api_key.strip() or (self.runtime_api_key or "")
        headers: dict[str, str] = {"Content-Type": "application/json"}
        if clean_key:
            headers["Authorization"] = f"Bearer {clean_key}"

        models_url = f"{clean_url}/models"
        client = self._client_for(clean_url)
        resp = await client.get("/models", headers=headers, timeout=15)
        resp.raise_for_status()
        payload = resp.json()

        raw_data = payload.get("data") if isinstance(payload, dict) else None
        models: list[str] = []
        if isinstance(raw_data, list):
            for item in raw_data:
                if isinstance(item, dict) and item.get("id"):
                    models.append(str(item["id"]))
        elif isinstance(payload, dict) and isinstance(payload.get("models"), list):
            # Fallback for Ollama /api/tags style if used
            for item in payload["models"]:
                if isinstance(item, dict) and item.get("name"):
                    models.append(str(item["name"]))

        models = sorted(set(models))
        if not models:
            raise ValueError("تم الاتصال بنجاح ولكن لم يرجع المزود أي نماذج متاحة.")

        chosen = (
            preferred_model
            if preferred_model and preferred_model in models
            else (self.runtime_model if self.runtime_model in models else models[0])
        )

        self.runtime_base_url = clean_url
        self.runtime_api_key = clean_key
        self.runtime_models = models
        self.runtime_model = chosen
        self._save_runtime_store()

        logger.info("Connected LLM provider host=%s models_count=%d active_model=%s", httpx.URL(clean_url).host, len(models), chosen)
        return self.get_status()

    def select_model(self, model_name: str) -> dict[str, Any]:
        clean = model_name.strip()
        if clean not in self.runtime_models:
            raise ValueError("اختر نموذجًا من نتائج المزوّد المتصل.")
        self.runtime_model = clean
        self._save_runtime_store()
        return self.get_status()

    # ------------------------------------------------------------------
    # HTTP plumbing
    # ------------------------------------------------------------------

    def _client_for(self, base_url: str) -> httpx.AsyncClient:
        """One keep-alive client per provider base URL (created once, shared).

        When a transport is injected (tests), clients are built on it but keep
        the effective base URL so request paths and hosts look real."""
        client = self._clients.get(base_url)
        if client is None:
            client = httpx.AsyncClient(
                base_url=base_url,
                transport=self._transport,
                timeout=httpx.Timeout(90, connect=3),  # safety net; each call is bounded by its tier
                limits=httpx.Limits(max_connections=100, max_keepalive_connections=20, keepalive_expiry=120),
            )
            self._clients[base_url] = client
        return client

    async def aclose(self) -> None:
        for client in self._clients.values():
            await client.aclose()
        self._clients.clear()

    def _headers(self, api_key: str) -> dict[str, str]:
        headers = {
            "Content-Type": "application/json",
            "HTTP-Referer": "https://ai-asaas.com",
            "X-Title": "ASAAS Data Detective Agent",
        }
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"
        return headers

    def _extra_body(self, provider: httpx.URL) -> dict[str, Any]:
        """Provider-wide options merged last so no call can drop the privacy setting."""
        extra = dict(self.settings.llm_extra_body or {})
        if provider.host == "openrouter.ai":
            provider_opts = dict(extra.get("provider") or {})
            provider_opts.setdefault("data_collection", "deny")
            extra["provider"] = provider_opts
        return extra

    def _tier_options(self, plan: Tier, provider: httpx.URL) -> dict[str, Any]:
        """Tier options minus keys the effective provider would reject."""
        options = dict(plan.options)
        if provider.host != "openrouter.ai" and not _is_local(provider):
            # Only OpenRouter-style endpoints understand `reasoning`; other
            # providers get their own knobs via llm_*_options if needed.
            options = {k: v for k, v in options.items() if k not in _PROVIDER_OPTIONS}
        return options

    def _body(
        self,
        plan: Tier,
        model: str,
        messages: list[dict[str, Any]],
        max_tokens: int,
        temperature: float,
        options: dict[str, Any],
        provider: httpx.URL,
    ) -> dict[str, Any]:
        return {
            "model": model,
            "messages": messages,
            "max_tokens": min(self.settings.llm_max_tokens, max_tokens),
            "temperature": temperature,
            **options,
            **self._tier_options(plan, provider),
            **self._extra_body(provider),
        }

    async def _pause(self, attempt: int, deadline: float) -> None:
        left = deadline - asyncio.get_running_loop().time()
        await asyncio.sleep(max(0.0, min(self._backoff_seconds * 2**attempt, left)))

    # ------------------------------------------------------------------
    # Model calls
    # ------------------------------------------------------------------

    async def chat(
        self,
        messages: list[dict[str, Any]],
        *,
        prompt_version: str,
        tier: str = "fast",
        max_tokens: int = 800,
        temperature: float = 0.2,
        deadline_seconds: float | None = None,
        model: str | None = None,
        api_key: str | None = None,
        base_url: str | None = None,
        **options: Any,
    ) -> dict[str, Any]:
        """Returns the assistant message; raises LLMError when every model failed."""
        message, _, _ = await self._complete(
            messages,
            prompt_version=prompt_version,
            tier=tier,
            max_tokens=max_tokens,
            temperature=temperature,
            deadline_seconds=deadline_seconds,
            model=model,
            api_key=api_key,
            base_url=base_url,
            **options,
        )
        return message

    async def _complete(
        self,
        messages: list[dict[str, Any]],
        *,
        prompt_version: str,
        tier: str,
        max_tokens: int,
        temperature: float,
        deadline_seconds: float | None,
        model: str | None,
        api_key: str | None,
        base_url: str | None,
        **options: Any,
    ) -> tuple[dict[str, Any], str, dict[str, Any] | None]:
        """One non-streamed call: returns (message, model_used, usage)."""
        plan = self._tiers()[tier]
        models = self._models_for(tier, model)
        base, key, provider = self._connection(base_url, api_key)
        if not key and not _is_local(provider):
            raise ValueError("LLM API key is not configured.")
        client = self._client_for(base)
        headers = self._headers(key)

        loop = asyncio.get_running_loop()
        deadline = loop.time() + min(plan.deadline_seconds, deadline_seconds or plan.deadline_seconds)
        if not self._breaker.allow():
            logger.warning("llm circuit open prompt=%s", prompt_version)
            raise LLMError(UNAVAILABLE)
        try:
            for chosen in models:
                for attempt in range(self._attempts_per_model):
                    remaining = deadline - loop.time()
                    if remaining <= 0:
                        logger.warning("llm deadline passed prompt=%s", prompt_version)
                        raise LLMError(UNAVAILABLE)
                    body = self._body(plan, chosen, messages, max_tokens, temperature, options, provider)
                    started = time.perf_counter()
                    try:
                        async with asyncio.timeout(min(plan.attempt_seconds, remaining)):
                            response = await client.post("chat/completions", headers=headers, json=body)
                    except (TimeoutError, httpx.TimeoutException):
                        # A model that hangs once usually hangs again: fail over at once.
                        logger.warning("llm timeout model=%s attempt=%s", chosen, attempt)
                        break
                    except httpx.TransportError as error:
                        logger.warning("llm transport error model=%s attempt=%s: %s", chosen, attempt, type(error).__name__)
                        await self._pause(attempt, deadline)
                        continue
                    if response.status_code in RETRYABLE_STATUS:
                        logger.warning("llm retryable status=%s model=%s attempt=%s", response.status_code, chosen, attempt)
                        await self._pause(attempt, deadline)
                        continue
                    if response.status_code >= 400:
                        # Bad request, auth or unsupported option: retrying the same
                        # model will not help, but the next model may support it.
                        logger.error("llm error status=%s model=%s body=%s", response.status_code, chosen, response.text[:300])
                        break
                    try:
                        data = response.json()
                    except ValueError:
                        logger.error("llm reply not json model=%s", chosen)
                        break
                    if not data.get("choices"):
                        logger.error("llm reply without choices model=%s body=%s", chosen, str(data)[:300])
                        break
                    usage = data.get("usage")
                    _log_ok(data.get("model", chosen), prompt_version, started, None, usage)
                    return data["choices"][0]["message"], chosen, usage
            raise LLMError(UNAVAILABLE)
        except LLMError:
            self._breaker.record(False)
            raise

    async def stream(
        self,
        messages: list[dict[str, Any]],
        *,
        prompt_version: str,
        tier: str = "fast",
        max_tokens: int = 800,
        temperature: float = 0.2,
        deadline_seconds: float | None = None,
        model: str | None = None,
        api_key: str | None = None,
        base_url: str | None = None,
        **options: Any,
    ) -> AsyncIterator[dict[str, Any]]:
        """Yields {"type": "text", "text": ...} as the answer is written, then one
        {"type": "message", "message": {...}} with the whole content and any tool calls.

        Until the first token arrives, a stuck model fails over to the next one and
        rate limits or server errors are retried as in ``chat``. After text has been
        shown there is no fallback (the user already sees part of an answer), so a
        failure raises LLMError."""
        plan = self._tiers()[tier]
        models = self._models_for(tier, model)
        base, key, provider = self._connection(base_url, api_key)
        if not key and not _is_local(provider):
            raise ValueError("LLM API key is not configured.")
        client = self._client_for(base)
        headers = self._headers(key)

        loop = asyncio.get_running_loop()
        deadline = loop.time() + min(plan.deadline_seconds, deadline_seconds or plan.deadline_seconds)
        if not self._breaker.allow():
            logger.warning("llm circuit open prompt=%s", prompt_version)
            raise LLMError(UNAVAILABLE)
        succeeded = False
        try:
            for chosen in models:
                for attempt in range(self._attempts_per_model):
                    remaining = deadline - loop.time()
                    if remaining <= 0:
                        logger.warning("llm deadline passed prompt=%s", prompt_version)
                        raise LLMError(UNAVAILABLE)
                    body = self._body(plan, chosen, messages, max_tokens, temperature, options, provider) | {"stream": True}
                    if self._stream_usage:
                        body["stream_options"] = {"include_usage": True}
                    started = time.perf_counter()
                    first_ms: float | None = None
                    text: list[str] = []
                    calls: dict[int, dict[str, Any]] = {}
                    usage: dict[str, Any] | None = None
                    complete = False
                    retry = True  # if this attempt gives no answer: True retries, False moves on
                    try:
                        async with asyncio.timeout(min(plan.first_token_seconds, remaining)) as wait:
                            # The read timeout is the longest silence allowed between chunks.
                            async with client.stream(
                                "POST", "chat/completions", headers=headers, json=body,
                                timeout=httpx.Timeout(plan.stall_seconds, connect=3.0),
                            ) as response:
                                if response.status_code >= 400:
                                    await response.aread()
                                    retry = response.status_code in RETRYABLE_STATUS
                                    logger.warning("llm stream status=%s model=%s body=%s", response.status_code, chosen, response.text[:300])
                                else:
                                    async for line in response.aiter_lines():
                                        if not line.startswith("data:"):
                                            continue  # blank separators and ": keep-alive" comments
                                        payload = line[5:].strip()
                                        if payload == "[DONE]":
                                            break
                                        chunk = json.loads(payload)
                                        if "error" in chunk:
                                            raise _StreamFailed(str(chunk["error"])[:300])
                                        usage = chunk.get("usage") or usage
                                        for choice in chunk.get("choices") or []:
                                            delta = choice.get("delta") or {}
                                            _merge_tool_calls(calls, delta.get("tool_calls") or [])
                                            if first_ms is None and (delta.get("content") or delta.get("tool_calls")):
                                                first_ms = (time.perf_counter() - started) * 1000
                                                wait.reschedule(None)  # it started: stall_seconds applies now
                                            if delta.get("content"):
                                                text.append(delta["content"])
                                                yield {"type": "text", "text": delta["content"]}
                                    complete = True
                    except (TimeoutError, httpx.HTTPError, ValueError, _StreamFailed) as error:
                        if text:
                            logger.error("llm stream broke after text model=%s: %s", chosen, type(error).__name__)
                            raise LLMError("تعذّر إكمال الجواب. حاول مرة أخرى.") from error
                        # A model that hangs once usually hangs again: fail over.
                        # Other failures are retried.
                        retry = not isinstance(error, (TimeoutError, httpx.TimeoutException))
                        logger.warning("llm stream failed model=%s attempt=%s: %s", chosen, attempt, type(error).__name__)
                    if complete and (text or calls):
                        _log_ok(chosen, prompt_version, started, first_ms, usage)
                        succeeded = True
                        message: dict[str, Any] = {"role": "assistant", "content": "".join(text) or None}
                        if calls:
                            message["tool_calls"] = [calls[i] for i in sorted(calls)]
                        yield {"type": "message", "message": message}
                        return
                    if complete:
                        logger.warning("llm stream empty model=%s", chosen)
                        retry = False
                    if not retry:
                        break
                    await self._pause(attempt, deadline)
            raise LLMError(UNAVAILABLE)
        except LLMError:
            if not succeeded:
                self._breaker.record(False)
            raise
        finally:
            if succeeded:
                self._breaker.record(True)

    async def structured(
        self,
        messages: list[dict[str, str]],
        schema: type[StructuredResult],
        *,
        prompt_version: str,
        tier: str = "fast",
        max_tokens: int = 300,
        temperature: float = 0.0,
        model: str | None = None,
        api_key: str | None = None,
        base_url: str | None = None,
        **options: Any,
    ) -> StructuredResult:
        """Asks for JSON matching ``schema``, validates it, and retries once with the error."""
        response_format = {
            "type": "json_schema",
            "json_schema": {"name": schema.__name__, "schema": schema.model_json_schema()},
        }
        conversation: list[dict[str, Any]] = list(messages)
        try:
            for _ in range(2):
                message = await self.chat(
                    conversation,
                    prompt_version=prompt_version,
                    tier=tier,
                    max_tokens=max_tokens,
                    temperature=temperature,
                    response_format=response_format,
                    model=model,
                    api_key=api_key,
                    base_url=base_url,
                    **options,
                )
                content = _strip_fences(message.get("content") or "")
                try:
                    return schema.model_validate_json(content)
                except ValidationError as error:
                    logger.warning("llm output invalid prompt=%s errors=%s", prompt_version, error.error_count())
                    conversation = [
                        *conversation,
                        {"role": "assistant", "content": content},
                        {
                            "role": "user",
                            "content": (
                                "That reply did not match the required JSON schema:\n"
                                f"{error}\nReply again with the JSON object only."
                            ),
                        },
                    ]
        except LLMError as error:
            raise LLMUnavailable(str(error) or UNAVAILABLE) from error
        raise LLMUnavailable(UNPARSEABLE)

    # ------------------------------------------------------------------
    # Compatibility wrappers
    # ------------------------------------------------------------------

    async def chat_completion(
        self,
        messages: list[dict[str, str]],
        model: str | None = None,
        api_key: str | None = None,
        base_url: str | None = None,
        temperature: float = 0.2,
        prompt_version: str | None = None,
        max_tokens: int | None = None,
        **options: Any,
    ) -> dict[str, Any]:
        """Legacy single-shot completion used by older callers."""
        message, used_model, usage = await self._complete(
            messages,
            prompt_version=prompt_version or "unversioned",
            tier="fast",
            max_tokens=max_tokens or self.settings.llm_max_tokens,
            temperature=temperature,
            deadline_seconds=None,
            model=model,
            api_key=api_key,
            base_url=base_url,
            **options,
        )
        return {"content": message.get("content"), "model": used_model, "usage": usage or {}}


def _merge_tool_calls(calls: dict[int, dict[str, Any]], parts: list[dict[str, Any]]) -> None:
    """Streams send each tool call in pieces: the id and name once, the arguments in fragments."""
    for part in parts:
        index = part.get("index", 0)
        slot = calls.setdefault(index, {"id": f"call_{index}", "type": "function", "function": {"name": "", "arguments": ""}})
        if part.get("id"):
            slot["id"] = part["id"]
        function = part.get("function") or {}
        slot["function"]["name"] = slot["function"]["name"] or function.get("name") or ""
        slot["function"]["arguments"] += function.get("arguments") or ""


def _log_ok(model: str, prompt_version: str, started: float, first_ms: float | None, usage: dict[str, Any] | None) -> None:
    usage = usage or {}
    logger.info(
        "llm ok model=%s prompt=%s ms=%d first_ms=%s in=%s cached=%s out=%s cost=%s",
        model,
        prompt_version,
        (time.perf_counter() - started) * 1000,
        None if first_ms is None else round(first_ms),
        usage.get("prompt_tokens"),
        (usage.get("prompt_tokens_details") or {}).get("cached_tokens"),
        usage.get("completion_tokens"),
        usage.get("cost"),
    )


def _strip_fences(text: str) -> str:
    """Some models wrap JSON in ```json fences even when asked not to."""
    text = text.strip()
    if text.startswith("```"):
        text = text.split("\n", 1)[1] if "\n" in text else ""
        text = text.rsplit("```", 1)[0]
    return text.strip()
