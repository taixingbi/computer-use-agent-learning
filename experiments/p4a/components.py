"""P4-A component scaling probe (no LLM): memory and latency cost of the in-process components at several sizes.

  python experiments/p4a/components.py [--out results/p4a/dev/components.json] [--smoke]

Each (component, size) runs in its own fresh subprocess, so footprint deltas are not mixed:
  * faiss: IndexFlatIP(768) with N random unit float32 vectors (the P3-K document index type). Footprint delta after
    add, analytic bytes N x 768 x 4, search latency (k = 20, 100 queries), footprint after the index is deleted.
  * ltm:   SQLite LifecycleStore with N facts (distinct slots) for one user. Build time, file bytes, footprint delta,
    read latency of all live facts (what Sources.memory() does) and cosine-rank latency over N precomputed vectors
    (Sources.rank without the embedding call).
Random vectors are used because only size matters here; retrieval quality is not measured.
"""
from __future__ import annotations

import argparse
import gc
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
DIM = 768


def fp():
    from adaptive_memory.runtime import resource_monitor as R
    return R.proc_mem(os.getpid())["footprint_mb"]


def pct(v, q):
    v = sorted(v)
    return v[min(len(v) - 1, int(q * (len(v) - 1) + 0.5))]


def child_faiss(n: int) -> dict:
    import faiss
    import numpy as np
    rng = np.random.default_rng(7)
    idx = faiss.IndexFlatIP(DIM)
    gc.collect()
    f0 = fp()
    add_s = 0.0
    for i in range(0, n, 1000):                  # batches: no full-size temporary array inflates the footprint
        X = rng.standard_normal((min(1000, n - i), DIM), dtype=np.float32)
        X /= np.linalg.norm(X, axis=1, keepdims=True)
        t0 = time.perf_counter(); idx.add(X); add_s += time.perf_counter() - t0
    del X; gc.collect()
    f1 = fp()
    f_vec = f0
    Q = rng.standard_normal((100, DIM), dtype=np.float32)
    Q /= np.linalg.norm(Q, axis=1, keepdims=True)
    lat = []
    for q in Q:
        t0 = time.perf_counter(); idx.search(q[None, :], 20); lat.append((time.perf_counter() - t0) * 1e3)
    keep = os.environ.get("P4A_FAISS_KEEP")
    if keep:
        p = Path(keep); faiss.write_index(idx, str(p)); disk = p.stat().st_size
    else:
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "i.faiss"; faiss.write_index(idx, str(p)); disk = p.stat().st_size
    del idx; gc.collect()
    f2 = fp()
    return {"comp": "faiss", "n": n, "footprint_base_mb": f0, "footprint_with_index_mb": f1,
            "index_delta_mb": f1 - f0, "analytic_mb": n * DIM * 4 / 2**20,
            "add_s": add_s, "search_ms_p50": pct(lat, 0.5), "search_ms_p95": pct(lat, 0.95), "disk_bytes": disk,
            "footprint_after_delete_mb": f2, "released_mb": f1 - f2}


def child_faiss_open(path: str) -> dict:
    """Footprint of opening a saved index in a fresh process (how the knowledge store opens it)."""
    import faiss
    gc.collect()
    f0 = fp()
    t0 = time.perf_counter(); idx = faiss.read_index(path); open_s = time.perf_counter() - t0
    f1 = fp()
    return {"comp": "faiss_open", "n": idx.ntotal, "open_s": open_s, "open_delta_mb": f1 - f0,
            "analytic_mb": idx.ntotal * DIM * 4 / 2**20}


def child_ltm(n: int) -> dict:
    import numpy as np
    from adaptive_memory.memory.lifecycle import LifecycleStore
    f0 = fp()
    with tempfile.TemporaryDirectory() as d:
        p = Path(d) / "ltm.db"
        st = LifecycleStore(p)
        t0 = time.perf_counter()
        for i in range(n):
            day = f"2025-{1 + i % 12:02d}-{1 + i % 28:02d}"
            st.assert_fact("u", f"The user noted item {i} about topic {i % 97}.", slot=f"slot_{i}", value=f"v{i}",
                           valid_from=day, recorded_at=day + "T12:00:00")
        build_s = time.perf_counter() - t0
        f1 = fp()
        rd = []
        for _ in range(20):
            t0 = time.perf_counter(); fs = st._facts("u", "AND status!='deleted'"); rd.append((time.perf_counter() - t0) * 1e3)
        V = np.random.default_rng(3).standard_normal((len(fs), DIM), dtype=np.float32)
        q = np.random.default_rng(4).standard_normal(DIM, dtype=np.float32)
        f2 = fp()
        rk = []
        for _ in range(20):
            t0 = time.perf_counter()
            s = V @ q / (np.linalg.norm(V, axis=1) * np.linalg.norm(q) + 1e-9); np.argsort(-s, kind="stable")
            rk.append((time.perf_counter() - t0) * 1e3)
        st.close()
        size = p.stat().st_size + sum(x.stat().st_size for x in Path(d).glob("ltm.db-*"))
    return {"comp": "ltm", "n": n, "n_read": len(fs), "build_s": build_s, "db_bytes": size,
            "store_delta_mb": f1 - f0, "vectors_delta_mb_incl_numpy_temporaries": f2 - f1,
            "vectors_analytic_mb": len(fs) * DIM * 4 / 2**20,
            "read_all_ms_p50": pct(rd, 0.5), "read_all_ms_p95": pct(rd, 0.95), "rank_ms_p50": pct(rk, 0.5),
            "rank_ms_p95": pct(rk, 0.95)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(ROOT / "results/p4a/dev/components.json"))
    ap.add_argument("--smoke", action="store_true")
    ap.add_argument("--child", nargs=2)
    a = ap.parse_args()
    if a.child:
        if a.child[0] == "faiss_open":
            print(json.dumps(child_faiss_open(a.child[1])))
            return
        f = {"faiss": child_faiss, "ltm": child_ltm}[a.child[0]]
        print(json.dumps(f(int(a.child[1]))))
        return
    plan = ([("faiss", 1000), ("ltm", 100)] if a.smoke else
            [("faiss", n) for n in (1000, 10000, 50000, 100000)] + [("ltm", n) for n in (100, 1000, 10000)])
    res = []
    tmp = tempfile.TemporaryDirectory()

    def child(*args, env=None):
        r = subprocess.run([sys.executable, __file__, "--child", *args], capture_output=True, text=True, timeout=900,
                           env={**os.environ, **(env or {})})
        try:
            res.append(json.loads(r.stdout.strip().splitlines()[-1]))
        except (ValueError, IndexError):
            res.append({"comp": args[0], "arg": args[1], "error": r.stderr[-400:]})
        print(json.dumps(res[-1])[:200], flush=True)
    for comp, n in plan:
        if comp == "faiss":
            keep = str(Path(tmp.name) / f"i{n}.faiss")
            child(comp, str(n), env={"P4A_FAISS_KEEP": keep})
            child("faiss_open", keep)
        else:
            child(comp, str(n))
    tmp.cleanup()
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    Path(a.out).write_text(json.dumps(res, indent=1))


if __name__ == "__main__":
    main()
