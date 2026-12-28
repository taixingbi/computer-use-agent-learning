"""P4-D2 real-time reactive KV-cache controller and its evaluation harness (docs/P4D2_PROTOCOL.md sections 6-8).

  EPY experiments/p4d2/rtc.py <out.json> --plan smoke|primary --seed N [--policies LRU,FIXED,D1,D2]

Run only through experiments/p4d2/run_p4d2.sh. One engine session: gemma-4-E4B (MLX) is loaded once; each policy
then serves the SAME frozen request trace under the SAME real co-tenant schedule, in wall-clock time, one worker,
FIFO. Every prefill, decode, restore, write, fsync and SHA-256 is real. Synthetic token content only.

Policies (equal configured budget B_cfg):
  LRU    fixed budget; capacity victims are discarded; a revisit recomputes. Ignores pressure.
  FIXED  fixed budget; capacity victims are offloaded (COMPACT, SHA-256 verified restore). Ignores pressure.
  D1     P4-D1 pressure-aware: budget = B_cfg x frac of the P4-D1 rule on live 4 Hz samples; shed at once.
  D2     P4-D2: frozen detector (detect.py) with hysteresis; on ON the budget drops to B_min; recovery only after
         the detector has been OFF for COOLDOWN_S, then +RECOVER_FRAC x B_cfg per RECOVER_STEP_S; the session being
         served and the most recently served one are never shed; victims with a clean persisted copy go first
         (zero-byte offload), then the smallest unpersisted delta.
Every policy except LRU restores on demand through verified restore; a failed verification falls back to
recompute (partial restore from the last valid chunk when possible). Detectors D1 and D2 also run in shadow on
every run, so online detection accuracy is measured under every policy's own memory behaviour.

Correctness oracle (independent of on-disk checksums): at offload, an order-invariant integer fingerprint of
every K/V buffer (sum of raw 16-bit words) is kept in memory; after a full restore it must match. A restore that
passes verification with a mismatching fingerprint is a SILENT WRONG output.
"""
from __future__ import annotations

import json
import math
import os
import random
import shutil
import sys
import time

os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["TRANSFORMERS_OFFLINE"] = "1"
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "p4c1"))
import sensors as S  # noqa: E402
import detect as DT  # noqa: E402
import mlx.core as mx  # noqa: E402
import offload_cost as OC  # noqa: E402
from mlx_vlm import load  # noqa: E402
import kvdelta as KD  # noqa: E402
from adaptive_memory.runtime.mem_workload import BackgroundWorkload  # noqa: E402

MiB = S.MiB
N_SESS = 14
TURN, DECODE = 96, 16
MEAN_GAP_S = 1.4
B_MIN_FRAC = 0.25
COOLDOWN_S = 5.0
RECOVER_FRAC, RECOVER_STEP_S = 0.25, 1.0
RAMP = 512.0
CO_MAX_MB = 4096.0
COOL_BETWEEN_S = 15.0


# ======================================================================= frozen workload
def make_trace(seed, T_end):
    rng = random.Random(1000 + seed)
    pre = [rng.choice([512, 768, 1024]) for _ in range(N_SESS)]
    w = [1.0 / (k + 1) ** 0.9 for k in range(N_SESS)]
    rng.shuffle(w)
    t, reqs = 3.0, []
    while t < T_end - 10:
        sid = rng.choices(range(N_SESS), weights=w)[0]
        reqs.append({"i": len(reqs), "t_arr": t, "sid": f"s{sid}", "text_seed": rng.randrange(10**6)})
        t += rng.expovariate(1.0 / MEAN_GAP_S)
    return {"prefix": {f"s{k}": pre[k] for k in range(N_SESS)}, "reqs": reqs}


def make_schedule(seed, high_mb, smoke=False):
    """Co-tenant schedule (t, kind, arg). Blocks in a seeded order after a negative block; same for every policy."""
    if smoke:
        return [(0, "seg", "warm"), (5, "seg", "neg_infer"), (25, "seg", "mod"), (27, "mem", (1536, RAMP)),
                (45, "mem", (0, RAMP)), (52, "seg", "neg_infer"), (70, "end", None)], 70.0
    rng = random.Random(2000 + seed)
    blocks = ["mod", "burst", "cpu", "high"]
    rng.shuffle(blocks)
    p, t = [(0, "seg", "warm"), (5, "seg", "neg_infer")], 50.0
    for b in blocks:
        p.append((t, "seg", b))
        if b == "mod":
            p += [(t + 3, "mem", (1536, RAMP)), (t + 40, "mem", (0, RAMP))]; t += 58
        elif b == "burst":
            on = t + 3
            for _ in range(3):
                p += [(on, "mem", (2048, 0)), (on + 6, "mem", (0, 0))]; on += 18
            t = on + 6
        elif b == "cpu":
            p += [(t, "cpu", 4), (t + 40, "cpu", 0)]; t += 45
        elif b == "high":
            p += [(t + 3, "mem", (high_mb, RAMP)), (t + 48, "mem", (0, RAMP))]; t += 68
    p += [(t, "seg", "neg_infer"), (t + 30, "end", None)]
    return p, t + 30


