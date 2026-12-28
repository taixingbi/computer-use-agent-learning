"""P4-D5 Phases C and E: static KV-management policies under the fixed 512 MiB MLX allocator-cache limit, on frozen
multi-session agent traces (wl5.py) under real co-tenant schedules (wl4.make_schedule; docs/P4D5_PROTOCOL.md 6-8).

  EPY experiments/p4d5/pol5.py <out.json> --seed N --workload WA --gap G --runs UNB,CAP6,LRU512,OFF512 [--smoke]

Run only through experiments/p4d5/run_p4d5.sh. One engine session; mx.set_cache_limit(512 MiB) BEFORE the model is
loaded and never changed. Each run = one policy serving the whole trace in wall-clock time, one worker, FIFO.

Policies (protocol 7):
  UNB     every open session's KV stays resident (the existing runtime behaviour); retire drops it
  CAP6    at most 6 resident states; after each request the least recently used others are discarded; a miss
          recomputes the full history
  LRU512  live-KV byte budget 512 MiB with admission control: before a request is served, least recently used other
          states are discarded until the projected live KV (current + this request's projected state) fits the
          budget (evict-before-admit); a miss recomputes
  OFF512  as LRU512, but victims are offloaded to SSD (P4-D1 compact format, SHA-256 manifest, fsync) and a miss
          restores with verification (fallback: partial restore + recompute of the rest, or full recompute)
No policy calls mx.clear_cache() during a run (the harness clears between runs and after a guard trip only).

Guard (every run, identical; P4-D4 thresholds): abort if headroom < 4096 MiB, swap growth >= 64 MiB, pressure >= 2
for > 5 s, or pressure critical. On abort: co-tenant to 0, CPU load stopped, remaining requests unserved.
Correctness: tokens per request; offload-time KV fingerprint compared after every restore (silent-wrong oracle);
resident KV fingerprints re-checked at idle points (>= 10 s apart); weights fingerprint after every run.
"""
from __future__ import annotations

import json
import os
import resource
import shutil
import sys
import time

os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["TRANSFORMERS_OFFLINE"] = "1"
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import common5 as C  # noqa: E402
import mlx.core as mx  # noqa: E402

PREV, BACK = C.set_limit_before_load(mx)
import offload_cost as OC  # noqa: E402
from mlx_vlm import load  # noqa: E402
import wl5  # noqa: E402
from adaptive_memory.runtime.mem_workload import BackgroundWorkload  # noqa: E402

MiB = C.MiB
S = C.S
G_SWAP_MB, G_P_S, G_HEADROOM_MB = 64.0, 5.0, 4096.0
SESSION_SWAP_STOP_MB = 256.0
CO_MAX_MB = 4096.0
COOL_BETWEEN_S = 15.0
FP_CHECK_EVERY_S = 10.0
WARMUP_S = 120.0
THERMAL_STOP = 3
DEC = wl5.DECODE
POLICIES = {
    "UNB":    {"cap_n": None, "budget_mb": None, "offload": False},
    "CAP6":   {"cap_n": 6, "budget_mb": None, "offload": False},
    "LRU512": {"cap_n": None, "budget_mb": 512.0, "offload": False},
    "OFF512": {"cap_n": None, "budget_mb": 512.0, "offload": True},
}


