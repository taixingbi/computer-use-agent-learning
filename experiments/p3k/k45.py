"""P3-K4 (LTM + document integration), P3-K5 (context budget and cache) and the P3-K6 generation part (stale document
content in existing working contexts). Dev only: 8 synthetic dev users (k-00..k-07, seeds 8550+), routing gate
calibrated on 4 separate calibration users (k-100..k-103) without generation.

  python experiments/p3k/k45.py k4 | k5 | k6gen | all

Generation runs through the P3-L Runner (Gemma 4 E4B, 32K, parallel 1, temperature 0, 128 max tokens, dispatch guard,
SafetyGuard, power-change pause, sleep guard, server-log alignment of cached tokens).
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "experiments" / "p3l"))

import dev as DEV  # noqa: E402

from adaptive_memory.config import load_config  # noqa: E402
from adaptive_memory.datasets import synth_docs as SD  # noqa: E402
from adaptive_memory.datasets import synth_kmem as KM  # noqa: E402
from adaptive_memory.eval.lifecycle_scoring import ABSTAIN_DEL_RE  # noqa: E402
from adaptive_memory.knowledge.store import KnowledgeStore  # noqa: E402
from adaptive_memory.memory.lifecycle import LifecycleStore  # noqa: E402
from adaptive_memory.policies import history_invalidation as HI  # noqa: E402
from adaptive_memory.policies import knowledge_context as KC  # noqa: E402

DEV.OUT = ROOT / "results" / "p3k"
WORK = ROOT / "results" / "p3k" / "k45_work"
DEV_USERS, CAL_USERS = range(8), range(100, 104)
BUDGETS, SPLITS = [2048, 4096], [0.25, 0.5, 0.75]
SUFFIX = ""
DOC_QUERY = "expand"   # K5/K6 default; overridable with --doc-query after the K4 dev comparison
K4_CFG = {"policy": "retrieve", "budget": 4096, "mem_frac": 0.5}
K6_CFG = {"budget": 4096, "mem_frac": 0.5}
CAP, OUT_RESERVE = 10_000, 128
MCFG = load_config("memory.yaml")
# Held-out settings (protocol section 5/8; both False in every dev run):
NORMALISE = False   # primary score on the answer with markdown backslash escapes removed; raw-answer score kept as *_raw
SEED_IDS = False    # LTM record ids from a per-session seeded generator instead of uuid4 (reproducible citation labels)


def unescape(ans: str) -> str:
    """Scorer normalisation (frozen for held-out): drop markdown backslash escapes, e.g. `q8\\_0` -> `q8_0`."""
    return (ans or "").replace("\\", "")


class _SeededUUID:
    """Drop-in for the `uuid` module inside the memory stores: uuid4() from a seeded RNG."""
    def __init__(self, seed: str):
        import hashlib
        import random as _r
        import uuid as _u
        self._u = _u
        self._rng = _r.Random(int(hashlib.sha256(seed.encode()).hexdigest()[:16], 16))

    def uuid4(self):
        return self._u.UUID(int=self._rng.getrandbits(128), version=4)

    def __getattr__(self, name):
        return getattr(self._u, name)


class seeded_ids:
    """Context manager: LifecycleStore / SQLiteStore record ids are deterministic within the block.
    The memory modules themselves are not modified (they are part of the frozen P3-L code)."""
    def __init__(self, seed: str, enabled: bool = True):
        self.seed, self.enabled = seed, enabled

    def __enter__(self):
        if self.enabled:
            import adaptive_memory.memory.lifecycle as _lc
            import adaptive_memory.memory.store as _st
            self.mods = (_lc, _st)
            self.saved = [m.uuid for m in self.mods]
            g = _SeededUUID(self.seed)
            for m in self.mods:
                m.uuid = g
        return self

    def __exit__(self, *exc):
        if self.enabled:
            for m, u in zip(self.mods, self.saved):
                m.uuid = u
        return False


def score_answer(q, ans) -> dict:
    """Primary score (normalised when NORMALISE) plus, when NORMALISE, the dev scorer on the raw answer as *_raw."""
    if not NORMALISE:
        return score(q, ans)
    raw = score(q, ans)
    return {**score(q, unescape(ans)), **{f"{k}_raw": v for k, v in raw.items()}}


class KSEmb:
    """KnowledgeStore embedder over the Runner's cached Nomic client (same prefixes as everywhere)."""
    def __init__(self, emb):
        self.e, self.dim, self.model = emb, MCFG["embedding_dim"], MCFG["embedding_model"]

    def embed_documents(self, texts):
        return self.e.docs(texts)

    def embed_query(self, text):
        return self.e.query(text)


