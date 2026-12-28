"""Read-only bridge to the frozen Paper B R1 harness (tool server + ledger oracle).

The frozen files are never modified. Before import, their sha256 is checked against the pins recorded before R2
(results/r2/prerun_hashes.json); a mismatch raises, so LFR can never silently run against altered Paper B code.
"""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
R1_DIR = ROOT / "experiments" / "r1"
PIN_FILE = ROOT / "results" / "r2" / "prerun_hashes.json"
PINNED = ("experiments/r1/toolserver.py", "experiments/r1/oracle.py")


class FrozenCodeChanged(RuntimeError):
    pass


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def verify_pins() -> dict:
    pins = json.loads(PIN_FILE.read_text())["sha256"]
    got = {}
    for rel in PINNED:
        h = sha256(ROOT / rel)
        if h != pins[rel]:
            raise FrozenCodeChanged(f"{rel}: {h} != pinned {pins[rel]}")
        got[rel] = h
    return got


verify_pins()
if str(R1_DIR) not in sys.path:
    sys.path.insert(0, str(R1_DIR))

import oracle  # noqa: E402  (frozen Paper B R1 oracle)
import toolserver  # noqa: E402  (frozen Paper B R1 mock external system)


class ToolServer:
    """The frozen tool server as its own process on loopback (so an agent failure never takes it down)."""

    def __init__(self, workdir: str):
        self.db = os.path.join(workdir, "server.db")
        self.port_file = os.path.join(workdir, "tool.port")
        self.proc = None
        self.port = None

    def start(self, timeout_s: float = 10.0):
        self.proc = subprocess.Popen([sys.executable, str(R1_DIR / "toolserver.py"), self.db, self.port_file],
                                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        t0 = time.monotonic()
        while not os.path.exists(self.port_file):
            if self.proc.poll() is not None or time.monotonic() - t0 > timeout_s:
                raise RuntimeError("tool server did not start")
            time.sleep(0.01)
        self.port = int(open(self.port_file).read())
        return self

    def client(self, timeout_s: float = 5.0):
        return toolserver.Client(self.port, timeout_s=timeout_s)

    def stop(self):
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(5)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait()
