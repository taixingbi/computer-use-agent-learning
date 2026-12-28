"""P3-K HELD-OUT runner (frozen design: datasets/p3k/heldout_design.json; protocol docs/P3K_PROTOCOL.md).

Every step refuses to start unless `experiments/p3k/freeze.py check` passes (protocol, code, design, statistics and the
regenerated held-out workload digest all match the freeze) and refuses to run twice (its output directory must not
exist). Each step runs once.

  python experiments/p3k/heldout.py k3       SciFact TEST (300 queries), full corpus + 10K level, all modes (embedding only)
  python experiments/p3k/heldout.py k45      16 held-out users x arms A-E x 24-turn session (generation)
  python experiments/p3k/heldout.py k6gen    16 held-out users x arms R / RI / RF, document lifecycle session (generation)
  python experiments/p3k/heldout.py k6det    deterministic lifecycle tests, held-out seeds, both backends (no model)
"""
from __future__ import annotations

import hashlib
import importlib.util
import json
import math
import shutil
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(Path(__file__).parent))
RES = ROOT / "results/p3k"
DESIGN = json.loads((ROOT / "datasets/p3k/heldout_design.json").read_text())

_f = importlib.util.spec_from_file_location("p3k_freeze", ROOT / "experiments/p3k/freeze.py")
FZ = importlib.util.module_from_spec(_f)
_f.loader.exec_module(FZ)


def once(name: str) -> Path:
    out = RES / f"heldout_{name}"
    if out.exists():
        raise SystemExit(f"held-out step {name} already has output (results/p3k/{out.name}); each step runs once. "
                         "A rerun after a guard stop requires archiving the directory and recording it.")
    return out


def users_and_corpus(root: Path):
    from adaptive_memory.datasets import synth_kmem as KM
    U = DESIGN["users"]
    meta = KM.make_corpus(root, seed=U["corpus_seed"])
    users = [KM.make_user(u, meta, seed_base=U["seed_base"]) for u in U["uids"]]
    return meta, users


def workload_digest() -> str:
    """sha256 of the generated held-out workload (corpus facts + users' events, questions and sessions)."""
    with tempfile.TemporaryDirectory() as d:
        meta, users = users_and_corpus(Path(d) / "c")
    blob = json.dumps({"corpus": meta, "users": users}, sort_keys=True, default=str)
    return hashlib.sha256(blob.encode()).hexdigest()


# ------------------------------------------------------------------ K3: SciFact test
def k3():
    FZ.check()
    out = once("k3")
    import k3 as K3
    from adaptive_memory.datasets import scifact as S
    from adaptive_memory.datasets import synth_docs as SD
    SM = K3.SM
    D = DESIGN["k3"]
    out.mkdir(parents=True)
    work = out / "work"
    work.mkdir()
    res = {"guard_start": SM.guard("start"), "env": SM.env(), "dataset": S.verify()["revisions"], "split": "test",
           "design": D}
    t0 = time.time()
    queries, qrels = S.load("test", allow_test=True)          # the only place in the repository that sets this flag
    assert len(queries) == D["expected_queries"], len(queries)
    full_dir = work / "scifact_all"
    ids = S.write_docs(full_dir)
    cache = work / "embcache.npz"
    qf = work / "queries.json"
    qf.write_text(json.dumps([{"qid": q, "text": queries[q], "rel": sorted(qrels[q])} for q in sorted(queries)]))
    res["levels"] = {}
    SM.guard("build full")
    b = SM.worker_k3(["w_build", "full", str(full_dir), str(work / "store_full"), str(cache), "1"])
    man = json.loads((work / "store_full" / "manifest.json").read_text())
    n_full = sum(len(d["chunk_ids"]) for d in man["docs"].values() if d["status"] == "active")
    levels = [("full", full_dir, work / "store_full", b)]
    syn = work / "syn_fill"
    need = max(0, math.ceil((10000 - n_full) / 10.8))
    SD.make_corpus(syn / "syn", need, seed=D["syn_fill_seed"])
    c10 = work / "corpus_10000"
    K3.link_tree(full_dir, c10, [f"{d}.md" for d in ids])
    shutil.copytree(syn / "syn", c10 / "syn")
    SM.guard("build 10000")
    b10 = SM.worker_k3(["w_build", "10000", str(c10), str(work / "store_10000"), str(cache), "1"])
    levels.append(("10000", c10, work / "store_10000", b10))
    for name, corpus, store, bb in levels:
        SM.guard(f"eval {name}")
        ev = SM.worker_k3(["w_eval", name, str(corpus), str(store), str(qf)])
        rows = ev.pop("rows")
        with open(out / f"rows_{name}.jsonl", "w") as f:
            for r in rows:
                f.write(json.dumps(r) + "\n")
        summ = K3.summarize({"rows": rows})
        sizes = {p.name: p.stat().st_size for p in Path(store).iterdir() if p.is_file()}
        res["levels"][name] = {"n_queries": len(rows), "build": bb, "eval": ev, "summary": summ, "store_bytes": sizes}
        print(f"level {name} chunks={bb['stats']['live_chunks']} " +
              " ".join(f"{m}={summ[m]['ndcg@10']:.3f}" for m in K3.MODES), flush=True)
        (out / "results.json").write_text(json.dumps(res, indent=1, default=str))
    res["guard_end"] = SM.guard("end")
    res["wall_s"] = time.time() - t0
    (out / "results.json").write_text(json.dumps(res, indent=1, default=str))
    shutil.rmtree(work, ignore_errors=True)