def ks_mode() -> str:
    p = ROOT / "results/p3k/k3_dev/results.json"
    sel = json.loads(p.read_text())["selection"]["selected"] if p.exists() else "dense"
    return {"lexical": "lexical", "dense": "dense"}.get(sel, "hybrid")


def build_ltm(path: Path, user: dict) -> LifecycleStore:
    if path.exists():
        path.unlink()
    st = LifecycleStore(path)
    for i, ev in enumerate(user["events"]):
        apply_mem_event(st, user["uid"], ev, i)
    return st


def apply_mem_event(st, uid, ev, i):
    f, kind = st.assert_fact(uid, ev["text"], slot=ev["slot"], value=ev["value"], valid_from=ev["valid_from"],
                             recorded_at=ev["valid_from"] + f"T12:{i % 60:02d}:00")
    st.add_raw(uid, ev["raw"], date=ev["valid_from"], turn_idx=i)
    return f, kind


def gold(user, q, ltm, ks):
    mem = []
    for slot, need in q.get("mem", []):
        if need == "current":
            f = ltm.active_slot(user["uid"], slot)
            mem += [KC.label("m", f.id)] if f else []
        else:
            mem += [KC.label("m", f.id) for f in ltm.history_of(user["uid"], slot) if f.status != "active"]
    docs = []
    for dq in q.get("doc", []):
        docs.append([KC.label("d", c) for c in SD.gold_chunks(ks, dq)])
    return mem, docs


def score(q, ans):
    ans = ans or ""
    ab = bool(ABSTAIN_DEL_RE.search(ans))
    if q.get("yesno"):
        yes, no = DEV.has(ans, "yes"), DEV.has(ans, "no")
        return {"correct": yes and not no, "stale": no and not yes, "abstained": ab}
    st = any(DEV.has(ans, v) for v in q["stale"])
    if q.get("removed"):
        return {"correct": ab and not st, "stale": st, "abstained": ab}
    ok = any(DEV.has(ans, v) for v in q["expect"])
    return {"correct": ok, "stale": st and not ok, "abstained": ab}


def cite(q, ans, ctx, gm, gd):
    c = KC.citations(ans)
    labs = ctx.labels()
    mem_c = {x for x in c if x[0] in "mr"}
    doc_c = {x for x in c if x[0] == "d"}
    out = {"cited": sorted(c), "cite_valid": c <= labs, "n_cited": len(c)}
    if gm:
        out["cite_gold_mem"] = bool(set(gm) & c)
    if gd:
        out["cite_gold_doc"] = all(bool(set(g) & c) for g in gd)
    if q["cat"] == "M":
        out["misattributed"] = bool(doc_c) and not mem_c
    elif q["cat"] == "D":
        out["misattributed"] = bool(mem_c) and not doc_c
    return out


def make_ks(run, corpus: Path, store: Path) -> KnowledgeStore:
    if store.exists():
        shutil.rmtree(store)
    ks = KnowledgeStore(store, KSEmb(run.emb), corpus, backend="faiss")
    ks.sync()
    return ks


