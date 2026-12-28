"""P4-D2 sensors (docs/P4D2_PROTOCOL.md section 4): raw OS samples, a background sampler thread, bounded co-tenants,
write accounting.

Signals are user-level only (no root, no subprocess on the sampling path): host_statistics64, vm.swapusage,
kern.memorystatus_vm_pressure_level, kern.memorystatus_level, and proc_pid_rusage of this process (phys_footprint,
read twice: before and after the system-wide read, so the skew of a non-atomic sample is visible). MLX's own
allocator counters (active / cache bytes) are recorded when MLX is loaded. They are what lets us separate our own
allocator fluctuation from memory used by other processes.

Not available, never filled in: GPU utilisation, temperature, power, KV bytes inside the footprint.
"""
from __future__ import annotations

import ctypes
import json
import os
import subprocess
import sys
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "p4d1"))
import ossignals as O  # noqa: E402  (P4-D1; imports the lean profiler without psutil, puts src/ on sys.path)

RM = O.RM
ROOT = O.ROOT
VENV_PY = os.path.join(ROOT, ".venv", "bin", "python")
TOTAL_MB = RM.TOTAL_MB
PERIOD_S = 0.25                    # frozen sensor frequency: 4 Hz
MiB = 2**20


def level():
    return int(RM._sysctl_raw("kern.memorystatus_level", ctypes.c_int).value)


def sample(mx=None):
    """One raw sample. Derived fields:
      used_nr_mb   = wired + anonymous - purgeable + compressor (system-wide non-reclaimable use)
      headroom_mb  = total RAM - used_nr_mb (absolute headroom, no subtraction of our own footprint)
      external_mb  = used_nr_mb - own footprint (P4-D1 signal; footprint = mean of the two reads)
      skew_mb      = |footprint after - footprint before| (how much our own memory moved during the sample)"""
    t0 = time.perf_counter()
    pid = os.getpid()
    f0 = (RM.proc_mem(pid) or {}).get("footprint_mb") or 0.0
    vm = RM.vm_stats()
    pr = RM.pressure_level()
    lv = level()
    sw = RM.swap()["swap_used_mb"]
    p1 = RM.proc_mem(pid) or {}
    f1 = p1.get("footprint_mb") or 0.0
    used = vm["wired_mb"] + vm["anonymous_mb"] - vm["purgeable_mb"] + vm["compressed_mb"]
    fp = 0.5 * (f0 + f1)
    s = {"t": time.time(), "used_nr_mb": used, "headroom_mb": TOTAL_MB - used, "external_mb": used - fp,
         "fp_mb": fp, "skew_mb": abs(f1 - f0), "pressure": pr, "level": lv, "swap_mb": sw,
         "avail_mb": vm["available_mb"], "free_mb": vm["free_mb"], "wired_mb": vm["wired_mb"],
         "anon_mb": vm["anonymous_mb"], "purg_mb": vm["purgeable_mb"], "comp_mb": vm["compressed_mb"],
         "file_mb": vm["file_backed_mb"], "swapouts": vm["swapouts"], "pageouts": vm["pageouts"],
         "disk_w_mb": p1.get("disk_written_mb")}
    if mx is not None:
        s["mx_active_mb"] = mx.get_active_memory() / MiB
        s["mx_cache_mb"] = mx.get_cache_memory() / MiB
    s["cost_s"] = time.perf_counter() - t0
    return s


class Sampler(threading.Thread):
    """Samples every PERIOD_S on its own thread. `tags` is a dict the harness updates (phase, co-tenant target, held);
    each sample gets a copy. Listeners (detectors) are called with every sample on the sampler thread."""

    def __init__(self, mx=None, period=PERIOD_S):
        super().__init__(daemon=True)
        self.mx, self.period = mx, period
        self.rows, self.tags, self.listeners = [], {}, []
        self._halt = threading.Event()

    def run(self):
        nxt = time.perf_counter()
        while not self._halt.is_set():
            s = sample(self.mx)
            s.update(self.tags)
            s["late_s"] = time.perf_counter() - nxt
            self.rows.append(s)
            for f in self.listeners:
                f(s)
            nxt += self.period
            d = nxt - time.perf_counter()
            if d < 0:
                nxt = time.perf_counter(); d = 0
            self._halt.wait(d)

    def stop(self):
        self._halt.set(); self.join(timeout=5)


class CpuWorkload:
    """CPU-heavy co-tenant without deliberate memory pressure: n busy-loop processes (a few MB each). Bounded by
    max_s; exits when told, when stdin closes, or when the parent dies."""

    CODE = r"""
import multiprocessing as mp, os, sys, time, select
def spin(stop_at, ppid):
    x = 0
    while time.time() < stop_at and os.getppid() == ppid:
        for i in range(20000): x += i * i
if __name__ == "__main__":
    n, max_s, parent = int(sys.argv[1]), float(sys.argv[2]), int(sys.argv[3])
    stop_at = time.time() + max_s
    ctx = mp.get_context("fork")
    ps = [ctx.Process(target=spin, args=(stop_at, os.getpid())) for _ in range(n)]
    for p in ps: p.start()
    print("ready", flush=True)
    while time.time() < stop_at and os.getppid() == parent:
        r, _, _ = select.select([sys.stdin], [], [], 0.2)
        if r and not sys.stdin.readline(): break
        if r: break
    for p in ps: p.terminate()
    for p in ps: p.join(2)
"""

    def __init__(self, n=4, max_s=120.0):
        self.n, self.max_s, self.proc = n, max_s, None

    def start(self):
        self.proc = subprocess.Popen([VENV_PY, "-c", self.CODE, str(self.n), str(self.max_s), str(os.getpid())],
                                     stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        self.proc.stdout.readline()
        return self

    def stop(self):
        if self.proc and self.proc.poll() is None:
            try:
                self.proc.stdin.write("stop\n"); self.proc.stdin.flush()
            except (BrokenPipeError, OSError):
                pass
            try:
                self.proc.wait(5)
            except subprocess.TimeoutExpired:
                self.proc.kill(); self.proc.wait(2)


def device_bytes_written():
    """System-wide bytes written by all block storage drivers (IOKit statistics; user-level). Includes every process."""
    try:
        out = subprocess.run(["ioreg", "-c", "IOBlockStorageDriver", "-r", "-k", "Statistics", "-d", "1"],
                             capture_output=True, text=True, timeout=10).stdout
    except Exception:
        return None
    tot = 0
    for part in out.split('"Bytes (Write)"=')[1:]:
        num = "".join(ch for ch in part[:24] if ch.isdigit())
        tot += int(num) if num else 0
    return tot


class Guard:
    """Harness guard (protocol section 10): swap growth > 256 MB, pressure >= 2 for > 10 s, or critical -> abort."""

    def __init__(self, swap_mb=256.0, pressure_s=10.0):
        self.swap0 = RM.swap()["swap_used_mb"]
        self.lim_swap, self.lim_p = swap_mb, pressure_s
        self.p_since, self.tripped = None, None

    def check(self, s):
        if s["swap_mb"] - self.swap0 > self.lim_swap:
            self.tripped = f"swap growth {s['swap_mb'] - self.swap0:.0f} MB"
        if s["pressure"] >= 2:
            self.p_since = self.p_since or time.time()
            if time.time() - self.p_since > self.lim_p:
                self.tripped = "pressure >= 2 for > 10 s"
        else:
            self.p_since = None
        if s["pressure"] >= 4:
            self.tripped = "pressure critical"
        return self.tripped


def ledger_append(path, rec):
    with open(path, "a") as f:
        f.write(json.dumps(rec) + "\n")
