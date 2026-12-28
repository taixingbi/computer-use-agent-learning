"""P4-C1-V profiler optimisation (docs/P4C1V_PROTOCOL.md section 11).

  python experiments/p4c1v/profiler_lean.py paired [--reps 3] [--s 180]   paired overhead blocks B, P0, P1, P2
  python experiments/p4c1v/profiler_lean.py block <cfg> <seconds> <out>    one block in this process (internal)

Diagnosis: in the P4-C1 sampler (src/adaptive_memory/runtime/observability.py, unchanged) the slow thread runs every
5 s and performs (i) an LM Studio pid refresh that iterates over every process reading its executable and command line
and (ii) a background scan that reads the footprint of every readable process. Together they were 0.79% of a core of
the 1.05% total in P4-C1.

Configurations (the fast 1 Hz loop is identical in all):
  P0  P4-C1: slow thread every 5 s, full pid refresh + background scan each time
  P1  lean: every 5 s only a liveness check of the tracked pids; a full pid refresh when a tracked pid has gone or
      every 60 s; background scan every 60 s
  P2  minimal: as P1 without background scan
  B   baseline: the same subprocess sleeping (interpreter and import cost without any sampling)

Each block runs in a fresh subprocess so that getrusage(RUSAGE_SELF) isolates it.
"""
from __future__ import annotations

import gzip
import json
import math
import os
import resource
import statistics
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / "src"))
import psutil  # noqa: E402
from adaptive_memory.runtime import observability as O  # noqa: E402

OUT = ROOT / "results" / "p4c1v" / "profiler"
REQUIRED = ("available_mb", "pressure", "swap_used_mb", "swap_growth_mb", "llm_footprint_mb", "gpu_device_util_pct",
            "thermal_state", "disk_written_mb", "llm_disk_written_mb")
T_975 = {1: 12.706, 2: 4.303, 3: 3.182, 4: 2.776, 5: 2.571}


@dataclass
class LeanSampler(O.ObservabilitySampler):
    """ObservabilitySampler with a cheaper slow thread: liveness checks of the tracked pids every scan_every_s, a full
    pid refresh only when a tracked pid has gone or every full_every_s, the background scan every bg_every_s (None:
    never). The fast loop and every fast-sample field are unchanged."""
    full_every_s: float = 60.0
    bg_every_s: float | None = 60.0

    def _tracked(self):
        with self._lock:
            p = dict(self._pids)
        return [v for k, v in p.items() if k in ("llm", "emb") and v] + list(p.get("app_all") or [])

    def _run_slow(self):
        t_cpu0 = time.thread_time()
        t_full = t_bg = time.time()
        while not self._stop.is_set():
            if getattr(self, "_paused", False):
                self._stop.wait(0.05)
                continue
            t0 = time.perf_counter()
            now = time.time()
            d = None
            try:
                gone = any(not psutil.pid_exists(p) for p in self._tracked())
                if gone or now - t_full >= self.full_every_s:
                    self._refresh_pids(); t_full = now
                if self.background and self.bg_every_s is not None and now - t_bg >= self.bg_every_s:
                    with self._lock:
                        p = dict(self._pids)
                    excl = {x for k, x in p.items() if k != "app_all" and x} | set(p.get("app_all") or [])
                    d = O.background_scan(excl); t_bg = now
            except Exception as e:  # never kill the experiment
                d = {"slow_error": repr(e)[:200]}
            if d is not None:
                with self._lock:
                    self._slow, self._slow_t = d, time.time()
            dt = time.perf_counter() - t0
            o = self.slow_overhead
            o["n"] += 1; o["wall_s"] += dt; o["max_wall_s"] = max(o["max_wall_s"], dt)
            o["thread_cpu_s"] = time.thread_time() - t_cpu0
            self._stop.wait(max(0.0, self.scan_every_s - dt))


def make(cfg, path):
    if cfg == "P0":
        return O.ObservabilitySampler(1.0, path=path, keep_in_memory=False)
    if cfg == "P1":
        return LeanSampler(1.0, path=path, keep_in_memory=False, full_every_s=60.0, bg_every_s=60.0)
    if cfg == "P2":
        return LeanSampler(1.0, path=path, keep_in_memory=False, full_every_s=60.0, bg_every_s=None, background=False)
    raise ValueError(cfg)