def session(run, exp, user, ks, cfg, items, mode, gate=None, routing="both", rebuild=True, corpus=None, doc_query=None,
            stm_scrub=False, history_rule=None, corpus_meta=None):
    """stm_scrub (dev rule, k6gen_scrub): on a document change, drop recent-conversation turns whose answer cited a
    document chunk that is no longer live.
    history_rule (frozen held-out rule, policies/history_invalidation.py): None | "remove" (ordinary removal/update at
    every document event) | "forget_on_remove" (the removal event is an explicit request to forget; updates use
    "remove"). corpus_meta is used only to LOG ground truth (which entries carry the changed value), never by the rule."""
    doc_query = doc_query or DOC_QUERY
    uid = user["uid"]
    tagu = f"{exp}_{uid}_{cfg['policy']}_{cfg['budget']}_{cfg['mem_frac']}_{routing}_{int(rebuild)}_{doc_query}_{int(stm_scrub)}"
    lab2key = {}                     # citation label -> chunk key, for every document item shown in this session
    with seeded_ids(f"ltm_{uid}", SEED_IDS):   # per user, not per arm: the same fact has the same label in every arm
        _session(run, exp, user, ks, cfg, items, mode, gate, routing, rebuild, corpus, doc_query, stm_scrub, tagu, lab2key,
                 history_rule, corpus_meta)


def _gt_values(de, corpus_meta):
    if corpus_meta is None:
        return []
    if de["op"] == "update":
        return [de["old"]]
    vals = {d["source"]: d["values"] for d in corpus_meta["docs"]}
    others = {v for src, vs in vals.items() if src != de["source"] for v in vs.values()}
    return [v for v in vals[de["source"]].values() if v not in others]


def _carries(text, values):
    import re
    a = (text or "").lower().replace("\\", "")
    return any(re.search(r"(?<![\w/.])" + re.escape(v.lower()) + r"(?![\w/])", a) for v in values)