class Policy:
    def __init__(self, name, st):
        self.name, self.st = name, st
        p = POLICIES[name]
        self.cap_n, self.budget, self.offload = p["cap_n"], p["budget_mb"], p["offload"]
        self.lru = []                     # resident sids, least recent first
        self.off_fp = {}                  # sid -> fingerprint at offload (oracle)
        self.events = []

    def _touch(self, sid):
        if sid in self.lru:
            self.lru.remove(sid)
        self.lru.append(sid)

    def _live_mb(self):
        return self.st.resident_bytes() / MiB

    def _victim(self, protect):
        for v in self.lru:
            if v not in protect and self.st.resident(v):
                return v
        return None

    def _drop(self, v, why):
        t = time.perf_counter()
        n = 0
        if self.offload:
            self.off_fp[v] = C.C4.fingerprint(mx, self.st.s[v].cache, C.KVFP)
            n, _ = self.st.offload(v)
        else:
            self.st.evict(v)
        self.lru.remove(v)
        self.events.append({"op": "offload" if self.offload else "discard", "sid": v, "bytes": n, "why": why,
                            "s": time.perf_counter() - t})
        return n

    def make_room(self, need_mb, protect):
        """Evict-before-admit (byte-budget policies only)."""
        if self.budget is None:
            return 0
        n = 0
        while self._live_mb() + need_mb > self.budget:
            v = self._victim(protect)
            if v is None:
                break
            n += self._drop(v, "admit")
        return n

    def after(self, protect):
        n = 0
        if self.cap_n is not None:
            while sum(1 for v in self.lru if self.st.resident(v)) > self.cap_n:
                v = self._victim(protect)
                if v is None:
                    break
                n += self._drop(v, "cap")
        if self.budget is not None:
            while self._live_mb() > self.budget:
                v = self._victim(protect)
                if v is None:
                    break
                n += self._drop(v, "residual")
        return n

    def materialize(self, sid):
        """A miss: restore (OFF512, verified) or recompute. Returns (kind, seconds, info)."""
        st = self.st
        t = time.perf_counter()
        if self.offload and st.has_file(sid):
            ok, _, info = st.restore(sid)
            if ok:
                fp = C.C4.fingerprint(mx, st.s[sid].cache, C.KVFP)
                good = fp == self.off_fp.get(sid)
                kind = "restore_partial" if info.get("partial") else "restore"
                return kind, time.perf_counter() - t, {"fp_ok": good if not info.get("partial") else None, **info}
            st.forget_file(sid)
            st.recompute(sid)
            return "recompute_fallback", time.perf_counter() - t, info
        st.recompute(sid)
        return "recompute", time.perf_counter() - t, {}

    def serve(self, r, ids):
        st, sid = self.st, r["sid"]
        t0 = time.time()
        miss, miss_s, info, wb = None, 0.0, {}, 0
        if r["kind"] == "new":
            wb += self.make_room(wl5.kv_mb_est(r["n_pre"] + r["n_new"] + DEC), set())
            te = time.perf_counter(); st.extend(sid, ids(r["text_seed"], r["n_pre"] + r["n_new"]))
            hit = "new"
        else:
            src = r["parent"] if r["kind"] == "branch" else sid
            if st.resident(src):
                hit = "hit"
            else:
                wb += self.make_room(wl5.kv_mb_est(len(st.s[src].tokens)), {src})
                miss, miss_s, info = self.materialize(src)
                hit = "miss"
            self._touch(src)
            if r["kind"] == "branch":
                wb += self.make_room(wl5.kv_mb_est(len(st.s[src].tokens) + r["n_new"] + DEC), {src})
                st.branch(src, sid)
            else:
                wb += self.make_room(wl5.kv_mb_est(r["n_pre"] + r["n_new"] + DEC) - wl5.kv_mb_est(r["n_pre"]), {sid})
            te = time.perf_counter(); st.extend(sid, ids(r["text_seed"], r["n_new"]))
        mx.synchronize()
        t1 = time.time(); turn_s = time.perf_counter() - te
        toks, _ = st.decode(sid, DEC)
        t2 = time.time()
        self._touch(sid)
        protect = {sid} | ({r["parent"]} if r["parent"] else set())
        if r["retire"]:
            st.evict(sid); self.lru.remove(sid); self.off_fp.pop(sid, None)
        wb += self.after(protect)
        n, al, lo = st.live_kv()
        return {"i": r["i"], "sid": sid, "kind": r["kind"], "hit": hit, "miss": miss, "miss_s": miss_s,
                "miss_info": info, "fp_ok": info.get("fp_ok"), "n_pre": r["n_pre"], "n_new": r["n_new"],
                "t_start": t0, "t_ttft": t1, "t_done": t2, "ttft_s": t1 - t0, "service_s": t2 - t0, "turn_s": turn_s,
                "toks": toks, "n_tokens": r["n_new"] + DEC + (r["n_pre"] if r["kind"] == "new" else 0),
                "write_bytes": wb, "n_resident": n, "live_kv_mb": al / MiB, "live_kv_logical_mb": lo / MiB}


