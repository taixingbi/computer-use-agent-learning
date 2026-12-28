"""P4-D6 Phases C, D and E (docs/P4D6_PROTOCOL.md sections 6-8): the P4-D5 policy harness (pol5.py, unchanged
file) on Qwen3-VL-8B, with the P4-D6 differences applied at run time:

  D2  wl5.kv_mb_est -> the frozen Phase A fit (36 MiB + 144 KiB / token)
  D3  OFFH          = OFF512 with the budget B_H from the frozen headroom rule (results/p4d6/model_params.json)
  D5  request-level safety projection: before each request, if headroom - (predicted KV growth + T2k) < 4,096 + 512
      MiB the request is not run and the run ends as a PROJECTED TRIP (counted as a trip in every gate)
  D7  Store6 (recompute bumps the version), via env6.patch()
  D8  warm-up = the P4-D5 120 s warm-up + a discarded 120 s UNB replay of dev seed 100 (never analysed)
  D12 in-session SSD-write hard cap (env6.WriteCap): a run that reaches it ends with why 'write cap (critical ...)',
      which the unchanged pol5 session logic treats as a session stop; the analysis reports such a run as incomplete
  Phase D policy D2R (protocol 6; P4-D5 protocol 7): the frozen P4-D2 sustained detector, not retrained; budget
      unbounded while OFF; 512 MiB with offload while ON and for 5 s after it turns OFF; the served session protected.

  EPY experiments/p4d6/pol6.py <out.json> --seed N --workload WA --gap G --runs UNB,CAP6,LRU512,OFF512,OFFH [--smoke]
"""
from __future__ import annotations

import json
import os
import sys
import time

os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["TRANSFORMERS_OFFLINE"] = "1"
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import env6  # noqa: E402

C, OC = env6.patch()
import pol5  # noqa: E402  (sets the 512 MiB limit before any model exists)
import wl5  # noqa: E402
import detect as DT  # noqa: E402  (P4-D2, frozen)

mx = pol5.mx
MiB = C.MiB
P = env6.params()
T2K = float(P["t2k_mb"])
wl5.kv_mb_est = lambda L: env6.kv_mb_est(L, P)
pol5.POLICIES["OFFH"] = {"cap_n": None, "budget_mb": float(P["b_h_mb"]), "offload": True}
pol5.POLICIES["D2R"] = {"cap_n": None, "budget_mb": None, "offload": True}
D2R_BUDGET_MB, D2R_COOLDOWN_S = 512.0, 5.0
FROZEN_D2 = json.load(open(os.path.join(env6.ROOT, "results", "p4d2", "frozen.json")))["detector"]
DEV_SEED, REPLAY_S = 100, 120.0
WRITE_CHECK_S = 5.0
DEC = pol5.DEC


class Policy6(pol5.Policy):
    def __init__(self, name, st):
        super().__init__(name, st)
        self.d2r = name == "D2R"
        self.det_on, self.t_off = False, None
        self.btrace = []

    def refresh(self):
        """D2R budget from the detector state (called at request boundaries and idle ticks)."""
        if not self.d2r:
            return
        now = time.time()
        b = D2R_BUDGET_MB if (self.det_on or (self.t_off is not None and now - self.t_off < D2R_COOLDOWN_S)) else None
        if b != self.budget:
            self.btrace.append((now, b))
        self.budget = b


def predicted_growth_mb(pol, st, r):
    """D5: projected live-KV growth of serving r under the policy (evictions it makes first are credited only
    for byte-budget policies)."""
    k = wl5.kv_mb_est
    if r["kind"] == "new":
        need, served = k(r["n_pre"] + r["n_new"] + DEC), k(r["n_pre"] + r["n_new"] + DEC)
    else:
        src = r["parent"] if r["kind"] == "branch" else r["sid"]
        L = len(st.s[src].tokens) if src in st.s else r["n_pre"]
        need = 0.0 if st.resident(src) else k(L)
        if r["kind"] == "branch":
            need += k(L + r["n_new"] + DEC)
            served = k(L + r["n_new"] + DEC)
        else:
            need += k(L + r["n_new"] + DEC) - k(L)
            served = k(L + r["n_new"] + DEC)
    if pol.budget is None:
        return need
    cur = st.resident_bytes() / MiB
    after = max(min(cur + need, pol.budget), served)
    return max(0.0, after - cur)


