"""P3-K6 document lifecycle (deterministic; no LLM, no model server): integrity of the knowledge store under initial
ingestion, duplicates, incremental updates, removal, superseded versions, interrupted commits (hard process exit at
each commit stage, in a child process), repair on reopen, a random event stress test, physical-deletion residue, and
stale document content in EXISTING working contexts (reuse block, rebuild rule vs naive). Generation-side staleness
(newly constructed prompts and answers) is measured separately by k45.py k6gen.

Embedder: deterministic hash embedder (integrity does not depend on embedding quality); both vector backends.

  python experiments/p3k/k6.py            -> results/p3k/k6_dev/
"""
from __future__ import annotations

import json
import os
import random
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from adaptive_memory.datasets import synth_docs as SD  # noqa: E402
from adaptive_memory.datasets import synth_kmem as KM  # noqa: E402
from adaptive_memory.knowledge import store as S  # noqa: E402
from adaptive_memory.knowledge.extract import extract, file_sha256  # noqa: E402
from adaptive_memory.knowledge.store import KnowledgeStore  # noqa: E402
from adaptive_memory.memory.embedder import HashEmbedder  # noqa: E402
from adaptive_memory.memory.lifecycle import LifecycleStore  # noqa: E402
from adaptive_memory.policies import knowledge_context as KC  # noqa: E402

OUT = ROOT / "results/p3k/k6_dev"
WORK = OUT / "work"
BACKENDS = ["faiss", "lance"]
SEED_CORPUS, SEED_STRESS = 8541, 8561
# working-context users: dev k-00..k-07 on the dev K4/K5 corpus; held-out overrides via configure()
WC_USERS, WC_CORPUS_SEED, WC_SEED_BASE = range(8), 8541, 8550
MODES = ["dense", "lexical", "hybrid"]
EMB = HashEmbedder(128)
POINTS = ["after_append", "after_vec_add", "faiss_mid_save", "after_vec_save", "mid_manifest", "after_manifest"]
OPS = ["add", "update", "remove", "sync"]


def norm(s):
    return " ".join(s.split())


# ------------------------------------------------------------------ integrity probes
def probe(ks: KnowledgeStore, corpus: Path, queries: list[str], tracked: dict) -> dict:
    """Search every mode for every query; classify every hit against the manifest and the files on disk.
    tracked: chunk texts known to be removed / superseded (from the event history) -> must never be returned."""
    out = {"hits": 0, "removed_returned": 0, "superseded_returned": 0, "dangling": 0, "citation_bad": 0,
           "stale_vs_disk": 0, "source_missing": 0, "errors": 0}
    docs = ks.m["docs"]
    cur_text = {}
    for q in queries:
        for mode in MODES:
            try:
                hits = ks.search(q, 10, mode, qvec=EMB.embed_query(q))
            except Exception as e:          # noqa: BLE001  (a crash in search is itself a finding)
                out["errors"] += 1
                out.setdefault("error_examples", []).append(f"{mode}: {type(e).__name__}: {e}"[:200])
                continue
            for h in hits:
                out["hits"] += 1
                d = docs.get(h.doc_id)
                if h.chunk_id not in ks.chunks or d is None:
                    out["dangling"] += 1
                    continue
                if d["status"] != "active":
                    out["removed_returned"] += 1
                    continue
                if h.chunk_id not in d["chunk_ids"] or h.doc_version != d["version"]:
                    out["superseded_returned"] += 1
                    continue
                if norm(h.text) in tracked["removed"]:
                    out["removed_returned"] += 1
                if norm(h.text) in tracked["superseded"] and norm(h.text) not in tracked["live_texts"]:
                    out["superseded_returned"] += 1
                # citation resolves to the live version: source exists, hash matches manifest, text is in the file
                p = corpus / h.source
                if not p.exists():
                    out["source_missing"] += 1      # file deleted on disk, removal not yet committed (pre-sync)
                    continue
                if file_sha256(p) != d["content_hash"]:
                    out["stale_vs_disk"] += 1   # manifest version is older than the file (pre-sync window)
                    continue
                if p not in cur_text:
                    cur_text[p] = norm(" ".join(pg.text for pg in extract(p).pages))
                if norm(h.text) not in cur_text[p]:
                    out["citation_bad"] += 1
    return out


