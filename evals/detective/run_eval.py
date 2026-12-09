"""Evaluation runner for ASAAS Data Detective Agent."""

import asyncio
import json
import tempfile
from math import ceil
from pathlib import Path
from statistics import median
from time import perf_counter
from unittest.mock import patch

from data_detective_agent import DataDetectiveAgent


async def main() -> None:
    agent = DataDetectiveAgent()
    with tempfile.TemporaryDirectory() as tmp, patch.object(agent.settings, "llm_api_key", ""):
        csv_p = Path(tmp) / "test.csv"
        csv_p.write_text("name,dept,salary\nAli,AI,1000\nAli,AI,1000\nSara,RND,\n", encoding="utf-8")
        cases_file = Path(__file__).parent / "cases.jsonl"
        cases = [json.loads(line) for line in cases_file.read_text(encoding="utf-8").splitlines() if line.strip()]
        original = csv_p.read_bytes()
        durations = []
        for c in cases:
            dataset = None if c.get("no_dataset") else str(csv_p)
            output = csv_p.with_name("cleaned.csv") if c.get("confirm") else None
            start = perf_counter()
            res, _ = await agent.run_turn("eval_sess", c["input"], dataset, [], confirmed_output=output)
            durations.append((perf_counter() - start) * 1000)
            assert res.tool_used == c["expected_tool"], f"{c['id']} expected {c['expected_tool']} got {res.tool_used}"
            assert res.verification.verified == c["must_verify"], f"{c['id']} not verified"
            if c.get("must_confirm_mutation"):
                assert res.verification.mutation_confirmed and res.verification.diff_summary, f"{c['id']} missing mutation confirm"
                assert output.is_file() and output.read_bytes() != original
            if c.get("expected_reply"):
                assert c["expected_reply"] in res.reply, f"{c['id']} missing response evidence"
            assert csv_p.read_bytes() == original, f"{c['id']} changed the original file"
            print(f"PASS {c['id']}: tool={res.tool_used}, verified={res.verification.verified}")
        print(f"{len(cases)} cases, p50={median(durations):.0f} ms, p95={sorted(durations)[ceil(len(durations) * .95) - 1]:.0f} ms")


if __name__ == "__main__":
    asyncio.run(main())
