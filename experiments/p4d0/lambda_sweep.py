"""P4-D0 post-hoc diagnostic (SIMULATION, not a measurement, not a gate): the SSD-write / recompute trade-off of the
PRR controller as the write-cost weight lambda varies, on the 6 Phase D holdout traces.

The real controller code (ablation.Run) drives a fake store. Latency is modeled from the Phase C cost fit
(recompute / verified restore / 96-token extend); queueing is ignored. Predictors: the frozen rf p300, and an
oracle that knows whether the session returns within 300 s (upper bound on what prediction could achieve).

  .venv/bin/python experiments/p4d0/lambda_sweep.py results/p4d0/ablation/lambda_sweep.json
"""
from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import types

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
_mt = types.ModuleType("mlx_cache_tests")
_mt.corrupt_bitflip = lambda path, n=256, seed=3: open(path, "ab").write(b"X")
sys.modules.setdefault("mlx_cache_tests", _mt)
import ablation as A  # noqa: E402

MB_PER_TOKEN = 56.0 / 1024          # Phase C: 56.0 MB at 1K, 112.0 MB at 2K (state bytes)
EXTEND_S = 0.155                    # Phase D median revisit hit latency (96-token extend), measured


class _S:
    def __init__(self, sid):
        self.sid, self.tokens, self.cache, self.file, self.state_bytes, self.ver, self.fver = sid, [], None, None, 0, 0, None


class _Err(Exception):
    def __init__(self, k):
        self.kind = k


class SimStore:
    def __init__(self, work):
        self.s, self.ops, self.bytes_written, self.verify, self.work = {}, [], 0, True, work

    def session(self, sid):
        return self.s.setdefault(sid, _S(sid))

    def resident(self, sid):
        return sid in self.s and self.s[sid].cache is not None

    def resident_bytes(self):
        return sum(x.state_bytes for x in self.s.values() if x.cache is not None)

    def _set(self, x):
        x.cache = 1
        x.state_bytes = int(MB_PER_TOKEN * len(x.tokens) * 2**20)

    def extend(self, sid, ids):
        x = self.session(sid); x.tokens += ids; x.ver += 1; self._set(x)

    def recompute(self, sid):
        self._set(self.s[sid]); self.ops.append({"op": "recompute", "s": 0.0, "n": len(self.s[sid].tokens)})

    def offload(self, sid):
        x, w = self.s[sid], 0
        if not (x.fver == x.ver and x.file and os.path.exists(x.file)):
            p = os.path.join(self.work, str(sid)); open(p, "wb").write(b"0")
            x.file, x.fver, w = p, x.ver, x.state_bytes
            self.bytes_written += w
        x.cache = None
        return w

    def restore(self, sid):
        x = self.s[sid]
        if not x.file or not os.path.exists(x.file):
            raise _Err("missing")
        if os.path.getsize(x.file) != 1:
            raise _Err("corrupt")
        self._set(x)

    def evict(self, sid):
        x = self.s[sid]; x.cache = None
        if x.file and os.path.exists(x.file):
            os.remove(x.file)
        x.file = x.fver = None


class Tok:
    def encode(self, t):
        return t.split()


def text(seed, n):
    return " ".join(str(seed + i) for i in range(n))


def modeled_ttft(rec, costm):
    L = rec["history"]
    if rec["kind"] == "cold_first":
        return A.cost(costm["recompute"], 1000)
    if rec["kind"] == "hit_keep":
        return EXTEND_S
    if rec["kind"] == "hit_restore":
        return A.cost(costm["restore"], L) + EXTEND_S
    return A.cost(costm["recompute"], L) + EXTEND_S       # miss / recovered


def run_one(tr, lam, oracle, models, costm, work):
    A.LAMBDA_S_PER_GB = lam
    st = SimStore(work)
    r = A.Run(st, Tok(), tr, "PRR", models, costm, {"chain_budget_left_gb": 1e9}, text)
    if oracle:
        arr = {}
        for q in tr["requests"]:
            arr.setdefault(q["sid"], []).append(q["arr"])
        r.p = lambda sid, t: 1.0 if any(t < a <= t + 300.0 for a in arr.get(sid, [])) else 0.0
    t = r.run()
    s = r.summary(t)
    rv = [modeled_ttft(q, costm) for q in r.recs if q["history"] > 0]
    return {"bytes": st.bytes_written, "wasted_writes": s["offloads_never_restored"], "writes": s["offloads_written"],
            "misses": sum(q["kind"] in ("miss_recompute", "recovered") for q in r.recs),
            "recomputed_tokens": s["recomputed_tokens"], "revisit_model_mean_s": sum(rv) / len(rv), "revisits": len(rv)}


def main():
    out = sys.argv[1]
    models = json.load(open(A.MODELS_JSON))
    costm = A.fit_cost()
    traces = A.select_devices("holdout", A.N_DEVICES, A.N_REQ)
    res = {"label": "SIMULATION (post hoc diagnostic; not a measurement, not a gate)", "cost_model": costm,
           "mb_per_token": MB_PER_TOKEN, "extend_s": EXTEND_S, "rows": []}
    lam0 = A.LAMBDA_S_PER_GB
    for oracle in (False, True):
        for lam in (0.0, 1.0, 2.0, 4.0, 8.0, 16.0, 32.0, 64.0, 1e9):
            agg = {"bytes": 0, "wasted_writes": 0, "writes": 0, "misses": 0, "recomputed_tokens": 0, "rv_sum": 0.0, "revisits": 0}
            for tr in traces:
                work = tempfile.mkdtemp(dir=os.path.join(A.T.ROOT, "results", "p4d0", "ablation"), prefix="work_sweep_")
                try:
                    o = run_one(tr, lam, oracle, models, costm, work)
                finally:
                    shutil.rmtree(work, ignore_errors=True)
                for k in ("bytes", "wasted_writes", "writes", "misses", "recomputed_tokens", "revisits"):
                    agg[k] += o[k]
                agg["rv_sum"] += o["revisit_model_mean_s"] * o["revisits"]
            row = {"predictor": "oracle" if oracle else "rf_p300", "lambda_s_per_gb": lam if lam < 1e8 else "inf",
                   "gb_written": agg["bytes"] / 1e9, "writes": agg["writes"], "wasted_writes": agg["wasted_writes"],
                   "misses": agg["misses"], "recomputed_tokens": agg["recomputed_tokens"],
                   "revisit_model_mean_s": agg["rv_sum"] / agg["revisits"]}
            res["rows"].append(row)
            print(json.dumps({k: (round(v, 3) if isinstance(v, float) else v) for k, v in row.items()}), flush=True)
    A.LAMBDA_S_PER_GB = lam0
    json.dump(res, open(out, "w"), indent=1)


if __name__ == "__main__":
    main()