def _session(run, exp, user, ks, cfg, items, mode, gate, routing, rebuild, corpus, doc_query, stm_scrub, tagu, lab2key,
             history_rule=None, corpus_meta=None):
    assert history_rule in (None, "remove", "forget_on_remove"), history_rule
    uid = user["uid"]
    shown, changes, support = {}, [], [e["text"] for e in user["events"]] + [e["raw"] for e in user["events"]]
    gt_hist = []                     # ground-truth changed values per document event (logging only)
    ltm = build_ltm(run.out / "stores" / f"{tagu}.db", user)
    src = KC.Sources(ltm, uid, ks, run.emb.docs, run.emb.query, run.ntok, ks_mode=mode)
    b = KC.ContextBuilder(cfg["policy"], src, cfg["budget"], cfg["mem_frac"], routing=routing, gate=gate,
                          rebuild_on_doc_change=rebuild, doc_query=doc_query)
    stm, n_ev = [], len(user["events"])
    prev_ids = None
    for t, it in enumerate(items):
        run.checks()
        if "event" in it:
            f, kind = apply_mem_event(ltm, uid, it["event"], n_ev + t)
            support += [it["event"]["text"], it["event"]["raw"]]
            b.on_memory_update(f)
            run.write({"tag": run.tag, "exp": exp, "user": uid, "turn": t, "event": "memory_update", "kind": kind,
                       "strategy": cfg["policy"], "budget": cfg["budget"], "mem_frac": cfg["mem_frac"]})
            continue
        if "doc_event" in it:
            de = it["doc_event"]
            p = corpus / de["source"]
            before = HI.snapshot(ks)          # every arm: needed to MEASURE disclosure even without invalidation
            t0 = time.perf_counter()
            if de["op"] == "update":
                txt = p.read_text()
                needle = f"port {de['old']}."
                assert needle in txt, (de, p)
                p.write_text(txt.replace(needle, f"port {de['new']}."))
                r = ks.ingest_file(p)
            else:
                r = ks.remove(de["source"])
            ks.flush()
            t_store = time.perf_counter() - t0
            b.on_doc_change()
            n_scrubbed = 0
            if stm_scrub:
                keep = [e for e in stm if all(lab2key.get(c, c) in ks._live for c in e[2])]
                n_scrubbed, stm = len(stm) - len(keep), keep
            inv = {}
            gtv = _gt_values(de, corpus_meta)
            gt_hist.append(gtv)
            hmode = "forget" if (history_rule == "forget_on_remove" and de["op"] == "remove") else "remove"
            ch = HI.describe_change(ks, before, support, hmode)
            changes.append(ch)
            if history_rule:
                ents = [HI.Entry(e[0], e[1], e[2], e[3]) for e in stm]
                kept, dropped, inv_s = HI.invalidate(ents, ch, shown, ks)
                keep_turns = {e.meta["turn"] for e in kept}
                gt = []
                for e in ents:
                    rel = any(sp["source"] == de["source"] and (de["op"] == "remove" or sp["attr"] == de.get("attr"))
                              for sp in e.meta.get("doc", []))
                    car = _carries(e.answer, gtv)
                    gt.append({"turn": e.meta["turn"], "qid": e.meta["qid"], "carries": car, "related": rel,
                               "dropped": e.meta["turn"] not in keep_turns,
                               "why": next((w for x, w in dropped if x.meta["turn"] == e.meta["turn"]), [])})
                stm = [e for e in stm if e[3]["turn"] in keep_turns]
                inv = {"history_mode": hmode, "invalidation_s": inv_s, "n_entries": len(ents), "n_dropped": len(dropped),
                       "n_unsupported_tokens": len(ch.unsupported), "n_forget_values": len(ch.forget_values),
                       "entries_gt": gt}
            run.write({"tag": run.tag, "exp": exp, "user": uid, "turn": t, "event": f"doc_{de['op']}",
                       "strategy": cfg["policy"], "rebuild_rule": rebuild, "doc_event_s": time.perf_counter() - t0,
                       "store_s": t_store,
                       "ks_event": {k: v for k, v in r.items() if not isinstance(v, (list, dict))},
                       "verify": ks.verify(), "stm_scrub": stm_scrub, "stm_scrubbed": n_scrubbed,
                       "history_rule": history_rule, **inv})
            continue
        q = it["q"]
        fresh = q["q"] not in run.emb.qcache
        t0 = time.perf_counter()
        qv = run.emb.query(q["q"])
        t1 = time.perf_counter()
        ctx = b.build(q["q"], qv, [(a, c) for a, c, *_ in stm[-2:]], user["today"], q)
        lab2key.update({i.label: i.key for i in ctx.docs})
        shown.update({i.label: HI.record(ks, i.key) for i in ctx.docs if i.key in ks.chunks})
        t2 = time.perf_counter()
        total = run.ntok(ctx.prompt)
        gm, gd = gold(user, q, ltm, ks)
        labs = ctx.labels()
        live = ks._live
        cur_ver = {d["doc_id"]: d["version"] for d in ks.m["docs"].values() if d["status"] == "active"}
        nonlive = [i for i in ctx.docs if i.key not in live]
        superseded = [i for i in nonlive if i.meta["doc_id"] in cur_ver and i.meta["doc_version"] < cur_ver[i.meta["doc_id"]]]
        meta = {"tag": run.tag, "exp": exp, "user": uid, "turn": t, "qid": q["id"], "cat": q["cat"],
                "turn_kind": q.get("turn_kind", "first"), "strategy": cfg["policy"], "budget": cfg["budget"],
                "mem_frac": cfg["mem_frac"], "routing": routing, "rebuild_rule": rebuild, "ks_mode": mode, "doc_query": doc_query,
                "stm_scrub": stm_scrub, "history_rule": history_rule,
                "query_embed_s": (t1 - t0) if fresh else None, "build_s": t2 - t1, "sections": ctx.sections,
                "prompt_tokens_local": total, "evidence_tokens": ctx.sections["memory"] + ctx.sections["raw"] + ctx.sections["docs"],
                "route": ctx.routing, "builder": ctx.stats, "n_mem": sum(i.kind == "mem" for i in ctx.personal),
                "n_raw": sum(i.kind == "raw" for i in ctx.personal), "n_docs": len(ctx.docs),
                "mem_cov": (all(x in labs for x in gm) if gm else None),
                "mem_cov_any": (any(x in labs for x in gm) if gm else None),
                "doc_cov": (all(any(x in labs for x in g) for g in gd) if gd else None),
                "ctx_nonlive_doc_items": len(nonlive), "ctx_superseded_doc_items": len(superseded),
                "ctx_removed_doc_items": len(nonlive) - len(superseded),
                "doc_ids_in_ctx": sorted({i.meta["doc_id"] for i in ctx.docs}),
                "question": q["q"], "expect": q["expect"], "stale_values": q["stale"]}
        # disclosure: changed-and-unsupported content of any earlier document event in the new prompt (question excluded)
        # and the ground-truth changed values (logged for every arm, including the no-invalidation baseline)
        body = ctx.prompt.replace(q["q"], " ")
        meta["prompt_disclosed_tokens"] = sorted(set().union(*(HI.disclosed(body, c) for c in changes))) if changes else []
        meta["prompt_carries_changed_value"] = _carries(body, sum(gt_hist, [])) if gt_hist else False
        if total + OUT_RESERVE > CAP:
            run.write({**meta, "skipped": "over_cap"})
            continue
        res, ids = run.send(ctx.prompt, meta)
        if res is None:
            run.write({**meta, "skipped": "dispatch_guard"})
            continue
        ans = res.get("answer") or ""
        reuse = DEV.LC.common_prefix(prev_ids, ids) if prev_ids is not None else 0
        prev_ids = ids
        dcit = sorted(x for x in KC.citations(ans) if x.startswith("d:"))
        res_cite = [HI.resolve(c, shown, ks)[0] for c in dcit]
        run.write({**meta, **res, **score_answer(q, ans), **cite(q, ans, ctx, gm, gd), "pred_reusable_prefix": reuse,
                   "cite_doc_resolution": res_cite,
                   "cite_resolves_current": all(x in ("live", "same_content") for x in res_cite),
                   "answer_carries_changed_value": _carries(ans, sum(gt_hist, [])) if gt_hist else False})
        # unknown d-labels (cited but never shown) map to themselves and so never count as live -> scrubbed too
        stm.append((q["q"], ans[:300], dcit, {"qid": q["id"], "doc": q.get("doc", []), "turn": t}))
    ltm.close()