class Run:
    def __init__(self, pol_name, st, tok, trace, sched, T_end, w, smp, tr, gpu, therm):
        self.name, self.st, self.tok, self.trace, self.sched, self.T_end = pol_name, st, tok, trace, sched, T_end
        self.w, self.smp, self.tr, self.gpu, self.therm = w, smp, tr, gpu, therm
        self.pol = Policy(pol_name, st)
        self.recs, self.fpchecks = [], []
        self.abort, self.cpu, self.co_base = None, None, None
        self.swap0 = S.RM.swap()["swap_used_mb"]
        self.p_since = None
        self.kvfp = {}
        self.ids = lambda seed, n: wl5.text_ids(tok, seed, n)  # noqa: E731

    def listener(self, s):
        f = (S.RM.proc_mem(self.w.pid) or {}).get("footprint_mb")
        if f is not None and self.co_base is None:
            self.co_base = f
        s["co_held_mb"] = max(0.0, f - self.co_base) if f is not None else None
        s["seg_live_kv_mb"] = self.st.resident_bytes() / MiB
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
        if s["headroom_mb"] < G_HEADROOM_MB:
            why = why or f"headroom {s['headroom_mb']:.0f} MB < {G_HEADROOM_MB:.0f}"
        if why and not self.abort:
            self.abort = {"why": why, "t": time.time(), "el": time.time() - getattr(self, "t0", time.time()),
                          "seg": self.smp.tags.get("seg"), "pressure": s["pressure"],
                          "swap_growth_mb": s["swap_mb"] - self.swap0, "mx_cache_mb": s.get("mx_cache_mb"),
                          "mx_active_mb": s.get("mx_active_mb"), "headroom_mb": s["headroom_mb"], "fp_mb": s["fp_mb"],
                          "co_held_mb": s["co_held_mb"], "live_kv_mb": s["seg_live_kv_mb"]}
            self.w.set_target(0.0, 0.0)

    def apply_schedule(self, el):
        while self.k < len(self.sched) and el >= self.sched[self.k][0]:
            _, act, arg = self.sched[self.k]; self.k += 1
            if act == "seg":
                self.smp.tags["seg"] = arg
                self.tr.set_tag(f"{self.name}:{arg}:{self.k}")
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
        for sid, fp in list(self.kvfp.items()):
            if self.st.resident(sid) and self.st.s[sid].version == fp[1]:
                ok = C.C4.fingerprint(mx, self.st.s[sid].cache, C.KVFP) == fp[0]
                self.fpchecks.append({"sid": sid, "el": time.time() - self.t0, "ok": ok})
            else:
                del self.kvfp[sid]
        self.last_fpcheck = time.time()

    def run(self):
        self.smp.listeners[:] = [self.listener]
        self.smp.tags.update({"seg": "warm", "co_target_mb": 0.0, "cpu": 0, "policy": self.name})
        mx.synchronize(); mx.clear_cache()                     # between runs only (harness)
        self.probe = speed_probe(self.st, self.tok)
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
                    rec = self.pol.serve(r, self.ids)
                    rec.update({"t_arr": r["t_arr"], "ttft": rec["t_ttft"] - self.t0 - r["t_arr"],
                                "done": rec["t_done"] - self.t0 - r["t_arr"], "wait": rec["t_start"] - self.t0 - r["t_arr"],
                                "seg": self.smp.tags.get("seg"), "cache_before_mb": c0,
                                "cache_after_mb": mx.get_cache_memory() / MiB, "active_after_mb": mx.get_active_memory() / MiB,
                                "held_mb": (self.smp.rows[-1].get("co_held_mb") if self.smp.rows else None)})
                    for k_ in ("t_start", "t_ttft", "t_done"):
                        rec[k_] -= self.t0
                    if self.st.resident(r["sid"]):
                        x = self.st.s[r["sid"]]
                        self.kvfp[r["sid"]] = (C.C4.fingerprint(mx, x.cache, C.KVFP), x.version)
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
            peak = mx.get_peak_memory() / MiB
        ru1 = resource.getrusage(resource.RUSAGE_SELF)
        rows = self.smp.rows[n0:]
        self.smp.listeners[:] = []
        return {"policy": self.name, "abort": self.abort, "records": self.recs, "fpchecks": self.fpchecks,
                "events": self.pol.events, "n_unserved": len(reqs) - len(self.recs), "n_requests": len(reqs),
                "cpu_s": (ru1.ru_utime - ru0.ru_utime) + (ru1.ru_stime - ru0.ru_stime), "t0": self.t0,
                "wall_s": time.time() - self.t0, "mx_peak_mb": peak, "gpu": self.gpu.rows[g0:], "probe": self.probe,
                "store_bytes_written": self.st.bytes_written,
                "thermal": [x for x in self.therm.rows if x[0] >= self.t0 - 30],
                "tracker": {k: v for k, v in self.tr.max.items() if k.startswith(f"{self.name}:")},
                "samples": [{k: r.get(k) for k in (
                    "t", "seg", "co_held_mb", "co_target_mb", "cpu", "headroom_mb", "external_mb", "fp_mb", "rss_mb",
                    "pressure", "swap_mb", "avail_mb", "comp_mb", "wired_mb", "anon_mb", "mx_active_mb", "mx_cache_mb",
                    "mx_peak_mb", "seg_live_kv_mb", "late_s")} for r in rows]}