def block(cfg, seconds, out):
    r0 = resource.getrusage(resource.RUSAGE_SELF)
    t0 = time.time()
    path = Path(out).with_suffix(".jsonl")
    s = None
    if cfg != "B":
        s = make(cfg, path).start()
    time.sleep(seconds)
    ov = s.stop() if s else None
    wall = time.time() - t0
    r1 = resource.getrusage(resource.RUSAGE_SELF)
    cpu = (r1.ru_utime + r1.ru_stime) - (r0.ru_utime + r0.ru_stime)
    res = {"cfg": cfg, "wall_s": wall, "cpu_s": cpu, "cpu_pct_one_core": 100 * cpu / wall, "maxrss_mb": r1.ru_maxrss / 2**20,
           "sampler_overhead": ov}
    if s:
        rows = [json.loads(l) for l in open(path)]
        fast = [r for r in rows if "pressure" in r]
        res["scheduled"] = int(wall)
        res["delivered"] = len(fast)
        res["delivered_share"] = len(fast) / max(1, int(wall))
        res["signal_presence"] = {k: sum(1 for r in fast if r.get(k) is not None) / max(1, len(fast)) for k in REQUIRED}
        res["bg_present_share"] = sum(1 for r in fast if "bg_footprint_mb" in r) / max(1, len(fast))
        res["sample_cost_ms_mean"] = statistics.mean([r["sample_cost_ms"] for r in fast if "sample_cost_ms" in r] or [0])
        with open(path, "rb") as f, gzip.open(str(path) + ".gz", "wb") as g:
            g.write(f.read())
        path.unlink()
    Path(out).write_text(json.dumps(res, indent=1, default=str))


def paired(reps=3, seconds=180.0):
    OUT.mkdir(parents=True, exist_ok=True)
    base = ["B", "P0", "P1", "P2"]
    blocks = []
    for r in range(reps):
        order = base[r % 4:] + base[:r % 4]                  # rotated order per repetition
        for cfg in order:
            out = OUT / f"block_r{r}_{cfg}.json"
            subprocess.run([sys.executable, __file__, "block", cfg, str(seconds), str(out)], check=True)
            b = json.loads(out.read_text()); b["rep"] = r; b["pos"] = order.index(cfg)
            blocks.append(b)
            print(cfg, r, round(b["cpu_pct_one_core"], 3), flush=True)
    summ = {}
    for cfg in ("P0", "P1", "P2"):
        d = []
        for r in range(reps):
            a = next(b for b in blocks if b["rep"] == r and b["cfg"] == cfg)
            z = next(b for b in blocks if b["rep"] == r and b["cfg"] == "B")
            d.append(a["cpu_pct_one_core"] - z["cpu_pct_one_core"])
        m = statistics.mean(d); sd = statistics.stdev(d) if len(d) > 1 else 0.0
        bl = [b for b in blocks if b["cfg"] == cfg]
        summ[cfg] = {"overhead_pct_one_core": d, "mean": m, "upper95": m + T_975.get(len(d) - 1, 2.0) * sd / math.sqrt(len(d)),
                     "gross_cpu_pct_mean": statistics.mean(b["cpu_pct_one_core"] for b in bl),
                     "maxrss_mb_max": max(b["maxrss_mb"] for b in bl),
                     "delivered_share_min": min(b["delivered_share"] for b in bl),
                     "signal_presence_min": {k: min(b["signal_presence"][k] for b in bl) for k in REQUIRED},
                     "bg_present_share_mean": statistics.mean(b["bg_present_share"] for b in bl),
                     "slow_thread_cpu_s_mean": statistics.mean((b["sampler_overhead"] or {}).get("slow", {}).get("thread_cpu_s", 0) for b in bl),
                     "fast_thread_cpu_s_mean": statistics.mean((b["sampler_overhead"] or {}).get("fast", {}).get("thread_cpu_s", 0) for b in bl)}
        s = summ[cfg]
        s["gate"] = {"cpu_le_1pct": s["mean"] <= 1.0 and s["upper95"] <= 1.0, "rss_le_60mb": s["maxrss_mb_max"] <= 60,
                     "delivered_ge_99pct": s["delivered_share_min"] >= 0.99,
                     "signals_ge_99pct": all(v >= 0.99 for v in s["signal_presence_min"].values())}
    summ["B"] = {"cpu_pct_one_core": [b["cpu_pct_one_core"] for b in blocks if b["cfg"] == "B"]}
    res = {"reps": reps, "block_s": seconds, "blocks": blocks, "summary": summ, "required_signals": REQUIRED,
           "condition": "LM Studio with qwen/qwen3-vl-8b loaded and idle; no other experiment running"}
    (OUT / "paired_overhead.json").write_text(json.dumps(res, indent=1, default=str))
    print(json.dumps(summ, indent=1, default=str))


if __name__ == "__main__":
    a = sys.argv[1:]
    if a[0] == "block":
        block(a[1], float(a[2]), a[3])
    elif a[0] == "paired":
        paired(int(a[a.index("--reps") + 1]) if "--reps" in a else 3, float(a[a.index("--s") + 1]) if "--s" in a else 180.0)