def text_ids(tok, seed, n):
    return tok.encode(OC.text(seed, n * 2))[:n]


def fingerprint(cache):
    out = []
    for c in cache:
        k, v = KD._state(c)
        if k is None:
            out.append(None); continue
        out.append((mx.view(k, mx.uint16).astype(mx.uint32).sum().item(),
                    mx.view(v, mx.uint16).astype(mx.uint32).sum().item()))
    return out


# ======================================================================= controller
class Controller:
    def __init__(self, policy, store, b_cfg, frozen, cal):
        self.pol, self.st, self.b_cfg = policy, store, b_cfg
        self.b_min = B_MIN_FRAC * b_cfg
        self.lru = []                                 # resident sessions, oldest first
        self.d1 = DT.D1Estimator(cal)
        self.d2 = DT.KINDS[frozen["kind"]](cal, frozen["params"])
        self.on1 = self.on2 = False
        self.f1 = 1.0
        self.b = b_cfg
        self.t_off = None                            # when the D2 detector last turned OFF
        self.t_rec = 0.0
        self.det_cost = []

    def on_sample(self, s):                          # sampler thread, 4 Hz
        t0 = time.perf_counter()
        self.on1, self.f1 = self.d1.update(s)
        on2, _ = self.d2.update(s)
        if self.on2 and not on2:
            self.t_off = time.time()
        self.on2 = on2
        self.det_cost.append(time.perf_counter() - t0)
        s["d1_on"], s["d1_frac"], s["d2_on"] = self.on1, self.f1, self.on2

    def budget(self):
        if self.pol in ("LRU", "FIXED"):
            return self.b_cfg
        if self.pol == "D1":
            return self.b_cfg * self.f1
        now = time.time()                            # D2
        if self.on2:
            self.b = self.b_min
        elif self.b < self.b_cfg and (self.t_off is None or now - self.t_off >= COOLDOWN_S):
            if now - self.t_rec >= RECOVER_STEP_S:
                self.b = min(self.b_cfg, self.b + RECOVER_FRAC * self.b_cfg); self.t_rec = now
        return self.b

    def victims(self, protect):
        cand = [v for v in self.lru if v not in protect]
        if self.pol != "D2":
            return cand
        # D2: clean persisted copies first (0 bytes to write), then smallest unpersisted delta; LRU order breaks ties
        return sorted(cand, key=lambda v: (self.st.bytes_to_persist(v) > 0, self.st.bytes_to_persist(v), cand.index(v)))


