"""Versioned prompt files loaded once per process.

A prompt file's first line is ``version: <tag>``; the tag is logged with
every model call so a quality change can be traced to a prompt change.
"""

from __future__ import annotations

from functools import cache
from pathlib import Path


@cache
def load_prompt(folder: Path, name: str) -> tuple[str, str]:
    """Returns (text, version) for ``<folder>/<name>.md``."""
    first, _, text = (folder / f"{name}.md").read_text(encoding="utf-8").partition("\n")
    return text.strip(), first.removeprefix("version:").strip()
