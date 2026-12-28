"""macOS resource monitoring without elevated privileges.

Measured (available without sudo):
  * kern.memorystatus_vm_pressure_level (1=normal, 2=warn, 4=critical)
  * vm.swapusage (used MB)
  * vm_stat wired / compressed pages (Metal model buffers are wired, so wired
    memory is the best non-root proxy for model + KV-cache residency on Apple Silicon)
  * psutil: system CPU %, available memory, LM Studio process-tree RSS
  * pmset: power source, thermal / performance warning level
Unavailable without sudo (recorded explicitly as unavailable):
  * GPU utilisation, GPU/ANE/CPU power & energy (powermetrics requires root)
  * per-process Metal/GPU memory, KV-cache bytes (not exposed by LM Studio API)
"""
from __future__ import annotations

import re
import subprocess
import threading
import time
from dataclasses import dataclass, field

import psutil

UNAVAILABLE = {
    "gpu_utilization": "unavailable: requires root (powermetrics)",
    "power_energy": "unavailable: requires root (powermetrics)",
    "kv_cache_bytes": "unavailable: not exposed by LM Studio API",
    "prefix_cache_hits": "unavailable: LM Studio usage has no cached_tokens field; inferred from TTFT only",
    "per_process_gpu_memory": "unavailable: Metal allocations are not attributed per process without root",
}


def _sysctl(name: str) -> str:
    return subprocess.run(["sysctl", "-n", name], capture_output=True, text=True).stdout.strip()


def pressure_level() -> int:
    try:
        return int(_sysctl("kern.memorystatus_vm_pressure_level"))
    except ValueError:
        return -1


def swap_used_mb() -> float:
    m = re.search(r"used = ([\d.]+)M", _sysctl("vm.swapusage"))
    return float(m.group(1)) if m else float("nan")


def vm_stat_mb() -> dict:
    out = subprocess.run(["vm_stat"], capture_output=True, text=True).stdout
    page = int(re.search(r"page size of (\d+)", out).group(1))
    def g(label):
        m = re.search(label + r":\s+(\d+)", out)
        return int(m.group(1)) * page / 2**20 if m else float("nan")
    return {"wired_mb": g("Pages wired down"), "compressed_mb": g("Pages occupied by compressor")}


def power_state() -> dict:
    batt = subprocess.run(["pmset", "-g", "batt"], capture_output=True, text=True).stdout
    therm = subprocess.run(["pmset", "-g", "therm"], capture_output=True, text=True).stdout
    src = re.search(r"Now drawing from '([^']+)'", batt)
    pct = re.search(r"(\d+)%", batt)
    return {"power_source": src.group(1) if src else "unknown",
            "battery_pct": int(pct.group(1)) if pct else None,
            "thermal_note": " | ".join(l.strip() for l in therm.splitlines() if l.strip())}


MIN_BATTERY_PCT = 20          # below a strong adapter the battery drains under GPU load (P2 safety_events)
STRONG_ADAPTER_W, MIN_BATTERY_STRONG = 30, 5   # user override 2026-12-16 for >= 30 W adapters


def adapter_watts() -> int | None:
    m = re.search(r"Wattage = (\d+)W", subprocess.run(["pmset", "-g", "ac"], capture_output=True, text=True).stdout)
    return int(m.group(1)) if m else None


def power_guard(require_ac: bool = True) -> str | None:
    """Abort reason or None. Desktops without a battery pass when on AC; laptops need AC and a battery above
    the floor for their adapter (5% for >= 30 W, else 20%)."""
    ps = power_state()
    if ps["battery_pct"] is None:      # no internal battery (e.g. Mac mini)
        return None if (ps["power_source"] in ("AC Power", "unknown") or not require_ac) else "not on AC"
    if require_ac and ps["power_source"] != "AC Power":
        return f"not on AC (battery {ps['battery_pct']}%)"
    w = adapter_watts()
    floor = MIN_BATTERY_STRONG if (w or 0) >= STRONG_ADAPTER_W else MIN_BATTERY_PCT
    if ps["battery_pct"] < floor:
        return f"battery {ps['battery_pct']}% < {floor}% (adapter {w} W)"
    return None


# ---- Battery policy (user decision 2026-12-17, from P3-A on): AC is no longer required. Earlier phases keep
# power_guard() above unchanged so their scripts behave as when they were run.
BATTERY_START_PCT = 30     # do not start (or resume) below this on battery
BATTERY_PAUSE_PCT = 20     # checkpoint and pause below this on battery


