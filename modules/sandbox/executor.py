"""Sandboxed Python execution engine for custom ad-hoc data analysis."""

from __future__ import annotations

import ast
import json
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

from config import get_settings
from modules.tools.data_engine import get_csv_options

ALLOWED_IMPORTS = {"pandas", "numpy", "math", "statistics", "json", "datetime"}
FORBIDDEN_CALLS = {"eval", "exec", "compile", "open", "__import__", "input", "breakpoint"}
FORBIDDEN_MODULES = {"os", "sys", "subprocess", "shutil", "socket", "pathlib", "ctypes", "importlib"}


def validate_python_ast(code: str) -> tuple[bool, str]:
    """Validate user/agent-generated Python code via AST before execution."""
    try:
        tree = ast.parse(code)
    except SyntaxError as exc:
        return False, f"SyntaxError: {exc}"

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                root_pkg = alias.name.split(".")[0]
                if root_pkg in FORBIDDEN_MODULES or root_pkg not in ALLOWED_IMPORTS:
                    return False, f"Import '{alias.name}' is not permitted in sandbox."
        elif isinstance(node, ast.ImportFrom):
            mod = (node.module or "").split(".")[0]
            if mod in FORBIDDEN_MODULES or mod not in ALLOWED_IMPORTS:
                return False, f"Import from '{node.module}' is not permitted in sandbox."
        elif isinstance(node, ast.Call):
            if isinstance(node.func, ast.Name) and node.func.id in FORBIDDEN_CALLS:
                return False, f"Call to '{node.func.id}' is not permitted in sandbox."
        elif isinstance(node, ast.Attribute):
            if node.attr.startswith("__") and node.attr.endswith("__"):
                return False, f"Dunder attribute '{node.attr}' is not permitted in sandbox."

    return True, "OK"


def run_sandboxed_python(code: str, dataset_path: str) -> dict[str, Any]:
    """Execute validated Python code on a copy of the dataset in an isolated subprocess."""
    ok, reason = validate_python_ast(code)
    if not ok:
        return {"success": False, "error": reason, "result": None}

    settings = get_settings()
    src = Path(dataset_path)
    if not src.exists():
        return {"success": False, "error": "Dataset file not found.", "result": None}

    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir)
        copy_path = tmp / src.name
        copy_path.write_bytes(src.read_bytes())
        csv_options = get_csv_options(copy_path) if copy_path.suffix.lower() == ".csv" else {}

        indented = "\n".join("    " + line for line in code.splitlines())
        runner = f"""import json
import pandas as pd
import numpy as np

_path = {json.dumps(str(copy_path))}
if _path.lower().endswith('.csv'):
    df = pd.read_csv(_path, **{csv_options!r})
else:
    df = pd.read_excel(_path)

result = None
def _run():
    global result
{indented}
    return result

try:
    out = _run()
    if isinstance(out, pd.DataFrame):
        payload = {{"type": "dataframe", "rows": out.head(50).to_dict(orient="records"), "shape": list(out.shape)}}
    elif isinstance(out, pd.Series):
        payload = {{"type": "series", "data": out.head(50).to_dict()}}
    else:
        payload = {{"type": "value", "data": out}}
    print(json.dumps({{"success": True, "result": payload}}, default=str, ensure_ascii=False))
except Exception as exc:
    print(json.dumps({{"success": False, "error": str(exc)}}, ensure_ascii=False))
"""
        runner_file = tmp / "runner.py"
        runner_file.write_text(runner, encoding="utf-8")

        try:
            proc = subprocess.run(
                [sys.executable, str(runner_file)],
                capture_output=True,
                text=True,
                timeout=settings.sandbox_timeout_seconds,
                cwd=tmpdir,
            )
        except subprocess.TimeoutExpired:
            return {"success": False, "error": "Sandbox execution timed out.", "result": None}

        if proc.returncode != 0:
            err = proc.stderr.strip() or proc.stdout.strip() or "Unknown execution error"
            return {"success": False, "error": err, "result": None}

        try:
            return json.loads(proc.stdout.strip().splitlines()[-1])
        except Exception as exc:
            return {"success": False, "error": f"Invalid sandbox output: {exc}", "result": None}
