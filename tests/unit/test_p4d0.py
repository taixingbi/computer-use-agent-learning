"""P4-D0 unit tests: trace linking, splits, leakage, labels, predictors, metrics and gate logic (no model needed)."""
import importlib.util
import math
import os
import sys

import numpy as np
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
P4D0 = os.path.join(ROOT, "experiments", "p4d0")
sys.path.insert(0, P4D0)

import predictor_rt as P  # noqa: E402
import traces as T  # noqa: E402
import revisit as R  # noqa: E402


def req(i, t, blocks, inp=1024):
    return {"i": i, "t": t, "inp": inp, "out": 10, "blocks": blocks}


def test_link_sessions_requires_two_matched_blocks():
    rs = T.link_sessions([req(0, 0, [0, 1, 2]), req(1, 5, [0, 9]), req(2, 9, [0, 1, 2, 3]), req(3, 20, [0, 1, 7])])
    assert rs[1]["sid"] == 1                    # only block 0 shared: new session
    assert rs[2]["sid"] == 0 and rs[2]["parent"] == 0
    assert rs[3]["sid"] == 0 and rs[3]["matched"] == 2


def test_splits_are_disjoint_sessions():
    rs = T.link_sessions([req(0, 10, [0, 1, 2]), req(1, 1900, [0, 1, 2, 3]), req(2, 1950, [0, 5, 6])])
    tr, dv = T.split_sessions(rs, "train"), T.split_sessions(rs, "dev")
    assert tr == {0} and dv == {2} and not (tr & dv)
    devs = T.devices(rs, "train", 20.0)
    assert sum(len(d) for d in devs) == 2      # the session keeps its later request (t=1900)


def _dev():
    # sessions A (0), B (1); arrivals: A0 B0 A1 B1 A2
    return [{"i": 0, "t": 0.0, "sid": 0, "inp": 512}, {"i": 1, "t": 10.0, "sid": 1, "inp": 512},
            {"i": 2, "t": 40.0, "sid": 0, "inp": 512}, {"i": 3, "t": 200.0, "sid": 1, "inp": 512},
            {"i": 4, "t": 230.0, "sid": 0, "inp": 512}]


def test_snapshot_labels_and_features_use_only_past():
    rows = T.snapshot_rows(_dev(), "d")
    r = [x for x in rows if x["t"] == 10.0][0]           # at B0: candidate A (accessed at 0, next at 40)
    assert r["sid"] == 0 and r["feats"]["age"] == 10.0 and r["feats"]["n"] == 1
    assert r["y30"] == 1 and r["y60"] == 1 and r["y4"] is None      # fewer than 4 later arrivals
    r = [x for x in rows if x["t"] == 40.0][0]           # at A1: candidate B (last 10, next 200)
    assert r["sid"] == 1 and r["y60"] == 0 and r["y300"] == 1
    r = [x for x in rows if x["t"] == 200.0][0]          # at B1: candidate A (n=2, gap 40)
    assert r["feats"]["n"] == 2 and r["feats"]["last_gap"] == 40.0 and r["feats"]["age"] == 160.0
    assert r["feats"]["reuse_distance"] == 0              # no other session accessed between 40 and 200 (B1 is now)


def test_features_do_not_change_when_future_changes():
    a = T.snapshot_rows(_dev(), "d")
    d2 = _dev(); d2[4]["t"] = 3000.0                      # change only the last (future) arrival
    b = T.snapshot_rows(d2, "d")
    fa = [x["feats"] for x in a if x["t"] <= 200.0]
    fb = [x["feats"] for x in b if x["t"] <= 200.0]
    assert fa == fb


def test_censoring_near_trace_end():
    dev = [{"i": 0, "t": 3500.0, "sid": 0, "inp": 512}, {"i": 1, "t": 3510.0, "sid": 1, "inp": 512}]
    r = T.snapshot_rows(dev, "d")[0]
    assert r["y30"] is None and r["y60"] is None and r["y300"] is None


def test_average_precision_and_auc_known_values():
    y = [1, 0, 1, 0]; s = [0.9, 0.8, 0.7, 0.1]
    assert R.average_precision(y, s) == pytest.approx((1 + 2 / 3) / 2)
    assert R.roc_auc(y, s) == pytest.approx(0.75)
    assert R.roc_auc([1, 0], [0.5, 0.5]) == pytest.approx(0.5)
    assert R.average_precision([1, 0], [0.5, 0.5]) == pytest.approx(0.5)    # ties grouped


