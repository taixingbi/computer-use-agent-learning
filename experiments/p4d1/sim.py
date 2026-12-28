"""P4-D1 simulation store and shared run metrics. Pure Python (venv and MLX engine Python).

SimStore implements the controller's store interface with MODELED durations from the frozen P4-D0 Phase C cost
fit; nothing here is a measurement. Metrics (summary) are shared by simulated and measured runs.
"""
from __future__ import annotations

import os
import statistics

import controller as Ctl

MB_PER_TOKEN = 56.0 / 1024           # P4-D0 Phase C: 56.0 MB state at 1,024 tokens, 112.0 MB at 2,048
EXTEND_S = 0.155                     # P4-D0 Phase D: median measured revisit-hit service (96-token extend)
UNVERIFIED_RESTORE_FACTOR = 0.36     # P4-D0 Phase C: unverified / verified cold restore at 2K (21.4 / 60.6 ms)
WRITE_FIT = {"a": 0.0503, "b": 0.0000197}   # P4-D0 Phase C offload write+fsync+sha: 70 / 103 / 121 ms at 1K/2K/4K (least squares)
COLD_FIRST_EXTRA = 0.0


class _S:
    __slots__ = ("sid", "tokens", "cache", "file", "fver", "ver", "state_bytes", "damage", "persisted")

    def __init__(self, sid):
        self.sid, self.tokens, self.cache, self.file, self.fver, self.ver = sid, [], None, None, None, 0
        self.state_bytes, self.damage, self.persisted = 0, None, 0


class SimStore:
    measured = False

    def __init__(self, costm, incremental=False, delta_mb_per_token=None, base_mb_fixed=0.0):
        self.c, self.incremental = costm, incremental
        self.delta_mb_per_token = delta_mb_per_token or MB_PER_TOKEN
        self.s, self.bytes_written, self.verify, self.ops = {}, 0, False, []

    def session(self, sid):
        return self.s.setdefault(sid, _S(sid))

    def resident(self, sid):
        return sid in self.s and self.s[sid].cache is not None

    def has_file(self, sid):
        return sid in self.s and self.s[sid].file is not None

    def resident_bytes(self):
        return sum(x.state_bytes for x in self.s.values() if x.cache is not None)

    def _set(self, x):
        x.cache = 1
        x.state_bytes = int(MB_PER_TOKEN * len(x.tokens) * Ctl.MiB)

    def bytes_to_persist(self, sid):
        x = self.s[sid]
        if x.file is not None and x.fver == x.ver:
            return 0
        if self.incremental and x.file is not None:
            return int(self.delta_mb_per_token * (len(x.tokens) - x.persisted) * Ctl.MiB)
        return x.state_bytes

    def extend(self, sid, ids):
        x = self.session(sid)
        first = not x.tokens
        x.tokens = x.tokens + list(ids); x.ver += 1; self._set(x)
        d = Ctl.cost(self.c["recompute"], len(ids)) if first else EXTEND_S * len(ids) / Ctl.TURN_TOKENS
        self.ops.append(("extend", d)); return d

    def recompute(self, sid):
        x = self.s[sid]; self._set(x)
        d = Ctl.cost(self.c["recompute"], len(x.tokens)); self.ops.append(("recompute", d)); return d

    def offload(self, sid):
        x = self.s[sid]
        nbytes = self.bytes_to_persist(sid)
        d = 0.0
        if nbytes:
            if self.incremental and x.file is not None:
                d = 0.005 + nbytes / 2e9
            else:
                d = Ctl.cost(WRITE_FIT, len(x.tokens)); x.damage = None
            x.file, x.fver, x.persisted = "sim", x.ver, len(x.tokens)
            self.bytes_written += nbytes
        x.cache = None
        self.ops.append(("offload", d)); return nbytes, d

    def damage(self, sid, kind, seed):
        self.s[sid].damage = kind

    def restore(self, sid):
        x = self.s[sid]
        L = len(x.tokens)
        d = Ctl.cost(self.c["restore"], L) * (1.0 if self.verify else UNVERIFIED_RESTORE_FACTOR)
        if x.damage == "delete":
            return False, 0.001, {"error": "missing"}
        if x.damage == "flip" and self.verify:
            return False, d, {"error": "corrupt"}
        self._set(x)
        self.ops.append(("restore", d)); return True, d, {}

    def forget_file(self, sid):
        x = self.s[sid]; x.file = x.fver = None; x.damage = None; x.persisted = 0

    def evict(self, sid):
        x = self.s[sid]; x.cache = None
        self.forget_file(sid)
        self.ops.append(("evict", 0.0)); return 0.0


