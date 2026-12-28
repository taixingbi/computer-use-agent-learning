"""P4-D1 Phase D pre-freeze signal calibration (no model loaded): which user-level memory signal tracks a bounded
co-tenant? Schedule: 0 MiB 15 s, 2048 MiB 30 s, 0 MiB 20 s, twice. Logs host_statistics64 fields, memorystatus_level,
pressure and swap at 4 Hz. Run with .venv/bin/python (psutil available for the co-tenant child)."""
import ctypes, json, os, sys, time
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "src"))
from adaptive_memory.runtime import resource_monitor as RM
from adaptive_memory.runtime.mem_workload import BackgroundWorkload

def level():
    return int(RM._sysctl_raw("kern.memorystatus_level", ctypes.c_int).value)

out = sys.argv[1]
rows = []
sw0 = RM.swap()["swap_used_mb"]
with BackgroundWorkload({"max_mb": 2048.0}, log_path=os.path.join(os.path.dirname(out), "co_cal.jsonl")) as w:
    t0 = time.time()
    plan = [(0, 0), (15, 2048), (45, 0), (65, 2048), (95, 0), (115, None)]
    k = 0
    while True:
        el = time.time() - t0
        if el >= plan[k][0]:
            if plan[k][1] is None:
                break
            w.set_target(plan[k][1], 512.0); k += 1
        v = RM.vm_stats(); s = RM.swap()
        held = next((e.get("held_mb") for e in reversed(w.events) if "held_mb" in e), None)
        rows.append({"el": el, "target": plan[k - 1][1], "held": held, "level": level(), "pressure": RM.pressure_level(),
                     "swap_mb": s["swap_used_mb"], **{x: v[x] for x in ("free_mb", "active_mb", "inactive_mb", "speculative_mb",
                     "wired_mb", "purgeable_mb", "compressed_mb", "file_backed_mb", "anonymous_mb", "available_mb", "pageouts", "swapouts")}})
        if s["swap_used_mb"] - sw0 > 256 or w.safety_events():
            print("SAFETY", w.safety_events()); break
        time.sleep(0.25)
    w.set_target(0, 0, wait_s=10)
json.dump(rows, open(out, "w"))
