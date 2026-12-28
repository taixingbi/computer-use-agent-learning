"""Append-only JSONL action log (opt-in via CU_ACTION_LOG). Typed text is never logged."""

from __future__ import annotations

import json
import threading
import time

REDACT_KEYS = {"text"}


def redact(args: dict) -> dict:
    out = {}
    for k, v in (args or {}).items():
        if k in REDACT_KEYS and isinstance(v, str):
            out[k] = f"<{len(v)} chars>"
        else:
            out[k] = v
    return out


class ActionLog:
    def __init__(self, path: str | None):
        self.path = path
        self.count = 0
        self._lock = threading.Lock()

    def write(self, tool: str, args: dict, ok: bool, elapsed_ms: float, error: dict | None = None) -> None:
        with self._lock:
            self.count += 1
            if not self.path:
                return
            rec = {"t": round(time.time(), 3), "n": self.count, "tool": tool, "args": redact(args),
                   "ok": ok, "elapsed_ms": round(elapsed_ms, 1)}
            if error:
                rec["error"] = error
            with open(self.path, "a", encoding="utf-8") as f:
                f.write(json.dumps(rec) + "\n")
