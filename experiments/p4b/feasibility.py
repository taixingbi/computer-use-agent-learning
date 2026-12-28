"""P4-B design-time feasibility: request counts, wall-clock time and the frozen P2-G estimator's predicted cache residency
for every candidate cell. No LLM requests are made; this only replays synthetic token sequences through the estimator.

  python experiments/p4b/feasibility.py            # writes results/p4b/feasibility.json
"""
from __future__ import annotations

import json
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
from adaptive_memory.runtime.cache_state import CHUNK, RecordLRUEstimator, key_hex  # noqa: E402

P2G = json.loads((ROOT / "results/p2g/frozen_model.json").read_text())["estimator"]
LENGTHS = [2048, 4096, 8192]
SESSIONS = [1, 2, 4, 8]
PATTERNS = ["SEQ", "RR", "BURST", "ZIPF"]
EXPLORATORY_N = [16]                        # beyond the required levels: where the estimator predicts contention
K = 4                                       # visits per session (ZIPF: N*K requests in total)
K_ISO = 8                                   # isolated-session baseline: one session, 8 visits
SUFFIX = 128                                # unique per-turn question tokens at the end of each prompt
SENTINEL_TOKENS, WARMUP_TOKENS = 2048, 200
STREAM_EVERY = 4                            # every 4th session request is streamed (E2E outcome), max_tokens 64
BLOCK_ACTIVE_S, GAP_S = 50.0, 60.0
SESSION_CAP_S, SESSION_OVERHEAD_S = 45 * 60, 7 * 60   # load, cool-start gate >= 120 s, idle baselines, restore
WINDOW_S, OVERHEAD_S = 1.05, 0.25           # P4-A per-request resource window; client overhead
# time model (P4-A W1, cool machine): cold prefill 0.13 s + 0.524 s per 1K uncached tokens; restore ~0.2 s + 0.03 s/1K
TPOT_S, STREAM_TOKENS = 0.0333, 64


def ttft(cached, uncached):
    return 0.13 + 0.524 * uncached / 1000 + (0.2 + 0.03 * cached / 1000 if cached else 0.0)


class Tok:
    def __init__(self, seed):
        self.r = random.Random(seed)

    def ids(self, n):
        return [self.r.randrange(1000, 250000) for _ in range(n)]