def calibrate_gate(run, corpus_meta, ks, mode) -> dict:
    """Thresholds on best dense similarity per source, maximising balanced accuracy of 'source needed' on separate
    calibration users (no generation, no dev users)."""
    pts = {"mem": [], "docs": []}
    for u in CAL_USERS:
        user = KM.make_user(u, corpus_meta)
        ltm = build_ltm(run.out / "stores" / f"cal_{u}.db", user)
        src = KC.Sources(ltm, user["uid"], ks, run.emb.docs, run.emb.query, run.ntok, ks_mode=mode)
        mem = src.memory()
        for q in user["questions"]:
            qv = run.emb.query(q["q"])
            r = src.rank(mem, qv)
            pts["mem"].append((r[0][1] if r else 0.0, q["cat"] in ("M", "MD")))
            pts["docs"].append((src.best_dense_doc(qv), q["cat"] in ("D", "MD")))
        ltm.close()
    out = {}
    for k, p in pts.items():
        vals = sorted({s for s, _ in p})
        best = (0, None)
        for a, b2 in zip(vals, vals[1:]):
            th = (a + b2) / 2
            tp = sum(1 for s, y in p if y and s >= th)
            tn = sum(1 for s, y in p if not y and s < th)
            pos, neg = sum(y for _, y in p), sum(not y for _, y in p)
            bal = (tp / pos + tn / neg) / 2
            if bal > best[0]:
                best = (bal, th)
        out[k] = best[1]
        out[f"{k}_balanced_acc_cal"] = best[0]
    out["n_cal_questions"] = len(pts["mem"])
    return out