def ideal_ttft(rec, costm):
    """Policy-independent reference: a cold first turn costs its prefill; a revisit costs a resident hit."""
    if rec["history"] == 0:
        return Ctl.cost(costm["recompute"], rec.get("first_tokens", 1024))
    return EXTEND_S


def pct(v, q):
    v = sorted(v)
    return v[min(len(v) - 1, int(q * len(v)))] if v else float("nan")


def summary(run, t_end, costm):
    recs = run.recs
    ok = [r for r in recs if not r["failed"]]
    tt = [r["ttft_s"] for r in ok]
    for r in recs:
        r["slowdown"] = r["ttft_s"] / max(1e-6, ideal_ttft(r, costm))
    by_s = {}
    for r in ok:
        by_s.setdefault(r["sid"], []).append(r["slowdown"])
    means = [statistics.mean(v) for v in by_s.values()]
    jain = (sum(means) ** 2) / (len(means) * sum(m * m for m in means)) if means else float("nan")
    revisit_t = {}
    for r in recs:
        revisit_t.setdefault(r["sid"], []).append(r["arr"])
    rv = [r for r in recs if r["history"] > 0]
    mean_mb, prev = 0.0, 0.0
    over = 0.0
    for (t, mb, b) in run.mem_trace:
        mean_mb += mb * (t - prev); over += max(0.0, mb - b) * (t - prev); prev = t
    cs = sorted(run.ctrl_s)
    kinds = {}
    for r in recs:
        kinds[r["kind"]] = kinds.get(r["kind"], 0) + 1
    written = [o for o in run.offload_log if o["wrote"]]
    op_s = {}
    for name, d in run.st.ops:
        op_s[name] = op_s.get(name, 0.0) + d
    return {
        "n": len(recs), "failed": sum(r["failed"] for r in recs), "tainted_outputs": sum(r["tainted"] for r in recs),
        "p50_ttft_s": pct(tt, 0.5), "p95_ttft_s": pct(tt, 0.95), "mean_ttft_s": statistics.mean(tt) if tt else float("nan"),
        "sum_ttft_s": sum(r["ttft_s"] for r in recs), "revisits": len(rv),
        "revisit_mean_ttft_s": statistics.mean([r["ttft_s"] for r in rv if not r["failed"]]) if rv else float("nan"),
        "missed_reuse": sum(1 for r in rv if r["kind"] in ("miss_recompute", "recovered", "failed_rebuilt")),
        "reuse_rate": sum(1 for r in rv if r["kind"] in ("hit_keep", "hit_restore", "partial_recovered")) / max(1, len(rv)),
        "max_wait_s": max(r["wait_s"] for r in recs), "kinds": kinds,
        "recomputed_tokens": sum(r["recomputed_tokens"] for r in recs),
        "bytes_written": run.st.bytes_written, "offload_writes": len(written),
        "unused_offload_bytes": sum(o["wrote"] for o in written if not o["restored"]),
        "unused_offload_writes": sum(1 for o in written if not o["restored"]),
        "evictions": len(run.evict_log),
        "evict_then_revisit": sum(1 for e in run.evict_log if any(e["t"] < a <= e["t"] + Ctl.RETENTION_S for a in revisit_t.get(e["sid"], []))),
        "mean_resident_mb": mean_mb / max(1e-9, t_end), "peak_resident_mb": max((m for _, m, _ in run.mem_trace), default=0.0),
        "over_budget_mb_s": over, "deferred_steps": run.deferred_steps,
        "jain_slowdown": jain, "worst_session_mean_slowdown": max(means) if means else float("nan"),
        "p95_slowdown": pct([r["slowdown"] for r in ok], 0.95),
        "restore_s": op_s.get("restore", 0.0), "recompute_s": op_s.get("recompute", 0.0),
        "offload_s": op_s.get("offload", 0.0),
        "ctrl_p50_ms": pct(cs, 0.5) * 1e3, "ctrl_p99_ms": pct(cs, 0.99) * 1e3, "virtual_end_s": t_end}


def net_cost(s, lam):
    """Frozen objective: total TTFT seconds + lambda * GB written (failed requests count their recovery-free
    rebuild time via the virtual clock; they are also counted separately)."""
    return s["sum_ttft_s"] + lam * s["bytes_written"] / Ctl.GB
