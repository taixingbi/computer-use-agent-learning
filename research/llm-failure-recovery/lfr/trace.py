"""Deterministic episode traces. Canonical events carry no wall-clock values, so the same (task, baseline, fault,
seed) yields a byte-identical canonical trace; measured timings are kept apart in `timing`."""
from __future__ import annotations

import hashlib
import json
import time


class Trace:
    def __init__(self):
        self.events: list[dict] = []
        self.timing: list[dict] = []
        self._t0 = time.monotonic()

    def add(self, kind: str, **fields):
        self.events.append({"i": len(self.events), "kind": kind, **fields})
        self.timing.append({"i": len(self.timing), "t": round(time.monotonic() - self._t0, 6)})

    def canonical(self) -> str:
        return json.dumps(self.events, sort_keys=True, separators=(",", ":"))

    def digest(self) -> str:
        return hashlib.sha256(self.canonical().encode()).hexdigest()

    def first_time(self, kind: str):
        for e, t in zip(self.events, self.timing):
            if e["kind"] == kind:
                return t["t"]
        return None
