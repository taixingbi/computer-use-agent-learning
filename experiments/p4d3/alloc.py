"""P4-D3 Phases C/D: allocator-cache clearing policies on one frozen workload under real co-tenant schedules
(docs/P4D3_PROTOCOL.md sections 6-8).

  EPY experiments/p4d3/alloc.py <out.json> --plan smoke|primary --seed N [--policies A,B,C,CS,L]

Run only through experiments/p4d3/run_p4d3.sh. One engine session: gemma-4-E4B (MLX) is loaded once; each policy
serves the SAME frozen request trace (wl.py) under the SAME co-tenant schedule, in wall-clock time, one worker, FIFO.
No KV state files: eviction drops the cache object; its buffers go to MLX's allocator cache.

Policies (all clears happen only at a SAFE POINT: in the serving thread, between requests, after mx.synchronize()):
  A   no proactive clearing (MLX default allocator; cache limit = memory limit).
  B   periodic: clear when >= PERIOD_S since the last clear and cache >= CLEAR_MIN_MB.
  C   pressure-triggered, P4-D2 frozen detector (external pressure, hysteresis inside the detector): while the
      detector is ON, clear when cache >= CLEAR_MIN_MB and >= COOLDOWN_S since the last clear.
  CS  (secondary) as C, trigger = detector ON  or  OS pressure level >= 2  or  headroom < SYS_ON_MB
      (off when pressure < 2 and headroom >= SYS_OFF_MB). Amendment 1: headroom replaces available memory.
  L   (secondary) mx.set_cache_limit(L_LIMIT_MB) for the run; no explicit clears.
Harness guard, every policy (safety, not a policy action): run aborts if swap grows >= 64 MiB from the run start,
pressure >= 2 for > 5 s, pressure critical, available < 3072 MiB, or headroom < 4096 MiB (Amendment 1).
A fresh co-tenant process is started for every policy run (Amendment 1), so its own swap-growth reference is the
run start. On abort the co-tenant and CPU load are released
and the cache is cleared (recorded as a safety clear, not a policy clear).
"""
from __future__ import annotations

import json
import os
import resource
import sys
import time

os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["TRANSFORMERS_OFFLINE"] = "1"
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import common as C  # noqa: E402
import wl  # noqa: E402
import detect as DT  # noqa: E402
import kvdelta as KD  # noqa: E402
import mlx.core as mx  # noqa: E402
import offload_cost as OC  # noqa: E402
from mlx_vlm import load  # noqa: E402
from adaptive_memory.runtime.mem_workload import BackgroundWorkload  # noqa: E402

MiB = C.MiB
S = C.S
CLEAR_MIN_MB = 256.0
PERIOD_S = 5.0
COOLDOWN_S = 2.0
SYS_ON_MB, SYS_OFF_MB = 6144.0, 7168.0                # on headroom (Amendment 1; was available)
L_LIMIT_MB = 1024.0
G_SWAP_MB, G_P_S, G_AVAIL_MB = 64.0, 5.0, 3072.0
G_HEADROOM_MB = 4096.0                                # Amendment 1
SESSION_SWAP_STOP_MB = 384.0
CO_MAX_MB = 4096.0
COOL_BETWEEN_S = 15.0


make_schedule = wl.make_schedule