class Harness:
    def __init__(self, policy, store, tok, trace, sched, T_end, b_cfg, frozen, w, smp, out_dir):
        self.pol, self.st, self.tok, self.trace = policy, store, tok, trace
        self.sched, self.T_end, self.b_cfg, self.frozen = sched, T_end, b_cfg, frozen
        self.w, self.smp = w, smp
        self.recs, self.sheds, self.btrace = [], [], []
        self.fp = {}                                  # sid -> fingerprint at offload
        self.cpu = None
        self.guard = S.Guard()
        self.abort = None
        self.seen = set()
        self.dec_s = []
        self.co_base = None

    def held(self):
        return next((e.get("held_mb") for e in reversed(self.w.events) if "held_mb" in e), 0.0)

    def listener(self, s):
        s["co_ack_mb"] = self.held()
        f = (S.RM.proc_mem(self.w.pid) or {}).get("footprint_mb")
        if f is not None and self.co_base is None:
            self.co_base = f
        s["co_fp_mb"] = f
        s["co_held_mb"] = max(0.0, f - self.co_base) if f is not None else s["co_ack_mb"]   # ground truth (Amdt 0)
        if self.ctl is not None:
            self.ctl.on_sample(s)
        if self.guard.check(s) and not self.abort:
            self.abort = self.guard.tripped
            self.w.set_target(0.0, 0.0)

    def offload_or_evict(self, v, reason, now):
        st = self.st
        x = st.s[v]
        t0 = time.perf_counter()
        if self.pol == "LRU":
            st.evict(v); n = 0; kind = "evict"
        else:
            self.fp[v] = fingerprint(x.cache)
            n, _ = st.offload(v); kind = "offload"
        self.ctl.lru.remove(v)
        return {"sid": v, "kind": kind, "bytes": n, "s": time.perf_counter() - t0, "reason": reason}

    def enforce(self, now, protect, reason):
        td = time.perf_counter()
        b = self.ctl.budget()
        res = self.st.resident_bytes() / MiB
        if res <= b + 1e-6:
            self.dec_s.append(time.perf_counter() - td)
            return None
        order = self.ctl.victims(protect)
        self.dec_s.append(time.perf_counter() - td)          # decision: budget + victim order (no store ops)
        fp0 = (S.RM.proc_mem(os.getpid()) or {}).get("footprint_mb")
        ops, freed = [], 0.0
        for v in order:
            if res <= b + 1e-6:
                break
            sz = self.st.s[v].state_bytes / MiB
            ops.append(self.offload_or_evict(v, reason, now))
            freed += sz
            res = self.st.resident_bytes() / MiB
        mx.clear_cache()
        fp1 = (S.RM.proc_mem(os.getpid()) or {}).get("footprint_mb")
        ev = {"el": now, "b": b, "reason": reason, "ops": ops, "freed_mb": freed, "fp_before": fp0, "fp_after": fp1,
              "label_held_mb": (self.smp.rows[-1].get("co_held_mb") if self.smp.rows else None), "seg": self.smp.tags.get("seg"), "d2_on": self.ctl.on2, "d1_on": self.ctl.on1}
        self.sheds.append(ev)
        return ev

    def serve(self, r, now_el):
        st, sid = self.st, r["sid"]
        t_start = time.time()
        kind, info, ok_fp = None, {}, None
        if st.resident(sid):
            kind = "hit"
        elif sid in self.seen and st.has_file(sid) and self.pol != "LRU":
            ok, d, info = st.restore(sid)
            if ok and not info.get("partial"):
                kind = "restore"
                ok_fp = fingerprint(st.s[sid].cache) == self.fp.get(sid)
            elif ok:
                kind = "partial"
            else:
                kind = "recompute_fail"
                st.forget_file(sid); st.recompute(sid)
        elif sid in self.seen:
            kind = "recompute"
            st.forget_file(sid); st.recompute(sid)
        if sid not in self.seen:
            kind = "new"
            ids = text_ids(self.tok, r["text_seed"], self.trace["prefix"][sid] + TURN)
            self.seen.add(sid)
        else:
            ids = text_ids(self.tok, r["text_seed"], TURN)
        st.extend(sid, ids)
        t_ttft = time.time()
        st.decode(sid, DECODE)
        t_done = time.time()
        if sid in self.ctl.lru:
            self.ctl.lru.remove(sid)
        self.ctl.lru.append(sid)
        rec = {"i": r["i"], "sid": sid, "kind": kind, "t_arr": r["t_arr"], "t_start": t_start - self.t0,
               "ttft": t_ttft - self.t0 - r["t_arr"], "done": t_done - self.t0 - r["t_arr"],
               "wait": t_start - self.t0 - r["t_arr"], "info": info, "fp_ok": ok_fp, "seg": self.smp.tags.get("seg"),
               "held_mb": (self.smp.rows[-1].get("co_held_mb") if self.smp.rows else None), "resident_mb": st.resident_bytes() / MiB}
        self.recs.append(rec)
        return rec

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
                self.w.set_target(arg[0], arg[1]); self.smp.tags["co_target_mb"] = arg[0]
            elif act == "end":
                self.ended = True

    def run(self):
        self.ctl = None
        self.smp.listeners[:] = [self.listener]
        self.smp.tags.update({"seg": "warm", "co_target_mb": 0.0, "cpu": 0, "policy": self.pol})
        time.sleep(2.5)                                       # calibration window: 8+ samples, no co-tenant
        n0 = len(self.smp.rows)
        cal = DT.calibrate(self.smp.rows[-10:])
        self.ctl = Controller(self.pol, self.st, self.b_cfg, self.frozen, cal)
        self.t0 = time.time()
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
                prot = {self.ctl.lru[-1]} if self.ctl.lru else set()
                if self.pol == "D2" and q:
                    prot.add(q[0]["sid"])                     # D2: never shed the session about to be served
                self.enforce(el, prot, "pressure_or_budget")
                self.btrace.append((round(el, 2), self.ctl.budget(), self.st.resident_bytes() / MiB))
                if q:
                    r = q.pop(0)
                    self.serve(r, el)
                    self.enforce(time.time() - self.t0, {r["sid"]}, "capacity")
                else:
                    time.sleep(0.05)
        finally:
            self.w.set_target(0.0, 0.0, wait_s=10)
            if self.cpu is not None:
                self.cpu.stop()
        rows = self.smp.rows[n0:]
        self.smp.listeners[:] = []
        return {"policy": self.pol, "abort": self.abort, "records": self.recs, "sheds": self.sheds,
                "budget_trace": self.btrace, "dec_s": self.dec_s, "n_unserved": len(reqs) - len(self.recs), "calibration": cal,
                "det_cost_s": self.ctl.det_cost, "samples": [{k: r.get(k) for k in (
                    "t", "seg", "co_held_mb", "co_ack_mb", "co_fp_mb", "co_target_mb", "cpu", "busy", "headroom_mb", "external_mb", "fp_mb",
                    "skew_mb", "pressure", "swap_mb", "anon_mb", "wired_mb", "comp_mb", "mx_active_mb", "mx_cache_mb",
                    "d1_on", "d1_frac", "d2_on", "cost_s")} for r in rows], "t0": self.t0,
                "store_bytes_written": self.st.bytes_written}


