"""P3-R2: bounded background memory workload (a separate process that allocates, touches and releases memory).

The allocator holds 64 MiB blocks filled with incompressible (random) bytes, so the macOS compressor cannot absorb
them: every MiB held is a MiB of physical memory the rest of the system has to give up. It is driven over stdin by
JSON lines {"target_mb": X, "rate_mb_s": R} and moves toward the target at most R MiB/s (R = 0: as fast as possible).
It writes JSON lines to stdout: {"event": "ready"|"reached"|"safety_release"|"exit", "held_mb": ...}.

Safety (checked every tick, independent of the parent):
  * pressure level >= 4 (critical)                 -> release everything, exit 3
  * pressure level >= 2 (warn) for > warn_hold_s    -> release everything, exit 3
  * available < floor_available_mb                  -> release everything, exit 3
  * available < stop_grow_available_mb              -> stop growing (hold), log "hold"
  * swap growth since start > max_swap_growth_mb    -> release everything, exit 3
  * held would exceed max_mb                        -> clipped
  * parent died (ppid changed)                      -> release, exit 4
  * SIGTERM / SIGINT / SIGHUP / stdin closed        -> release, exit 0
Each block is its own anonymous mmap and is munmapped on release, so memory goes back to the OS at once (plain
malloc/numpy frees of this size were cached by libmalloc and did not lower the footprint); exit releases it too.

Parent side: `BackgroundWorkload` starts the process, sends targets, waits for acknowledgements and guarantees
termination (context manager + atexit + explicit kill and reap).
"""
from __future__ import annotations

import atexit
import json
import os
import select
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

BLOCK_MB = 64
DEFAULT_LIMITS = {"max_mb": 8192, "warn_hold_s": 5.0, "floor_available_mb": 2600.0,
                  "stop_grow_available_mb": 3400.0, "max_swap_growth_mb": 1024.0, "tick_s": 0.05}


# ================================================================= child process
def _child(limits: dict, parent: int):
    import mmap
    from adaptive_memory.runtime import resource_monitor as R

    out = sys.stdout
    def emit(**d):
        try:
            out.write(json.dumps({"t": time.time(), **d}) + "\n"); out.flush()
        except (BrokenPipeError, OSError):           # parent gone: keep releasing/exiting silently
            pass

    template = os.urandom(BLOCK_MB * 2**20)                     # incompressible content
    blocks: list = []

    def drop(n=None):
        n = len(blocks) if n is None else n
        for _ in range(n):
            blocks.pop().close()                                  # munmap
    state = {"target": 0.0, "rate": 0.0, "acked": True, "exit": None}
    swap0 = R.swap()["swap_used_mb"]

    def held():
        return len(blocks) * BLOCK_MB

    def release(reason):
        drop()
        emit(event="released", reason=reason, held_mb=held())

    def on_signal(sig, _f):
        state["exit"] = 0

    for s in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
        signal.signal(s, on_signal)
    atexit.register(drop)

    emit(event="ready", held_mb=0, pid=os.getpid(), limits=limits)
    warn_since = None
    last = time.monotonic()
    budget = 0.0           # MiB that may be allocated this tick under the rate limit
    holding = False
    while state["exit"] is None:
        # ---- commands
        r, _, _ = select.select([sys.stdin], [], [], limits["tick_s"])
        if r:
            line = sys.stdin.readline()
            if not line:                               # parent closed stdin
                state["exit"] = 0; break
            try:
                cmd = json.loads(line)
                if cmd.get("cmd") == "exit":
                    state["exit"] = 0; break
                state["target"] = max(0.0, min(float(cmd["target_mb"]), limits["max_mb"]))
                state["rate"] = float(cmd.get("rate_mb_s", 0.0))
                state["acked"] = False
            except (ValueError, KeyError) as e:
                emit(event="bad_command", error=str(e)[:100])
        if os.getppid() != parent:
            release("parent_died"); state["exit"] = 4; break
        # ---- safety
        lvl = R.pressure_level()
        vm = R.vm_stats()
        sw = R.swap()["swap_used_mb"] - swap0
        reason = None
        if lvl >= 4:
            reason = f"pressure critical ({lvl})"
        elif lvl >= 2:
            warn_since = warn_since or time.monotonic()
            if time.monotonic() - warn_since > limits["warn_hold_s"]:
                reason = f"pressure warn > {limits['warn_hold_s']} s"
        else:
            warn_since = None
        if vm["available_mb"] < limits["floor_available_mb"]:
            reason = reason or f"available {vm['available_mb']:.0f} < floor {limits['floor_available_mb']:.0f} MiB"
        if sw > limits["max_swap_growth_mb"]:
            reason = reason or f"swap growth {sw:.0f} > {limits['max_swap_growth_mb']:.0f} MiB"
        if reason:
            emit(event="safety_release", reason=reason, held_mb=held(), pressure=lvl,
                 available_mb=vm["available_mb"], swap_growth_mb=sw)
            release("safety"); state["exit"] = 3; break
        # ---- move toward target
        now = time.monotonic()
        dt, last = now - last, now
        budget = float("inf") if state["rate"] <= 0 else min(budget + state["rate"] * dt, BLOCK_MB)
        tgt = state["target"]
        while held() + BLOCK_MB <= tgt and budget >= BLOCK_MB:
            if vm["available_mb"] < limits["stop_grow_available_mb"]:
                if not holding:
                    emit(event="hold", reason="available below stop-grow level", held_mb=held(),
                         available_mb=vm["available_mb"])
                    holding = True
                break
            b = mmap.mmap(-1, len(template))
            b[:] = template                                            # touch (write) every page
            blocks.append(b)
            budget -= BLOCK_MB
            if state["rate"] <= 0 and len(blocks) % 8 == 0:          # re-check safety during fast bursts
                break
        else:
            holding = False
        while blocks and held() - BLOCK_MB >= tgt:
            drop(1)
        if not state["acked"] and (abs(held() - tgt) < BLOCK_MB or (held() < tgt and holding)):
            state["acked"] = True
            emit(event="reached", held_mb=held(), target_mb=tgt, holding=holding)
    release("exit")
    emit(event="exit", code=state["exit"] or 0, held_mb=0)
    sys.exit(state["exit"] or 0)


