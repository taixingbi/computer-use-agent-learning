"""P4-B-V design: cells, request orders and frozen candidate predictions (docs/P4BV_PROTOCOL.md).

Two fixed candidates, never tuned on P4-B-V data:
  A: the frozen P2-G record-LRU estimator, budget 1,600 MiB (results/p2g/frozen_model.json);
  B: the same estimator code and sizes with budget 1,792 MiB (the runtime-reported disk-store cap).
Scored predictions are the frozen code replayed on the actual request sequence of each cell run (after a cache
reset). The planned predictions below (simulated sequences with real prompt lengths) are frozen for the design and
reported next to the scored ones.
"""
from __future__ import annotations

import hashlib
import importlib.util
import inspect
import json
import random
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / "src"))
from adaptive_memory.runtime import cache_state  # noqa: E402
from adaptive_memory.runtime.cache_state import RecordLRUEstimator, key_hex  # noqa: E402


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec); sys.modules[name] = m; spec.loader.exec_module(m); return m


FEAS = _load("p4bv_feas", ROOT / "experiments/p4b/feasibility.py")

P2G = json.loads((ROOT / "results/p2g/frozen_model.json").read_text())["estimator"]
MODELS = {"A": {"kv_mib": P2G["kv_mib"], "rot_mib": P2G["rot_mib"], "budget_mib": P2G["budget_mib"], "window_chunks": P2G["window_chunks"]},
          "B": {"kv_mib": P2G["kv_mib"], "rot_mib": P2G["rot_mib"], "budget_mib": 1792.0, "window_chunks": P2G["window_chunks"]}}
assert MODELS["A"]["budget_mib"] == 1600.0

K = 4                       # visits per session
SUFFIX = 128                # unique per-turn tokens
TEMPLATE = 5                # chat-template tokens of a rendered prompt (observed 4096 -> 4101)
SENTINEL = 2048
BLOCK_ACTIVE_S = 50
OVERHEAD_S = 1.15           # client window + sampling per request (P4-B observed)
ZIPF_SEED0 = 4100           # fresh ZIPF orders (P4-B used seed 7 + N); rep r uses ZIPF_SEED0 + 10 * r + N
PLAN_SEED = 2024


def estimator(m):
    return RecordLRUEstimator(**MODELS[m])


def seq(n, pat, rep):
    if pat == "RR":
        return [s for _ in range(K) for s in range(n)]
    if pat == "ZIPF":
        r = random.Random(ZIPF_SEED0 + 10 * rep + n)
        return r.choices(range(n), weights=[1 / (i + 1) for i in range(n)], k=n * K)
    if pat == "ISO":
        return [0] * 8
    raise ValueError(pat)


