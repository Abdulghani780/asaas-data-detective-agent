"""Test wiring for evaluations: builds the real assistant service on a temp dataset.

Requires a configured provider (LLM_API_KEY or a connected runtime provider);
cases fail honestly as provider errors when none is configured.
"""

from __future__ import annotations

import tempfile
from pathlib import Path

from modules.assistant.service import AssistantService
from modules.detective.assistant_tools import DatasetContext, build_tools, needs_lookup
from modules.llm.client import LLMClient
from modules.llm.prompts import load_prompt

PROMPTS = Path(__file__).parents[1] / "prompts"


class _Harness:
    def __init__(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        csv_path = Path(self._tmp.name) / "data.csv"
        csv_path.write_text(
            "name,dept,salary\nAli,AI,1000\nAli,AI,1000\nSara,RND,\nOmar,AI,3000\n",
            encoding="utf-8",
        )
        self.context = DatasetContext(session_id="eval", dataset_path=str(csv_path), user_id="eval")
        system_prompt, version = load_prompt(PROMPTS, "assistant_system")
        self.service = AssistantService(
            LLMClient(),
            build_tools(self.context),
            system_prompt,
            version,
            needs_lookup=needs_lookup,
        )


_harness: _Harness | None = None


def get_assistant() -> AssistantService:
    global _harness
    if _harness is None:
        _harness = _Harness()
    return _harness.service


def get_assistant_context() -> DatasetContext:
    global _harness
    if _harness is None:
        _harness = _Harness()
    return _harness.context
