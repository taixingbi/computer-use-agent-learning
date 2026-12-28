"""P4-D0 Phases D and E: minimal Predict -> Detect & React -> Recover controller ablation
(docs/P4D0_PROTOCOL.md sections 8-9, amendment 1).

  EPY experiments/p4d0/ablation.py <out_dir> <plan> [--part K/N]
      plan: dev | primary | e1 | e2 | e3 | e4 | e5

Execution model: one worker, FIFO dispatch, virtual clock. Arrival times come from the Mooncake holdout devices;
every prefill, restore, offload write and checksum runs for real on the MLX model and its measured duration
advances the clock; idle gaps are skipped. Latency = time to first token (queue wait + measured service).

Labels used in the outputs: memory budget and pressure events are SIMULATED (budget numbers enforced by the
controller on its own state bytes); token content is synthetic; the mixing of sessions onto a device is synthetic;
the session timing is the public trace's.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import statistics
import sys
import time

os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["TRANSFORMERS_OFFLINE"] = "1"
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "p4c1"))

import traces as T  # noqa: E402
import predictor_rt as P  # noqa: E402

MiB, GB = 2**20, 1e9
POLICIES = ("LRU", "REACT", "PRED", "PRED_REACT", "PRR")
TURN_TOKENS = 96
LAMBDA_S_PER_GB = 2.0
BUDGET_MB, PRESSURE_MB, PRESSURE_S = 256.0, 128.0, 300.0
INJ_FLIP, INJ_DELETE = 0.10, 0.05
N_DEVICES, N_REQ = 6, 24          # amendment 1: 24 requests (was 40) for the SSD write budget
CHAIN_WRITE_BUDGET_GB = 15.0
PREFIX_CAP = 1024                  # amendment 1: initial prefix cap 1024 tokens (was 2048), for the SSD write budget
MODELS_JSON = os.path.join(T.ROOT, "results", "p4d0", "revisit", "models.json")
COST_JSON = os.path.join(T.ROOT, "results", "p4d0", "mlx", "full_gates.json")
P300_MODEL = "rf"          # amendment 1: the frozen train-fitted rf for y300 (the logit y300 fit diverged)

PLANS = {
    # name: (split, n_devices, n_req, overrides)
    "dev": ("dev", 1, 12, {}),                                 # amendment 1: 1 device x 12 requests (SSD budget)
    "primary": ("holdout", N_DEVICES, N_REQ, {}),
    "e1": ("holdout", 1, N_REQ, {"gap_scale": 0.1}),          # amendment 1: 1 device per scenario
    "e2": ("holdout", 1, N_REQ, {"budget_mb": 64.0, "pressure_mb": 64.0}),
    "e3": ("holdout", 1, N_REQ, {"inj_flip": 0.30, "inj_delete": 0.20}),
    "e4": ("holdout", 1, N_REQ, {"pressure_mb": 64.0}),
    "e5": ("holdout", 1, N_REQ, {"invert_pred": True}),
}
E_POLICIES = ("LRU", "REACT", "PRR")


# ------------------------------------------------------------------ workload
def select_devices(split, n_dev, n_req):
    reqs = T.prepared("conversation")
    devs = T.devices(reqs, split, T.CONDITIONS["normal"][2])
    order = sorted(range(len(devs)), key=lambda k: (-len(devs[k]), k))[:n_dev]
    out = []
    for k in order:
        d = devs[k][:n_req]
        t0 = d[0]["t"]
        out.append({"device": f"{split}:{k}", "requests": [{"rid": j, "sid": r["sid"], "arr": r["t"] - t0, "inp": r["inp"]}
                                                          for j, r in enumerate(d)]})
    return out


def prefix_len(inp):
    return int(min(PREFIX_CAP, max(512, 256 * round(inp / 1024))))


def hseed(*parts):
    return int(hashlib.sha256(":".join(map(str, parts)).encode()).hexdigest()[:8], 16)


def inject(dev, sid, w, flip, delete):
    u = hseed(dev, sid, w) / 2**32
    return "flip" if u < flip else ("delete" if u < flip + delete else None)


# ------------------------------------------------------------------ cost model (from Phase C full-run medians)
def fit_cost():
    sz = json.load(open(COST_JSON))["sizes"]
    Ls = sorted(int(k) for k in sz)
    def lin(key):
        xs, ys = Ls, [sz[str(L)][key] for L in Ls]
        mx_, my = statistics.mean(xs), statistics.mean(ys)
        b = sum((x - mx_) * (y - my) for x, y in zip(xs, ys)) / sum((x - mx_) ** 2 for x in xs)
        return {"a": my - b * mx_, "b": b}
    return {"recompute": lin("recompute_s"), "restore": lin("restore_cold_verified_s")}


def cost(c, L):
    return max(0.0, c["a"] + c["b"] * L)


# ------------------------------------------------------------------ one run
class Run:
    def __init__(self, store, tok, trace, policy, models, costm, opt, text):
        self.store, self.tok, self.tr, self.pol = store, tok, trace, policy
        self.p300 = models["labels"]["y300"]["models"][P300_MODEL]
        self.c, self.opt, self.text = costm, opt, text
        self.verify = policy == "PRR"
        store.verify = self.verify
        self.predict = policy in ("PRED", "PRED_REACT", "PRR")
        self.react = policy in ("REACT", "PRED_REACT", "PRR")
        self.dev = trace["device"]
        self.hist, self.last_pos, self.order, self.arrs = {}, {}, [], []
        self.writes, self.injected, self.tainted = {}, {}, set()
        self.lru = []                      # resident sids, least recent first
        self.recs, self.decisions, self.ctrl_s, self.ctrl_ops_s = [], [], [], []
        self.op_acc = 0.0                  # seconds spent inside store operations during controller work
        self.evict_log, self.offload_log = [], []
        self.mem_trace = []                # (t, resident_mb, budget_mb)
        span = trace["requests"][-1]["arr"] * opt.get("gap_scale", 1.0)
        self.events = [(span / 3, span / 3 + PRESSURE_S), (2 * span / 3, 2 * span / 3 + PRESSURE_S)]
        self.events_done = set()

    # ---- helpers
    def budget(self, t):
        return self.opt.get("pressure_mb", PRESSURE_MB) if any(a <= t < b for a, b in self.events) else self.opt.get("budget_mb", BUDGET_MB)

    def res_mb(self):
        return self.store.resident_bytes() / MiB

    def ids(self, sid, turn, n):
        return self.tok.encode(self.text(hseed(self.dev, sid, turn), n * 2))[:n]

    def touch(self, sid):
        if sid in self.lru:
            self.lru.remove(sid)
        self.lru.append(sid)

    def drop_lru(self, sid):
        if sid in self.lru:
            self.lru.remove(sid)

    def feats(self, sid, t):
        h = self.hist[sid]
        i = len(self.order)
        lo = i
        while lo > 0 and self.arrs[lo - 1] >= t - 60.0:
            lo -= 1
        rd = len(set(self.order[self.last_pos[sid] + 1:i]))
        return T.features(h, t, i - lo, rd)

    def p(self, sid, t):
        q = P.prob(self.p300, self.feats(sid, t))
        return 1.0 - q if self.opt.get("invert_pred") else q

    def keep_worth(self, sid, t):
        """Offload (keep on SSD) is worth it if p300 * (recompute - restore) >= lambda * GB written."""
        L = len(self.store.s[sid].tokens)
        gain = self.p(sid, t) * (cost(self.c["recompute"], L) - cost(self.c["restore"], L))
        return gain >= LAMBDA_S_PER_GB * self.store.s[sid].state_bytes / GB

    # ---- operations with failure injection
    def do_offload(self, sid, t):
        t0 = time.perf_counter()
        try:
            self._offload(sid, t)
        finally:
            self.op_acc += time.perf_counter() - t0

    def _offload(self, sid, t):
        wrote = self.store.offload(sid)
        self.drop_lru(sid)
        if wrote:
            w = self.writes.get(sid, 0) + 1
            self.writes[sid] = w
            kind = inject(self.dev, sid, w, self.opt.get("inj_flip", INJ_FLIP), self.opt.get("inj_delete", INJ_DELETE))
            path = self.store.s[sid].file
            if kind == "flip":
                import mlx_cache_tests as MT
                MT.corrupt_bitflip(path, seed=hseed(self.dev, sid, w, "flip"))
            elif kind == "delete":
                os.remove(path)
            self.injected[sid] = kind
        self.offload_log.append({"t": t, "sid": sid, "wrote": wrote, "restored": False})

    def do_evict(self, sid, t, reason):
        t0 = time.perf_counter()
        self.store.evict(sid)
        self.op_acc += time.perf_counter() - t0
        self.drop_lru(sid)
        self.injected.pop(sid, None)
        self.evict_log.append({"t": t, "sid": sid, "reason": reason})

    def shed(self, t, budget):
        """Bring resident bytes within budget by the policy's victim rule."""
        while self.res_mb() > budget and self.lru:
            if self.predict:
                v = min(self.lru, key=lambda s: (self.p(s, t) * cost(self.c["recompute"], len(self.store.s[s].tokens)), s))
                if self.keep_worth(v, t):
                    self.do_offload(v, t)
                else:
                    self.do_evict(v, t, "victim")
            else:
                v = self.lru[0]
                if self.react:
                    self.do_offload(v, t)
                else:
                    self.do_evict(v, t, "victim")

    def post_service(self, t):
        t0 = time.perf_counter()
        self.op_acc = 0.0
        if self.predict:
            for s in list(self.lru):
                if not self.keep_worth(s, t):
                    self.do_evict(s, t, "proactive")
        self.shed(t, self.budget(t))
        dt = time.perf_counter() - t0
        self.ctrl_s.append(dt - self.op_acc)          # decision logic only (D5)
        self.ctrl_ops_s.append(self.op_acc)           # offload / evict operations it triggered
        return dt

    def pressure_events(self, t_now):
        """Reactive policies shed at pressure-event starts that have passed (at the first free moment)."""
        dt = 0.0
        for k, (a, b) in enumerate(self.events):
            if k not in self.events_done and a <= t_now:
                self.events_done.add(k)
                if self.react:
                    t0 = time.perf_counter()
                    self.shed(max(a, t_now), self.budget(a))
                    dt += time.perf_counter() - t0
        return dt

    # ---- serve one request
    def serve(self, q, t):
        sid = q["sid"]
        st = self.store.session(sid)
        new = self.ids(sid, q["turn"], TURN_TOKENS)
        rec = {"rid": q["rid"], "sid": sid, "arr": q["arr"], "dispatch": t, "turn": q["turn"],
               "history": len(st.tokens), "failed": False, "tainted": False}
        t0 = time.perf_counter()
        if not st.tokens:
            first = self.ids(sid, -1, prefix_len(q["inp"]))
            self.store.extend(sid, first + new)
            rec["kind"], rec["recomputed_tokens"] = "cold_first", 0
        elif self.store.resident(sid):
            self.store.extend(sid, new)
            rec["kind"], rec["recomputed_tokens"] = "hit_keep", 0
        elif self.store.s[sid].file is not None:
            try:
                self.store.restore(sid)
                for o in reversed(self.offload_log):
                    if o["sid"] == sid:
                        o["restored"] = True
                        break
                if self.injected.get(sid) == "flip":
                    self.tainted.add(sid)          # unverified restore of a corrupted file (oracle knowledge)
                self.injected.pop(sid, None)
                self.store.extend(sid, new)
                rec["kind"], rec["recomputed_tokens"] = "hit_restore", 0
            except Exception as e:             # MissingState / CorruptState
                rec["restore_error"] = getattr(e, "kind", type(e).__name__)
                self.injected.pop(sid, None)
                self.store.s[sid].file = None
                if self.verify:                # RECOVER: recompute, then serve
                    self.store.recompute(sid)
                    self.tainted.discard(sid)
                    self.store.extend(sid, new)
                    rec["kind"], rec["recomputed_tokens"] = "recovered", len(st.tokens) - len(new)
                else:                          # controlled failure; the state is rebuilt for later turns
                    rec["failed"] = True
                    rec["fail_s"] = time.perf_counter() - t0
                    self.store.recompute(sid)
                    self.tainted.discard(sid)
                    self.store.extend(sid, new)
                    rec["kind"], rec["recomputed_tokens"] = "failed_rebuilt", len(st.tokens) - len(new)
        else:
            self.store.recompute(sid)
            self.tainted.discard(sid)
            self.store.extend(sid, new)
            rec["kind"], rec["recomputed_tokens"] = "miss_recompute", len(st.tokens) - len(new)
        rec["service_s"] = time.perf_counter() - t0
        rec["tainted"] = sid in self.tainted
        self.touch(sid)
        # session history (what the controller observes)
        if sid in self.hist:
            self.hist[sid].access(q["arr"], q["inp"])
        else:
            self.hist[sid] = T.SessionHistory(q["arr"], q["inp"])
        self.last_pos[sid] = len(self.order)
        self.order.append(sid); self.arrs.append(q["arr"])
        return rec

    def run(self):
        scale = self.opt.get("gap_scale", 1.0)
        reqs = []
        turns = {}
        for q in self.tr["requests"]:
            turns[q["sid"]] = turns.get(q["sid"], -1) + 1
            reqs.append({**q, "arr": q["arr"] * scale, "turn": turns[q["sid"]]})
        t, i, queue = 0.0, 0, []
        while i < len(reqs) or queue:
            if not queue:
                t = max(t, reqs[i]["arr"])
            while i < len(reqs) and reqs[i]["arr"] <= t:
                queue.append(reqs[i]); i += 1
            t += self.pressure_events(t)
            q = queue.pop(0)
            rec = self.serve(q, t)
            t += rec["service_s"]
            rec["ttft_s"] = t - q["arr"]
            rec["wait_s"] = rec["dispatch"] - q["arr"]
            t += self.post_service(t)
            self.mem_trace.append((t, self.res_mb(), self.budget(t)))
            t += self.pressure_events(t)
            self.recs.append(rec)
            if self.store.bytes_written / GB > self.opt["chain_budget_left_gb"]:
                raise RuntimeError("chain SSD write budget exceeded")
        return t

    def summary(self, t_end):
        recs = self.recs
        ok = [r for r in recs if not r["failed"]]
        tt = sorted(r["ttft_s"] for r in ok)
        pct = lambda v, q: v[min(len(v) - 1, int(q * len(v)))] if v else float("nan")
        by_s = {}
        for r in ok:
            by_s.setdefault(r["sid"], []).append(r["ttft_s"])
        means = [statistics.mean(v) for v in by_s.values()]
        jain = (sum(means) ** 2) / (len(means) * sum(m * m for m in means)) if means else float("nan")
        # time-weighted resident MB and over-budget MB*s from post-service samples
        mean_mb, over = 0.0, 0.0
        prev_t = 0.0
        for (tt_, mb, bud) in self.mem_trace:
            mean_mb += mb * (tt_ - prev_t); over += max(0.0, mb - bud) * (tt_ - prev_t); prev_t = tt_
        revisit_times = {}
        for r in recs:
            revisit_times.setdefault(r["sid"], []).append(r["arr"])
        evict_err = sum(1 for e in self.evict_log if any(e["t"] < a <= e["t"] + 300.0 for a in revisit_times.get(e["sid"], [])))
        kinds = {}
        for r in recs:
            kinds[r["kind"]] = kinds.get(r["kind"], 0) + 1
        revisits = [r for r in recs if r["history"] > 0]
        reuse = sum(1 for r in revisits if r["kind"] in ("hit_keep", "hit_restore")) / max(1, len(revisits))
        ops = {}
        for o in self.store.ops:
            ops[o["op"]] = ops.get(o["op"], 0) + 1
        cs = sorted(self.ctrl_s)
        co = sorted(self.ctrl_ops_s)
        return {"n": len(recs), "failed": sum(r["failed"] for r in recs), "tainted_outputs": sum(r["tainted"] for r in recs),
                "p50_ttft_s": pct(tt, 0.5), "p95_ttft_s": pct(tt, 0.95), "max_wait_s": max(r["wait_s"] for r in recs),
                "kinds": kinds, "reuse_rate": reuse, "revisits": len(revisits),
                "recomputed_tokens": sum(r["recomputed_tokens"] for r in recs),
                "recompute_s": sum(o["s"] for o in self.store.ops if o["op"] == "recompute"),
                "restore_s": sum(o["s"] for o in self.store.ops if o["op"] == "restore"),
                "file_bytes_written": self.store.bytes_written, "ops": ops,
                "offloads_written": sum(1 for o in self.offload_log if o["wrote"]),
                "offloads_never_restored": sum(1 for o in self.offload_log if o["wrote"] and not o["restored"]),
                "evictions": len(self.evict_log), "evict_then_revisit_300s": evict_err,
                "mean_resident_mb": mean_mb / max(1e-9, t_end), "peak_resident_mb": max((m for _, m, _ in self.mem_trace), default=0.0),
                "over_budget_mb_s": over, "jain_session_mean_ttft": jain,
                "ctrl_p50_ms": pct(cs, 0.5) * 1e3, "ctrl_p99_ms": pct(cs, 0.99) * 1e3,
                "ctrl_ops_p50_ms": pct(co, 0.5) * 1e3, "ctrl_ops_p99_ms": pct(co, 0.99) * 1e3,
                "ctrl_ops_total_s": sum(co), "virtual_end_s": t_end}