def simulate_run(L, n, pat, rep, model, seed=0):
    """One cell run after a cache reset: block warm-up (no chunks), session requests, end-of-block sentinel."""
    tok = FEAS.Tok(seed + 17 * rep + n)
    est = estimator(model)
    prefix = {s: tok.ids(L - SUFFIX) for s in range(n)}
    t_block, out, seen = 0.0, [], set()

    def send(ids):
        k = key_hex(ids)
        c = est.predict_keys(k); est.observe_keys(k)
        return c, FEAS.ttft(c, len(ids) - c) + OVERHEAD_S
    for s in seq(n, pat, rep):
        if t_block >= BLOCK_ACTIVE_S:
            _, dt = send(tok.ids(SENTINEL + TEMPLATE)); t_block = 0.0
        ids = prefix[s] + tok.ids(SUFFIX + TEMPLATE)
        c, dt = send(ids)
        t_block += dt
        out.append({"session": s, "revisit": s in seen, "cached": c, "expected": ((L - SUFFIX) // 256) * 256 if s in seen else 0, "dt": dt})
        seen.add(s)
    send(tok.ids(SENTINEL + TEMPLATE))
    rv = [r for r in out if r["revisit"]]
    return {"R": sum(r["cached"] for r in rv) / sum(r["expected"] for r in rv) if rv else None,
            "active_s": sum(r["dt"] for r in out), "n": len(out)}


def code_hash():
    src = inspect.getsource(cache_state.RecordLRUEstimator) + inspect.getsource(cache_state.key_hex)
    return hashlib.sha256(src.encode()).hexdigest()[:16]


# ------------------------------------------------------------------ validation plan (fixed before any P4-B-V data)
GRID = [(L, n, p) for L in (4096, 8192) for n in (4, 6, 8) for p in ("RR", "ZIPF")]
BOUNDARY = [(4096, 9, "RR"), (8192, 5, "RR")]
INFORMATIVE = {(4096, 8, "RR"), (4096, 9, "RR"), (8192, 4, "RR"), (8192, 5, "RR"), (8192, 6, "ZIPF"), (8192, 8, "ZIPF")}
ISO = [(4096, 1, "ISO"), (8192, 1, "ISO")]
N_SESSIONS = 5
SESSION_BUDGET_S = 34 * 60          # measurement time per experiment session (cool start ~6 min; hard cap 45 min)
RESET_GAP_S = 20 + 60 + 4           # reload + idle gap + verification, before every run
GAP_S = 60


def reps(cell):
    return 3 if (cell in INFORMATIVE or cell in BOUNDARY) else 2


def tag(cell):
    L, n, p = cell
    return f"L{L // 1024}K-N{n}-{p}"


def est_run_s(cell, rep):
    L, n, p = cell
    act = simulate_run(L, n, p, rep, "B")["active_s"] if p != "ISO" else 8 * (FEAS.ttft(L - 256, 256) + OVERHEAD_S) + FEAS.ttft(0, L)
    blocks = int(act // BLOCK_ACTIVE_S) + 1
    return RESET_GAP_S + act + (blocks - 1) * GAP_S + blocks * 3.0


def plan():
    """Rep 1 in a seeded random order, rep 2 in the reverse of it, rep 3 (informative cells) in a new seeded order;
    concatenated and packed into experiment sessions by estimated time; one ISO 4K and one ISO 8K per session."""
    rng = random.Random(PLAN_SEED)
    cells = GRID + BOUNDARY
    r1 = cells[:]; rng.shuffle(r1)
    r2 = r1[::-1]
    r3 = [c for c in cells if reps(c) == 3]; rng.shuffle(r3)
    runs = [(c, 1) for c in r1] + [(c, 2) for c in r2] + [(c, 3) for c in r3]
    total = sum(est_run_s(c, r) for c, r in runs)
    target = total / N_SESSIONS
    sessions, cur, t = [], [], 0.0
    for c, r in runs:
        d = est_run_s(c, r)
        if cur and t + d > target * 1.08 and len(sessions) < N_SESSIONS - 1:
            sessions.append(cur); cur, t = [], 0.0
        cur.append((c, r)); t += d
    sessions.append(cur)
    out = []
    for k, sess in enumerate(sessions, 1):
        iso = [(ISO[(k - 1) % 2], k), (ISO[k % 2], k)]           # ISO order alternates across sessions
        sess = [iso[0]] + sess[: len(sess) // 2] + [iso[1]] + sess[len(sess) // 2:]
        out.append([{"cell": list(c), "tag": tag(c), "rep": r, "est_s": est_run_s(c, r)} for c, r in sess])
    for s_ in out:
        if sum(x["est_s"] for x in s_) > SESSION_BUDGET_S:
            raise ValueError("a session exceeds the measurement budget")
    return out


def frozen_predictions():
    pl = plan()
    pred = {}
    for s_ in pl:
        for x in s_:
            L, n, p = x["cell"]
            if p == "ISO":
                continue
            pred[f'{x["tag"]}|r{x["rep"]}'] = {m: simulate_run(L, n, p, x["rep"], m)["R"] for m in "AB"}
    return {"models": MODELS, "estimator_code_sha256_16": code_hash(), "plan_seed": PLAN_SEED, "zipf_seed0": ZIPF_SEED0,
            "template_tokens": TEMPLATE, "plan": pl, "planned_R": pred,
            "note": "Scored predictions are this frozen code replayed on the actual request sequence of each run; "
                    "planned_R is the design-time prediction for the same cell and rep (simulated tokens, real lengths)."}


if __name__ == "__main__" and len(sys.argv) > 1 and sys.argv[1] == "freeze":
    fp = frozen_predictions()
    out = ROOT / "results/p4bv"; out.mkdir(parents=True, exist_ok=True)
    (out / "frozen_predictions.json").write_text(json.dumps(fp, indent=1))
    for k, s_ in enumerate(fp["plan"], 1):
        print(f"session {k}: {len(s_)} runs, est {sum(x['est_s'] for x in s_) / 60:.1f} min:", " ".join(f'{x["tag"]}/r{x["rep"]}' for x in s_))
    for k, v in fp["planned_R"].items():
        if v["A"] != v["B"] or min(v.values()) < 0.95:
            print("  ", k, {m: round(x, 3) for m, x in v.items()})
    sys.exit(0)

if __name__ == "__main__":
    for L in (4096, 8192):
        for pat in ("RR", "ZIPF"):
            for n in (4, 5, 6, 7, 8):
                a = [simulate_run(L, n, pat, r, "A")["R"] for r in (1, 2)]
                b = [simulate_run(L, n, pat, r, "B")["R"] for r in (1, 2)]
                print(L, pat, n, "A", [round(x, 3) for x in a], "B", [round(x, 3) for x in b], f"{simulate_run(L, n, pat, 1, 'A')['active_s']:.0f}s")
