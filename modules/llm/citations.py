"""Citation-number checks for answers built on numbered sources."""

from __future__ import annotations

import re

CITATION = re.compile(r"\[(\d+(?:\s*[,،]\s*\d+)*)\]")


def cited_numbers(text: str, available: int) -> list[int]:
    """Source numbers cited as [2] or [1, 3], in order of first use.

    Numbers that were never provided are dropped, so the interface never
    shows a citation to a source the turn did not produce.
    """
    numbers = (int(n) for group in CITATION.findall(text) for n in re.split(r"\s*[,،]\s*", group))
    return list(dict.fromkeys(n for n in numbers if 1 <= n <= available))
