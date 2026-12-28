"""P4-D6 allocator-bound transfer check (docs/P4D6_PROTOCOL.md section 5, gate A1): the P4-D4 harness
(experiments/p4d4/limit.py, unchanged file) with the model swapped to Qwen3-VL-8B, W1 unchanged (P4-D3 frozen
workload, gap 1.9 s), configurations default and C512, plus the D5 request-level safety projection (a request whose
projected headroom - (KV growth + T2k) is < 4,096 + 512 MiB is not run; the run ends as a projected trip).

  EPY experiments/p4d6/limit6.py <out.json> --seed N --runs W1:default,W1:C512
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
import env6  # noqa: E402

env6.patch()
import limit as L4  # noqa: E402  (P4-D4)
import wl4  # noqa: E402

mx = L4.mx
MiB = L4.MiB
P = env6.params()
T2K = float(P["t2k_mb"])
kv = lambda n: env6.kv_mb_est(n, P)  # noqa: E731


def growth_mb(st, r):
    T, D = wl4.TURN, wl4.DECODE
    if r["kind"] == "new":
        return kv(r["n_pre"] + T + D)
    L = len(st.s[r["sid"]]["tokens"]) if r["sid"] in st.s else r["n_pre"]
    if r["kind"] == "recompute" or not st.resident(r["sid"]):
        return kv(L + T + D)
    return kv(L + T + D) - kv(L)


class RunL6(L4.Run):
    def run(self):
        """limit.Run.run with the D5 projection before each request."""
        self.smp.listeners[:] = [self.listener]
        self.smp.tags.update({"seg": "warm", "co_target_mb": 0.0, "cpu": 0, "config": self.cfg, "workload": self.wname})
        L4.C.clear(mx)
        self.probe = L4.speed_probe(self.st, self.tok)
        prev = L4.C.set_limit(mx, self.limit_b)
        mx.reset_peak_memory()
        time.sleep(2.5)
        n0 = len(self.smp.rows)
        ru0 = resource.getrusage(resource.RUSAGE_SELF)
        g0 = len(self.gpu.rows)
        self.t0 = time.time(); self.last_fpcheck = self.t0
        self.k, self.ended = 0, False
        q, nxt = [], 0
        reqs = self.trace["reqs"]
        proj = []
        try:
            while not self.abort:
                el = time.time() - self.t0
                self.apply_schedule(el)
                while nxt < len(reqs) and reqs[nxt]["t_arr"] <= el:
                    q.append(reqs[nxt]); nxt += 1
                if self.ended and (not q or el > self.T_end + 60):
                    break
                if q:
                    r = q[0]
                    sm = self.smp.rows[-1] if self.smp.rows else {}
                    h = sm.get("headroom_mb") or L4.C.headroom_mb()
                    g = growth_mb(self.st, r)
                    proj.append((r["i"], h, g))
                    if not env6.projected_ok(h, g, T2K):
                        self.abort = {"why": f"projected: headroom {h:.0f} - ({g:.0f} + {T2K:.0f}) < 4608 before request {r['i']}",
                                      "projected": True, "t": time.time(), "el": el, "seg": self.smp.tags.get("seg"),
                                      "headroom_mb": h, "mx_cache_mb": sm.get("mx_cache_mb"),
                                      "mx_active_mb": sm.get("mx_active_mb"), "co_held_mb": sm.get("co_held_mb"),
                                      "live_kv_mb": self.st.resident_bytes() / MiB, "pressure": sm.get("pressure"),
                                      "swap_growth_mb": (sm.get("swap_mb") or 0) - self.swap0, "fp_mb": sm.get("fp_mb"),
                                      "avail_mb": sm.get("avail_mb")}
                        self.w.set_target(0.0, 0.0)
                        break
                    q.pop(0)
                    c0 = mx.get_cache_memory() / MiB
                    rec = self.srv.serve(r)
                    rec.update({"t_arr": r["t_arr"], "ttft": rec["t_ttft"] - self.t0 - r["t_arr"],
                                "done": rec["t_done"] - self.t0 - r["t_arr"], "wait": rec["t_start"] - self.t0 - r["t_arr"],
                                "seg": self.smp.tags.get("seg"), "cache_before_mb": c0,
                                "cache_after_mb": mx.get_cache_memory() / MiB, "active_after_mb": mx.get_active_memory() / MiB,
                                "held_mb": sm.get("co_held_mb"), "live_kv_mb": self.st.resident_bytes() / MiB})
                    for k in ("t_start", "t_ttft", "t_done"):
                        rec[k] -= self.t0
                    if self.st.resident(r["sid"]):
                        self.kvfp[r["sid"]] = L4.C.fingerprint(mx, self.st.s[r["sid"]]["cache"], L4.KVFP)
                    self.recs.append(rec)
                else:
                    if time.time() - self.last_fpcheck >= L4.FP_CHECK_EVERY_S:
                        self.idle_check()
                    time.sleep(0.05)
        finally:
            self.w.set_target(0.0, 0.0, wait_s=10)
            if self.cpu is not None:
                self.cpu.stop()
            self.tr.set_tag(None)
            safety = None
            if self.abort:
                safety = L4.C.clear(mx)
            peak = mx.get_peak_memory() / MiB
            L4.C.set_limit(mx, prev)
        ru1 = resource.getrusage(resource.RUSAGE_SELF)
        rows = self.smp.rows[n0:]
        self.smp.listeners[:] = []
        trk = {k: v for k, v in self.tr.max.items() if k.startswith(f"{self.wname}:{self.cfg}:")}
        return {"workload": self.wname, "config": self.cfg, "limit_mb": self.limit_b / MiB, "abort": self.abort,
                "safety_clear": safety, "records": self.recs, "fpchecks": self.fpchecks, "projection": proj,
                "n_unserved": len(reqs) - len(self.recs), "n_requests": len(reqs), "co_reach_s": self.co_reach,
                "cpu_s": (ru1.ru_utime - ru0.ru_utime) + (ru1.ru_stime - ru0.ru_stime), "t0": self.t0,
                "wall_s": time.time() - self.t0, "mx_peak_mb": peak, "tracker": trk, "gpu": self.gpu.rows[g0:],
                "probe": self.probe, "thermal": [x for x in self.therm.rows if x[0] >= self.t0 - 30],
                "samples": [{k: r.get(k) for k in (
                    "t", "seg", "co_held_mb", "co_target_mb", "cpu", "headroom_mb", "external_mb", "fp_mb", "rss_mb",
                    "pressure", "swap_mb", "avail_mb", "comp_mb", "wired_mb", "anon_mb", "mx_active_mb", "mx_cache_mb",
                    "mx_peak_mb", "late_s")} for r in rows]}


if __name__ == "__main__":
    L4.Run = RunL6
    L4.main()
    try:
        out_path = sys.argv[1]
        d = json.load(open(out_path)); d["p4d6"] = {"params": P}; json.dump(d, open(out_path, "w"), default=str)
    except Exception as e:  # noqa: BLE001
        print("p4d6 annotate failed", e)
