"""P3-K3 retrieval development on BEIR SciFact (dev = official TRAIN queries; the test split is never loaded here).

Real-document levels (chunks of SciFact abstracts): ~100, ~1K, ~5K, full corpus (~8K), and ~10K = full SciFact +
synthetic filler documents (distractors only; never relevant). Random-vector scaling lives in the K1/K2 smoke
(results/p3k/dev_smoke) and is reported separately.

Document-level evaluation with the official relevance labels: the top CH chunks of each mode are aggregated into a
document ranking by best chunk rank (deduplicated). Modes:
  lexical       BM25 chunks -> documents
  dense         Nomic (search_query / search_document prefixes) + FAISS flat chunks -> documents
  hybrid_doc    RRF (k=60) of the lexical and dense DOCUMENT rankings
  hybrid_chunk  RRF (k=60) of the lexical and dense CHUNK rankings, then -> documents
Selection rule (draft, protocol section 4): highest dev nDCG@10 at the full level; a mode within 0.02 of the best
that is cheaper wins (cost order lexical < dense < hybrid_doc = hybrid_chunk); warm end-to-end P95 <= 100 ms.

  python experiments/p3k/k3.py all
"""
from __future__ import annotations

import json
import math
import os
import random
import shutil
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(Path(__file__).parent))

import smoke as SM  # noqa: E402

OUT = ROOT / "results" / "p3k" / "k3_dev"
WORK = OUT / "work"
SEEDS = {"subset": 8511, "fill": 8521, "boot": 0, "syn": 8531}
TARGETS = [100, 1000, 5000]           # chunk targets below the full corpus; plus "full" and 10000
CH = 100                              # chunks retrieved per mode before document aggregation
MODES = ["lexical", "dense", "hybrid_doc", "hybrid_chunk"]
COST = {"lexical": 0, "dense": 1, "hybrid_doc": 2, "hybrid_chunk": 2}
MARGIN, P95_MS = 0.02, 100.0


def ndcg10(ranked, rel):
    dcg = sum(1 / math.log2(i + 2) for i, d in enumerate(ranked[:10]) if d in rel)
    idcg = sum(1 / math.log2(i + 2) for i in range(min(len(rel), 10)))
    return dcg / idcg if idcg else 0.0


def metrics(ranked, rel):
    first = next((i + 1 for i, d in enumerate(ranked[:10]) if d in rel), None)
    return {"ndcg@10": ndcg10(ranked, rel), "recall@5": len(set(ranked[:5]) & set(rel)) / len(rel),
            "recall@10": len(set(ranked[:10]) & set(rel)) / len(rel), "mrr@10": 1 / first if first else 0.0}


def to_docs(chunk_list, cid2doc):
    out, seen = [], set()
    for c, _ in chunk_list:
        d = cid2doc[c]
        if d not in seen:
            seen.add(d)
            out.append(d)
    return out


def rrf(lists, k=60):
    sc = {}
    for lst in lists:
        for i, x in enumerate(lst):
            sc[x] = sc.get(x, 0.0) + 1 / (k + i + 1)
    return [x for x, _ in sorted(sc.items(), key=lambda t: (-t[1], t[0]))]


# ------------------------------------------------------------------ workers (fresh processes)
def w_build(level: str, corpus: str, store: str, cache: str, measure_embed: str) -> dict:
    from adaptive_memory.knowledge.store import KnowledgeStore
    SM._preimport()
    emb = SM.CachedEmbedder(SM.make_embedder(), Path(cache), use_cache=False)
    if Path(cache).exists():
        import numpy as np
        z = np.load(cache)
        emb.cache = dict(zip(z["keys"].tolist(), z["vecs"]))
    hits = {"n": 0}
    inner = emb.embed_documents

    def embed_documents(texts):                    # cache hit -> no model call; miss -> real embedding (timed)
        miss = [t for t in texts if t not in emb.cache]
        if miss:
            inner(miss)
        hits["n"] += len(texts) - len(miss)
        return [emb.cache[t].tolist() for t in texts]
    emb.embed_documents = embed_documents
    m0 = SM.me()
    sg = SM.SleepGuard()
    ks = KnowledgeStore(store, emb, corpus, backend="faiss")
    r = ks.sync()
    sg.check("build")
    m1 = SM.me()
    emb.save()
    return {"level": level, **{k: v for k, v in r.items() if k != "rows"}, "cache_hits": hits["n"],
            "embedding_measured": measure_embed == "1", "stats": ks.stats(), "verify": ks.verify(),
            "build_footprint_delta_mb": m1["footprint_mb"] - m0["footprint_mb"],
            "build_peak_footprint_mb": m1["lifetime_max_footprint_mb"]}


