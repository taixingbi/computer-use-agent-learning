"""P3-K1/K2 development smoke: storage, indexing, loading, retrieval and update costs of the local knowledge store.

Dev only, synthetic documents only (seeds 81xx). Not the P3-K3 experimental matrix: two corpus levels (~100 and
~1,000 chunks) with real Nomic embeddings, plus an index-mechanics sweep (100-10,000 random unit vectors, no model)
for storage/load/search costs. Every measurement that reports a process footprint runs in a fresh subprocess.

  python experiments/p3k/smoke.py all            # mechanics + pipeline; writes results/p3k/dev_smoke/
  python experiments/p3k/smoke.py mechanics
  python experiments/p3k/smoke.py pipeline

LM Studio: only the embedding model is loaded during the pipeline phase (no generation model); the original
configuration is restored by the caller (run_smoke.sh).

"Cold" here means application-cold (fresh process, index files not yet opened by it). OS file-cache state is NOT
controlled (no `sudo purge`); instead the fraction of each index file resident in the OS page cache is measured with
mincore() just before loading, so warm-OS loads are not mistaken for SSD reads.
"""
from __future__ import annotations

import argparse
import ctypes
import json
import os
import random
import statistics
import subprocess
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from adaptive_memory.config import load_config  # noqa: E402
from adaptive_memory.runtime import resource_monitor as R  # noqa: E402

OUT = ROOT / "results" / "p3k" / "dev_smoke"
WORK = OUT / "work"
PY = sys.executable
SEEDS = {"corpus_100": 8101, "corpus_1000": 8102, "queries": 8201, "mech": 8301, "inc": 8401}
LEVELS = {"100": 10, "1000": 93}           # documents per level (~10.8 chunks per document at max_chars=1200)
MECH_N = [100, 1000, 5000, 10000]
BACKENDS = ["faiss", "lance"]
N_QUERIES = 100
FLOOR_AVAILABLE_MB = 4000


# ------------------------------------------------------------------ guards and measurements
def guard(phase: str) -> dict:
    from adaptive_memory.runtime.monitor import power_record
    pw = power_record()
    src, pct = pw.get("power_source"), pw.get("battery_pct")
    vm = R.vm_stats()
    if src != "AC Power" and (pct is None or pct < 30):
        raise SystemExit(f"GUARD {phase}: battery {pct}% on {src}")
    if vm["available_mb"] < FLOOR_AVAILABLE_MB:
        raise SystemExit(f"GUARD {phase}: available {vm['available_mb']:.0f} MiB < {FLOOR_AVAILABLE_MB}")
    return {"phase": phase, "power_source": src, "battery_pct": pct, "available_mb": vm["available_mb"]}


class SleepGuard:
    def __init__(self):
        self.w, self.m = time.time(), time.monotonic()

    def check(self, where=""):
        dw, dm = time.time() - self.w, time.monotonic() - self.m
        if dw - dm > 20:
            raise SystemExit(f"ABORT: system sleep detected ({dw - dm:.0f} s) at {where}")
        self.w, self.m = time.time(), time.monotonic()


def me() -> dict:
    return R.proc_mem(os.getpid())


_libc = ctypes.CDLL(None, use_errno=True)
_libc.mmap.restype = ctypes.c_void_p
_libc.mmap.argtypes = [ctypes.c_void_p, ctypes.c_size_t, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_long]
_libc.munmap.argtypes = [ctypes.c_void_p, ctypes.c_size_t]
_libc.mincore.argtypes = [ctypes.c_void_p, ctypes.c_size_t, ctypes.c_char_p]


def resident(paths) -> dict:
    """Bytes of the given files resident in the OS page cache (mincore), without reading them."""
    tot = res = 0
    pg = os.sysconf("SC_PAGE_SIZE")
    for p in paths:
        size = os.path.getsize(p)
        if size == 0:
            continue
        fd = os.open(p, os.O_RDONLY)
        try:
            addr = _libc.mmap(None, size, 1, 1, fd, 0)           # PROT_READ, MAP_SHARED
            if addr in (None, ctypes.c_void_p(-1).value):
                continue
            n = (size + pg - 1) // pg
            vec = ctypes.create_string_buffer(n)
            if _libc.mincore(addr, size, vec) == 0:
                res += sum(min(pg, size - i * pg) for i, b in enumerate(vec.raw) if b & 1)
            _libc.munmap(addr, size)
        finally:
            os.close(fd)
        tot += size
    return {"bytes": tot, "resident_bytes": res, "resident_frac": (res / tot) if tot else None}