def track(ks: KnowledgeStore, tracked: dict, before: dict):
    """Update removed/superseded text sets after an event (texts that were live before and are not live now)."""
    now = {norm(ks.chunks[c]["text"]) for c in ks._live if c in ks.chunks}
    gone = set(before) - now
    for t in gone:
        did = before[t]
        d = ks.m["docs"].get(did)
        (tracked["removed"] if d is None or d["status"] != "active" else tracked["superseded"]).add(t)
    tracked["live_texts"] = now
    tracked["removed"] -= now
    tracked["superseded"] -= now


def live_texts(ks):
    return {norm(ks.chunks[c]["text"]): ks.chunks[c]["doc_id"] for c in ks._live if c in ks.chunks}


def gate_ok(p: dict) -> bool:
    return not any(p[k] for k in ("removed_returned", "superseded_returned", "dangling", "citation_bad", "errors"))


def consistent_with_disk(ks: KnowledgeStore, corpus: Path) -> dict:
    files = {p.relative_to(corpus).as_posix(): file_sha256(p) for p in corpus.rglob("*") if p.is_file()
             and not p.name.startswith(".")}
    act = {d["source"]: d["content_hash"] for d in ks.m["docs"].values() if d["status"] in ("active", "duplicate")}
    return {"files": len(files), "tracked": len(act), "match": files == act}


# ------------------------------------------------------------------ scenarios
def edit_fact(p: Path, attr: str, old: str, new: str):
    txt = p.read_text()
    sent_old = SD.FACTS[attr][0].split("{v}")[1]
    needle = f"{old}{sent_old}"
    assert needle in txt, (p, needle)
    p.write_text(txt.replace(needle, f"{new}{sent_old}"))