# ================================================================= parent side
_LIVE: set = set()


def _kill_all():
    for p in list(_LIVE):
        try:
            p.terminate(); p.wait(3)
        except Exception:
            try:
                p.kill(); p.wait(3)
            except Exception:
                pass
        _LIVE.discard(p)


atexit.register(_kill_all)


class BackgroundWorkload:
    """Context manager around the allocator process. All stdout events are kept in `events` (with receive time)."""

    def __init__(self, limits: dict | None = None, log_path: Path | None = None, python: str = sys.executable):
        self.limits = {**DEFAULT_LIMITS, **(limits or {})}
        self.log_path = log_path
        self.python = python
        self.events: list[dict] = []
        self.proc: subprocess.Popen | None = None
        self._cv = threading.Condition()

    # -- lifecycle
    def start(self, timeout_s: float = 20.0):
        src = str(Path(__file__).resolve().parents[2])
        env = {**os.environ, "PYTHONPATH": src + os.pathsep + os.environ.get("PYTHONPATH", "")}
        self.proc = subprocess.Popen([self.python, "-m", "adaptive_memory.runtime.mem_workload", "--child",
                                      json.dumps(self.limits), str(os.getpid())],
                                     stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, bufsize=1, env=env)
        _LIVE.add(self.proc)
        self._reader = threading.Thread(target=self._read, daemon=True)
        self._reader.start()
        if not self.wait_event("ready", timeout_s):
            self.stop()
            raise RuntimeError("allocator did not start")
        return self

    def _read(self):
        fh = open(self.log_path, "a") if self.log_path else None
        for line in self.proc.stdout:
            try:
                d = json.loads(line)
            except ValueError:
                d = {"raw": line.strip()}
            d["recv_t"] = time.time()
            with self._cv:
                self.events.append(d)
                self._cv.notify_all()
            if fh:
                fh.write(json.dumps(d) + "\n"); fh.flush()
        if fh:
            fh.close()

    def wait_event(self, name: str, timeout_s: float, after: int = 0) -> dict | None:
        end = time.time() + timeout_s
        with self._cv:
            while True:
                for e in self.events[after:]:
                    if e.get("event") == name:
                        return e
                if self.proc.poll() is not None and not any(e.get("event") == name for e in self.events[after:]):
                    # process ended; let the reader drain
                    self._cv.wait(0.2)
                    for e in self.events[after:]:
                        if e.get("event") == name:
                            return e
                    return None
                left = end - time.time()
                if left <= 0:
                    return None
                self._cv.wait(min(left, 0.5))

    @property
    def pid(self):
        return self.proc.pid if self.proc else None

    def alive(self) -> bool:
        return bool(self.proc) and self.proc.poll() is None

    def safety_events(self) -> list[dict]:
        return [e for e in self.events if e.get("event") in ("safety_release", "hold")]

    def set_target(self, target_mb: float, rate_mb_s: float = 0.0, wait_s: float | None = None) -> dict | None:
        """Send a target. If wait_s is given, block until the allocator reports `reached` (or timeout)."""
        if not self.alive():
            return None
        n = len(self.events)
        try:
            self.proc.stdin.write(json.dumps({"target_mb": target_mb, "rate_mb_s": rate_mb_s}) + "\n")
            self.proc.stdin.flush()
        except (BrokenPipeError, OSError):
            return None
        return self.wait_event("reached", wait_s, after=n) if wait_s else None

    def stop(self, timeout_s: float = 10.0) -> int | None:
        if not self.proc:
            return None
        if self.proc.poll() is None:
            try:
                self.proc.stdin.write(json.dumps({"cmd": "exit"}) + "\n"); self.proc.stdin.flush()
            except (BrokenPipeError, OSError):
                pass
            try:
                self.proc.wait(timeout_s)
            except subprocess.TimeoutExpired:
                self.proc.terminate()
                try:
                    self.proc.wait(3)
                except subprocess.TimeoutExpired:
                    self.proc.kill(); self.proc.wait(3)
        _LIVE.discard(self.proc)
        self._reader.join(timeout=3)
        return self.proc.returncode

    def __enter__(self):
        return self.start()

    def __exit__(self, *exc):
        self.stop()
        return False


if __name__ == "__main__":
    if len(sys.argv) >= 4 and sys.argv[1] == "--child":
        _child(json.loads(sys.argv[2]), int(sys.argv[3]))
    else:
        raise SystemExit("internal entry point: use BackgroundWorkload")