def pct(xs, q):
    xs = sorted(xs)
    if not xs:
        return None
    i = (len(xs) - 1) * q
    lo, hi = int(i), min(int(i) + 1, len(xs) - 1)
    return xs[lo] + (xs[hi] - xs[lo]) * (i - lo)


def worker(args: list[str]) -> dict:
    r = subprocess.run([PY, "-W", "ignore", __file__, *args], capture_output=True, text=True, cwd=ROOT)
    if r.returncode != 0:
        raise RuntimeError(f"worker {args} failed:\n{r.stderr[-3000:]}")
    return json.loads(r.stdout.strip().splitlines()[-1])


# ------------------------------------------------------------------ index mechanics (random vectors, no model)
def w_mech_build(backend: str, n: int, path: str) -> dict:
    from adaptive_memory.knowledge.vectors import BACKENDS as B, dir_bytes
    _preimport()
    n = int(n)
    rng = np.random.default_rng(SEEDS["mech"] + n)
    V = rng.normal(size=(n, 768)).astype(np.float32)
    m0 = me()
    t = time.perf_counter()
    idx = B[backend](path, 768)
    idx.add([f"c{i}" for i in range(n)], V)
    t_add = time.perf_counter() - t
    t = time.perf_counter()
    idx.save()
    t_save = time.perf_counter() - t
    # incremental: add 10, remove 1% (min 1), then save
    t = time.perf_counter()
    idx.add([f"n{i}" for i in range(10)], rng.normal(size=(10, 768)).astype(np.float32))
    idx.save()
    t_inc_add = time.perf_counter() - t
    k = max(1, n // 100)
    t = time.perf_counter()
    idx.remove([f"c{i}" for i in range(k)])
    idx.save()
    t_inc_rm = time.perf_counter() - t
    m1 = me()
    return {"backend": backend, "n": n, "add_s": t_add, "save_s": t_save, "inc_add10_save_s": t_inc_add,
            "inc_remove_pct1_save_s": t_inc_rm, "n_removed": k, "disk_bytes": dir_bytes(Path(path)),
            "vector_raw_bytes": n * 768 * 4, "build_footprint_delta_mb": m1["footprint_mb"] - m0["footprint_mb"],
            "build_peak_footprint_mb": m1["lifetime_max_footprint_mb"]}


def _preimport():
    """Import the backend libraries before the baseline footprint so library load is not counted as index load."""
    import faiss  # noqa: F401
    import lancedb  # noqa: F401
    import pyarrow  # noqa: F401


def w_mech_load(backend: str, n: int, path: str, mmap: str) -> dict:
    from adaptive_memory.knowledge.vectors import BACKENDS as B
    _preimport()
    n = int(n)
    files = [str(p) for p in Path(path).rglob("*") if p.is_file()]
    res = resident(files)
    m0 = me()
    t = time.perf_counter()
    kw = {"mmap": True} if mmap == "1" else {}
    idx = B[backend](path, 768, **kw)
    t_load = time.perf_counter() - t
    m1 = me()
    rng = np.random.default_rng(SEEDS["mech"] + 7)
    Q = rng.normal(size=(201, 768)).astype(np.float32)
    t = time.perf_counter()
    idx.search(Q[0], 10)
    cold = time.perf_counter() - t
    lat = []
    for q in Q[1:]:
        t = time.perf_counter()
        idx.search(q, 10)
        lat.append(time.perf_counter() - t)
    m2 = me()
    return {"backend": backend, "n": n, "mmap": mmap == "1", "os_cache_before_load": res, "load_s": t_load,
            "footprint_before_mb": m0["footprint_mb"], "load_footprint_delta_mb": m1["footprint_mb"] - m0["footprint_mb"],
            "after_search_footprint_delta_mb": m2["footprint_mb"] - m0["footprint_mb"],
            "peak_footprint_mb": m2["lifetime_max_footprint_mb"], "first_search_s": cold,
            "search_p50_s": pct(lat, .5), "search_p95_s": pct(lat, .95)}


def mechanics() -> list[dict]:
    rows = []
    for n in MECH_N:
        for b in BACKENDS:
            guard(f"mech {b} {n}")
            path = WORK / "mech" / f"{b}_{n}"
            if path.exists():
                import shutil
                shutil.rmtree(path)
            rb = worker(["w_mech_build", b, str(n), str(path)])
            loads = [worker(["w_mech_load", b, str(n), str(path), "0"])]
            if b == "faiss":
                try:
                    loads.append(worker(["w_mech_load", b, str(n), str(path), "1"]))
                except RuntimeError as e:
                    loads.append({"backend": b, "n": n, "mmap": True, "error": str(e)[-300:]})
            rows.append({**rb, "loads": loads})
            print(f"mech {b:5s} n={n:6d} disk={rb['disk_bytes']/1e6:7.2f}MB load={loads[0]['load_s']*1e3:7.1f}ms "
                  f"search p50={loads[0]['search_p50_s']*1e3:6.2f}ms", flush=True)
    return rows


# ------------------------------------------------------------------ pipeline (real embeddings)
class CachedEmbedder:
    """Wraps the Nomic embedder; document vectors are memoised in a file so the second backend reuses them."""
    def __init__(self, inner, cache_path: Path, use_cache: bool):
        self.inner, self.dim, self.model = inner, inner.dim, inner.model
        self.cache_path, self.use_cache = cache_path, use_cache
        self.cache = {}
        if use_cache and cache_path.exists():
            z = np.load(cache_path)
            self.cache = dict(zip(z["keys"].tolist(), z["vecs"]))
        self.calls = 0

    def embed_documents(self, texts):
        if self.use_cache:
            return [self.cache[t].tolist() for t in texts]
        out = self.inner.embed_documents(texts)
        self.calls += 1
        for t, v in zip(texts, out):
            self.cache[t] = np.asarray(v, dtype=np.float32)
        return out

    def embed_query(self, text):
        return self.inner.embed_query(text)

    def save(self):
        keys = list(self.cache)
        np.savez(self.cache_path, keys=np.array(keys, dtype=str), vecs=np.stack([self.cache[k] for k in keys]))


def make_embedder():
    from adaptive_memory.llm.client import LMStudioClient
    from adaptive_memory.memory.embedder import NomicEmbedder
    rcfg, mcfg = load_config("runtime.yaml"), load_config("memory.yaml")
    s = rcfg["server"]
    client = LMStudioClient(s["base_url"], s["rest_base_url"], s["timeout_s"])
    return NomicEmbedder(client, mcfg["embedding_model"], mcfg["embedding_dim"])


def w_build(level: str, backend: str) -> dict:
    from adaptive_memory.knowledge.store import KnowledgeStore
    _preimport()
    corpus, store = WORK / f"corpus_{level}", WORK / f"store_{level}_{backend}"
    cache = WORK / f"embcache_{level}.npz"
    first = backend == BACKENDS[0]
    emb = CachedEmbedder(make_embedder(), cache, use_cache=not first)
    m0 = me()
    sg = SleepGuard()
    ks = KnowledgeStore(store, emb, corpus, backend=backend)
    r = ks.sync()
    sg.check("build")
    m1 = me()
    if first:
        emb.save()
    st = ks.stats()
    return {"level": level, "backend": backend, "embedding_measured": first, **{k: v for k, v in r.items() if k != "rows"},
            "n_docs": len(r["rows"]), "stats": st, "verify": ks.verify(), "build_footprint_delta_mb":
            m1["footprint_mb"] - m0["footprint_mb"], "build_peak_footprint_mb": m1["lifetime_max_footprint_mb"]}


def w_query(level: str, backend: str) -> dict:
    """Fresh process: open the store, then run the query set in every mode; incremental ops at the end."""
    from adaptive_memory.datasets import synth_docs as SD
    from adaptive_memory.knowledge.store import KnowledgeStore
    _preimport()
    corpus, store = WORK / f"corpus_{level}", WORK / f"store_{level}_{backend}"
    meta = json.loads((WORK / f"corpus_{level}.json").read_text())
    rng = random.Random(SEEDS["queries"])
    lex = [q for q in meta["questions"] if q["form"] == "lexical"]
    par = [q for q in meta["questions"] if q["form"] == "paraphrase"]
    qs = rng.sample(lex, N_QUERIES // 2) + rng.sample(par, N_QUERIES // 2)
    vec_files = [str(p) for p in (store / "vectors" / backend).rglob("*") if p.is_file()]
    all_files = vec_files + [str(store / "chunks.jsonl"), str(store / "manifest.json")]
    res_vec, res_all = resident(vec_files), resident(all_files)
    emb = make_embedder()
    m0 = me()
    sg = SleepGuard()
    t = time.perf_counter()
    ks = KnowledgeStore(store, emb, corpus, backend=backend)
    t_open = time.perf_counter() - t
    m1 = me()
    rows, cold = [], {}
    for mode in ("lexical", "dense", "hybrid"):
        for i, q in enumerate(qs):
            gold = set(SD.gold_chunks(ks, q))
            t0 = time.perf_counter()
            qv = emb.embed_query(q["question"]) if mode != "lexical" else None
            t1 = time.perf_counter()
            hits = ks.search(q["question"], 10, mode, qvec=qv)
            t2 = time.perf_counter()
            ranks = [h.rank for h in hits if h.chunk_id in gold]
            r = {"mode": mode, "qid": q["qid"], "form": q["form"], "attr": q["attr"], "embed_s": t1 - t0,
                 "search_s": t2 - t1, "first_gold_rank": min(ranks) if ranks else None,
                 "top1_source_correct": bool(hits) and hits[0].source == q["source"]}
            if i == 0:
                cold[mode] = {"embed_s": t1 - t0, "search_s": t2 - t1}
            rows.append(r)
        sg.check(mode)
    m2 = me()

    def summ(rs):
        def rec(k):
            return sum(1 for r in rs if r["first_gold_rank"] and r["first_gold_rank"] <= k) / len(rs)
        warm = rs[1:]
        return {"n": len(rs), "recall@1": rec(1), "recall@5": rec(5), "recall@10": rec(10),
                "mrr@10": sum(1 / r["first_gold_rank"] for r in rs if r["first_gold_rank"]) / len(rs),
                "top1_source_acc": sum(r["top1_source_correct"] for r in rs) / len(rs),
                "search_p50_ms": pct([r["search_s"] * 1e3 for r in warm], .5),
                "search_p95_ms": pct([r["search_s"] * 1e3 for r in warm], .95),
                "embed_p50_ms": pct([r["embed_s"] * 1e3 for r in warm], .5),
                "embed_p95_ms": pct([r["embed_s"] * 1e3 for r in warm], .95),
                "e2e_p50_ms": pct([(r["embed_s"] + r["search_s"]) * 1e3 for r in warm], .5),
                "e2e_p95_ms": pct([(r["embed_s"] + r["search_s"]) * 1e3 for r in warm], .95)}
    by = {}
    for mode in ("lexical", "dense", "hybrid"):
        rs = [r for r in rows if r["mode"] == mode]
        by[mode] = {"all": summ(rs), "lexical_q": summ([r for r in rs if r["form"] == "lexical"]),
                    "paraphrase_q": summ([r for r in rs if r["form"] == "paraphrase"]), "cold": cold[mode]}
    inc = incremental(ks, corpus, level, meta)
    m3 = me()
    return {"level": level, "backend": backend, "os_cache_before_open": {"vectors": res_vec, "all_store_files": res_all},
            "open_s": t_open, "load_stats": ks.load_stats, "footprint_before_open_mb": m0["footprint_mb"],
            "open_footprint_delta_mb": m1["footprint_mb"] - m0["footprint_mb"],
            "after_queries_footprint_delta_mb": m2["footprint_mb"] - m0["footprint_mb"],
            "peak_footprint_mb": m3["lifetime_max_footprint_mb"], "retrieval": by, "incremental": inc,
            "rows": rows}


def incremental(ks, corpus: Path, level: str, meta: dict) -> dict:
    """Add one new document, update one fact in an existing Markdown document, remove one document."""
    from adaptive_memory.datasets import synth_docs as SD
    out = {}
    extra = SD.make_corpus(corpus, 1, seed=SEEDS["inc"], start=10_000)
    t = time.perf_counter()
    r = ks.ingest_file(corpus / extra["docs"][0]["source"])
    ks.flush()
    out["add_one_doc"] = {"s": time.perf_counter() - t, "n_chunks": r.get("n_chunks"), "embed_s": r.get("embed_s")}
    d = next(x for x in meta["docs"] if x["kind"] == "md")
    p = corpus / d["source"]
    old = d["values"]["port"]
    text = p.read_text()
    p.write_text(text.replace(f"port {old}.", "port 65001."))
    t = time.perf_counter()
    r = ks.ingest_file(p)
    ks.flush()
    out["update_one_fact"] = {"s": time.perf_counter() - t, "n_chunks": r.get("n_chunks"),
                              "reused_embeddings": r.get("reused_embeddings"), "embedded": r.get("embedded"),
                              "embed_s": r.get("embed_s")}
    stale = [h.chunk_id for m in ("lexical", "dense", "hybrid")
             for h in ks.search(f"{d['system']} port {old}", 20, m) if h.source == d["source"] and f"port {old}." in h.text]
    out["update_stale_hits"] = len(stale)
    victim = next(x for x in meta["docs"] if x["source"] != d["source"])
    t = time.perf_counter()
    r = ks.remove(victim["source"])
    ks.flush()
    out["remove_one_doc"] = {"s": time.perf_counter() - t, "n_chunks": r.get("n_chunks")}
    out["remove_hits_after"] = sum(1 for m in ("lexical", "dense", "hybrid")
                                   for h in ks.search(victim["system"], 20, m) if h.source == victim["source"])
    out["verify"] = ks.verify()
    # restore the corpus and store for repeatability of later runs
    p.write_text(text)
    (corpus / extra["docs"][0]["source"]).unlink()
    return out


def pipeline() -> list[dict]:
    from adaptive_memory.datasets import synth_docs as SD
    rows = []
    for level, n_docs in LEVELS.items():
        guard(f"pipeline {level}")
        corpus = WORK / f"corpus_{level}"
        import shutil
        for p in [corpus, *WORK.glob(f"store_{level}_*")]:
            if p.exists():
                shutil.rmtree(p)
        meta = SD.make_corpus(corpus, n_docs, seed=SEEDS[f"corpus_{level}"])
        SD.save(meta, WORK / f"corpus_{level}.json")
        src_bytes = sum(p.stat().st_size for p in corpus.rglob("*") if p.is_file())
        kinds = {}
        for d in meta["docs"]:
            kinds[d["kind"]] = kinds.get(d["kind"], 0) + 1
        for b in BACKENDS:
            guard(f"build {level} {b}")
            rb = worker(["w_build", level, b])
            rq = worker(["w_query", level, b])
            rq_rows = rq.pop("rows")
            with open(OUT / f"queries_{level}_{b}.jsonl", "w") as f:
                for r in rq_rows:
                    f.write(json.dumps(r) + "\n")
            rows.append({"level": level, "n_docs": n_docs, "kinds": kinds, "source_bytes": src_bytes,
                         "build": rb, "query": rq})
            a = rq["retrieval"]
            print(f"pipe {level:5s} {b:5s} chunks={rb['stats']['live_chunks']} embed={rb.get('embed_s', 0):.1f}s "
                  f"open={rq['open_s']*1e3:.0f}ms R@5 lex={a['lexical']['all']['recall@5']:.2f} "
                  f"dense={a['dense']['all']['recall@5']:.2f} hyb={a['hybrid']['all']['recall@5']:.2f}", flush=True)
    return rows


def env() -> dict:
    import faiss
    import lancedb
    import pypdf
    return {"python": sys.version.split()[0], "numpy": np.__version__, "faiss": faiss.__version__,
            "lancedb": lancedb.__version__, "pypdf": pypdf.__version__, "page_size": os.sysconf("SC_PAGE_SIZE"),
            "total_ram_mb": R.TOTAL_MB}


def main():
    if len(sys.argv) > 1 and sys.argv[1].startswith("w_"):
        fn = globals()[sys.argv[1]]
        print(json.dumps(fn(*sys.argv[2:]), default=str))
        return
    ap = argparse.ArgumentParser()
    ap.add_argument("what", choices=["all", "mechanics", "pipeline"])
    a = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    WORK.mkdir(parents=True, exist_ok=True)
    res_p = OUT / "results.json"
    res = json.loads(res_p.read_text()) if res_p.exists() else {}
    res.update({"env": env(), "seeds": SEEDS, "guard_start": guard("start")})
    t0 = time.time()
    if a.what in ("all", "mechanics"):
        res["mechanics"] = mechanics()
        res_p.write_text(json.dumps(res, indent=1, default=str))
    if a.what in ("all", "pipeline"):
        res["pipeline"] = pipeline()
    res["guard_end"] = guard("end")
    res["wall_s"] = time.time() - t0
    res_p.write_text(json.dumps(res, indent=1, default=str))
    print(f"done in {res['wall_s']:.0f}s -> {res_p.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