class Run6(pol5.Run):
    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.cap = WRITE_CAP
        self.cal, self.det = [], None
        self.pol_sid_last = None

    def listener(self, s):
        super().listener(s)
        if self.pol.d2r:
            if self.det is None:
                if s.get("external_mb") is not None:
                    self.cal.append(s)
                if len(self.cal) >= 8:
                    self.det = DT.KINDS[FROZEN_D2["kind"]](DT.calibrate(self.cal, n=8), FROZEN_D2["params"])
            else:
                on, _ = self.det.update(s)
                if self.pol.det_on and not on:
                    self.pol.t_off = time.time()
                self.pol.det_on = on
                s["d2_on"] = on

    def stop(self, why, extra=None):
        if not self.abort:
            sm = self.smp.rows[-1] if self.smp.rows else {}
            self.abort = {"why": why, "t": time.time(), "el": time.time() - self.t0, "seg": self.smp.tags.get("seg"),
                          "pressure": sm.get("pressure"), "swap_growth_mb": (sm.get("swap_mb") or 0) - self.swap0,
                          "mx_cache_mb": sm.get("mx_cache_mb"), "mx_active_mb": sm.get("mx_active_mb"),
                          "headroom_mb": sm.get("headroom_mb"), "fp_mb": sm.get("fp_mb"),
                          "co_held_mb": sm.get("co_held_mb"), "live_kv_mb": self.st.resident_bytes() / MiB,
                          **(extra or {})}
            self.w.set_target(0.0, 0.0)

    def run(self):
        """pol5.Run.run with the D5 projection and the D12 write cap before each request; D2R refresh and idle shed."""
        import resource
        self.smp.listeners[:] = [self.listener]
        self.smp.tags.update({"seg": "warm", "co_target_mb": 0.0, "cpu": 0, "policy": self.name})
        mx.synchronize(); mx.clear_cache()
        self.probe = pol5.speed_probe(self.st, self.tok)
        mx.reset_peak_memory()
        time.sleep(2.5)
        n0 = len(self.smp.rows)
        ru0 = resource.getrusage(resource.RUSAGE_SELF)
        g0 = len(self.gpu.rows)
        self.t0 = time.time(); self.last_fpcheck = self.t0
        self.k, self.ended = 0, False
        q, nxt = [], 0
        reqs = self.trace["reqs"]
        last_w = 0.0
        proj = []
        try:
            while not self.abort:
                el = time.time() - self.t0
                self.apply_schedule(el)
                while nxt < len(reqs) and reqs[nxt]["t_arr"] <= el:
                    q.append(reqs[nxt]); nxt += 1
                if self.ended and (not q or el > self.T_end + 60):
                    break
                if time.time() - last_w >= WRITE_CHECK_S:
                    last_w = time.time()
                    if self.cap.hit():
                        self.stop(f"write cap (critical: SSD hard limit) {self.cap.used() / 1e9:.2f} GB"); break
                self.pol.refresh()
                if q:
                    r = q[0]
                    h = self.smp.rows[-1]["headroom_mb"] if self.smp.rows else C.mem_now(mx)["headroom_mb"]
                    g = predicted_growth_mb(self.pol, self.st, r)
                    proj.append((r["i"], h, g))
                    if not env6.projected_ok(h, g, T2K):
                        self.stop(f"projected: headroom {h:.0f} - ({g:.0f} + {T2K:.0f}) < 4608 before request {r['i']}",
                                  {"projected": True, "request": r["i"], "growth_mb": g})
                        break
                    q.pop(0)
                    c0 = mx.get_cache_memory() / MiB
                    rec = self.pol.serve(r, self.ids)
                    rec.update({"t_arr": r["t_arr"], "ttft": rec["t_ttft"] - self.t0 - r["t_arr"],
                                "done": rec["t_done"] - self.t0 - r["t_arr"], "wait": rec["t_start"] - self.t0 - r["t_arr"],
                                "seg": self.smp.tags.get("seg"), "cache_before_mb": c0,
                                "cache_after_mb": mx.get_cache_memory() / MiB, "active_after_mb": mx.get_active_memory() / MiB,
                                "held_mb": (self.smp.rows[-1].get("co_held_mb") if self.smp.rows else None),
                                "budget_mb": self.pol.budget, "pred_growth_mb": g})
                    for k_ in ("t_start", "t_ttft", "t_done"):
                        rec[k_] -= self.t0
                    if self.st.resident(r["sid"]):
                        x = self.st.s[r["sid"]]
                        self.kvfp[r["sid"]] = (C.C4.fingerprint(mx, x.cache, C.KVFP), x.version)
                    self.recs.append(rec)
                    self.pol_sid_last = r["sid"]
                else:
                    if self.pol.d2r and self.pol.budget is not None and self.st.resident_bytes() / MiB > self.pol.budget:
                        self.pol.after({self.pol_sid_last} if self.pol_sid_last else set())    # shed while ON
                    if time.time() - self.last_fpcheck >= pol5.FP_CHECK_EVERY_S:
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
                "store_bytes_written": self.st.bytes_written, "projection": proj, "budget_trace": self.pol.btrace,
                "budget_mb": pol5.POLICIES[self.name]["budget_mb"],
                "thermal": [x for x in self.therm.rows if x[0] >= self.t0 - 30],
                "tracker": {k: v for k, v in self.tr.max.items() if k.startswith(f"{self.name}:")},
                "samples": [{k: r.get(k) for k in (
                    "t", "seg", "co_held_mb", "co_target_mb", "cpu", "headroom_mb", "external_mb", "fp_mb", "rss_mb",
                    "pressure", "swap_mb", "avail_mb", "comp_mb", "wired_mb", "anon_mb", "mx_active_mb", "mx_cache_mb",
                    "mx_peak_mb", "seg_live_kv_mb", "late_s", "d2_on")} for r in rows]}