def w_eval(level: str, corpus: str, store: str, qfile: str) -> dict:
    from adaptive_memory.knowledge.store import KnowledgeStore
    SM._preimport()
    qs = json.loads(Path(qfile).read_text())
    files = [str(p) for p in Path(store).rglob("*") if p.is_file()]
    res = SM.resident(files)
    emb = SM.make_embedder()
    m0 = SM.me()
    t = time.perf_counter()
    ks = KnowledgeStore(store, emb, corpus, backend="faiss")
    t_open = time.perf_counter() - t
    m1 = SM.me()
    cid2doc = {c: Path(r["source"]).stem if not r["source"].startswith("syn/") else "syn:" + r["source"]
               for c, r in ks.chunks.items()}
    sg = SM.SleepGuard()
    rows = []
    for i, q in enumerate(qs):
        rel = q["rel"]
        t0 = time.perf_counter()
        qv = emb.embed_query(q["text"])
        t1 = time.perf_counter()
        lex = ks.lexical(q["text"], CH)
        t2 = time.perf_counter()
        den = ks.dense(qv, CH)
        t3 = time.perf_counter()
        d_lex, d_den = to_docs(lex, cid2doc), to_docs(den, cid2doc)
        t4 = time.perf_counter()
        d_hd = rrf([d_lex, d_den])
        t5 = time.perf_counter()
        d_hc = to_docs([(c, 0) for c in rrf([[c for c, _ in den], [c for c, _ in lex]])], cid2doc)
        t6 = time.perf_counter()
        agg = (t4 - t3) / 2
        lat = {"lexical": (t2 - t1) + agg, "dense": (t3 - t2) + agg, "hybrid_doc": (t3 - t1) + 2 * agg + (t5 - t4),
               "hybrid_chunk": (t3 - t1) + (t6 - t5)}
        row = {"qid": q["qid"], "n_rel": len(rel), "embed_s": t1 - t0, "first": i == 0}
        for m, ranked in (("lexical", d_lex), ("dense", d_den), ("hybrid_doc", d_hd), ("hybrid_chunk", d_hc)):
            row[m] = {**metrics(ranked, rel), "search_s": lat[m],
                      "e2e_s": lat[m] + (0.0 if m == "lexical" else t1 - t0), "top10": ranked[:10]}
        rows.append(row)
        if i % 100 == 0:
            sg.check(f"eval {i}")
    m2 = SM.me()
    return {"level": level, "os_cache_before_open": res, "open_s": t_open, "load_stats": ks.load_stats,
            "open_footprint_delta_mb": m1["footprint_mb"] - m0["footprint_mb"],
            "after_eval_footprint_delta_mb": m2["footprint_mb"] - m0["footprint_mb"],
            "peak_footprint_mb": m2["lifetime_max_footprint_mb"], "n_queries": len(qs), "rows": rows}


# ------------------------------------------------------------------ orchestration
def summarize(ev: dict) -> dict:
    rows = ev["rows"]
    warm = [r for r in rows if not r["first"]]
    out = {}
    for m in MODES:
        out[m] = {k: sum(r[m][k] for r in rows) / len(rows) for k in ("ndcg@10", "recall@5", "recall@10", "mrr@10")}
        out[m].update({"search_p50_ms": SM.pct([r[m]["search_s"] * 1e3 for r in warm], .5),
                       "search_p95_ms": SM.pct([r[m]["search_s"] * 1e3 for r in warm], .95),
                       "e2e_p50_ms": SM.pct([r[m]["e2e_s"] * 1e3 for r in warm], .5),
                       "e2e_p95_ms": SM.pct([r[m]["e2e_s"] * 1e3 for r in warm], .95),
                       "cold_e2e_ms": next(r[m]["e2e_s"] * 1e3 for r in rows if r["first"])})
    out["query_embed"] = {"p50_ms": SM.pct([r["embed_s"] * 1e3 for r in warm], .5),
                          "p95_ms": SM.pct([r["embed_s"] * 1e3 for r in warm], .95),
                          "cold_ms": next(r["embed_s"] * 1e3 for r in rows if r["first"])}
    return out


