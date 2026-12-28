"""P4-D4 Phases C and E: fixed MLX allocator-cache limits on frozen open-loop workloads under real co-tenant schedules
(docs/P4D4_PROTOCOL.md sections 6-8).

  EPY experiments/p4d4/limit.py <out.json> --seed N --runs W1:default,W1:C256,... [--smoke] [--ladder]

Run only through experiments/p4d4/run_p4d4.sh. One engine session: gemma-4-E4B (MLX) is loaded once. Each run =
(workload, configuration): mx.set_cache_limit(limit) at a safe point, then the frozen trace (wl4.py) is served in
wall-clock time, one worker, FIFO, under the seed's co-tenant schedule; then the default limit is restored and the
cache cleared (between runs only). Configurations: default (installed MLX default = memory limit), C256, C512,
C1024, C2048 (MiB). No configuration ever calls clear_cache during a run; the only in-run clear is the harness
SAFETY clear after a guard trip (recorded).

Harness guard (every run; safety, not a configuration action; P4-D3 Amendment 1 thresholds, unchanged): abort the run
if swap grows >= 64 MiB from the run start, pressure >= 2 for > 5 s, pressure critical, available < 3072 MiB, or
headroom < 4096 MiB. On abort: co-tenant to 0, CPU load stopped, safety clear, 45 s cooling.
A fresh co-tenant process per run (its own swap-growth release at 256 MiB).

--ladder (Phase C only, rule of protocol section 11): runs W1 for every configuration listed, then the W2 ladder for
`default` rung by rung until one qualifies (no trip and minimum headroom >= 4608 MiB), then C256 on that rung.

Correctness instrumentation: tokens per request; KV fingerprint of the served session stored after each request
and re-checked for every resident session at idle points (>= 10 s apart); weights fingerprint (32 MB slices)
before and after every run.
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
import common4 as C  # noqa: E402
import wl4  # noqa: E402
import mlx.core as mx  # noqa: E402
import offload_cost as OC  # noqa: E402
from mlx_vlm import load  # noqa: E402
from adaptive_memory.runtime.mem_workload import BackgroundWorkload  # noqa: E402

MiB = C.MiB
S = C.S
G_SWAP_MB, G_P_S, G_AVAIL_MB, G_HEADROOM_MB = 64.0, 5.0, 3072.0, 4096.0
QUALIFY_HEADROOM_MB = 4608.0
SESSION_SWAP_STOP_MB = 256.0
CO_MAX_MB = 4096.0
COOL_BETWEEN_S = 15.0
FP_CHECK_EVERY_S = 10.0
WARMUP_S = 120.0                                      # Amendment 1
THERMAL_STOP = 3                                      # Amendment 1: thermal pressure 'trapping' or worse -> session stop
KVFP = lambda c: c.state  # noqa: E731


class Run:
    def __init__(self, wname, cfg, limit_b, st, tok, trace, sched, T_end, w, smp, tr):
        self.wname, self.cfg, self.limit_b = wname, cfg, limit_b
        self.st, self.tok, self.trace, self.sched, self.T_end = st, tok, trace, sched, T_end
        self.w, self.smp, self.tr = w, smp, tr
        self.srv = wl4.Server(st, tok, trace)
        self.recs, self.fpchecks = [], []
        self.abort, self.cpu, self.co_base = None, None, None
        self.swap0 = S.RM.swap()["swap_used_mb"]
        self.p_since = None
        self.kvfp = {}
        self.co_reach = {}          # seg -> first elapsed time co_held >= 0.9 x target (actual allocation timing)

    def listener(self, s):
        f = (S.RM.proc_mem(self.w.pid) or {}).get("footprint_mb")
        if f is not None and self.co_base is None:
            self.co_base = f
        s["co_held_mb"] = max(0.0, f - self.co_base) if f is not None else None
        tgt = self.smp.tags.get("co_target_mb") or 0.0
        seg = self.smp.tags.get("seg")
        if tgt > 0 and s["co_held_mb"] is not None and s["co_held_mb"] >= 0.9 * tgt and seg not in self.co_reach:
            self.co_reach[seg] = time.time() - getattr(self, "t0", time.time())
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
                          "seg": seg, "avail_mb": s["avail_mb"], "pressure": s["pressure"],
                          "swap_growth_mb": s["swap_mb"] - self.swap0, "mx_cache_mb": s.get("mx_cache_mb"),
                          "mx_active_mb": s.get("mx_active_mb"), "headroom_mb": s["headroom_mb"], "fp_mb": s["fp_mb"],
                          "co_held_mb": s["co_held_mb"]}
            self.w.set_target(0.0, 0.0)

    def apply_schedule(self, el):
        while self.k < len(self.sched) and el >= self.sched[self.k][0]:
            _, act, arg = self.sched[self.k]; self.k += 1
            if act == "seg":
                self.smp.tags["seg"] = arg
                self.tr.set_tag(f"{self.wname}:{self.cfg}:{arg}:{self.k}")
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

    def idle_check(self):
        """Re-fingerprint every resident session that has a stored fingerprint (live KV integrity under trimming)."""
        for sid, fp in list(self.kvfp.items()):
            if self.st.resident(sid):
                ok = C.fingerprint(mx, self.st.s[sid]["cache"], KVFP) == fp
                self.fpchecks.append({"sid": sid, "el": time.time() - self.t0, "ok": ok})
            else:
                del self.kvfp[sid]
        self.last_fpcheck = time.time()

    def run(self):
        self.smp.listeners[:] = [self.listener]
        self.smp.tags.update({"seg": "warm", "co_target_mb": 0.0, "cpu": 0, "config": self.cfg, "workload": self.wname})
        C.clear(mx)
        self.probe = speed_probe(self.st, self.tok)          # Amendment 1: device speed index, default limit, cleared
        prev = C.set_limit(mx, self.limit_b)
        mx.reset_peak_memory()
        time.sleep(2.5)
        n0 = len(self.smp.rows)
        ru0 = resource.getrusage(resource.RUSAGE_SELF)
        g0 = len(self.gpu.rows)
        self.t0 = time.time(); self.last_fpcheck = self.t0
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
                if q:
                    r = q.pop(0)
                    c0 = mx.get_cache_memory() / MiB
                    rec = self.srv.serve(r)
                    rec.update({"t_arr": r["t_arr"], "ttft": rec["t_ttft"] - self.t0 - r["t_arr"],
                                "done": rec["t_done"] - self.t0 - r["t_arr"], "wait": rec["t_start"] - self.t0 - r["t_arr"],
                                "seg": self.smp.tags.get("seg"), "cache_before_mb": c0,
                                "cache_after_mb": mx.get_cache_memory() / MiB, "active_after_mb": mx.get_active_memory() / MiB,
                                "held_mb": (self.smp.rows[-1].get("co_held_mb") if self.smp.rows else None)})
                    for k in ("t_start", "t_ttft", "t_done"):
                        rec[k] -= self.t0
                    if self.st.resident(r["sid"]):
                        self.kvfp[r["sid"]] = C.fingerprint(mx, self.st.s[r["sid"]]["cache"], KVFP)
                    self.recs.append(rec)
                else:
                    if time.time() - self.last_fpcheck >= FP_CHECK_EVERY_S:
                        self.idle_check()
                    time.sleep(0.05)
        finally:
            self.w.set_target(0.0, 0.0, wait_s=10)
            if self.cpu is not None:
                self.cpu.stop()
            self.tr.set_tag(None)
            safety = None
            if self.abort:
                safety = C.clear(mx)
            peak = mx.get_peak_memory() / MiB
            C.set_limit(mx, prev)
        ru1 = resource.getrusage(resource.RUSAGE_SELF)
        rows = self.smp.rows[n0:]
        self.smp.listeners[:] = []
        trk = {k: v for k, v in self.tr.max.items() if k.startswith(f"{self.wname}:{self.cfg}:")}
        return {"workload": self.wname, "config": self.cfg, "limit_mb": self.limit_b / MiB, "abort": self.abort,
                "safety_clear": safety, "records": self.recs, "fpchecks": self.fpchecks,
                "n_unserved": len(reqs) - len(self.recs), "n_requests": len(reqs), "co_reach_s": self.co_reach,
                "cpu_s": (ru1.ru_utime - ru0.ru_utime) + (ru1.ru_stime - ru0.ru_stime), "t0": self.t0,
                "wall_s": time.time() - self.t0, "mx_peak_mb": peak, "tracker": trk, "gpu": self.gpu.rows[g0:],
                "probe": self.probe, "thermal": [x for x in self.therm.rows if x[0] >= self.t0 - 30],
                "samples": [{k: r.get(k) for k in (
                    "t", "seg", "co_held_mb", "co_target_mb", "cpu", "headroom_mb", "external_mb", "fp_mb", "rss_mb",
                    "pressure", "swap_mb", "avail_mb", "comp_mb", "wired_mb", "anon_mb", "mx_active_mb", "mx_cache_mb",
                    "mx_peak_mb", "late_s")} for r in rows]}


def speed_probe(st, tok, n=1024, dec=16):
    """Amendment 1: one fixed request (new session, 1,024 prefill + 16 decode) under the DEFAULT limit with the cache
    cleared before and after: a configuration-independent index of device speed at the start of each run."""
    t0 = time.perf_counter()
    st.extend("_probe", wl4.text_ids(tok, 999, n)); mx.synchronize(); t1 = time.perf_counter()
    st.decode("_probe", dec); t2 = time.perf_counter()
    st.evict("_probe"); del st.s["_probe"]
    C.clear(mx)
    return {"prefill_s": t1 - t0, "decode_s": t2 - t1, "total_s": t2 - t0}


def warmup(lm, tok, seconds):
    """Amendment 1: closed-loop inference before the first measured run (not analysed), so the measured runs start
    nearer a thermal steady state."""
    st = C.MemStore(mx, lm)
    t_end, k = time.time() + seconds, 0
    while time.time() < t_end:
        st.extend("_w", wl4.text_ids(tok, 900 + k % 7, 512 + 128 * (k % 5))); st.decode("_w", 32); st.evict("_w")
        del st.s["_w"]; C.clear(mx); k += 1
    return k


def qualifies(res):
    hs = [s["headroom_mb"] for s in res["samples"] if s.get("headroom_mb") is not None]
    return (not res["abort"]) and bool(hs) and min(hs) >= QUALIFY_HEADROOM_MB


def main():
    out_path = sys.argv[1]
    seed = int(sys.argv[sys.argv.index("--seed") + 1])
    runs = [tuple(x.split(":")) for x in sys.argv[sys.argv.index("--runs") + 1].split(",")]
    smoke, ladder = "--smoke" in sys.argv, "--ladder" in sys.argv
    sched, T_end = wl4.make_schedule(seed, smoke=smoke)
    model, proc = load(OC.MODEL_DIR)
    lm = model.language_model
    tok = getattr(proc, "tokenizer", proc)
    default_b = mx.get_memory_limit()
    smp = C.Sampler3(mx=mx); smp.start()
    gpu = C.GpuSampler(); gpu.start()
    tr = C.Tracker(mx); tr.start()
    th = C.ThermalSampler(); th.start()
    out_dir = os.path.dirname(out_path)
    swap_s0 = S.RM.swap()["swap_used_mb"]
    W0 = C.weights_fingerprint(mx, model); C.clear(mx)
    out = {"seed": seed, "smoke": smoke, "ladder": ladder, "planned": runs, "schedule": sched, "T_end": T_end,
           "workloads": wl4.WORKLOADS, "runs": [], "session_stop": None, "mlx_version": mx.__version__,
           "default_limit_bytes": default_b, "weights_fp_checks": [], "ladder_result": None}
    w = None

    def one(wname, cfg):
        nonlocal w
        trace = wl4.make_trace(seed, T_end, wname)
        w = BackgroundWorkload({"max_mb": CO_MAX_MB, "max_swap_growth_mb": 256.0},
                               log_path=os.path.join(out_dir, f"cotenant_{seed}_{wname}_{cfg}.jsonl"), python=S.VENV_PY).start()
        st = C.MemStore(mx, lm)
        r = Run(wname, cfg, C.limit_bytes(cfg, default_b), st, tok, trace, sched, T_end, w, smp, tr)
        r.gpu, r.therm = gpu, th
        res = r.run()
        st.drop_all(); del st
        C.clear(mx)
        res["cotenant_safety"] = w.safety_events()
        w.stop()
        ok = C.weights_fingerprint(mx, model) == W0; C.clear(mx)
        out["weights_fp_checks"].append({"workload": wname, "config": cfg, "ok": ok})
        out["runs"].append(res)
        print(wname, cfg, "reqs", len(res["records"]), "/", res["n_requests"], "abort", res["abort"],
              "fpchecks", sum(x["ok"] for x in res["fpchecks"]), "/", len(res["fpchecks"]), "weights_ok", ok, flush=True)
        json.dump(out, open(out_path, "w"), default=str)
        sw = S.RM.swap()["swap_used_mb"] - swap_s0
        crit = res["abort"] and "critical" in res["abort"]["why"]
        hot = max((lv for (_, lv) in res["thermal"] if lv is not None), default=0) >= THERMAL_STOP
        if sw >= SESSION_SWAP_STOP_MB or crit or hot or any("critical" in str(e) for e in res["cotenant_safety"]):
            out["session_stop"] = {"after": f"{wname}:{cfg}", "swap_growth_mb": sw, "critical": bool(crit), "thermal": hot}
            print("SESSION STOP", out["session_stop"], flush=True)
            return None
        time.sleep(COOL_BETWEEN_S + (30 if res["abort"] else 0))
        return res

    try:
        t0w = time.time()
        out["warmup"] = {"requests": warmup(lm, tok, 30.0 if smoke else WARMUP_S), "s": None}
        out["warmup"]["s"] = time.time() - t0w
        for wname, cfg in runs:
            if one(wname, cfg) is None and out["session_stop"]:
                break
        if ladder and not out["session_stop"]:
            chosen = None
            for rung in wl4.W2_LADDER:
                res = one(rung, "default")
                if res is None:
                    break
                if qualifies(res):
                    chosen = rung; break
            out["ladder_result"] = chosen
            if chosen and not out["session_stop"]:
                one(chosen, "C256")
    finally:
        try:
            if w is not None and w.alive():
                w.stop()
        except Exception:  # noqa: BLE001
            pass
        smp.stop(); gpu.stop(); tr.stop(); th.stop()
        out["thermal_all"] = th.rows
        mx.set_cache_limit(default_b)
        pm = S.RM.proc_mem(os.getpid()) or {}
        out["proc_disk_written_mb"] = pm.get("disk_written_mb")
        out["store_bytes_written"] = 0
        out["session_swap_growth_mb"] = S.RM.swap()["swap_used_mb"] - swap_s0
        json.dump(out, open(out_path, "w"), default=str)


if __name__ == "__main__":
    main()
