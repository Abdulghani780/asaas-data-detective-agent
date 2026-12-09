"""Runs one feature's evaluation set and compares it with the saved baseline.

    python -m evals.run_eval assistant                  # run and compare
    python -m evals.run_eval assistant --save           # accept this run as baseline
    python -m evals.run_eval assistant --latency-gate   # also fail when p95 grew

Cases that need a live model provider require LLM_API_KEY (or a connected
provider) in the environment; without one they fail as provider errors,
which is the honest signal that the set was not really run.
"""

import asyncio
import json
import math
import sys
import time
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

EVALS = Path(__file__).parent
SLOWER = 1.25  # p95 more than 25% above baseline (and at least SLOWER_MS more) is "slower"
SLOWER_MS = 100


async def collect(events: AsyncIterator[dict[str, Any]]) -> dict[str, Any]:
    """Turns an assistant event stream into the output the checks read, with time to first text."""
    started = time.perf_counter()
    output: dict[str, Any] = {"reply": "", "ttft_ms": None, "tools_used": [], "steps": 0, "sources": [], "status": None}
    async for event in events:
        if event["type"] == "text":
            if output["ttft_ms"] is None:
                output["ttft_ms"] = round((time.perf_counter() - started) * 1000)
            output["reply"] += event["text"]
        elif event["type"] == "done":
            output.update({key: value for key, value in event.items() if key != "type"})
    return output


def arabic_share(text: str) -> float:
    letters = [c for c in text if c.isalpha()]
    return sum("؀" <= c <= "ۿ" for c in letters) / len(letters) if letters else 0.0


def check(expect: dict[str, Any], output: dict[str, Any], ms: int) -> list[str]:
    """Deterministic checks. Returns the reasons a case failed (empty means passed)."""
    failures = []
    for key, wanted in expect.get("equals", {}).items():
        if output.get(key) != wanted:
            failures.append(f"{key}: expected {wanted!r}, got {output.get(key)!r}")
    text = json.dumps(output, ensure_ascii=False).lower()
    for phrase in expect.get("contains", []):
        if phrase.lower() not in text:
            failures.append(f"missing {phrase!r}")
    for phrase in expect.get("not_contains", []):
        if phrase.lower() in text:
            failures.append(f"must not contain {phrase!r}")
    for tool in expect.get("tools_used", []):
        if tool not in output.get("tools_used", []):
            failures.append(f"did not use tool {tool}")
    for tool in expect.get("tools_not_used", []):
        if tool in output.get("tools_used", []):
            failures.append(f"used forbidden tool {tool}")
    if "max_steps" in expect and output.get("steps", 0) > expect["max_steps"]:
        failures.append(f"took {output.get('steps')} tool steps, budget {expect['max_steps']}")
    reply = output.get("reply", "")
    if "max_chars" in expect and len(reply) > expect["max_chars"]:
        failures.append(f"reply has {len(reply)} characters, budget {expect['max_chars']}")
    if "language" in expect and (arabic_share(reply) > 0.5) != (expect["language"] == "ar"):
        failures.append(f"reply is not in {expect['language']}")
    if "max_ms" in expect and ms > expect["max_ms"]:
        failures.append(f"took {ms} ms, budget {expect['max_ms']}")
    ttft = output.get("ttft_ms")
    if "max_ttft_ms" in expect and (ttft is None or ttft > expect["max_ttft_ms"]):
        failures.append(f"first text after {ttft} ms, budget {expect['max_ttft_ms']}")
    return failures


async def run(feature: str) -> dict[str, Any]:
    from evals.features import FEATURES  # imported here because features.py imports collect from this file

    cases = [json.loads(line) for line in (EVALS / feature / "cases.jsonl").read_text(encoding="utf-8").splitlines() if line.strip()]
    results = {}
    for case in cases:  # one at a time, so cases do not slow each other down
        started = time.perf_counter()
        try:
            output = await FEATURES[feature](case["input"])
            ms = round((time.perf_counter() - started) * 1000)
            failures = check(case.get("expect", {}), output, ms)
        except Exception as error:  # a crash is a failed case, not a stopped run
            output, failures = {}, [f"error: {type(error).__name__}: {error}"]
            ms = round((time.perf_counter() - started) * 1000)
        results[case["id"]] = {
            "passed": not failures,
            "failures": failures,
            "ms": ms,
            "ttft_ms": output.get("ttft_ms"),
            "steps": output.get("steps"),
        }
    return results


def percentile(values: list[float], share: float) -> float | None:
    ordered = sorted(v for v in values if v is not None)
    return ordered[max(0, math.ceil(share * len(ordered)) - 1)] if ordered else None


def speed(results: dict[str, Any]) -> dict[str, Any]:
    ms = [r["ms"] for r in results.values()]
    ttft = [r.get("ttft_ms") for r in results.values()]
    steps = [r["steps"] for r in results.values() if r.get("steps") is not None]
    return {
        "p50_ms": percentile(ms, 0.5),
        "p95_ms": percentile(ms, 0.95),
        "p95_ttft_ms": percentile(ttft, 0.95),
        "mean_steps": round(sum(steps) / len(steps), 2) if steps else None,
    }


def compare(feature: str, results: dict[str, Any], save: bool, latency_gate: bool = False) -> int:
    baseline_path = EVALS / feature / "baseline.json"
    baseline = json.loads(baseline_path.read_text(encoding="utf-8")) if baseline_path.exists() else {}
    passed = sum(r["passed"] for r in results.values())
    print(f"{feature}: {passed}/{len(results)} passed")
    regressions = [cid for cid, r in results.items() if not r["passed"] and baseline.get(cid, {}).get("passed")]
    fixed = [cid for cid, r in results.items() if r["passed"] and cid in baseline and not baseline[cid]["passed"]]
    for cid, r in results.items():
        if not r["passed"]:
            print(f"  FAIL {cid}: {'; '.join(r['failures'])}")
    if fixed:
        print(f"  fixed since baseline: {', '.join(fixed)}")
    if regressions:
        print(f"  REGRESSED since baseline: {', '.join(regressions)}")

    now = speed(results)
    print("  speed: " + ", ".join(f"{k}={v}" for k, v in now.items()))
    slower = False
    if baseline:
        before = speed(baseline)
        print("  baseline speed: " + ", ".join(f"{k}={v}" for k, v in before.items()))
        for key in ("p95_ms", "p95_ttft_ms"):
            if now[key] is not None and before[key] is not None and now[key] > max(before[key] * SLOWER, before[key] + SLOWER_MS):
                slower = True
                print(f"  SLOWER since baseline: {key} {before[key]} -> {now[key]}")
        if now["mean_steps"] is not None and before["mean_steps"] is not None and now["mean_steps"] > before["mean_steps"]:
            print(f"  more tool steps since baseline: {before['mean_steps']} -> {now['mean_steps']}")
    if save:
        baseline_path.write_text(json.dumps(results, indent=2, ensure_ascii=False), encoding="utf-8")
        print("  baseline saved")
    return 1 if regressions or (latency_gate and slower) else 0


if __name__ == "__main__":
    name = sys.argv[1]
    sys.exit(compare(name, asyncio.run(run(name)), "--save" in sys.argv, "--latency-gate" in sys.argv))