def paired(rows, a, b, metric="ndcg@10", n=5000, seed=0):
    d = [r[a][metric] - r[b][metric] for r in rows]
    rng = random.Random(seed)
    bs = sorted(sum(rng.choice(d) for _ in d) / len(d) for _ in range(n))
    # two-sided sign-flip, Monte Carlo (units > 20)
    obs = abs(sum(d))
    rng2 = random.Random(seed)
    ge = sum(1 for _ in range(10000) if abs(sum(x if rng2.random() < .5 else -x for x in d)) >= obs - 1e-12)
    return {"estimate": sum(d) / len(d), "ci": [bs[int(.025 * n)], bs[int(.975 * n) - 1]], "p_signflip": (ge + 1) / 10001,
            "n": len(d)}


def select(summ: dict, rows: list) -> dict:
    ok = [m for m in MODES if summ[m]["e2e_p95_ms"] <= P95_MS]
    best = max(ok, key=lambda m: summ[m]["ndcg@10"])
    near = [m for m in ok if summ[best]["ndcg@10"] - summ[m]["ndcg@10"] < MARGIN]
    choice = min(near, key=lambda m: (COST[m], -summ[m]["ndcg@10"]))
    return {"eligible_p95": ok, "best_quality": best, "within_margin": near, "selected": choice,
            "margin": MARGIN, "p95_limit_ms": P95_MS,
            "comparisons": {f"{a}-{b}": paired(rows, a, b) for a, b in
                            [("dense", "lexical"), ("hybrid_doc", "dense"), ("hybrid_chunk", "dense"),
                             ("hybrid_doc", "lexical"), ("hybrid_doc", "hybrid_chunk")]}}


def link_tree(src: Path, dst: Path, names):
    dst.mkdir(parents=True, exist_ok=True)
    for n in names:
        os.link(src / n, dst / n)