class Run:
    def __init__(self, pol, st, tok, trace, sched, T_end, frozen, w, smp):
        self.pol, self.st, self.tok, self.trace = pol, st, tok, trace
        self.sched, self.T_end, self.frozen, self.w, self.smp = sched, T_end, frozen, w, smp
        self.srv = wl.Server(st, tok, trace)
        self.recs, self.clears, self.fpchecks = [], [], []
        self.abort, self.cpu, self.co_base = None, None, None
        self.d2_on = self.sys_on = False
        self.swap0 = S.RM.swap()["swap_used_mb"]
        self.p_since = None
        self.det = None
        self.det_cost = []

    # ---------------------------------------------------------------- sampler thread
    def listener(self, s):
        f = (S.RM.proc_mem(self.w.pid) or {}).get("footprint_mb")
        if f is not None and self.co_base is None:
            self.co_base = f
        s["co_held_mb"] = max(0.0, f - self.co_base) if f is not None else None   # ground truth (P4-D2 Amdt 0)
        if self.det is not None:
            t0 = time.perf_counter()
            self.d2_on, _ = self.det.update(s)
            self.det_cost.append(time.perf_counter() - t0)
        if s["pressure"] >= 2 or s["headroom_mb"] < SYS_ON_MB:
            self.sys_on = True
        elif s["pressure"] < 2 and s["headroom_mb"] >= SYS_OFF_MB:
            self.sys_on = False
        s["d2_on"], s["sys_on"] = self.d2_on, self.sys_on
        # guard
        why = None
        if s["swap_mb"] - self.swap0 >= G_SWAP_MB:
            why = f"swap growth {s['swap_mb'] - self.swap0:.0f} MB"
        if s["pressure"] >= 2:
            self.p_since = self.p_since or time.time()
            if time.time() - self.p_since > G_P_S:
                why = why or "pressure >= 2 for > 5 s"
        else:
            self.p_since = None
        if s["pressure"] >= 4:
            why = "pressure critical"
        if s["avail_mb"] < G_AVAIL_MB:
            why = why or f"available {s['avail_mb']:.0f} MB < {G_AVAIL_MB:.0f}"
        if s["headroom_mb"] < G_HEADROOM_MB:
            why = why or f"headroom {s['headroom_mb']:.0f} MB < {G_HEADROOM_MB:.0f}"
        if why and not self.abort:
            self.abort = {"why": why, "t": time.time(), "el": time.time() - getattr(self, "t0", time.time()),
                          "seg": s.get("seg"), "avail_mb": s["avail_mb"], "pressure": s["pressure"],
                          "swap_growth_mb": s["swap_mb"] - self.swap0, "mx_cache_mb": s.get("mx_cache_mb"),
                          "headroom_mb": s["headroom_mb"], "fp_mb": s["fp_mb"]}
            self.w.set_target(0.0, 0.0)

    # ---------------------------------------------------------------- serving thread
    def do_clear(self, reason, idle):
        el = time.time() - self.t0
        chk = None
        if reason != "safety" and idle:                       # every idle clear (off the request path)
            sid = next((r["sid"] for r in reversed(self.recs) if self.st.resident(r["sid"])), None)
            if sid:
                chk = {"sid": sid, "before": C.fingerprint(mx, self.st.s[sid]["cache"], KD._state)}
        rec = C.clear(mx)
        rec.update(reason=reason, el=el, seg=self.smp.tags.get("seg"), d2_on=self.d2_on, sys_on=self.sys_on, idle=idle,
                   co_held_mb=(self.smp.rows[-1].get("co_held_mb") if self.smp.rows else None))
        if chk:
            ok = C.fingerprint(mx, self.st.s[chk["sid"]]["cache"], KD._state) == chk["before"]
            self.fpchecks.append({"sid": chk["sid"], "el": el, "ok": ok})
        self.clears.append(rec)
        self.last_clear = time.time()

    def safe_point(self, idle):
        if self.pol in ("A", "L"):
            return
        now = time.time()
        if mx.get_cache_memory() / MiB < CLEAR_MIN_MB:
            return
        if self.pol == "B":
            if now - self.last_clear >= PERIOD_S:
                self.do_clear("periodic", idle)
            return
        if now - self.last_clear < COOLDOWN_S:
            return
        if self.pol == "C" and self.d2_on:
            self.do_clear("pressure", idle)
        elif self.pol == "CS" and (self.d2_on or self.sys_on):
            self.do_clear("pressure_d2" if self.d2_on else "pressure_sys", idle)

    def apply_schedule(self, el):
        while self.k < len(self.sched) and el >= self.sched[self.k][0]:
            _, act, arg = self.sched[self.k]; self.k += 1
            if act == "seg":
                self.smp.tags["seg"] = arg
            elif act == "cpu":
                if arg and self.cpu is None:
                    self.cpu = S.CpuWorkload(arg, 60).start()
                elif not arg and self.cpu is not None:
                    self.cpu.stop(); self.cpu = None
                self.smp.tags["cpu"] = arg
            elif act == "mem":
                if not self.abort:
                    self.w.set_target(arg[0], arg[1])
                self.smp.tags["co_target_mb"] = arg[0]
            elif act == "end":
                self.ended = True

    def run(self):
        self.smp.listeners[:] = [self.listener]
        self.smp.tags.update({"seg": "warm", "co_target_mb": 0.0, "cpu": 0, "policy": self.pol})
        prev_limit = None
        if self.pol == "L":
            prev_limit = mx.set_cache_limit(int(L_LIMIT_MB * MiB))
        time.sleep(2.5)
        n0 = len(self.smp.rows)
        cal = DT.calibrate(self.smp.rows[-10:])
        self.det = DT.KINDS[self.frozen["kind"]](cal, self.frozen["params"])
        ru0 = resource.getrusage(resource.RUSAGE_SELF)
        g0 = len(self.gpu.rows)
        self.t0 = time.time(); self.last_clear = self.t0
        self.k, self.ended = 0, False
        q, nxt = [], 0
        reqs = self.trace["reqs"]
        try:
            while not self.abort:
                el = time.time() - self.t0
                self.apply_schedule(el)
                while nxt < len(reqs) and reqs[nxt]["t_arr"] <= el:
                    q.append(reqs[nxt]); nxt += 1
                if self.ended and (not q or el > self.T_end + 60):
                    break
                self.safe_point(idle=not q)
                if q:
                    r = q.pop(0)
                    c0 = mx.get_cache_memory() / MiB
                    rec = self.srv.serve(r)
                    rec.update({"t_arr": r["t_arr"], "ttft": rec["t_ttft"] - self.t0 - r["t_arr"],
                                "done": rec["t_done"] - self.t0 - r["t_arr"], "wait": rec["t_start"] - self.t0 - r["t_arr"],
                                "seg": self.smp.tags.get("seg"), "cache_before_mb": c0,
                                "cache_after_mb": mx.get_cache_memory() / MiB,
                                "last_clear_age_s": rec["t_start"] - self.last_clear,
                                "held_mb": (self.smp.rows[-1].get("co_held_mb") if self.smp.rows else None)})
                    for k in ("t_start", "t_ttft", "t_done"):
                        rec[k] -= self.t0
                    self.recs.append(rec)
                else:
                    time.sleep(0.05)
        finally:
            self.w.set_target(0.0, 0.0, wait_s=10)
            if self.cpu is not None:
                self.cpu.stop()
            if self.abort:
                self.do_clear("safety", idle=True)
            if prev_limit is not None:
                mx.set_cache_limit(prev_limit)
        ru1 = resource.getrusage(resource.RUSAGE_SELF)
        rows = self.smp.rows[n0:]
        self.smp.listeners[:] = []
        return {"policy": self.pol, "abort": self.abort, "records": self.recs, "clears": self.clears,
                "fpchecks": self.fpchecks, "n_unserved": len(reqs) - len(self.recs), "calibration": cal,
                "cpu_s": (ru1.ru_utime - ru0.ru_utime) + (ru1.ru_stime - ru0.ru_stime), "t0": self.t0,
                "wall_s": time.time() - self.t0, "det_cost_s": self.det_cost, "gpu": self.gpu.rows[g0:],
                "samples": [{k: r.get(k) for k in (
                    "t", "seg", "co_held_mb", "co_target_mb", "cpu", "headroom_mb", "external_mb", "fp_mb", "rss_mb",
                    "pressure", "swap_mb", "avail_mb", "comp_mb", "wired_mb", "anon_mb", "mx_active_mb", "mx_cache_mb",
                    "d2_on", "sys_on", "late_s")} for r in rows]}