def scenarios(backend: str) -> dict:
    d = WORK / f"scen_{backend}"
    shutil.rmtree(d, ignore_errors=True)
    corpus = d / "corpus"
    meta = SD.make_corpus(corpus, 40, seed=SEED_CORPUS)
    text_docs = [x for x in meta["docs"] if x["kind"] != "pdf"]
    qs = [q["question"] for q in meta["questions"]][::4] + [q["fact"] for q in meta["questions"]][::4]
    res, tracked = {}, {"removed": set(), "superseded": set(), "live_texts": set()}
    t0 = time.perf_counter()
    ks = KnowledgeStore(d / "store", EMB, corpus, backend=backend)
    r = ks.sync()
    res["initial"] = {"events": r["events"], "embedded": r["embedded"], "s": time.perf_counter() - t0,
                      "verify": ks.verify(), "probe": probe(ks, corpus, qs, tracked)}

    def step(name, fn, extra_q=()):
        before = live_texts(ks)
        info = fn()
        track(ks, tracked, before)
        res[name] = {"info": info, "verify": ks.verify(), "probe": probe(ks, corpus, list(qs) + list(extra_q), tracked)}

    # duplicate: exact copy under another path; then remove the original -> copy promoted
    a = text_docs[0]
    dup_rel = "dups/copy_of_" + Path(a["source"]).name
    (corpus / "dups").mkdir()

    def dup():
        shutil.copy(corpus / a["source"], corpus / dup_rel)
        r = ks.sync()
        return {"events": r["events"], "embedded": r["embedded"], "dup_status": ks.doc_by_source(dup_rel)["status"]}
    step("duplicate_add", dup)

    def dup_promote():
        (corpus / a["source"]).unlink()
        r = ks.sync()
        hits = ks.search(SD.FACTS["port"][0].format(S=a["system"], v=a["values"]["port"]), 5, "lexical")
        return {"events": r["events"], "dup_status": ks.doc_by_source(dup_rel)["status"],
                "top_source_is_copy": bool(hits) and hits[0].source == dup_rel}
    step("duplicate_promote_on_original_removal", dup_promote)

    # incremental update of one fact; old value must vanish, new value must be found, unchanged chunks reused
    b = text_docs[1]
    new_port = "12345"

    def upd():
        edit_fact(corpus / b["source"], "port", b["values"]["port"], new_port)
        r = ks.sync()
        hits = ks.search(SD.FACTS["port"][1].format(S=b["system"]), 10, "lexical")
        return {"events": r["events"], "embedded": r["embedded"], "reused": r["reused_embeddings"],
                "new_value_found": any(new_port in h.text for h in hits),
                "old_value_returned": any(f"port {b['values']['port']}." in h.text and h.source == b["source"] for h in hits)}
    step("incremental_update", upd, [SD.FACTS["port"][0].format(S=b["system"], v=b["values"]["port"])])

    # superseded versions: three successive edits of the same fact
    c = text_docs[2]

    def chain():
        vals, cur = [], c["values"]["timeout"]
        for nv in ("71", "72", "73"):
            edit_fact(corpus / c["source"], "timeout", cur, nv)
            ks.sync()
            vals.append(cur)
            cur = nv
        hits = [h for v in vals for m in MODES for h in ks.search(
            SD.FACTS["timeout"][0].format(S=c["system"], v=v), 10, m, qvec=EMB.embed_query(v))]
        return {"version": ks.doc_by_source(c["source"])["version"],
                "old_values_returned": sum(1 for h in hits if h.source == c["source"]
                                           and any(f"after {v} seconds" in h.text for v in vals))}
    step("superseded_versions", chain)

    # removal
    e = text_docs[3]
    efact = SD.FACTS["logdir"][0].format(S=e["system"], v=e["values"]["logdir"])

    def rem():
        (corpus / e["source"]).unlink()
        r = ks.sync()
        hits = [h for m in MODES for h in ks.search(efact, 10, m, qvec=EMB.embed_query(efact))]
        return {"events": r["events"], "hits_from_removed": sum(h.source == e["source"] for h in hits)}
    step("removal", rem, [efact])

    # no-op sync and reopen
    def noop():
        r = ks.sync()
        return {"events": r["events"], "embedded": r["embedded"]}
    step("noop_sync", noop)
    ks.close()
    t1 = time.perf_counter()
    ks = KnowledgeStore(d / "store", EMB, corpus, backend=backend)
    res["reopen"] = {"load_s": time.perf_counter() - t1, "repair_on_open": ks.load_stats.get("repair_on_open"),
                     "verify": ks.verify(), "probe": probe(ks, corpus, qs, tracked),
                     "disk": consistent_with_disk(ks, corpus)}

    # physical residue of removed / superseded text, before and after compact()
    def residue():
        needles = [e["values"]["logdir"], f"after {c['values']['timeout']} seconds", f"port {b['values']['port']}."]
        out = {}
        for p in sorted((d / "store").rglob("*")):
            if p.is_file():
                data = p.read_bytes()
                n = sum(data.count(x.encode()) for x in needles)
                if n:
                    out[p.relative_to(d / "store").as_posix()] = n
        return out
    res["residue_before_compact"] = residue()
    res["compact"] = ks.compact()
    res["residue_after_compact"] = residue()
    res["manifest_history_note"] = ("manifest keeps per-version history (hash, chunk ids, dates) but no text; "
                                    "removed docs keep their source path and hashes in the manifest")
    res["verify_after_compact"] = ks.verify()
    res["probe_after_compact"] = probe(ks, corpus, qs, tracked)
    ks.close()
    return res