def main():
    from adaptive_memory.datasets import scifact as S
    from adaptive_memory.datasets import synth_docs as SD
    OUT.mkdir(parents=True, exist_ok=True)
    WORK.mkdir(parents=True, exist_ok=True)
    res = {"guard_start": SM.guard("start"), "env": SM.env(), "seeds": SEEDS, "dataset": S.verify()["revisions"],
           "split": "train (dev)", "chunks_per_mode": CH}
    t0 = time.time()
    queries, qrels = S.load("train")
    full_dir = WORK / "scifact_all"
    if full_dir.exists():
        shutil.rmtree(full_dir)
    ids = S.write_docs(full_dir)
    cache = WORK / "embcache.npz"
    if cache.exists():
        cache.unlink()
    # 1) full corpus: real embeddings, measured
    SM.guard("build full")
    for p in WORK.glob("store_*"):
        shutil.rmtree(p)
    b_full = SM.worker_k3(["w_build", "full", str(full_dir), str(WORK / "store_full"), str(cache), "1"])
    man = json.loads((WORK / "store_full" / "manifest.json").read_text())
    nch = {Path(d["source"]).stem: len(d["chunk_ids"]) for d in man["docs"].values() if d["status"] == "active"}
    n_full = sum(nch.values())
    print(f"full: {len(nch)} docs, {n_full} chunks, embed {b_full['embed_s']:.1f}s", flush=True)
    # 2) subsets
    rng = random.Random(SEEDS["subset"])
    qorder = sorted(queries)
    rng.shuffle(qorder)
    levels = {}
    for tgt in TARGETS:
        chosen_q, docs, n = [], set(), 0
        for qid in qorder:
            rel = [d for d in qrels[qid] if d in nch]
            add = [d for d in rel if d not in docs]
            if n + sum(nch[d] for d in add) > 0.3 * tgt:
                continue
            chosen_q.append(qid)
            docs |= set(add)
            n += sum(nch[d] for d in add)
        relset = {d for q in qrels for d in qrels[q]}
        pool = [d for d in ids if d not in docs and d not in relset]
        random.Random(SEEDS["fill"] + tgt).shuffle(pool)
        for d in pool:
            if n >= tgt:
                break
            docs.add(d)
            n += nch.get(d, 0)
        levels[str(tgt)] = {"docs": sorted(docs), "queries": chosen_q, "chunks_expected": n}
    levels["full"] = {"docs": ids, "queries": sorted(queries), "chunks_expected": n_full}
    # 10K: full SciFact + synthetic filler documents (distractors)
    syn_dir = WORK / "syn_fill"
    if syn_dir.exists():
        shutil.rmtree(syn_dir)
    need_docs = max(0, math.ceil((10000 - n_full) / 10.8))
    syn_meta = SD.make_corpus(syn_dir / "syn", need_docs, seed=SEEDS["syn"]) if need_docs else {"docs": []}
    levels["10000"] = {"docs": ids, "queries": sorted(queries), "syn_docs": len(syn_meta["docs"])}
    res["levels"] = {}
    for name, lv in levels.items():
        SM.guard(f"level {name}")
        cdir = WORK / f"corpus_{name}"
        if cdir.exists():
            shutil.rmtree(cdir)
        link_tree(full_dir, cdir, [f"{d}.md" for d in lv["docs"]])
        if name == "10000":
            shutil.copytree(syn_dir / "syn", cdir / "syn")
        qf = WORK / f"queries_{name}.json"
        qf.write_text(json.dumps([{"qid": q, "text": queries[q], "rel": sorted(qrels[q])} for q in lv["queries"]]))
        store = WORK / f"store_{name}"
        if name == "full":
            b = b_full
        else:
            b = SM.worker_k3(["w_build", name, str(cdir), str(store), str(cache), "1" if name == "10000" else "0"])
        ev = SM.worker_k3(["w_eval", name, str(cdir if name != "full" else full_dir), str(store if name != "full" else WORK / "store_full"), str(qf)])
        rows = ev.pop("rows")
        with open(OUT / f"rows_{name}.jsonl", "w") as f:
            for r in rows:
                f.write(json.dumps(r) + "\n")
        summ = summarize({"rows": rows})
        res["levels"][name] = {"n_docs": len(lv["docs"]) + lv.get("syn_docs", 0), "syn_docs": lv.get("syn_docs", 0),
                               "n_queries": len(lv["queries"]), "build": b, "eval": ev, "summary": summ}
        if name == "full":
            res["selection"] = select(summ, rows)
        print(f"level {name:5s} chunks={b['stats']['live_chunks']:5d} q={len(lv['queries'])} " +
              " ".join(f"{m}={summ[m]['ndcg@10']:.3f}" for m in MODES) +
              f" | dense e2e p95={summ['dense']['e2e_p95_ms']:.1f}ms lex p95={summ['lexical']['e2e_p95_ms']:.1f}ms",
              flush=True)
        (OUT / "results.json").write_text(json.dumps(res, indent=1, default=str))
    res["guard_end"] = SM.guard("end")
    res["wall_s"] = time.time() - t0
    (OUT / "results.json").write_text(json.dumps(res, indent=1, default=str))
    print("selection:", json.dumps({k: v for k, v in res["selection"].items() if k != "comparisons"}))


def _worker(args):
    import subprocess
    r = subprocess.run([sys.executable, "-W", "ignore", __file__, *args], capture_output=True, text=True, cwd=ROOT)
    if r.returncode != 0:
        raise RuntimeError(f"worker {args} failed:\n{r.stderr[-3000:]}")
    return json.loads(r.stdout.strip().splitlines()[-1])


SM.worker_k3 = _worker

if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1].startswith("w_"):
        print(json.dumps(globals()[sys.argv[1]](*sys.argv[2:]), default=str))
    else:
        main()