def test_brier_ece_threshold():
    assert R.brier([1, 0], [1.0, 0.0]) == 0.0
    assert R.ece([1, 0, 1, 0], [0.5, 0.5, 0.5, 0.5]) == pytest.approx(0.0)
    thr = R.threshold_for_recall([1, 1, 1, 1, 0], [0.9, 0.8, 0.7, 0.2, 0.95])
    m = R.at_threshold([1, 1, 1, 1, 0], [0.9, 0.8, 0.7, 0.2, 0.95], thr)
    assert m["recall"] >= 0.8 and thr == 0.2      # 3/4 = 0.75 < 0.8, so all 4 positives are needed


def test_predictor_rt_probabilities_in_range():
    f = T.features(T.SessionHistory(0.0, 2048), 30.0, 2, 1)
    rows = [{"feats": f, "y60": 1}, {"feats": T.features(T.SessionHistory(0.0, 512), 900.0, 0, 3), "y60": 0}] * 30
    m = R.fit_models(rows, "y60")
    for k in R.BASELINES + R.CANDIDATES:
        p = P.prob(m[k], f)
        assert 0.0 <= p <= 1.0
    assert P.score(m["lru"], f) == -30.0 and P.score(m["lfu"], f) == 1.0
    assert P.prob(m["rf"], f) > P.prob(m["rf"], rows[1]["feats"])


def test_bins():
    assert P.age_bin(0) == 0 and P.age_bin(2) == 1 and P.age_bin(5000) == len(P.AGE_EDGES)
    assert P.n_bin(1) == 0 and P.n_bin(3) == 2 and P.n_bin(12) == 5


def _gate_out(sel_ap, base_ap, ci_low, roc=0.8, ece=0.01, bss=0.05, p99=10.0, shift_ok=True):
    ms = {b: {"pr_auc": base_ap, "roc_auc": 0.7, "ece": 0.01, "bss": 0.01} for b in R.BASELINES}
    ms["rf"] = {"pr_auc": sel_ap, "roc_auc": roc, "ece": ece, "bss": bss}
    ms["logit"] = dict(ms["rf"])
    lab = {"base_rate": 0.03, "models": ms,
           "bootstrap": {"pr_auc_diff_vs": {b: {"ci": [ci_low, 0.1]} for b in R.BASELINES + ("logit",)}}}
    sh = {b: {"pr_auc": 0.1, "bss": 0.01} for b in R.BASELINES}
    sh["rf"] = {"pr_auc": 0.1 if shift_ok else 0.05, "bss": 0.01}
    cond = lambda l: {"labels": {"y60": l}}
    return {"selected": "rf", "conditions": {"normal": {**cond(lab), "overhead": {"rf": {"p99_us": p99}}},
                                             "bursty": {"labels": {"y60": {"models": sh}}},
                                             "shift_toolagent": {"labels": {"y60": {"models": sh}}}}}


def test_gate_decisions():
    assert R.gates(_gate_out(0.15, 0.10, 0.01))["decision"] == "GO"
    assert R.gates(_gate_out(0.11, 0.10, 0.001))["decision"] == "CONDITIONAL GO"      # margin < 0.03
    assert R.gates(_gate_out(0.15, 0.10, 0.01, shift_ok=False))["decision"] == "CONDITIONAL GO"
    assert R.gates(_gate_out(0.15, 0.10, -0.01))["decision"] == "NO-GO"
    assert R.gates(_gate_out(0.15, 0.10, 0.01, roc=0.6))["decision"] == "NO-GO"


def test_holdout_requires_frozen_models(tmp_path, monkeypatch):
    monkeypatch.setattr(R, "OUT", str(tmp_path))
    with pytest.raises(FileNotFoundError):
        R.holdout_cmd()


# ------------------------------------------------------------------ Phase D controller logic (fake store, no model)
import types  # noqa: E402

_mt = types.ModuleType("mlx_cache_tests")
_mt.corrupt_bitflip = lambda path, n=256, seed=3: open(path, "ab").write(b"X")
sys.modules.setdefault("mlx_cache_tests", _mt)
import ablation as A  # noqa: E402