def pattern(name, n, k=K, seed=7):
    if name == "SEQ":
        return [s for s in range(n) for _ in range(k)]
    if name == "RR":
        return [s for _ in range(k) for s in range(n)]
    if name == "BURST":                       # runs of 2 turns per session, sessions in order, repeated
        return [s for _ in range(k // 2) for s in range(n) for _ in range(2)]
    if name == "ZIPF":                        # popularity 1/(rank), seeded draw, N*K requests
        r = random.Random(seed + n)
        w = [1 / (i + 1) for i in range(n)]
        return r.choices(range(n), weights=w, k=n * k)
    raise ValueError(name)


def cell_requests(L, n, pat, tok):
    """Session prompts: unique prefix of L - SUFFIX tokens per session, unique SUFFIX tokens per turn."""
    prefix = {s: tok.ids(L - SUFFIX) for s in range(n)}
    seq = pattern(pat, n) if n > 1 else [0] * K_ISO
    out, seen = [], set()
    for i, s in enumerate(seq):
        ids = prefix[s] + tok.ids(SUFFIX)
        out.append({"session": s, "ids": ids, "revisit": s in seen, "stream": (i % STREAM_EVERY) == STREAM_EVERY - 1,
                    "expected_reusable": ((L - SUFFIX) // CHUNK) * CHUNK if s in seen else 0})
        seen.add(s)
    return out


def simulate(cells, seed=1):
    """Replay cells in order through one estimator (cache persists across cells within an experiment session),
    with a warm-up (<256 tokens, no cached chunks) and a cold 2K sentinel at the start of each 50 s block."""
    tok = Tok(seed)
    est = RecordLRUEstimator(kv_mib=P2G["kv_mib"], rot_mib=P2G["rot_mib"], budget_mib=P2G["budget_mib"],
                             window_chunks=P2G["window_chunks"])
    t_block, n_blocks, active = 0.0, 0, 0.0
    written = {"mib": 0.0}
    rec_mib = P2G["kv_mib"] + P2G["rot_mib"]
    res = []

    def send(ids, stream=False):
        nonlocal t_block, n_blocks, active
        if t_block == 0.0 or t_block >= BLOCK_ACTIVE_S:   # new block: warm-up + sentinel first
            n_blocks += 1
            t_block = 0.0
            for extra in (tok.ids(WARMUP_TOKENS), tok.ids(SENTINEL_TOKENS)):
                k = key_hex(extra); written["mib"] += (len(k) - est.predict_keys(k) // CHUNK) * rec_mib; est.observe_keys(k)
                dt = ttft(0, len(extra)) + WINDOW_S + OVERHEAD_S
                t_block += dt; active += dt
        k = key_hex(ids)
        c = est.predict_keys(k); written["mib"] += (len(k) - c // CHUNK) * rec_mib; est.observe_keys(k)
        dt = ttft(c, len(ids) - c) + (TPOT_S * STREAM_TOKENS if stream else 0) + WINDOW_S + OVERHEAD_S
        t_block += dt; active += dt
        return c, ttft(c, len(ids) - c)

    for (L, n, pat) in cells:
        rr = cell_requests(L, n, pat, tok)
        for r in rr:
            c, t = send(r["ids"], r["stream"])
            res.append({"L": L, "N": n, "pat": pat, "revisit": r["revisit"], "cached": c,
                        "expected": r["expected_reusable"], "ttft": t, "stream": r["stream"]})
    wall = active + max(0, n_blocks - 1) * GAP_S
    return res, {"n_blocks": n_blocks, "active_s": active, "wall_s": wall, "ssd_written_gib": written["mib"] / 1024}


def summarise(res, cells):
    out = []
    for (L, n, pat) in cells:
        v = [r for r in res if (r["L"], r["N"], r["pat"]) == (L, n, pat)]
        rv = [r for r in v if r["revisit"]]
        resid = sum(r["cached"] for r in rv) / sum(r["expected"] for r in rv) if rv else None
        out.append({"L": L, "N": n, "pat": pat, "requests": len(v), "revisits": len(rv),
                    "pred_residency": resid, "pred_full_hit_frac": (sum(r["cached"] >= r["expected"] for r in rv) / len(rv)) if rv else None,
                    "pred_revisit_ttft_gm": (lambda xs: __import__("math").exp(sum(map(__import__("math").log, xs)) / len(xs)))([r["ttft"] for r in rv]) if rv else None})
    return out


def design(lengths, ns, pats, include_baseline=True):
    cells = []
    for L in lengths:
        if include_baseline:
            cells.append((L, 1, "ISO"))
        for n in ns:
            for p in pats:
                cells.append((L, n, p))
    return cells


def evaluate(name, cells, reps=2):
    """Each repetition in its own order (rep 2 = reverse of rep 1); estimator state carries over within a repetition
    as it would within an experiment session; the time totals add the per-session overhead."""
    rng = random.Random(11)
    order = cells[:]; rng.shuffle(order)
    allres, wall, active, blocks, ssd = [], 0.0, 0.0, 0, 0.0
    for rep in range(reps):
        o = order if rep % 2 == 0 else order[::-1]
        res, t = simulate(o, seed=100 + rep)
        allres += res; wall += t["wall_s"]; active += t["active_s"]; blocks += t["n_blocks"]; ssd += t["ssd_written_gib"]
    n_sessions = -(-wall // (SESSION_CAP_S - SESSION_OVERHEAD_S))
    return {"name": name, "cells": len(cells), "reps": reps, "requests": len(allres) + 2 * blocks,
            "session_requests": len(allres), "blocks": blocks, "active_min": active / 60, "measure_wall_min": wall / 60,
            "experiment_sessions_needed": int(n_sessions), "ssd_written_gib_est": ssd,
            "total_wall_min_incl_overhead": (wall + n_sessions * SESSION_OVERHEAD_S) / 60,
            "cells_pred": summarise(allres, [c for c in cells])}


def main():
    full = evaluate("full_required", design(LENGTHS, [2, 4, 8], PATTERNS))
    primary = evaluate("primary", design(LENGTHS, [2, 4, 8], ["RR", "ZIPF"]))
    explore = evaluate("exploratory", design([4096, 8192], [2, 4, 8], ["SEQ", "BURST"], include_baseline=False)
                       + [(L, n, "RR") for L in (4096, 8192) for n in (6, 16)])
    out = {"assumptions": {"K": K, "suffix": SUFFIX, "sentinel_tokens": SENTINEL_TOKENS, "warmup_tokens": WARMUP_TOKENS, "K_iso": K_ISO,
                           "block_active_s": BLOCK_ACTIVE_S, "gap_s": GAP_S, "session_cap_min": SESSION_CAP_S / 60,
                           "session_overhead_min": SESSION_OVERHEAD_S / 60, "p2g": P2G, "stream_every": STREAM_EVERY},
           "designs": [full, primary, explore]}
    p = ROOT / "results" / "p4b"; p.mkdir(parents=True, exist_ok=True)
    (p / "feasibility.json").write_text(json.dumps(out, indent=1))
    for d in out["designs"]:
        print(d["name"], {k: (round(v, 1) if isinstance(v, float) else v) for k, v in d.items() if k != "cells_pred"})
        for c in d["cells_pred"]:
            if c["revisits"]:
                print(f"   L={c['L']:5d} N={c['N']:2d} {c['pat']:5s} req={c['requests']:3d} rev={c['revisits']:3d} "
                      f"resid={c['pred_residency']:.3f} fullhit={c['pred_full_hit_frac']:.2f} ttft={c['pred_revisit_ttft_gm']:.2f}")


if __name__ == "__main__":
    main()
