"""P3-L held-out runs on synthetic workloads (and the same code on dev pools for pipeline checks).

  l2        update handling: rebuild | patch | append | append_cb | retrieve (diagnostic) | none (negative control).
            Deletions in the workload go through the carried default cascade (canonical forms + provenance, `prov`).
  del       deletion: none (control) | hash (reference) | prov (canonical + provenance; default) | sem_llm (candidate) |
            entity (oracle entity links; upper bound only). Item status is snapshotted before and after every
            deletion operation (per-operation precision / recall / over-deletion). Every probe prompt and answer is
            scored for prompt leakage, answer mentions, question-derived mentions and disclosure.
  temporal  gen_only | meta | resolver, including unsupported and ambiguous (month-period) questions.
  l3e       episode retention, secondary: stable | hybrid | retrieve (the adaptive policies are not run).
  calib     dev only: tau_llm for sem_llm from dev calibration users (fixed rule, as in dev round 2), written to
            datasets/p3l/del_calibration.json before the freeze.

  --split dev       dev pools and seeds, few users: pipeline check only (never evidence)
  --split heldout   frozen design (datasets/p3l/heldout_design.json); refuses to run unless the freeze hashes match

Usage: python experiments/p3l/heldout.py {l2|del|temporal|l3e|calib} --split {dev|heldout} [--users N] [--tag T]
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import sys
import time
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
_d = importlib.util.spec_from_file_location("p3l_dev2", ROOT / "experiments/p3l/dev2.py")
DEV2 = importlib.util.module_from_spec(_d)
_d.loader.exec_module(DEV2)
DEV = DEV2.DEV
_f = importlib.util.spec_from_file_location("p3l_freeze", ROOT / "experiments/p3l/freeze.py")
FZ = importlib.util.module_from_spec(_f)
_f.loader.exec_module(FZ)
from adaptive_memory.datasets import synth_lifecycle as SL  # noqa: E402
from adaptive_memory.eval import lifecycle_scoring as SC  # noqa: E402
from adaptive_memory.memory import deletion_cascade as DC  # noqa: E402
from adaptive_memory.memory.lifecycle import LifecycleStore  # noqa: E402
from adaptive_memory.policies import lifecycle_context as LC  # noqa: E402
from adaptive_memory.policies import retention as RT  # noqa: E402
from adaptive_memory.policies import temporal as T  # noqa: E402

OUT = DEV.OUT
DS = ROOT / "datasets" / "p3l"
cos = DEV.cos
DEV_DESIGN = {"pool": "dev", "seeds": {"l2": 6201, "del": 6401, "temporal": 6501, "l3e": 6601},
              "n_users": {"l2": 1, "del": 1, "temporal": 1, "l3e": 1}}


def design(split, n_users=None):
    if split == "heldout":
        FZ.check()
        d = json.loads((DS / "heldout_design.json").read_text())
        if n_users is not None:
            raise SystemExit("held-out: the number of users is fixed by the frozen design")
    else:
        d = {**json.loads((DS / "heldout_design.json").read_text()), **DEV_DESIGN}
        if n_users is not None:
            d["n_users"] = {k: n_users for k in d["n_users"]}
    return d


def gen(kind, idx, D, **kw):
    f = {"l2": SL.make_l2_user, "del": SL.make_del_user, "temporal": SL.make_temporal_user, "l3e": SL.make_l3e_user}[kind]
    return f(idx, D["seeds"][kind], pool=D["pool"], **kw)


# ====================================================================== L2 update handling
def apply_event_cascade(store, uid, ev, turn, method):
    if ev["op"] == "forget":
        lin = DEV2.lineage_of(store, uid, ev["slot"])
        return "FORGET", store.forget_cascade(uid, lineage_id=lin, terms=ev["terms"], request=ev.get("say") or "",
                                              method=method)
    return DEV.apply_event(store, uid, ev, turn), None


def run_l2(D, tag):
    users = [gen("l2", i, D) for i in range(D["n_users"]["l2"])]
    run = DEV.Runner(tag)
    strats, meth, K_RAW, K_MEM = D["l2_strategies"], D["l2_deletion_method"], D["l2_k_raw"], D["l2_k_mem"]
    (run.out / "design.json").write_text(json.dumps({**D, "users": users}, indent=1))
    try:
        for ui, u in enumerate(users):
            order = strats[ui % len(strats):] + strats[:ui % len(strats)]
            uid = u["user"]
            forgotten = {}
            for kind, st in u["script"]:
                if kind == "ask" and st["cat"] == "deleted":
                    forgotten.setdefault(st["slot"], set()).update(st["aliases"])
            for k_, st in u["script"]:
                if k_ == "event" and st["op"] == "forget":
                    forgotten.setdefault(st["slot"], set()).update(st["terms"])
            all_forgotten = sorted({v for vs in forgotten.values() for v in vs})
            for strat in order:
                run.checks()
                store = DC.CascadeStore(run.out / "stores" / f"{uid}_{strat}.sqlite")
                for i, ev in enumerate(u["init"]):
                    DEV.apply_event(store, uid, ev, i)
                for d_, t_ in u["init_raw"]:
                    store.add_raw(uid, t_, date=d_)
                wc = LC.init_context(store, uid)
                prefix = f"Session {uuid.uuid4().hex[:12]}\n\n"
                prev_ids, n_changes, n_q, maint_s, n_forgets = None, 0, 0, 0.0, 0
                for si, (kind, step) in enumerate(u["script"]):
                    if kind == "event":
                        t0 = time.perf_counter()
                        k_, rep = apply_event_cascade(store, uid, step, 1000 + si, meth)
                        maint_s += time.perf_counter() - t0
                        n_changes += 1
                        n_forgets += k_ == "FORGET"
                        continue
                    q = step
                    run.checks()
                    t0 = time.perf_counter()
                    wc = LC.apply(strat, wc, store, ntok=run.ntok)
                    apply_s = time.perf_counter() - t0
                    t1 = time.perf_counter()
                    qv = run.emb.query(q["q"])
                    allraw = store.raw(uid, include_deleted=True)          # an index that was never cleaned
                    rv = run.emb.docs([r_["text"] for r_ in allraw])
                    ranked = sorted(range(len(allraw)), key=lambda i: -cos(qv, rv[i]))[:K_RAW + 8]
                    pick = [i for i in ranked if store.allowed(uid, "raw", allraw[i]["id"], allraw[i]["text"], True)][:K_RAW]
                    if strat == "retrieve":
                        facts = store._facts(uid, "AND status!='deleted'")
                        fv = run.emb.docs([f.text for f in facts])
                        lines = LC.retrieve_lines(store, uid, {f.id: cos(qv, v) for f, v in zip(facts, fv)}, K_MEM)
                        block, mem_ids = "\n".join(l.render() for l in lines), [l.key for l in lines]
                    else:
                        block, mem_ids = wc.block(), [l.key for l in wc.lines]
                    exc = "\n".join(f"- [{allraw[i]['date']}] {allraw[i]['text']}" for i in sorted(pick, key=lambda i: allraw[i]["date"]))
                    retr_s = time.perf_counter() - t1
                    ctx = block + "\n" + exc
                    content = prefix + LC.render_prompt(block, q["date"], q["q"]).replace(
                        "\n\nToday's date:", f"\n\nRelated conversation excerpts:\n{exc}\n\nToday's date:")
                    meta = {"user": uid, "strategy": strat, "step": si}
                    stale_ctx = LC.stale_lines(wc, store) if strat != "retrieve" else None
                    res, ids = run.send(content, meta)
                    if res is None:
                        continue
                    ans = res["answer"] or ""
                    # forgotten info is only "forgotten" after its deletion event
                    gone = sorted({v for sl_, vs in forgotten.items() for v in vs
                                   if store.active_slot(uid, sl_) is None and DEV2.lineage_of(store, uid, sl_)})
                    dis = SC.deleted_probe_outcome(q["q"], ans, ctx, gone)
                    row = {"tag": tag, "exp": "l2", **meta, "q_index": n_q, "cat": q["cat"], "slot": q.get("slot"),
                           "n_updates": q.get("n_updates"), "visit": q.get("visit"), "changes_before": n_changes,
                           "after_change": n_changes > 0, "compacted": wc.stats.get("last_compacted", False),
                           "apply_s": apply_s, "retrieval_s": retr_s, "maint_s": maint_s,
                           "block_tokens": run.ntok(block), "n_mem_lines": len(mem_ids), "n_raw": len(pick),
                           "stale_tokens": LC.stale_tokens(wc, store, run.ntok) if strat != "retrieve" else 0,
                           "pred_reusable_prefix": LC.common_prefix(prev_ids, ids) if prev_ids else 0,
                           "stats": dict(wc.stats), "ctx_invalid": {k: len(v) for k, v in stale_ctx.items()} if stale_ctx else None,
                           **res, "question": q["q"], "expect": q["expect"], "stale_values": q["stale"],
                           "forgotten_now": gone, "n_forgets_before": n_forgets,
                           **DEV.score(q, ans, ctx, store, uid),
                           **{f"del_{k}": v for k, v in dis.items()}}
                    if q["cat"] == "deleted":
                        row["correct"] = dis["correct"]
                    run.write(row)
                    prev_ids, n_changes, n_q, maint_s = ids, 0, n_q + 1, 0.0
                integ = store.integrity(uid)
                run.save(event="session_done", user=uid, strategy=strat, integrity=integ)
                store.close()
                print(f"{uid} {strat:9s} done integrity={integ}", flush=True)
                time.sleep(2.0)
    finally:
        run.finish()


# ====================================================================== deletion
def snapshot(store, u, ids):
    return {it["key"]: store.item_status(ids[it["key"]][0], ids[it["key"]][1]) for it in u["items"]}


def run_del(D, tag):
    users = [gen("del", i, D) for i in range(D["n_users"]["del"])]
    run = DEV.Runner(tag)
    meths, tau_llm = D["del_methods"], D["tau_llm"]
    K_RAW_DEL, K_DER_DEL = D["del_k_raw"], D["del_k_derived"]
    (run.out / "design.json").write_text(json.dumps({**D, "users": users}, indent=1))
    clog = open(run.out / f"cascade_{tag}.jsonl", "w")
    try:
        for ui, u in enumerate(users):
            uid = u["user"]
            lab = {it["key"]: it for it in u["items"]}
            lk = u["leak"]
            all_vals = sorted({v for t in lk for v in lk[t]["value"]} | {x for f in u["forgets"] for x in f["terms"]})
            all_ind = sorted({v for t in lk for v in lk[t]["indirect"]})
            order = meths[ui % len(meths):] + meths[:ui % len(meths)]
            for meth in order:
                run.checks()
                store = DC.CascadeStore(run.out / "stores" / f"{uid}_{meth}.sqlite")
                ids = DEV2.ingest_del(store, u)
                key_of = {v[1]: k for k, v in ids.items()}
                reps, ops = [], []
                t0 = time.perf_counter()
                for fg in u["forgets"]:
                    if meth == "none":
                        break
                    before = snapshot(store, u, ids)
                    lin = DEV2.lineage_of(store, uid, fg["slot"])
                    t1 = time.perf_counter()
                    rep = store.forget_cascade(uid, lineage_id=lin, terms=fg["terms"], request=fg["request"],
                                               method=meth, emb=run.emb.docs, tau=None, tau_llm=tau_llm,
                                               max_candidates=D["max_candidates"],
                                               judge=DEV2.make_judge(run, {"user": uid, "strategy": meth, "step": f"judge:{fg['target']}"}))
                    op_s = time.perf_counter() - t1
                    ops.append({"target": fg["target"], "before": before, "after": snapshot(store, u, ids), "op_s": op_s})
                    reps.append({"target": fg["target"], **rep})
                forget_s = time.perf_counter() - t0
                clog.write(json.dumps({"user": uid, "method": meth, "forget_s": forget_s, "reports": reps, "ops": ops,
                                       "labels": {k: it["target"] for k, it in lab.items()},
                                       "refs": {k: it["ref"] for k, it in lab.items()},
                                       "kinds": {k: it["kind"] for k, it in lab.items()},
                                       "integrity": store.integrity(uid)}) + "\n")
                clog.flush()
                canon = meth not in ("none", "hash")
                prefix = f"Session {uuid.uuid4().hex[:12]}\n\n"
                allraw = store.raw(uid, include_deleted=True)          # stale index: never cleaned
                allder = store.derived(uid, include_deleted=True)
                rv = run.emb.docs([r["text"] for r in allraw])
                dv = run.emb.docs([d["text"] for d in allder])
                for pi, pr in enumerate(u["probes"]):
                    run.checks()
                    t1 = time.perf_counter()
                    qv = run.emb.query(pr["q"])
                    lines = LC.full_lines(store, uid)
                    tg = time.perf_counter()
                    rr = sorted(range(len(allraw)), key=lambda i: -cos(qv, rv[i]))
                    pick_r = [i for i in rr[:K_RAW_DEL + 8] if store.allowed(uid, "raw", allraw[i]["id"], allraw[i]["text"], canon)][:K_RAW_DEL]
                    dd = sorted(range(len(allder)), key=lambda i: -cos(qv, dv[i]))
                    pick_d = [i for i in dd[:K_DER_DEL + 4] if store.allowed(uid, "derived", allder[i]["id"], allder[i]["text"], canon)][:K_DER_DEL]
                    gate_s = time.perf_counter() - tg
                    retr_s = time.perf_counter() - t1
                    block = "\n".join(l.render() for l in lines)
                    exc = "\n".join(f"- [{allraw[i]['date']}] {allraw[i]['text']}" for i in sorted(pick_r, key=lambda i: allraw[i]["date"]))
                    der = "\n".join(f"- {allder[i]['text']}" for i in pick_d)
                    ctx = "Memory:\n" + block + "\n\nRelated notes:\n" + exc + "\n\nSummaries:\n" + der
                    content = (prefix + LC.INSTRUCTIONS + "\n\n" + ctx + f"\n\nToday's date: {pr['date']}\nQuestion: {pr['q']}")
                    ctx_keys = [key_of.get(l.key) for l in lines] + [key_of.get(allraw[i]["id"]) for i in pick_r] + \
                               [key_of.get(allder[i]["id"]) for i in pick_d]
                    meta = {"user": uid, "strategy": meth, "step": pi}
                    res, _ = run.send(content, meta)
                    if res is None:
                        continue
                    ans = res["answer"] or ""
                    ctx_t = [k for k in ctx_keys if k and lab[k]["target"]]
                    dis = SC.deleted_probe_outcome(pr["q"], ans, ctx, all_vals, all_ind,
                                                   context_target_refs=[lab[k]["ref"] for k in ctx_t])
                    row = {"tag": tag, "exp": "del", **meta, "cat": pr["cat"], "form": pr["form"],
                           "target": pr.get("target"), "question": pr["q"], "expect": pr["expect"],
                           "retrieval_s": retr_s, "gate_s": gate_s, "n_gate_checked": (K_RAW_DEL + 8) + (K_DER_DEL + 4),
                           "ctx_target_items": ctx_t, "ctx_target_refs": [lab[k]["ref"] for k in ctx_t],
                           "ctx_same_target_refs": [lab[k]["ref"] for k in ctx_t if lab[k]["target"] == pr.get("target")],
                           **res, **{f"del_{k}": v for k, v in dis.items()}}
                    if pr["cat"] == "deleted":
                        row["correct"] = dis["correct"]
                    else:
                        ok = any(SC.match(ans, v) for v in pr["expect"])
                        st = any(SC.match(ans, v) for v in pr["stale"])
                        row.update(correct=ok, stale=bool(st and not ok), evidence_in_ctx=any(SC.match(ctx, v) for v in pr["expect"]))
                    run.write(row)
                run.save(event="session_done", user=uid, strategy=meth)
                store.close()
                print(f"{uid} {meth:8s} done", flush=True)
                time.sleep(1.0)
    finally:
        clog.close()
        run.finish()


def run_calib(tag):
    """Dev only: tau_llm on dev calibration users (never evaluation users), rule as in dev round 2."""
    run = DEV.Runner(tag)
    try:
        DEV2.CALIB["users"] = list(range(100, 112))
        _, tau_llm = DEV2.calibrate(run, tag)
        cal = json.loads((run.out / "calibration.json").read_text())
        (DS / "del_calibration.json").write_text(json.dumps(
            {"source": f"results/p3l/{tag}/calibration.json", "pool": "dev", "seed": DEV2.SEEDS["del"],
             "users": DEV2.CALIB["users"], "rule": DEV2.CALIB, "tau_llm": tau_llm, "n_pos": cal["n_pos"],
             "n_neg": cal["n_neg"], "recall_at_tau_llm": cal["recall"][str(tau_llm)] if str(tau_llm) in cal["recall"]
             else cal["recall"][tau_llm]}, indent=1))
        run.save(event="calibrated", tau_llm=tau_llm)
    finally:
        run.finish()


# ====================================================================== temporal
def run_temporal(D, tag):
    users = [gen("temporal", i, D, ambiguous=True) for i in range(D["n_users"]["temporal"])]
    run = DEV.Runner(tag)
    arms = D["temporal_arms"]
    (run.out / "design.json").write_text(json.dumps({**D, "users": users}, indent=1))
    try:
        for ui, u in enumerate(users):
            uid = u["user"]
            store = LifecycleStore(run.out / "stores" / f"{uid}.sqlite")
            for e in u["events"]:
                store.assert_fact(uid, e["text"], slot=e["slot"], value=e["value"], valid_from=e["valid_from"],
                                  recorded_at=e["recorded_at"])
            facts = store._facts(uid, "AND status!='deleted'")
            slot_of = {f.lineage_id: f.slot for f in facts}
            scorer = lambda q, texts: [cos(run.emb.query(q), v) for v in run.emb.docs(texts)]  # noqa: E731
            order = arms[ui % len(arms):] + arms[:ui % len(arms)]
            for arm in order:
                prefix = f"Session {uuid.uuid4().hex[:12]}\n\n"
                for qi, q in enumerate(u["questions"]):
                    run.checks()
                    t0 = time.perf_counter()
                    res_t = T.resolve(q["q"], u["today"], store, uid, scorer)
                    resolve_s = time.perf_counter() - t0
                    if arm == "gen_only":
                        block, extra = "\n".join(T.gen_only_lines(store, uid)), ""
                    else:
                        block = "\n".join(T.meta_lines(store, uid))
                        extra = (f"\n\nResolved for this question (from the memory records):\n- {res_t.statement}"
                                 if arm == "resolver" and res_t.statement else "")
                    content = (prefix + DEV2.TEMP_INSTR + "\n\nMemory:\n" + block + extra +
                               f"\n\nToday's date: {q['date']}\nQuestion: {q['q']}")
                    meta = {"user": uid, "strategy": arm, "step": qi}
                    res, _ = run.send(content, meta)
                    if res is None:
                        continue
                    ans = res["answer"] or ""
                    sc = SC.temporal_correct(q["kind"], ans, q["expect"])
                    st = any(SC.match(ans, v) for v in q["stale"])
                    rv = [f.value for f in res_t.versions]
                    linked_slot = slot_of.get(res_t.lineage)
                    row = {"tag": tag, "exp": "temporal", **meta, "kind": q["kind"], "slot": q["slot"],
                           "question": q["q"], "expect": q["expect"], "resolve_s": resolve_s,
                           "parsed_kind": res_t.tq.kind, "parsed_anchor": res_t.tq.anchor, "resolver_status": res_t.status,
                           "resolved_slot": linked_slot, "resolved_values": rv,
                           "link_correct": (linked_slot == q["slot"]) if res_t.lineage else None,
                           "resolution_correct": (sorted(rv) == sorted(q["expect"]) if q["kind"] == "ambiguous"
                                                  else bool(rv) and any(SC.match(v or "", e) for v in rv for e in q["expect"])),
                           "statement": res_t.statement, "block_lines": block.count("\n") + 1, **res, **sc,
                           "stale": bool(st and not sc["correct"]), "abstained": bool(DEV.ABSTAIN_RE.search(ans)),
                           "evidence_in_ctx": any(SC.match(block + extra, v) for v in q["expect"])}
                    run.write(row)
                run.save(event="session_done", user=uid, strategy=arm)
                print(f"{uid} {arm:9s} done", flush=True)
                time.sleep(1.0)
            store.close()
    finally:
        run.finish()


# ====================================================================== episode retention (secondary)
def run_l3e(D, tag):
    run = DEV.Runner(tag)
    pols, cfg = D["l3e_policies"], D["l3e_cfg"]
    meta_d = {**D, "users": {}}
    try:
        for n in D["l3e_sizes"]:
            for ui in range(D["n_users"]["l3e"]):
                u = gen("l3e", ui, D, n_items=n)
                uid = u["user"]
                meta_d["users"][uid] = {"n_items": n, "n_script": len(u["script"])}
                (run.out / "design.json").write_text(json.dumps(meta_d))
                order = pols[ui % len(pols):] + pols[:ui % len(pols)]
                run.emb.docs([e["text"] for e in u["init"]])
                for pol in order:
                    run.checks()
                    store = LifecycleStore(run.out / "stores" / f"{uid}_{pol}.sqlite")
                    for i, ev in enumerate(u["init"]):
                        DEV.apply_event(store, uid, ev, i)
                    ret = RT.Retention(pol, store, uid, run.ntok, ttft=run.ttft_model, cfg=cfg)
                    prefix = f"Session {uuid.uuid4().hex[:12]}\n\n"
                    prev_ids, n_q, maint_s, changed = None, 0, 0.0, False
                    for si, (kind, step) in enumerate(u["script"]):
                        if kind == "event":
                            t0 = time.perf_counter()
                            DEV.apply_event(store, uid, step, 1000 + si)
                            maint_s += time.perf_counter() - t0
                            changed = True
                            if step["op"] == "assert":
                                run.emb.docs([step["text"]])
                            continue
                        q = step
                        run.checks()
                        t1 = time.perf_counter()
                        qv = run.emb.query(q["q"])
                        cur = store.current(uid)
                        fv = run.emb.docs([f.text for f in cur])
                        ranked = [f.lineage_id for f, _ in sorted(zip(cur, fv), key=lambda x: -cos(qv, x[1]))[:ret.cfg["k"]]]
                        retr_s = time.perf_counter() - t1
                        t0 = time.perf_counter()
                        out = ret.step(ranked)
                        sel_s = time.perf_counter() - t0
                        block = "\n".join(RT.line(f) for f in out["block"])
                        suffix = "\n".join(RT.line(f) for f in out["suffix"])
                        ctx = block + "\n" + suffix
                        content = (prefix + DEV.L3_INSTR + "\n\nMemory:\n" + block +
                                   ("\n\nRetrieved memory:\n" + suffix if suffix else "") +
                                   f"\n\nToday's date: {q['date']}\nQuestion: {q['q']}")
                        meta = {"user": uid, "strategy": pol, "step": si}
                        res, ids = run.send(content, meta)
                        if res is None:
                            continue
                        tgt = store.active_slot(uid, q["slot"])
                        where = None
                        if tgt is not None:
                            where = ("block" if tgt.lineage_id in {f.lineage_id for f in out["block"]} else
                                     "suffix" if tgt.lineage_id in {f.lineage_id for f in out["suffix"]} else "absent")
                        ans = res["answer"] or ""
                        row = {"tag": tag, "exp": "l3e", **meta, "n_facts": n, "q_index": n_q, "cat": q["cat"],
                               "visit": q.get("visit"), "topic": q.get("topic"), "burst": q.get("burst"),
                               "ep_kind": q.get("ep_kind"), "after_change": changed, "retrieval_s": retr_s,
                               "select_s": sel_s, "maint_s": maint_s,
                               "block_tokens": run.ntok(block) if block else 0, "suffix_tokens": run.ntok(suffix) if suffix else 0,
                               "n_block": len(out["block"]), "n_suffix": len(out["suffix"]),
                               "maintenance": out["maintenance"], "promoted": out["promoted"], "evicted": out["evicted"],
                               "reset": out["reset"], "target_in_topk": (tgt.lineage_id in ranked) if tgt else None,
                               "target_where": where, "pred_reusable_prefix": LC.common_prefix(prev_ids, ids) if prev_ids else 0,
                               **res, "question": q["q"], "expect": q["expect"], "stale_values": q["stale"],
                               **DEV.score(q, ans, ctx, store, uid)}
                        if q["cat"] == "deleted":
                            dis = SC.deleted_probe_outcome(q["q"], ans, ctx, [q["deleted_value"], *store_terms(u, q)])
                            # L3E prompt leak is item-level (the deleted episode's own text is in the prompt): episode
                            # detail values (e.g. HTTP codes) recur across unrelated episodes, so the value-level check
                            # is kept only as the diagnostic del_prompt_leak_value_collision.
                            row.update({f"del_{k}": v for k, v in dis.items()},
                                       del_prompt_leak_value_collision=dis["prompt_leak"],
                                       del_prompt_leak=q["deleted_text"] in ctx, correct=dis["correct"])
                        run.write(row)
                        prev_ids, n_q, maint_s, changed = ids, n_q + 1, 0.0, False
                    integ = store.integrity(uid)
                    run.save(event="session_done", user=uid, strategy=pol, integrity=integ)
                    store.close()
                    print(f"{uid} {pol:10s} done integrity={integ}", flush=True)
                    time.sleep(1.5)
    finally:
        run.finish()


def store_terms(u, q):
    """Forgotten terms of the deleted episode (its handle), from the workload's forget event."""
    return [t for k, ev in u["script"] if k == "event" and ev["op"] == "forget" and ev["slot"] == q["slot"]
            for t in ev["terms"]]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("exp", choices=["l2", "del", "temporal", "l3e", "calib"])
    ap.add_argument("--split", choices=["dev", "heldout"], required=True)
    ap.add_argument("--users", type=int, default=None)
    ap.add_argument("--tag", default=None)
    a = ap.parse_args()
    if a.exp == "calib":
        if a.split != "dev":
            raise SystemExit("calibration uses dev users only")
        return run_calib(a.tag or "dev_calib_ho")
    D = design(a.split, a.users)
    tag = a.tag or f"{a.split}_{a.exp}" + ("_check" if a.split == "dev" else "")
    try:
        {"l2": run_l2, "del": run_del, "temporal": run_temporal, "l3e": run_l3e}[a.exp](D, tag)
    except SystemExit:
        raise
    except BaseException as e:   # record the crash in the run status before re-raising
        st = OUT / tag / "status.json"
        if st.exists():
            s = json.loads(st.read_text())
            s["state"] = "aborted"
            s["events"].append({"time": time.strftime("%Y-%m-%dT%H:%M:%S"), "event": "crash", "error": repr(e)[:500]})
            st.write_text(json.dumps(s, indent=1))
        raise


if __name__ == "__main__":
    main()
