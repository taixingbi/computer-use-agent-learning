"""Runs a model-written solve(records) function: no imports beyond a short list, no network, no file writes, five seconds."""
from __future__ import annotations

import ast
import json
import re
import subprocess
import sys

ALLOWED = {"itertools", "math", "datetime", "re", "collections", "functools"}
BANNED = {"open", "exec", "eval", "compile", "__import__", "input", "globals", "locals", "vars", "getattr", "setattr", "delattr", "breakpoint", "help", "memoryview"}
PROFILE = "(version 1)(allow default)(deny network*)(deny file-write*)(deny process-fork)"
TAIL = """
import json as _j, sys as _s
_r = solve(_j.loads(_s.stdin.read()))
print("\\n@@" + _j.dumps(_r if isinstance(_r, dict) else [_r] if isinstance(_r, str) else sorted(_r), default=str))
"""


def code_of(text):
    m = re.findall(r"```(?:python|py)?\s*\n(.*?)```", text, re.S)
    m = [x for x in m if "def solve" in x]
    return m[-1] if m else None


def check(src):
    for n in ast.walk(ast.parse(src)):
        if isinstance(n, (ast.Import, ast.ImportFrom)):
            mods = [a.name for a in n.names] if isinstance(n, ast.Import) else [n.module or ""]
            if any(m.split(".")[0] not in ALLOWED for m in mods):
                return f"import not allowed: {mods}"
        if isinstance(n, ast.Attribute) and n.attr.startswith("__") or isinstance(n, ast.Name) and (n.id in BANNED or n.id.startswith("__")):
            return "name not allowed"
    return None


def run(text, records):
    """(decision or None, error or None)"""
    src = code_of(text)
    if not src:
        return None, "no solve() found"
    try:
        bad = check(src)
    except SyntaxError as e:
        return None, f"syntax: {e}"
    if bad:
        return None, bad
    try:
        p = subprocess.run(["/usr/bin/sandbox-exec", "-p", PROFILE, sys.executable, "-I", "-c", src + TAIL], input=json.dumps(records), capture_output=True, text=True, timeout=5, cwd="/", env={})
    except subprocess.TimeoutExpired:
        return None, "timeout"
    if "\n@@" not in p.stdout:
        return None, (p.stderr.strip().splitlines() or ["no output"])[-1][:200]
    return json.loads(p.stdout.rsplit("\n@@", 1)[1]), None