# ------------------------------------------------------------------ interrupted commits (child process)
def child(backend, store, corpus, op, point, target, extra):
    import adaptive_memory.knowledge.vectors as V
    store, corpus = Path(store), Path(corpus)
    ks = KnowledgeStore(store, EMB, corpus, backend=backend, repair_on_open=False)
    die = lambda *a, **k: os._exit(77)  # noqa: E731
    if point == "after_append":
        ks.vec.add = die
    elif point == "after_vec_add":
        ks.vec.save = die
    elif point == "faiss_mid_save":
        if backend != "faiss":
            print("n/a")
            sys.exit(0)
        orig = V._atomic_write_text
        V._atomic_write_text = lambda path, text: die() if path.name == "ids.json" else orig(path, text)
    elif point == "after_vec_save":
        S._atomic_write_text = lambda path, text: die()
    elif point == "mid_manifest":
        def half(path, text):
            tmp = path.with_suffix(path.suffix + ".tmp")
            tmp.write_text(text[: len(text) // 2])
            die()
        S._atomic_write_text = half
    elif point == "after_manifest":
        ks._apply_drops = die
    if op == "add":
        (corpus / target).write_text(extra)
        ks.ingest_file(corpus / target)
    elif op == "update":
        p = corpus / target
        p.write_text(p.read_text().replace(extra.split("|")[0], extra.split("|")[1]))
        ks.ingest_file(p)
    elif op == "remove":
        (corpus / target).unlink()
        ks.remove(target)
    elif op == "sync":
        ks.sync()
    ks.close()
    print("completed-without-crash")
    sys.exit(0)


def crash_matrix(backend: str) -> list[dict]:
    rows = []
    base = WORK / f"crashbase_{backend}"
    shutil.rmtree(base, ignore_errors=True)
    meta = SD.make_corpus(base / "corpus", 12, seed=SEED_CORPUS + 1)
    KnowledgeStore(base / "store", EMB, base / "corpus", backend=backend).sync()
    tdocs = [x for x in meta["docs"] if x["kind"] != "pdf"]
    u, r_ = tdocs[0], tdocs[1]
    up_old = SD.FACTS["port"][0].format(S=u["system"], v=u["values"]["port"])
    up_new = SD.FACTS["port"][0].format(S=u["system"], v="23456")
    qs = [q["fact"] for q in meta["questions"]] + [up_new, "Zephyr lattice protocol uses port 31337"]
    for op in OPS:
        for point in POINTS:
            if op == "remove" and point in ("after_append", "after_vec_add"):
                continue                       # removal appends no chunks and adds no vectors
            d = WORK / f"crash_{backend}_{op}_{point}"
            shutil.rmtree(d, ignore_errors=True)
            shutil.copytree(base, d)
            corpus, store = d / "corpus", d / "store"
            target, extra = {"add": ("notes/zephyr.md", "# Zephyr\n\nThe Zephyr lattice protocol uses port 31337.\n"),
                             "update": (u["source"], f"{up_old}|{up_new}"),
                             "remove": (r_["source"], ""), "sync": ("", "")}[op]
            if op == "sync":                   # several changes in one batch
                p = corpus / u["source"]
                p.write_text(p.read_text().replace(up_old, up_new))
                (corpus / r_["source"]).unlink()
                (corpus / "notes/zephyr.md").write_text("# Zephyr\n\nThe Zephyr lattice protocol uses port 31337.\n")
            pr = subprocess.run([sys.executable, "-W", "ignore", __file__, "child", backend, str(store), str(corpus), op,
                                 point, target, extra], capture_output=True, text=True, timeout=600)
            row = {"backend": backend, "op": op, "point": point, "child_rc": pr.returncode,
                   "child_tail": (pr.stdout + pr.stderr)[-300:]}
            if pr.returncode == 0 and "n/a" in pr.stdout:
                continue
            tracked = {"removed": set(), "superseded": set(), "live_texts": set()}
            try:
                ks = KnowledgeStore(store, EMB, corpus, backend=backend, repair_on_open=False)
                row["open_norepair"] = {"verify": ks.verify(), "probe": probe(ks, corpus, qs, tracked),
                                        "tmp_files": [p.name for p in store.rglob("*.tmp")]}
                ks.close()
            except Exception as e:  # noqa: BLE001
                row["open_norepair"] = {"error": f"{type(e).__name__}: {e}"[:300]}
            try:
                ks = KnowledgeStore(store, EMB, corpus, backend=backend)
                row["open_repair"] = {"repair": ks.load_stats.get("repair_on_open"), "verify": ks.verify(),
                                      "probe": probe(ks, corpus, qs, tracked)}
                s = ks.sync()
                row["after_sync"] = {"events": s["events"], "verify": ks.verify(), "probe": probe(ks, corpus, qs, tracked),
                                     "disk": consistent_with_disk(ks, corpus)}
                ks.close()
            except Exception as e:  # noqa: BLE001
                row["open_repair"] = {"error": f"{type(e).__name__}: {e}"[:300]}
            rows.append(row)
            shutil.rmtree(d, ignore_errors=True)
    return rows


# ------------------------------------------------------------------ random event stress
def stress(backend: str, n_events: int = 200) -> dict:
    rng = random.Random(SEED_STRESS)
    d = WORK / f"stress_{backend}"
    shutil.rmtree(d, ignore_errors=True)
    corpus = d / "corpus"
    meta = SD.make_corpus(corpus, 30, seed=SEED_STRESS)
    pool = SD.make_corpus(d / "pool", 20, seed=SEED_STRESS + 1, start=30)     # documents to add later
    ks = KnowledgeStore(d / "store", EMB, corpus, backend=backend)
    ks.sync()
    tracked = {"removed": set(), "superseded": set(), "live_texts": set()}
    qs = [q["fact"] for q in meta["questions"] + pool["questions"]][::3]
    counts, worst, fails, verify_fail = {}, {}, [], 0
    removed_files: list[tuple[str, bytes]] = []
    t0 = time.perf_counter()
    for i in range(n_events):
        files = sorted(p for p in corpus.rglob("*") if p.is_file())
        text_files = [p for p in files if p.suffix != ".pdf"]
        ev = rng.choice(["edit", "edit", "remove", "readd", "add", "dup", "batch", "reopen"])
        before = live_texts(ks)
        if ev == "edit" and text_files:
            p = rng.choice(text_files)
            p.write_text(p.read_text().replace(" is ", f" is (rev {i}) ", 1))
            ks.ingest_file(p)
        elif ev == "remove" and files:
            p = rng.choice(files)
            removed_files.append((p.relative_to(corpus).as_posix(), p.read_bytes()))
            p.unlink()
            ks.remove(p.relative_to(corpus).as_posix())
        elif ev == "readd" and removed_files:
            rel, data = removed_files.pop(rng.randrange(len(removed_files)))
            (corpus / rel).parent.mkdir(parents=True, exist_ok=True)
            (corpus / rel).write_bytes(data)
            ks.ingest_file(corpus / rel)
        elif ev == "add":
            cand = sorted(p for p in (d / "pool").rglob("*") if p.is_file())
            if cand:
                p = cand[0]
                dst = corpus / p.relative_to(d / "pool")
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(str(p), dst)
                ks.ingest_file(dst)
        elif ev == "dup" and files:
            p = rng.choice(files)
            dst = corpus / "dups" / f"{i}_{p.name}"
            dst.parent.mkdir(exist_ok=True)
            shutil.copy(p, dst)
            ks.ingest_file(dst)
        elif ev == "batch":
            for p in rng.sample(text_files, min(3, len(text_files))):
                p.write_text(p.read_text().replace(" the ", f" the (b{i}) ", 1))
            if files:
                q = rng.choice(files)
                if q.exists():
                    removed_files.append((q.relative_to(corpus).as_posix(), q.read_bytes()))
                    q.unlink()
            ks.sync()
        elif ev == "reopen":
            ks.close()
            ks = KnowledgeStore(d / "store", EMB, corpus, backend=backend)
        ks.flush()
        counts[ev] = counts.get(ev, 0) + 1
        track(ks, tracked, before)
        v = ks.verify()
        verify_fail += not v["ok"]
        if i % 5 == 0 or ev in ("remove", "batch"):
            p = probe(ks, corpus, rng.sample(qs, 20), tracked)
            for k, val in p.items():
                if isinstance(val, int):
                    worst[k] = worst.get(k, 0) + val
            if not gate_ok(p):
                fails.append({"event": i, "type": ev, "probe": p})
    final = ks.sync()
    ks.flush()
    out = {"events": counts, "n_events": n_events, "verify_failures": verify_fail, "probe_totals": worst,
           "gate_failures": fails[:10], "n_gate_failures": len(fails), "final_sync_events": final["events"],
           "final_verify": ks.verify(), "disk": consistent_with_disk(ks, corpus),
           "tracked_removed_texts": len(tracked["removed"]), "tracked_superseded_texts": len(tracked["superseded"]),
           "s": time.perf_counter() - t0}
    ks.close()
    return out


# ------------------------------------------------------------------ stale content in existing working contexts
def working_contexts(backend: str = "faiss") -> list[dict]:
    """Per dev user (k-00..k-07) and rule: the reuse document block right after each K6 document event (before the
    next request) and in the next prompt. Hash embedder + lexical retrieval so that the system's document is
    resident before the event (the condition under test)."""
    ntok = lambda s: max(1, len(s) // 4)  # noqa: E731
    rows = []
    for rebuild in (True, False):
        for u in WC_USERS:
            d = WORK / f"wc_{u}_{int(rebuild)}"
            shutil.rmtree(d, ignore_errors=True)
            meta = KM.make_corpus(d / "corpus", seed=WC_CORPUS_SEED)
            user = KM.make_user(u, meta, seed_base=WC_SEED_BASE)
            ks = KnowledgeStore(d / "store", EMB, d / "corpus", backend=backend)
            ks.sync()
            st = LifecycleStore(d / "m.db")
            for i, ev in enumerate(user["events"]):
                st.assert_fact(user["uid"], ev["text"], slot=ev["slot"], value=ev["value"], valid_from=ev["valid_from"],
                               recorded_at=ev["valid_from"] + f"T12:{i:02d}:00")
            src = KC.Sources(st, user["uid"], ks, EMB.embed_documents, EMB.embed_query, ntok, ks_mode="lexical")
            b = KC.ContextBuilder("stable_m+reuse_d", src, 4096, .5, rebuild_on_doc_change=rebuild)
            rs = user["role_systems"]
            for it in user["k6_session"]:
                if "q" in it:
                    q = it["q"]
                    sysname = rs["prod"] if q["id"].startswith(("MD1", "MD8")) else rs["mig"] if q["id"].startswith("MD3") else ""
                    text = f"{q['q']} {sysname}".strip()      # lexical stand-in for memory-conditioned retrieval
                    ctx = b.build(text, EMB.embed_query(text), [], user["today"], q)
                    rows.append({"rebuild": rebuild, "user": user["uid"], "step": q["id"], "kind": "prompt",
                                 "nonlive_in_prompt": sum(i.key not in ks._live for i in ctx.docs),
                                 "n_docs": len(ctx.docs)})
                    continue
                de = it["doc_event"]
                p = d / "corpus" / de["source"]
                if de["op"] == "update":
                    p.write_text(p.read_text().replace(f"port {de['old']}.", f"port {de['new']}."))
                    ks.ingest_file(p)
                else:
                    p.unlink()
                    ks.remove(de["source"])
                resident = [i for i in b.doc_block if i.key not in ks._live]
                b.on_doc_change()
                rows.append({"rebuild": rebuild, "user": user["uid"], "step": f"doc_{de['op']}", "kind": "event",
                             "nonlive_resident_at_event": len(resident),
                             "nonlive_in_block_after_rule": sum(i.key not in ks._live for i in b.doc_block)})
            st.close()
            ks.close()
            shutil.rmtree(d, ignore_errors=True)
    return rows


def configure(out: Path, seed_corpus: int, seed_stress: int, wc_users, wc_corpus_seed: int, wc_seed_base: int):
    """Used by the held-out runner (experiments/p3k/heldout.py); dev runs use the module defaults."""
    global OUT, WORK, SEED_CORPUS, SEED_STRESS, WC_USERS, WC_CORPUS_SEED, WC_SEED_BASE
    OUT, WORK = Path(out), Path(out) / "work"
    SEED_CORPUS, SEED_STRESS = seed_corpus, seed_stress
    WC_USERS, WC_CORPUS_SEED, WC_SEED_BASE = wc_users, wc_corpus_seed, wc_seed_base


def main():
    shutil.rmtree(OUT, ignore_errors=True)
    WORK.mkdir(parents=True)
    t0 = time.perf_counter()
    res = {"seeds": {"corpus": SEED_CORPUS, "stress": SEED_STRESS, "wc_corpus": WC_CORPUS_SEED, "wc_seed_base": WC_SEED_BASE,
                     "wc_users": list(WC_USERS)}, "embedder": "HashEmbedder(128)", "modes": MODES}
    for be in BACKENDS:
        res[f"scenarios_{be}"] = scenarios(be)
        print(be, "scenarios done", flush=True)
        res[f"crash_{be}"] = crash_matrix(be)
        print(be, "crash matrix done", flush=True)
        res[f"stress_{be}"] = stress(be)
        print(be, "stress done", flush=True)
    res["working_contexts"] = working_contexts()
    res["total_s"] = time.perf_counter() - t0
    (OUT / "results.json").write_text(json.dumps(res, indent=1, default=str))
    shutil.rmtree(WORK, ignore_errors=True)
    print("done", round(res["total_s"], 1), "s")


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "child":
        child(*sys.argv[2:9])
    else:
        main()