def main():
    out_path = sys.argv[1]
    plan = sys.argv[sys.argv.index("--plan") + 1]
    seed = int(sys.argv[sys.argv.index("--seed") + 1])
    pols = (sys.argv[sys.argv.index("--policies") + 1] if "--policies" in sys.argv else "A,B,C,CS,L").split(",")
    fz = json.load(open(os.environ.get("P4D3_FROZEN") or os.path.join(S.ROOT, "results", "p4d3", "frozen.json")))
    sched, T_end = make_schedule(seed, smoke=(plan == "smoke"))
    trace = wl.make_trace(seed, T_end, fz["gap_s"])
    rot = seed % len(pols)
    pols = pols[rot:] + pols[:rot]
    model, proc = load(OC.MODEL_DIR)
    lm = model.language_model
    tok = getattr(proc, "tokenizer", proc)
    smp = C.Sampler3(mx=mx); smp.start()
    gpu = C.GpuSampler(); gpu.start()
    out_dir = os.path.dirname(out_path)
    swap_s0 = S.RM.swap()["swap_used_mb"]
    out = {"plan": plan, "seed": seed, "policies": pols, "schedule": sched, "T_end": T_end, "gap_s": fz["gap_s"],
           "n_requests": len(trace["reqs"]), "frozen_detector": fz["detector"], "runs": [], "session_stop": None,
           "mlx_version": mx.__version__, "cache_limit_default_mb": mx.get_memory_limit() / MiB}
    try:
        for pol in pols:
            w = BackgroundWorkload({"max_mb": CO_MAX_MB, "max_swap_growth_mb": 256.0},
                                   log_path=os.path.join(out_dir, f"cotenant_{plan}_{seed}_{pol}.jsonl"), python=S.VENV_PY).start()
            st = C.MemStore(mx, lm)
            r = Run(pol, st, tok, trace, sched, T_end, fz["detector"], w, smp)
            r.gpu = gpu
            res = r.run()
            st.drop_all(); del st
            C.clear(mx)
            res["cotenant_safety"] = w.safety_events()
            w.stop()
            out["runs"].append(res)
            print(pol, "reqs", len(res["records"]), "clears", len(res["clears"]), "abort", res["abort"], flush=True)
            json.dump(out, open(out_path, "w"), default=str)
            sw = S.RM.swap()["swap_used_mb"] - swap_s0
            crit = res["abort"] and "critical" in res["abort"]["why"]
            if sw >= SESSION_SWAP_STOP_MB or crit or any("critical" in str(e) for e in res["cotenant_safety"]):
                out["session_stop"] = {"after": pol, "swap_growth_mb": sw, "critical": bool(crit)}
                print("SESSION STOP", out["session_stop"], flush=True); break
            time.sleep(COOL_BETWEEN_S + (30 if res["abort"] else 0))
    finally:
        try:
            if w.alive():
                w.stop()
        except NameError:
            pass
        smp.stop(); gpu.stop()
        pm = S.RM.proc_mem(os.getpid()) or {}
        out["proc_disk_written_mb"] = pm.get("disk_written_mb")
        out["store_bytes_written"] = 0
        out["session_swap_growth_mb"] = S.RM.swap()["swap_used_mb"] - swap_s0
        json.dump(out, open(out_path, "w"), default=str)


if __name__ == "__main__":
    main()