_warmup5 = pol5.warmup


def warmup6(lm, tok, seconds, work):
    """D8: the P4-D5 warm-up, then a discarded UNB replay of the dev-seed-100 WA trace, back to back, for `seconds`
    (120 s; 30 s in smoke), under the D5 projection (stops early if it would fail). Never analysed."""
    k = _warmup5(lm, tok, seconds, work)
    st = C.Store5(lm, work + "_replay", mode="compact")
    tr = wl5.make_trace(DEV_SEED, 300.0, "WA", 6.0)
    t_end, n, stopped = time.time() + seconds, 0, None
    for r in tr["reqs"]:
        if time.time() >= t_end:
            break
        h = C.mem_now(mx)["headroom_mb"]
        g = predicted_growth_mb(type("U", (), {"budget": None})(), st, r)
        if not env6.projected_ok(h, g, T2K):
            stopped = f"projection at replay request {r['i']}"; break
        ids = lambda s_, n_: wl5.text_ids(tok, s_, n_)  # noqa: E731
        if r["kind"] == "new":
            st.extend(r["sid"], ids(r["text_seed"], r["n_pre"] + r["n_new"]))
        else:
            src = r["parent"] if r["kind"] == "branch" else r["sid"]
            if r["kind"] == "branch":
                st.branch(src, r["sid"])
            st.extend(r["sid"], ids(r["text_seed"], r["n_new"]))
        st.decode(r["sid"], DEC)
        if r["retire"]:
            st.evict(r["sid"])
        n += 1
    st.drop_all(); st.s = {}
    mx.synchronize(); mx.clear_cache()
    REPLAY_LOG.update({"replay_requests": n, "replay_stopped": stopped})
    return k


REPLAY_LOG = {}
WRITE_CAP = None


def main():
    global WRITE_CAP
    WRITE_CAP = env6.WriteCap()
    pol5.Policy = Policy6
    pol5.Run = Run6
    pol5.warmup = warmup6
    pol5.main()
    out_path = sys.argv[1]
    try:
        d = json.load(open(out_path))
        d["p4d6"] = {"params": P, "replay": REPLAY_LOG, "write_cap_allow": WRITE_CAP.allow,
                     "write_used_session": WRITE_CAP.used()}
        json.dump(d, open(out_path, "w"), default=str)
    except Exception as e:  # noqa: BLE001
        print("p4d6 annotate failed", e)


if __name__ == "__main__":
    main()
