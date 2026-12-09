"""Maps evaluation feature names to the code under test."""

from __future__ import annotations

from evals.run_eval import collect
from evals.setup import get_assistant, get_assistant_context
from modules.assistant.service import AskRequest


async def assistant(case_input: dict) -> dict:
    service = get_assistant()
    context = get_assistant_context()
    request = AskRequest(messages=[{"role": "user", "content": case_input["text"]}])
    return await collect(service.events(context, request))


FEATURES = {"assistant": assistant}
