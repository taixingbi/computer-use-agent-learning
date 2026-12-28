"""P4-D1 Phase D: OS memory signals and the deterministic resource-aware budget (docs/P4D1_PROTOCOL.md section 7).

Signals come from the P3-R1 lean profiler (src/adaptive_memory/runtime/resource_monitor.py): host_statistics64,
kern.memorystatus_vm_pressure_level, vm.swapusage and proc_pid_rusage. All are user-level APIs, with no root and no
subprocess on the hot path. In LM Studio's engine Python, psutil is not installed. The ctypes functions used here do
not need it, so an empty placeholder is registered only while the profiler is imported, then removed.

Not available, never filled in: GPU utilisation, temperature, power, KV bytes separate from the footprint.
"""
from __future__ import annotations

import os
import statistics
import sys
import time
import types

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "src"))
_stub = None
try:
    import psutil  # noqa: F401
except ImportError:                                   # engine Python: placeholder only while importing the profiler
    _stub = types.ModuleType("psutil")
    sys.modules["psutil"] = _stub
from adaptive_memory.runtime import resource_monitor as RM  # noqa: E402
if _stub is not None and sys.modules.get("psutil") is _stub:
    del sys.modules["psutil"]                         # never visible to other libraries (torch, transformers)

WINDOW = 8
MIN_PERIOD_S = 0.25
LOSS_SCALE_MB = 2048.0
B_MIN_FRAC = 0.25
RECOVER_STEP_FRAC = 0.25
SWAP_TRIGGER_MB = 128.0
PRESSURE_TRIGGER = 2


def sample():
    """One OS sample. external_mb = non-reclaimable memory in use by everything except this process:
    wired + anonymous - purgeable + compressor - own phys_footprint (pre-freeze calibration, protocol 7.1)."""
    t0 = time.perf_counter()
    vm = RM.vm_stats()
    sw = RM.swap()
    p = RM.proc_mem(os.getpid()) or {}
    used = vm["wired_mb"] + vm["anonymous_mb"] - vm["purgeable_mb"] + vm["compressed_mb"]
    fp = p.get("footprint_mb") or 0.0
    return {"t": time.time(), "avail_mb": vm["available_mb"], "free_mb": vm["free_mb"], "used_nr_mb": used,
            "external_mb": used - fp, "anonymous_mb": vm["anonymous_mb"], "wired_mb": vm["wired_mb"],
            "compressed_mb": vm["compressed_mb"], "file_backed_mb": vm["file_backed_mb"],
            "swapouts": vm["swapouts"], "pageouts": vm["pageouts"],
            "pressure": RM.pressure_level(), "swap_used_mb": sw["swap_used_mb"],
            "footprint_mb": p.get("footprint_mb"), "disk_written_mb": p.get("disk_written_mb"),
            "sample_s": time.perf_counter() - t0}


def budget_rule(b_cfg, baseline_ext, window_ext, pressure, swap_growth_mb, prev_applied):
    """Pure function of the frozen rule (section 7.2). Returns (B_applied, info).
    Conservative external-use estimate: ext_hi = mean + 2 SD over the window; loss = max(0, ext_hi - baseline)."""
    m = statistics.fmean(window_ext)
    sd = statistics.pstdev(window_ext) if len(window_ext) > 1 else 0.0
    hi = m + 2.0 * sd
    loss = max(0.0, hi - baseline_ext)
    b = b_cfg * min(1.0, max(B_MIN_FRAC, 1.0 - loss / LOSS_SCALE_MB))
    trig = None
    if pressure >= PRESSURE_TRIGGER:
        b, trig = B_MIN_FRAC * b_cfg, "pressure"
    elif swap_growth_mb > SWAP_TRIGGER_MB:
        b, trig = B_MIN_FRAC * b_cfg, "swap"
    if prev_applied is not None:
        b = min(b, prev_applied + RECOVER_STEP_FRAC * b_cfg)
    return b, {"ext_mean": m, "ext_sd": sd, "ext_hi": hi, "loss_mb": loss, "trigger": trig}


class ResourceBudget:
    """Callable: returns the current applied budget in MB (samples at most every MIN_PERIOD_S)."""

    def __init__(self, b_cfg_mb):
        self.b_cfg = b_cfg_mb
        self.win, self.log = [], []
        self.baseline = self.swap0 = None
        self.applied = None
        self.t_last = 0.0
        self.cost_s = []

    def calibrate(self, n=WINDOW, period=MIN_PERIOD_S):
        xs = []
        for _ in range(n):
            xs.append(sample()); time.sleep(period)
        self.baseline = statistics.median(x["external_mb"] for x in xs)
        self.swap0 = statistics.median(x["swap_used_mb"] for x in xs)
        self.win = [x["external_mb"] for x in xs][-WINDOW:]
        self.applied = self.b_cfg
        return {"baseline_external_mb": self.baseline, "swap0_mb": self.swap0}

    def tick(self, force=False):
        now = time.perf_counter()
        if not force and now - self.t_last < MIN_PERIOD_S:
            return self.applied
        t0 = now
        s = sample()
        self.win = (self.win + [s["external_mb"]])[-WINDOW:]
        b, info = budget_rule(self.b_cfg, self.baseline, self.win, s["pressure"], s["swap_used_mb"] - self.swap0, self.applied)
        self.applied = b
        self.t_last = now
        c = time.perf_counter() - t0
        self.cost_s.append(c)
        self.log.append({**s, **info, "b_applied_mb": b, "cost_s": c})
        return b

    def __call__(self):
        return self.tick()