# ------------------------------------------------------------------ K4/K5 and K6-gen (generation)
def _k45_setup(tag):
    import k45 as K
    K.NORMALISE, K.SEED_IDS = True, True
    K.CAL_USERS = DESIGN["users"]["calibration_users"]
    run = K.DEV.Runner(tag)
    work = K.WORK.parent / f"{tag}_work"
    if work.exists():
        shutil.rmtree(work)
    work.mkdir(parents=True)
    meta, users = users_and_corpus(work / "kcorpus")
    return K, run, work, meta, users


def k45():
    FZ.check()
    once("k45")
    K, run, work, meta, users = _k45_setup("heldout_k45")
    try:
        ks = K.make_ks(run, work / "kcorpus", work / "ks_shared")
        mode = DESIGN["k45"]["common"]["ks_mode"]
        gate = K.calibrate_gate(run, meta, ks, mode)            # calibration users over the held-out corpus
        (run.out / "gate.json").write_text(json.dumps(gate, indent=1))
        (run.out / "design.json").write_text(json.dumps(DESIGN["k45"], indent=1))
        for user in users:
            for arm, a in DESIGN["k45"]["arms"].items():
                K.session(run, f"k45{arm}", user, ks, {"policy": a["policy"], "budget": a["budget"], "mem_frac": a["mem_frac"]},
                          user["session"], mode, gate=gate, routing=a["routing"], doc_query=a["doc_query"])
            print(f"heldout k45 {user['uid']} done", flush=True)
    finally:
        run.finish()
        shutil.rmtree(work, ignore_errors=True)


def k6gen():
    FZ.check()
    once("k6gen")
    K, run, work, meta, users = _k45_setup("heldout_k6gen")
    G = DESIGN["k6gen"]
    try:
        mode = DESIGN["k45"]["common"]["ks_mode"]
        (run.out / "design.json").write_text(json.dumps(G, indent=1))
        for user in users:
            for arm, a in G["arms"].items():
                d = work / "k6" / f"{user['uid']}_{arm}"
                shutil.copytree(work / "kcorpus", d / "corpus")
                ks = K.make_ks(run, d / "corpus", d / "store")
                K.session(run, f"k6{arm}", user, ks, {"policy": G["common"]["policy"], "budget": G["common"]["budget"],
                                                       "mem_frac": G["common"]["mem_frac"]},
                          user["k6_session"], mode, rebuild=G["common"]["rebuild"], corpus=d / "corpus",
                          doc_query=G["common"]["doc_query"], history_rule=a["history_rule"], corpus_meta=meta)
                ks.close()
            print(f"heldout k6gen {user['uid']} done", flush=True)
    finally:
        run.finish()
        shutil.rmtree(work, ignore_errors=True)


def k6det():
    FZ.check()
    out = once("k6det")
    import k6 as K6
    D = DESIGN["k6det"]
    K6.configure(out, D["seed_corpus"], D["seed_stress"], D["wc_users"], D["wc_corpus_seed"], D["wc_seed_base"])
    K6.main()


if __name__ == "__main__":
    {"k3": k3, "k45": k45, "k6gen": k6gen, "k6det": k6det}[sys.argv[1]]()