def main():
    out_dir, plan = sys.argv[1], sys.argv[2]
    part = sys.argv[sys.argv.index("--part") + 1] if "--part" in sys.argv else "1/1"
    k, n = map(int, part.split("/"))
    import mlx.core as mx
    import offload_cost as OC
    from mlx_vlm import load
    import kvctl as K
    split, n_dev, n_req, over = PLANS[plan]
    traces = select_devices(split, n_dev, n_req)
    traces = [tr for j, tr in enumerate(traces) if j % n == k - 1]
    pols = POLICIES if plan in ("dev", "primary") else E_POLICIES
    models = json.load(open(MODELS_JSON))
    costm = fit_cost()
    os.makedirs(out_dir, exist_ok=True)
    model, proc = load(OC.MODEL_DIR)
    lm = model.language_model
    tok = getattr(proc, "tokenizer", proc)
    warm = K.KVStore(lm, os.path.join(out_dir, "work_warm"))
    warm.extend("w", tok.encode(OC.text(1, 2000))[:1024]); warm.evict("w"); mx.clear_cache()
    shutil.rmtree(os.path.join(out_dir, "work_warm"), ignore_errors=True)
    written_gb = 0.0
    meta = {"plan": plan, "part": part, "split": split, "policies": pols, "options": over, "cost_model": costm,
            "p300_model": P300_MODEL, "budget_mb": over.get("budget_mb", BUDGET_MB), "lambda_s_per_gb": LAMBDA_S_PER_GB,
            "traces": [{"device": tr["device"], "n": len(tr["requests"]), "sessions": len({q["sid"] for q in tr["requests"]})} for tr in traces]}
    json.dump(meta, open(os.path.join(out_dir, f"meta_{plan}_{k}.json"), "w"), indent=1)
    for ti, tr in enumerate(traces):
        rot = (ti + k) % len(pols)
        order = pols[rot:] + pols[:rot]                     # rotate policy order across traces
        for pol in order:
            work = os.path.join(out_dir, f"work_{plan}_{ti}_{pol}")
            store = K.KVStore(lm, work, verify=pol == "PRR")
            d0 = K.mem()["disk_written_mb"]
            opt = dict(over); opt["chain_budget_left_gb"] = CHAIN_WRITE_BUDGET_GB - written_gb
            run = Run(store, tok, tr, pol, models, costm, opt, OC.text)
            t_wall = time.perf_counter()
            t_end = run.run()
            s = run.summary(t_end)
            s.update({"device": tr["device"], "policy": pol, "wall_s": time.perf_counter() - t_wall,
                      "proc_disk_written_mb": K.mem()["disk_written_mb"] - d0, "mem_end": K.mem()})
            written_gb += store.bytes_written / GB
            store.drop_files(); shutil.rmtree(work, ignore_errors=True)
            del store; mx.clear_cache()
            with open(os.path.join(out_dir, f"runs_{plan}.jsonl"), "a") as f:
                f.write(json.dumps({"summary": s, "requests": run.recs}) + "\n")
            print(json.dumps({k2: (round(v, 3) if isinstance(v, float) else v) for k2, v in s.items() if k2 not in ("mem_end", "kinds", "ops")}), flush=True)
    print("chain_written_gb", round(written_gb, 2), flush=True)


if __name__ == "__main__":
    main()