def main():
    out_path = sys.argv[1]
    plan = sys.argv[sys.argv.index("--plan") + 1]
    seed = int(sys.argv[sys.argv.index("--seed") + 1])
    pols = (sys.argv[sys.argv.index("--policies") + 1] if "--policies" in sys.argv else "LRU,FIXED,D1,D2").split(",")
    out_dir = os.path.dirname(out_path)
    fz = json.load(open(os.environ.get("P4D2_FROZEN") or os.path.join(S.ROOT, "results", "p4d2", "frozen.json")))
    sched, T_end = make_schedule(seed, fz["high_mb"], smoke=(plan == "smoke"))
    trace = make_trace(seed, T_end)
    rot = seed % len(pols)
    pols = pols[rot:] + pols[:rot]                            # rotate policy order across seeds
    model, proc = load(OC.MODEL_DIR)
    lm = model.language_model
    tok = getattr(proc, "tokenizer", proc)
    smp = S.Sampler(mx=mx)
    smp.start()
    w = BackgroundWorkload({"max_mb": CO_MAX_MB}, log_path=os.path.join(out_dir, f"cotenant_rtc_{plan}_{seed}.jsonl"),
                           python=S.VENV_PY).start()
    out = {"plan": plan, "seed": seed, "policies": pols, "schedule": sched, "T_end": T_end, "b_cfg_mb": fz["b_cfg_mb"],
           "frozen_detector": fz["detector"], "runs": [], "write_cap_gb": fz["run_write_cap_gb"],
           "trace_prefix": trace["prefix"], "n_requests": len(trace["reqs"])}
    written = 0
    try:
        for pol in pols:
            work = os.path.join(out_dir, f"work_rtc_{seed}_{pol}")
            store = KD.DeltaStore(lm, work, mode="compact", verify=True)
            h = Harness(pol, store, tok, trace, sched, T_end, fz["b_cfg_mb"], fz["detector"], w, smp, out_dir)
            r = h.run()
            written += store.bytes_written
            store.drop_all(); shutil.rmtree(work, ignore_errors=True)
            del store; mx.clear_cache()
            out["runs"].append(r)
            print(pol, "reqs", len(r["records"]), "sheds", len(r["sheds"]), "GB", round(store_gb := r["store_bytes_written"] / 1e9, 3),
                  "abort", r["abort"], flush=True)
            json.dump(out, open(out_path, "w"), default=str)
            if r["abort"] or w.safety_events():
                print("SAFETY STOP", r["abort"], w.safety_events(), flush=True); break
            if written / 1e9 > fz["run_write_cap_gb"]:
                print("RUN WRITE CAP", written / 1e9, flush=True); break
            time.sleep(COOL_BETWEEN_S)
    finally:
        out["cotenant_safety"] = w.safety_events()
        w.stop(); smp.stop()
        pm = S.RM.proc_mem(os.getpid()) or {}
        out["proc_disk_written_mb"] = pm.get("disk_written_mb")
        out["store_bytes_written"] = written
        json.dump(out, open(out_path, "w"), default=str)


if __name__ == "__main__":
    main()
