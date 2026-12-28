"""Failure classes F1-F10 (FAILURE_TAXONOMY.md) and a deterministic, matched fault schedule.

A Fault is ground truth (what was injected). What the client *observes* is a symptom (lfr.client.SYMPTOMS); the
mapping symptom -> class is many-to-one in reverse (e.g. F1 reset and F9 ambiguous completion look identical to the
client). Recovery is chosen from symptoms only; the checker judges against ground truth.
"""
from __future__ import annotations

import random
from dataclasses import asdict, dataclass, field

CLASSES = {
    "F1": "reset",              # connection reset before any response byte (server did not generate)
    "F2": "timeout",            # server stalls past the client's timeout (does not generate)
    "F3": "http429",            # 429 + Retry-After / retry-after-ms
    "F4": "http5xx",            # 500/502/503/504 (params.status); 502/504 may follow a completed upstream
    "F5": "partial_stream",     # stream cut after params.chunks content chunks (generated, partially delivered)
    "F6": "crash",              # model-service process exits (process mode only)
    "F7": "loading",            # service answers 503 "Loading model" for params.loading_s
    "F8": "truncated_json",     # 200 but the tool-call JSON is truncated, finish_reason=length
    "F9": "ambiguous",          # generated (and billed / stored server-side), then connection reset before reply
    "F10": "post_effect_crash",  # agent fails after a tool effect applied, before its durable outcome record
}
LLM_SIDE = {"F1", "F2", "F3", "F4", "F5", "F6", "F7", "F8", "F9"}
AGENT_SIDE = {"F10", "F9t"}     # F9t: tool connection lost after send (effect may or may not apply)


@dataclass(frozen=True)
class Fault:
    cls: str                    # F1..F10 or F9t
    at: int                     # LLM-side: 1-based server request ordinal; agent-side: 0-based tool step index
    repeat: int = 1             # consecutive ordinals affected (persistent variant if > 1)
    params: dict = field(default_factory=dict)

    @property
    def kind(self) -> str:
        return "tool_ambiguous" if self.cls == "F9t" else CLASSES[self.cls]

    def to_dict(self) -> dict:
        return asdict(self)

    @staticmethod
    def from_dict(d: dict) -> "Fault":
        return Fault(d["cls"], int(d["at"]), int(d.get("repeat", 1)), dict(d.get("params", {})))


DEFAULT_PARAMS = {
    "F2": {"hang_s": 1.0},
    "F3": {"retry_after_ms": 50},
    "F4": {"status": 503},
    "F5": {"chunks": 2},
    "F7": {"loading_s": 0.3},
}


def schedule(n_steps: int, cls: str, seed: int, repeat: int = 1, params: dict | None = None) -> Fault:
    """Deterministic injection point for (task, class, seed); the same triple is used for every baseline.
    A task with n_steps tool steps issues n_steps + 1 LLM requests when fault-free (the last one says 'done')."""
    r = random.Random(f"lfr|{cls}|{seed}|{n_steps}")
    p = dict(DEFAULT_PARAMS.get(cls, {}))
    p.update(params or {})
    if cls in ("F10", "F9t"):
        at = r.randrange(n_steps)
    elif cls in ("F5", "F8"):
        at = 1 + r.randrange(n_steps)          # a request whose output is a tool call
    else:
        at = 1 + r.randrange(n_steps + 1)
    return Fault(cls, at, repeat, p)