def low_power_mode() -> int | None:
    """macOS Low Power Mode flag as reported by `pmset -g` (read-only; settings are never changed)."""
    m = re.search(r"lowpowermode\s+(\d+)", subprocess.run(["pmset", "-g"], capture_output=True, text=True).stdout)
    return int(m.group(1)) if m else None


def power_record() -> dict:
    """Power covariates logged with every request: source, battery %, adapter watts, Low Power Mode."""
    ps = power_state()
    return {"power_source": ps["power_source"], "battery_pct": ps["battery_pct"], "adapter_watts": adapter_watts(),
            "low_power_mode": low_power_mode()}


def battery_policy(starting: bool) -> str | None:
    """Stop reason or None. On AC (or no battery): always OK. On battery: starting/resuming needs
    >= BATTERY_START_PCT; a running experiment pauses (checkpoints) below BATTERY_PAUSE_PCT."""
    ps = power_state()
    if ps["battery_pct"] is None or ps["power_source"] == "AC Power":
        return None
    floor = BATTERY_START_PCT if starting else BATTERY_PAUSE_PCT
    if ps["battery_pct"] < floor:
        return f"battery {ps['battery_pct']}% < {floor}% on battery ({'start' if starting else 'pause'} threshold)"
    return None


def lmstudio_rss_mb() -> float:
    total = 0
    for p in psutil.process_iter(["name", "exe", "cmdline"]):
        try:
            blob = " ".join(filter(None, [p.info.get("name") or "", p.info.get("exe") or ""]))
            if "LM Studio" in blob or ".lmstudio" in blob:
                total += p.memory_info().rss
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue
    return total / 2**20


def snapshot() -> dict:
    vm = psutil.virtual_memory()
    d = {"t": time.time(), "pressure_level": pressure_level(), "swap_used_mb": swap_used_mb(),
         "available_mb": vm.available / 2**20, "available_frac": vm.available / vm.total,
         "cpu_percent": psutil.cpu_percent(interval=None), "lmstudio_rss_mb": lmstudio_rss_mb()}
    d.update(vm_stat_mb())
    return d


@dataclass
class Monitor:
    """Background sampler; call start(), then window() around a request."""
    interval_s: float = 0.25
    samples: list = field(default_factory=list)
    _stop: threading.Event = field(default_factory=threading.Event)
    _thread: threading.Thread | None = None

    def start(self):
        psutil.cpu_percent(interval=None)
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()
        return self

    def _run(self):
        while not self._stop.is_set():
            try:
                self.samples.append(snapshot())
            except Exception:  # monitoring must never kill the benchmark
                pass
            self._stop.wait(self.interval_s)

    def stop(self):
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=5)

    def window(self, t0: float, t1: float) -> dict:
        s = [x for x in self.samples if t0 <= x["t"] <= t1]
        if not s:
            return {"n_samples": 0}
        return {
            "n_samples": len(s),
            "pressure_level_max": max(x["pressure_level"] for x in s),
            "swap_used_mb_max": max(x["swap_used_mb"] for x in s),
            "available_mb_min": min(x["available_mb"] for x in s),
            "wired_mb_max": max(x["wired_mb"] for x in s),
            "compressed_mb_max": max(x["compressed_mb"] for x in s),
            "cpu_percent_mean": sum(x["cpu_percent"] for x in s) / len(s),
            "cpu_percent_max": max(x["cpu_percent"] for x in s),
            "lmstudio_rss_mb_max": max(x["lmstudio_rss_mb"] for x in s),
        }


class SafetyGuard:
    def __init__(self, cfg: dict):
        self.cfg = cfg
        self.swap0 = swap_used_mb()
        self.warn_since: float | None = None

    def check(self) -> str | None:
        """Return an abort reason, or None if safe."""
        lvl = pressure_level()
        if lvl > self.cfg["max_pressure_level"]:
            return f"memory pressure level {lvl} > {self.cfg['max_pressure_level']}"
        if lvl >= 2:
            self.warn_since = self.warn_since or time.time()
            if time.time() - self.warn_since > self.cfg["abort_on_sustained_warn_s"]:
                return f"memory pressure WARN sustained > {self.cfg['abort_on_sustained_warn_s']}s"
        else:
            self.warn_since = None
        vm = psutil.virtual_memory()
        if vm.available / vm.total < self.cfg["min_available_fraction"]:
            return f"available memory {vm.available / vm.total:.2%} < {self.cfg['min_available_fraction']:.0%}"
        growth = swap_used_mb() - self.swap0
        if growth > self.cfg["max_swap_growth_mb"]:
            return f"swap grew by {growth:.0f} MB > {self.cfg['max_swap_growth_mb']} MB"
        return None