class _S:
    def __init__(self, sid):
        self.sid, self.tokens, self.cache, self.file, self.state_bytes, self.ver, self.fver = sid, [], None, None, 0, 0, None


class _Err(Exception):
    def __init__(self, k):
        self.kind = k


class FakeStore:
    MB_PER_TOKEN = 0.055

    def __init__(self, work, verify):
        self.s, self.ops, self.bytes_written, self.verify, self.work = {}, [], 0, verify, work
        os.makedirs(work, exist_ok=True)

    def session(self, sid):
        return self.s.setdefault(sid, _S(sid))

    def resident(self, sid):
        return sid in self.s and self.s[sid].cache is not None

    def resident_bytes(self):
        return sum(x.state_bytes for x in self.s.values() if x.cache is not None)

    def _set(self, x):
        x.cache = 1
        x.state_bytes = int(self.MB_PER_TOKEN * len(x.tokens) * 2**20)

    def extend(self, sid, ids):
        x = self.session(sid); x.tokens += ids; x.ver += 1; self._set(x); self.ops.append({"op": "extend", "s": 0.1})

    def recompute(self, sid):
        self._set(self.s[sid]); self.ops.append({"op": "recompute", "s": 1.0})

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
        if self.verify and os.path.getsize(x.file) != 1:
            raise _Err("corrupt")
        self._set(x); self.ops.append({"op": "restore", "s": 0.03})

    def evict(self, sid):
        x = self.s[sid]; x.cache = None
        if x.file and os.path.exists(x.file):
            os.remove(x.file)
        x.file = x.fver = None


class _Tok:
    def encode(self, t):
        return [hash(w) % 1000 for w in t.split()]


def _trace(n=30, n_s=6):
    reqs = [{"rid": i, "sid": i % n_s, "arr": 20.0 * i, "inp": 2048} for i in range(n)]
    return {"device": "test:0", "requests": reqs}


def _run(pol, tmp_path, **opt):
    models = {"labels": {"y300": {"models": {"rf": {"kind": "base", "p": 0.9}}}}}
    costm = {"recompute": {"a": 0.0, "b": 0.001}, "restore": {"a": 0.01, "b": 0.0}}
    st = FakeStore(str(tmp_path / pol), pol == "PRR")
    o = {"chain_budget_left_gb": 99, "inj_flip": 0.3, "inj_delete": 0.2, **opt}
    r = A.Run(st, _Tok(), _trace(), pol, models, costm, o, lambda seed, n: " ".join(str(seed + i) for i in range(n)))
    t = r.run()
    return r, r.summary(t)


def test_policies_respect_budget_and_recovery(tmp_path):
    out = {p: _run(p, tmp_path) for p in A.POLICIES}
    assert out["LRU"][1]["file_bytes_written"] == 0
    assert out["PRR"][1]["failed"] == 0 and out["PRR"][1]["tainted_outputs"] == 0
    assert out["PRR"][1]["kinds"].get("recovered", 0) > 0
    bad = out["REACT"][1]
    assert bad["failed"] + bad["tainted_outputs"] > 0          # unverified restores do hit injected failures
    for p, (r, s) in out.items():
        for (t, mb, bud) in r.mem_trace:
            assert mb <= bud + 1e-6                               # post-service enforcement
        assert s["n"] == 30


def test_injection_is_deterministic():
    a = [A.inject("d", s, w, 0.1, 0.05) for s in range(20) for w in range(1, 4)]
    b = [A.inject("d", s, w, 0.1, 0.05) for s in range(20) for w in range(1, 4)]
    assert a == b and "flip" in a


def test_prediction_low_p_evicts(tmp_path):
    models = {"labels": {"y300": {"models": {"rf": {"kind": "base", "p": 0.0}}}}}
    costm = {"recompute": {"a": 0.0, "b": 0.001}, "restore": {"a": 0.01, "b": 0.0}}
    st = FakeStore(str(tmp_path / "p0"), True)
    r = A.Run(st, _Tok(), _trace(), "PRR", models, costm, {"chain_budget_left_gb": 99},
              lambda seed, n: " ".join(str(seed + i) for i in range(n)))
    s = r.summary(r.run())
    assert s["file_bytes_written"] == 0 and s["evictions"] > 0     # p = 0: never worth writing


def test_prefix_len_cap():
    assert A.prefix_len(100) == 512 and A.prefix_len(1_000_000) == A.PREFIX_CAP == 1024
