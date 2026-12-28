"""P4-D6 shared environment (docs/P4D6_PROTOCOL.md): the Qwen3-VL-8B replication of P4-D4 / P4-D5.

P4-D6 reuses the P4-D5 / P4-D4 modules WITHOUT editing them (their frozen hashes back D20 / D21). Every difference
of protocol section 2 is applied at run time, from here:
  D1  model path            OC.MODEL_DIR -> Qwen3-VL-8B (read only)
  D2  KV estimator          kv_mb_est(L) = a + b * L from results/p4d6/model_params.json (frozen Phase A fit)
  D7  recompute version     Store6.recompute bumps the state version (the P4-D5 Amendment 2 instrument defect)
  D5  safety projection     projected_ok(): headroom - (predicted KV growth + T2k) >= 4,096 + 512 MiB
  D12 SSD-write hard cap    write_cap_hit(): device bytes since session start against the cap the wrapper passes
Call patch() BEFORE any module resolves OC.MODEL_DIR (it is read inside main()).
"""
from __future__ import annotations

import json
import math
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "p4d5"))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "p4d4"))

MODEL_DIR = os.path.expanduser("~/.lmstudio/models/lmstudio-community/Qwen3-VL-8B-Instruct-MLX-4bit")
PARAMS_PATH = os.path.join(ROOT, "results", "p4d6", "model_params.json")
GUARD_MB, MARGIN_EXTRA_MB = 4096.0, 512.0
MiB = 1024 * 1024


def params():
    """Frozen Phase A parameters (protocol D2, D3): kv_a_mb, kv_b_kib, t2k_mb, h0_mb, b_h_mb, off_h_runs, batched_ok."""
    return json.load(open(PARAMS_PATH))


def fit_params(audit):
    """The frozen D2 / D3 rules applied to a Phase A audit record (pure; unit-tested).
    D2: least squares a + b*L over L in {512, 1K, 2K, 4K} on KV allocated after the first decoded token; b rounded UP to
        whole KiB per token, a rounded UP to whole MiB.
    D3: B_H = max(512, 256 * floor((H0 - T2k - 512 - 2048 - 4096) / 256)) MiB."""
    rows = [r for r in audit["kv_vs_length"] if not r.get("skipped") and r["L"] in (512, 1024, 2048, 4096)]
    xs = [r["L"] for r in rows]
    ys = [r["kv_alloc_after_1_decode_mb"] for r in rows]
    n = len(xs)
    mx_, my = sum(xs) / n, sum(ys) / n
    b = sum((x - mx_) * (y - my) for x, y in zip(xs, ys)) / sum((x - mx_) ** 2 for x in xs)
    a = my - b * mx_
    b_kib = math.ceil(b * 1024 - 1e-9)
    a_mb = max(0, math.ceil(a - 1e-9))
    t2k = audit["t2k_mb"]
    h0 = audit["after_load"]["headroom_mb"]
    bh = max(512, 256 * math.floor((h0 - t2k - 512 - 2048 - 4096) / 256))
    return {"kv_a_mb": a_mb, "kv_b_kib": b_kib, "fit_raw": {"a_mb": a, "b_mb_per_token": b, "points": list(zip(xs, ys))},
            "t2k_mb": t2k, "h0_mb": h0, "b_h_mb": bh, "off_h_runs": bh > 512,
            "batched_ok": bool(audit.get("batched_ok"))}


def kv_mb_est(L, p=None):
    p = p or params()
    return p["kv_a_mb"] + L * p["kv_b_kib"] / 1024.0


def projected_ok(headroom_mb, growth_mb, t2k_mb):
    """D5: a request runs only if headroom - (predicted KV growth + T2k) >= 4,096 + 512 MiB."""
    return headroom_mb - (max(0.0, growth_mb) + t2k_mb) >= GUARD_MB + MARGIN_EXTRA_MB


def device_write_bytes():
    out = subprocess.run(["ioreg", "-c", "IOBlockStorageDriver", "-r", "-k", "Statistics", "-d", "1"],
                         capture_output=True, text=True).stdout
    tot = 0
    for part in out.split('"Bytes (Write)"=')[1:]:
        num = ""
        for ch in part:
            if ch.isdigit():
                num += ch
            else:
                break
        tot += int(num or 0)
    return tot


class WriteCap:
    """D12 hard cap inside a session: the wrapper passes P4D6_WRITE_ALLOW_BYTES = (hard limit - margin - ledger)."""

    def __init__(self):
        self.allow = float(os.environ.get("P4D6_WRITE_ALLOW_BYTES", "inf"))
        self.d0 = device_write_bytes()

    def used(self):
        return device_write_bytes() - self.d0

    def hit(self):
        return self.used() >= self.allow


def patch():
    """Point the reused modules at Qwen3-VL-8B and install Store6. Returns (common5 module, offload_cost module)."""
    import common5 as C5
    import offload_cost as OC
    OC.MODEL_DIR = MODEL_DIR
    C5.Store5 = make_store6(C5)
    add_make_cache()
    return C5, OC


def add_make_cache():
    """Qwen3-VL's LanguageModel has no make_cache(); mlx_vlm's own make_prompt_cache() then builds one plain KVCache
    per layer. The reused stores call lm.make_cache(), so the same default is attached to the class (no other change;
    recorded in P4-D6 Amendment 1)."""
    try:
        import mlx_vlm.models.cache as MC
        import mlx_vlm.models.qwen3_vl.language as QL
    except Exception:  # noqa: BLE001  (not in the engine Python: unit tests)
        return False
    if not hasattr(QL.LanguageModel, "make_cache"):
        QL.LanguageModel.make_cache = lambda self: [MC.KVCache() for _ in range(len(self.layers))]
    return True


def make_store6(C5):
    base = C5.Store5
    if getattr(base, "_p4d6", False):
        return base

    class Store6(base):
        """Store5 + D7: a recomputed state is a different computation, so it gets a new version."""
        _p4d6 = True

        def recompute(self, sid):
            d = super().recompute(sid)
            self.s[sid].version += 1
            return d

    return Store6