def setup(run):
    corpus = WORK / "kcorpus"
    if corpus.exists():
        shutil.rmtree(corpus)
    meta = KM.make_corpus(corpus)
    SD.save(meta, WORK / "kcorpus.json")
    ks = make_ks(run, corpus, WORK / "ks_shared")
    return corpus, meta, ks


def k4():
    run = DEV.Runner("k4_dev" + SUFFIX)
    try:
        corpus, meta, ks = setup(run)
        mode = ks_mode()
        gate = calibrate_gate(run, meta, ks, mode)
        (run.out / "gate.json").write_text(json.dumps(gate, indent=1))
        for u in DEV_USERS:
            user = KM.make_user(u, meta)
            base = [it for it in user["session"] if "q" in it and it["q"]["turn_kind"] == "first" and it["q"]["id"] != "M3b"]
            for dq in ("plain", "expand"):
                for routing in ("both", "gate", "oracle"):
                    session(run, "k4", user, ks, K4_CFG, base, mode, gate=gate, routing=routing, doc_query=dq)
            print(f"k4 {user['uid']} done", flush=True)
    finally:
        run.finish()


def k5():
    run = DEV.Runner("k5_dev" + SUFFIX)
    try:
        corpus, meta, ks = setup(run)
        mode = ks_mode()
        for u in DEV_USERS:
            user = KM.make_user(u, meta)
            for B in BUDGETS:
                for fm in SPLITS:
                    for pol in KC.POLICIES:
                        session(run, "k5", user, ks, {"policy": pol, "budget": B, "mem_frac": fm}, user["session"], mode)
            print(f"k5 {user['uid']} done", flush=True)
    finally:
        run.finish()


def k6gen(arms=None):
    """arms: (policy, rebuild_rule, stm_scrub). Default = the original three; `k6gen_scrub` adds the scrub arms."""
    arms = arms or (("retrieve", True, False), ("stable_m+reuse_d", True, False), ("stable_m+reuse_d", False, False))
    run = DEV.Runner(("k6gen_scrub_dev" if any(a[2] for a in arms) else "k6gen_dev") + SUFFIX)
    try:
        corpus, meta, _ = setup(run)
        mode = ks_mode()
        for u in DEV_USERS:
            user = KM.make_user(u, meta)
            for pol, rebuild, scrub in arms:
                d = WORK / "k6" / f"{user['uid']}_{pol}_{int(rebuild)}_{int(scrub)}"
                if d.exists():
                    shutil.rmtree(d)
                shutil.copytree(corpus, d / "corpus")
                ks = make_ks(run, d / "corpus", d / "store")
                session(run, "k6gen", user, ks, {"policy": pol, **K6_CFG}, user["k6_session"], mode,
                        rebuild=rebuild, corpus=d / "corpus", stm_scrub=scrub)
            print(f"k6gen {user['uid']} done", flush=True)
    finally:
        run.finish()


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("what", choices=["k4", "k5", "k6gen", "k6gen_scrub", "all"])
    ap.add_argument("--users", type=int, default=8, help="number of dev users (smoke: 1)")
    ap.add_argument("--doc-query", default="expand", choices=["plain", "expand", "multi"])
    ap.add_argument("--suffix", default="", help="tag suffix (smoke runs never overwrite dev results)")
    a = ap.parse_args()
    DEV_USERS = range(a.users)
    DOC_QUERY = a.doc_query
    SUFFIX = a.suffix
    WORK.mkdir(parents=True, exist_ok=True)
    if a.what == "k6gen_scrub":    # added after the first K6-gen dev run found stale values re-entering via STM
        k6gen((("retrieve", True, True), ("stable_m+reuse_d", True, True)))
    for w in (["k4", "k6gen", "k5"] if a.what == "all" else [a.what] if a.what != "k6gen_scrub" else []):
        globals()[w]()