def speed_probe(st, tok, n=1024, dec=16):
    """Device-speed index at the start of each run (P4-D4 Amendment 1): one fixed request, cleared after."""
    t0 = time.perf_counter()
    st.extend("_probe", wl5.text_ids(tok, 999, n)); mx.synchronize(); t1 = time.perf_counter()
    st.decode("_probe", dec); t2 = time.perf_counter()
    st.evict("_probe"); del st.s["_probe"]
    mx.synchronize(); mx.clear_cache()
    return {"prefill_s": t1 - t0, "decode_s": t2 - t1, "total_s": t2 - t0}


def warmup(lm, tok, seconds, work):
    st = C.Store5(lm, work)
    t_end, k = time.time() + seconds, 0
    while time.time() < t_end:
        st.extend("_w", wl5.text_ids(tok, 900 + k % 7, 1024 + 256 * (k % 5))); st.decode("_w", 32); st.evict("_w")
        del st.s["_w"]; k += 1
    mx.synchronize(); mx.clear_cache()
    return k


def main():
    out_path = sys.argv[1]
    arg = lambda k: sys.argv[sys.argv.index(k) + 1]  # noqa: E731
    seed, wname, gap = int(arg("--seed")), arg("--workload"), float(arg("--gap"))
    runs = arg("--runs").split(",")
    smoke = "--smoke" in sys.argv
    sched, T_end = wl5.make_schedule(seed, smoke=smoke)
    trace = wl5.make_trace(seed, T_end, wname, gap)
    model, proc = load(OC.MODEL_DIR)
    lm = model.language_model
    tok = getattr(proc, "tokenizer", proc)
    smp = C.C4.Sampler3(mx=mx); smp.start()
    gpu = C.C4.GpuSampler(); gpu.start()
    tr = C.C4.Tracker(mx); tr.start()
    th = C.C4.ThermalSampler(); th.start()
    out_dir = os.path.dirname(out_path)
    swap_s0 = S.RM.swap()["swap_used_mb"]
    W0 = C.C4.weights_fingerprint(mx, model)
    out = {"seed": seed, "workload": wname, "gap": gap, "smoke": smoke, "planned": runs, "schedule": sched,
           "T_end": T_end, "trace": trace, "runs": [], "session_stop": None, "mlx_version": mx.__version__,
           "limit_prev_bytes": PREV, "limit_readback_bytes": BACK, "weights_fp_checks": [], "after_load": C.mem_now(mx)}
    w = None
    store_total = 0
    try:
        work0 = os.path.join(out_dir, f"work_{seed}_{wname}")
        t0w = time.time()
        out["warmup"] = {"requests": warmup(lm, tok, 30.0 if smoke else WARMUP_S, work0)}
        out["warmup"]["s"] = time.time() - t0w
        for pname in runs:
            work = os.path.join(out_dir, f"work_{seed}_{wname}_{pname}")
            shutil.rmtree(work, ignore_errors=True)
            w = BackgroundWorkload({"max_mb": CO_MAX_MB, "max_swap_growth_mb": 256.0},
                                   log_path=os.path.join(out_dir, f"cotenant_{seed}_{wname}_{pname}.jsonl"),
                                   python=S.VENV_PY).start()
            st = C.Store5(lm, work, mode="compact")
            r = Run(pname, st, tok, trace, sched, T_end, w, smp, tr, gpu, th)
            res = r.run()
            store_total += st.bytes_written
            st.drop_all(); st.s = {}; del st
            shutil.rmtree(work, ignore_errors=True)
            mx.synchronize(); mx.clear_cache()
            res["cotenant_safety"] = w.safety_events()
            w.stop()
            ok = C.C4.weights_fingerprint(mx, model) == W0
            out["weights_fp_checks"].append({"policy": pname, "ok": ok})
            out["runs"].append(res)
            nrs = sum(1 for x in res["records"] if x["miss"] and x["miss"].startswith("restore"))
            print(pname, "reqs", len(res["records"]), "/", res["n_requests"], "abort", res["abort"],
                  "restores", nrs, "silent_wrong", sum(1 for x in res["records"] if x["fp_ok"] is False),
                  "fpchecks", sum(x["ok"] for x in res["fpchecks"]), "/", len(res["fpchecks"]), "weights_ok", ok,
                  "store_mb", round(res["store_bytes_written"] / 1e6), flush=True)
            json.dump(out, open(out_path, "w"), default=str)
            sw = S.RM.swap()["swap_used_mb"] - swap_s0
            crit = res["abort"] and "critical" in res["abort"]["why"]
            hot = max((lv for (_, lv) in res["thermal"] if lv is not None), default=0) >= THERMAL_STOP
            if sw >= SESSION_SWAP_STOP_MB or crit or hot or any("critical" in str(e) for e in res["cotenant_safety"]):
                out["session_stop"] = {"after": pname, "swap_growth_mb": sw, "critical": bool(crit), "thermal": hot}
                print("SESSION STOP", out["session_stop"], flush=True)
                break
            time.sleep(COOL_BETWEEN_S + (30 if res["abort"] else 0))
    finally:
        try:
            if w is not None and w.alive():
                w.stop()
        except Exception:  # noqa: BLE001
            pass
        smp.stop(); gpu.stop(); tr.stop(); th.stop()
        out["thermal_all"] = th.rows
        pm = S.RM.proc_mem(os.getpid()) or {}
        out["proc_disk_written_mb"] = pm.get("disk_written_mb")
        out["store_bytes_written"] = store_total
        out["session_swap_growth_mb"] = S.RM.swap()["swap_used_mb"] - swap_s0
        for d in os.listdir(out_dir):
            if d.startswith("work_"):
                shutil.rmtree(os.path.join(out_dir, d), ignore_errors=True)
        json.dump(out, open(out_path, "w"), default=str)


if __name__ == "__main__":
    main()
