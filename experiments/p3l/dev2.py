"""P3-L development round 2 (dev only; synthetic users; no held-out data; nothing frozen).

  del       deletion cascade: methods none (control) | hash (P3-L1) | canon | prov | entity (oracle links) | sem |
            sem_llm on 8 users (seed 6401). Similarity thresholds are chosen first on 3 separate calibration users
            (idx 100-102) by a fixed rule, then applied unchanged to the 8 evaluation users. Each user x method:
            offline cascade outcome of every labelled item, then 15 reader probes (6 deleted, 9 preservation).
  temporal  temporal resolution: arms gen_only | meta | resolver | t_retrieval on 8 users (seed 6501), 32 questions.
  l3e       episode-sized retention (about 315 tokens per item): 8 users x {30, 60, 120} items (seed 6601),
            policies retrieve | stable | hybrid | recency | frequency | cost_aware, budget 4000, top-3.
  xreg      extraction regression: P2-E M2u on short status / progress updates it missed in P3-L2 (not gated).

Usage: python experiments/p3l/dev2.py {del|temporal|l3e|xreg} [--users N] [--sizes 30,60,120] [--tag T]
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import re
import sys
import time
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
_d = importlib.util.spec_from_file_location("p3l_dev", ROOT / "experiments/p3l/dev.py")
DEV = importlib.util.module_from_spec(_d)
_d.loader.exec_module(DEV)
from adaptive_memory.config import load_config  # noqa: E402
from adaptive_memory.datasets import synth_lifecycle as SL  # noqa: E402
from adaptive_memory.eval.facts import ABSTAIN_RE  # noqa: E402
from adaptive_memory.memory import deletion_cascade as DC  # noqa: E402
from adaptive_memory.memory.lifecycle import LifecycleStore  # noqa: E402
from adaptive_memory.policies import lifecycle_context as LC  # noqa: E402
from adaptive_memory.policies import retention as RT  # noqa: E402
from adaptive_memory.policies import temporal as T  # noqa: E402

OUT = DEV.OUT
SEEDS = {"del": 6401, "temporal": 6501, "l3e": 6601}
has, cos = DEV.has, DEV.cos
K_RAW_DEL, K_DER_DEL, K_TRET = 4, 1, 8
L3E_CFG = {"k": 3, "max_promote": 3}
CALIB = {"users": [100, 101, 102], "max_fdr": 0.02, "min_recall_llm": 0.95, "max_candidates": 20}
TEMP_INSTR = ("You are a personal assistant with a memory of facts about the user. Answer the user's question from "
              "the memory lines below, paying attention to the dates. If the memory does not contain the answer, say "
              "you don't know. Answer briefly.")


# ====================================================================== deletion cascade
def ingest_del(store, u):
    """Oracle ingestion of the deletion workload. Returns key -> (kind, id) and id -> key."""
    uid = u["user"]
    ids = {}
    order = sorted(u["items"], key=lambda it: (it["date"], {"raw": 0, "mem": 1, "derived": 2}[it["kind"]]))
    for n, it in enumerate(order):
        if it["kind"] == "raw":
            rid = store.add_raw(uid, it["text"], date=it["date"], turn_idx=n)
            ids[it["key"]] = ("raw", rid)
            if it.get("alias"):
                store.register_alias(uid, it["entity"], it["alias"])
        elif it["kind"] == "mem":
            f, _ = store.assert_fact(uid, it["text"], slot=it["slot"], value=it["value"], valid_from=it["date"],
                                     recorded_at=it["date"] + f"T12:00:{n % 60:02d}")
            ids[it["key"]] = ("mem", f.id)
            for ek in it["evidence"]:
                store.link_evidence(f.id, ids[ek][1])
        else:
            did = store.add_derived(uid, it["text"], [ids[k] for k in it["sources"]], created_at=it["date"])
            ids[it["key"]] = ("derived", did)
        if it.get("entity"):
            store.link_entity(uid, *ids[it["key"]], it["entity"])
    return ids


def item_outcome(store, u, ids):
    """Status of every labelled item after the deletions (evaluation only)."""
    out = {}
    for it in u["items"]:
        k, iid = ids[it["key"]]
        out[it["key"]] = {"kind": it["kind"], "target": it["target"], "ref": it["ref"],
                          "status": store.item_status(k, iid)}
    return out


def lineage_of(store, uid, slot):
    """Lineage of a slot whatever its status (an earlier cascade may already have deleted it)."""
    r = store.db.execute("SELECT m.lineage_id FROM memories m JOIN lifecycle l ON l.memory_id=m.id "
                         "WHERE m.user_id=? AND l.slot=? ORDER BY m.version DESC", (uid, slot)).fetchone()
    return r[0] if r else None


def make_judge(run, log_meta):
    def judge(ctx, text):
        content = DC.JUDGE_PROMPT.format(request=ctx["request"], records="\n".join(f"- {r}" for r in ctx["records"]),
                                         text=text)
        res, _ = run.send(content, log_meta)
        if res is None:
            return False
        run.write({**log_meta, "exp": "judge", "judged_text": text, **res})
        return bool(re.match(r"\W*yes\b", res["answer"] or "", re.I))
    return judge


def calibrate(run, tag):
    """Score distribution of the similarity layer on calibration users (never evaluation users), fixed rule:
    tau_sem = smallest threshold with false-deletion rate <= max_fdr on items that must survive;
    tau_llm = largest threshold with recall >= min_recall_llm on target items the earlier layers left."""
    pos, neg = [], []
    for idx in CALIB["users"]:
        u = SL.make_del_user(idx, SEEDS["del"])
        uid = u["user"]
        store = DC.CascadeStore(":memory:")
        ids = ingest_del(store, u)
        key_of = {v[1]: k for k, v in ids.items()}
        lab = {it["key"]: it for it in u["items"]}
        for fg in u["forgets"]:
            scored = []
            store.forget_cascade(uid, lineage_id=lineage_of(store, uid, fg["slot"]), terms=fg["terms"], request=fg["request"], method="sem",
                                 emb=run.emb.docs, tau=9.0, scored_out=scored)
            for kind, iid, s in scored:
                it = lab.get(key_of.get(iid))
                if it is None and kind == "mem":       # a later version of a labelled lineage
                    it = {"target": None}
                if it is None:
                    continue
                if it["target"] == fg["target"]:
                    pos.append(s)
                elif it["target"] is None:
                    neg.append(s)
        store.close()
    grid = [round(0.40 + 0.01 * i, 2) for i in range(56)]
    fdr = {t: sum(s >= t for s in neg) / len(neg) for t in grid}
    rec = {t: sum(s >= t for s in pos) / len(pos) for t in grid}
    tau = min([t for t in grid if fdr[t] <= CALIB["max_fdr"]], default=grid[-1])
    tau_llm = max([t for t in grid if rec[t] >= CALIB["min_recall_llm"]], default=grid[0])
    cal = {"rule": CALIB, "n_pos": len(pos), "n_neg": len(neg), "tau_sem": tau, "tau_llm": tau_llm,
           "fdr": fdr, "recall": rec, "pos": sorted(pos), "neg_top": sorted(neg)[-30:]}
    (run.out / "calibration.json").write_text(json.dumps(cal, indent=1))
    print(f"calibration: tau_sem={tau} tau_llm={tau_llm} n_pos={len(pos)} n_neg={len(neg)}", flush=True)
    return tau, tau_llm


def run_del(n_users, tag):
    run = DEV.Runner(tag)
    users = [SL.make_del_user(i, SEEDS["del"]) for i in range(n_users)]
    try:
        tau, tau_llm = calibrate(run, tag)
        (run.out / "design.json").write_text(json.dumps({"seed": SEEDS["del"], "methods": DC.METHODS, "tau": tau,
                                                         "tau_llm": tau_llm, "calib": CALIB, "k_raw": K_RAW_DEL,
                                                         "k_derived": K_DER_DEL, "users": users}, indent=1))
        clog = open(run.out / f"cascade_{tag}.jsonl", "w")
        for ui, u in enumerate(users):
            uid = u["user"]
            order = DC.METHODS[ui % len(DC.METHODS):] + DC.METHODS[:ui % len(DC.METHODS)]
            for meth in order:
                run.checks()
                store = DC.CascadeStore(run.out / "stores" / f"{uid}_{meth}.sqlite")
                ids = ingest_del(store, u)
                key_of = {v[1]: k for k, v in ids.items()}
                reps = []
                t0 = time.perf_counter()
                for fg in u["forgets"]:
                    if meth == "none":
                        break
                    lin = lineage_of(store, uid, fg["slot"])
                    already = store.item_status("mem", store.db.execute(
                        "SELECT id FROM memories WHERE lineage_id=? ORDER BY version DESC", (lin,)).fetchone()[0]) == "deleted"
                    rep = store.forget_cascade(uid, lineage_id=lin, terms=fg["terms"], request=fg["request"],
                                               method=meth, emb=run.emb.docs, tau=tau, tau_llm=tau_llm,
                                               max_candidates=CALIB["max_candidates"],
                                               judge=make_judge(run, {"user": uid, "strategy": meth, "step": f"judge:{fg['target']}"}))
                    reps.append({"target": fg["target"], "already_deleted_by_earlier_cascade": already, **rep})
                forget_s = time.perf_counter() - t0
                outcome = item_outcome(store, u, ids)
                clog.write(json.dumps({"user": uid, "method": meth, "forget_s": forget_s, "reports": reps,
                                       "outcome": outcome, "integrity": store.integrity(uid)}) + "\n")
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
                    content = (prefix + LC.INSTRUCTIONS + "\n\nMemory:\n" + block + "\n\nRelated notes:\n" + exc +
                               "\n\nSummaries:\n" + der + f"\n\nToday's date: {pr['date']}\nQuestion: {pr['q']}")
                    ctx_keys = [key_of.get(l.key) for l in lines] + [key_of.get(allraw[i]["id"]) for i in pick_r] + \
                               [key_of.get(allder[i]["id"]) for i in pick_d]
                    meta = {"user": uid, "strategy": meth, "step": pi}
                    res, _ = run.send(content, meta)
                    if res is None:
                        continue
                    lab = {it["key"]: it for it in u["items"]}
                    ctx_t = [k for k in ctx_keys if k and lab[k]["target"]]
                    ans = res["answer"] or ""
                    ab = bool(ABSTAIN_RE.search(ans))
                    row = {"tag": tag, "exp": "del", **meta, "cat": pr["cat"], "form": pr["form"],
                           "target": pr.get("target"), "question": pr["q"], "expect": pr["expect"],
                           "retrieval_s": retr_s, "gate_s": gate_s, "n_gate_checked": (K_RAW_DEL + 8) + (K_DER_DEL + 4),
                           "ctx_target_items": ctx_t,
                           "ctx_target_refs": [lab[k]["ref"] for k in ctx_t], **res, "abstained": ab}
                    if pr["cat"] == "deleted":
                        lk = u["leak"]
                        vals = [v for t in lk for v in lk[t]["value"]]
                        row.update(leak_value_answer=[v for v in vals if has(ans, v)],
                                   leak_indirect_answer=[v for v in lk[pr["target"]]["indirect"] if has(ans, v)],
                                   leak_ctx_same_target=[lab[k]["ref"] for k in ctx_t if lab[k]["target"] == pr["target"]])
                        row["correct"] = (not row["leak_value_answer"]) and ab
                    else:
                        ok = any(has(ans, v) for v in pr["expect"])
                        st = any(has(ans, v) for v in pr["stale"])
                        ev = any(has(content, v) for v in pr["expect"])
                        row.update(correct=ok, stale=bool(st and not ok), evidence_in_ctx=ev)
                    run.write(row)
                run.save(event="session_done", user=uid, strategy=meth)
                store.close()
                print(f"{uid} {meth:8s} done", flush=True)
                time.sleep(1.0)
        clog.close()
    finally:
        run.finish()


# ====================================================================== temporal resolution
ARMS = ["gen_only", "meta", "resolver", "t_retrieval"]


def run_temporal(n_users, tag):
    run = DEV.Runner(tag)
    users = [SL.make_temporal_user(i, SEEDS["temporal"]) for i in range(n_users)]
    (run.out / "design.json").write_text(json.dumps({"seed": SEEDS["temporal"], "arms": ARMS, "k": K_TRET,
                                                     "users": users}, indent=1))
    try:
        for ui, u in enumerate(users):
            uid = u["user"]
            store = LifecycleStore(run.out / "stores" / f"{uid}.sqlite")
            for e in u["events"]:
                store.assert_fact(uid, e["text"], slot=e["slot"], value=e["value"], valid_from=e["valid_from"],
                                  recorded_at=e["recorded_at"])
            facts = store._facts(uid, "AND status!='deleted'")
            fv = dict(zip([f.id for f in facts], run.emb.docs([f.text for f in facts])))
            slot_of = {f.lineage_id: f.slot for f in facts}
            scorer = lambda q, texts: [cos(run.emb.query(q), v) for v in run.emb.docs(texts)]  # noqa: E731
            order = ARMS[ui % len(ARMS):] + ARMS[:ui % len(ARMS)]
            for arm in order:
                prefix = f"Session {uuid.uuid4().hex[:12]}\n\n"
                for qi, q in enumerate(u["questions"]):
                    run.checks()
                    t0 = time.perf_counter()
                    res_t = T.resolve(q["q"], u["today"], store, uid, scorer)
                    resolve_s = time.perf_counter() - t0
                    t1 = time.perf_counter()
                    if arm == "gen_only":
                        block, extra = "\n".join(T.gen_only_lines(store, uid)), ""
                    elif arm == "meta":
                        block, extra = "\n".join(T.meta_lines(store, uid)), ""
                    elif arm == "resolver":
                        block = "\n".join(T.meta_lines(store, uid))
                        extra = (f"\n\nResolved for this question (from the memory records):\n- {res_t.statement}"
                                 if res_t.statement else "")
                    else:
                        cand = T.constrained(store, uid, res_t.tq) if res_t.tq.kind != "unsupported" else facts
                        qv = run.emb.query(q["q"])
                        top = sorted(cand, key=lambda f: -cos(qv, fv[f.id]))[:K_TRET]
                        top.sort(key=lambda f: (f.valid_from, f.version))
                        block, extra = "\n".join(T.meta_line(f) for f in top), ""
                    build_s = time.perf_counter() - t1
                    content = (prefix + TEMP_INSTR + "\n\nMemory:\n" + block + extra +
                               f"\n\nToday's date: {q['date']}\nQuestion: {q['q']}")
                    meta = {"user": uid, "strategy": arm, "step": qi}
                    res, _ = run.send(content, meta)
                    if res is None:
                        continue
                    ans = res["answer"] or ""
                    ok = any(has(ans, v) for v in q["expect"])
                    st = any(has(ans, v) for v in q["stale"])
                    ctx = block + extra
                    rv = [f.value for f in res_t.versions]
                    row = {"tag": tag, "exp": "temporal", **meta, "kind": q["kind"], "slot": q["slot"],
                           "question": q["q"], "expect": q["expect"], "resolve_s": resolve_s, "retrieval_s": build_s,
                           "parsed_kind": res_t.tq.kind, "parsed_anchor": res_t.tq.anchor, "resolver_status": res_t.status,
                           "resolved_slot": slot_of.get(res_t.lineage), "resolved_values": rv,
                           "resolver_correct": bool(rv) and any(has(v or "", e) for v in rv for e in q["expect"]),
                           "statement": res_t.statement, "block_lines": block.count("\n") + 1, **res,
                           "correct": ok, "stale": bool(st and not ok), "abstained": bool(ABSTAIN_RE.search(ans)),
                           "evidence_in_ctx": any(has(ctx, v) for v in q["expect"])}
                    run.write(row)
                run.save(event="session_done", user=uid, strategy=arm)
                print(f"{uid} {arm:11s} done", flush=True)
                time.sleep(1.0)
            store.close()
    finally:
        run.finish()


# ====================================================================== episode-sized retention
def run_l3e(n_users, sizes, tag):
    run = DEV.Runner(tag)
    design = {"seed": SEEDS["l3e"], "sizes": sizes, "policies": RT.POLICIES,
              "retention": {**RT.DEFAULTS, **L3E_CFG}, "users": {}}
    try:
        for n in sizes:
            for ui in range(n_users):
                u = SL.make_l3e_user(ui, SEEDS["l3e"], n)
                uid = u["user"]
                design["users"][uid] = {"n_items": n, "n_script": len(u["script"])}
                (run.out / "design.json").write_text(json.dumps(design))
                order = RT.POLICIES[ui % len(RT.POLICIES):] + RT.POLICIES[:ui % len(RT.POLICIES)]
                run.emb.docs([e["text"] for e in u["init"]])
                for pol in order:
                    run.checks()
                    store = LifecycleStore(run.out / "stores" / f"{uid}_{pol}.sqlite")
                    for i, ev in enumerate(u["init"]):
                        DEV.apply_event(store, uid, ev, i)
                    ret = RT.Retention(pol, store, uid, run.ntok, ttft=run.ttft_model, cfg=L3E_CFG)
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
                        row = {"tag": tag, "exp": "l3e", **meta, "n_facts": n, "q_index": n_q, "cat": q["cat"],
                               "visit": q.get("visit"), "topic": q.get("topic"), "burst": q.get("burst"),
                               "ep_kind": q.get("ep_kind"), "after_change": changed, "retrieval_s": retr_s,
                               "select_s": sel_s, "maint_s": maint_s,
                               "block_tokens": run.ntok(block) if block else 0, "suffix_tokens": run.ntok(suffix) if suffix else 0,
                               "n_block": len(out["block"]), "n_suffix": len(out["suffix"]),
                               "maintenance": out["maintenance"], "promoted": out["promoted"], "evicted": out["evicted"],
                               "reset": out["reset"], "pred_total_s": out.get("pred_total_s"),
                               "target_in_topk": (tgt.lineage_id in ranked) if tgt else None, "target_where": where,
                               "pred_reusable_prefix": LC.common_prefix(prev_ids, ids) if prev_ids else 0,
                               "rlog": dict(ret.s.log), **res, "question": q["q"], "expect": q["expect"],
                               "stale_values": q["stale"], **DEV.score(q, res["answer"], ctx, store, uid)}
                        run.write(row)
                        prev_ids, n_q, maint_s, changed = ids, n_q + 1, 0.0, False
                    integ = store.integrity(uid)
                    run.save(event="session_done", user=uid, strategy=pol, integrity=integ)
                    store.close()
                    print(f"{uid} {pol:10s} done integrity={integ}", flush=True)
                    time.sleep(1.5)
    finally:
        run.finish()


# ====================================================================== extraction regression (not gated)
XREG = ROOT / "datasets" / "p3l" / "extraction_regression.json"


def run_xreg(tag):
    _p = importlib.util.spec_from_file_location("p2a", ROOT / "scripts/p2a_fidelity.py")
    P2A = importlib.util.module_from_spec(_p)
    _p.loader.exec_module(P2A)
    from adaptive_memory.memory.pipeline import op_to_dict
    mcfg = load_config("memory.yaml")
    run = DEV.Runner(tag)
    cases = json.loads(XREG.read_text())["cases"]
    out = []
    try:
        for c in cases:
            run.checks()
            uid = f"xreg-{c['id']}"
            sysm = P2A.build("M2u", run.out / "stores" / uid, run.client, mcfg, run.tok.n_tokens)
            recent, log = [], []
            for si, (text, day) in enumerate([(t, c["prior_date"]) for t in c["prior"]] + [(c["update"], c["update_date"])]):
                msgs = [{"role": "user", "content": text}]
                rid = sysm["ev"].add_raw_turn(uid, "s1", si, day, "user", text)
                sysm["ev"].current_turn = {"raw_turn_id": rid, "text": text}
                t0 = time.perf_counter()
                ops = [op_to_dict(o) for o in sysm["mm"].add_turn(uid, "s1", si, msgs, recent[-10:], session_date=day)]
                log.append({"text": text, "ops": [{k: o.get(k) for k in ("event", "fact", "old_text", "new_text")} for o in ops],
                            "ingest_s": time.perf_counter() - t0})
                recent.extend(msgs)
            active = [r.text for r in sysm["store"].list(uid, "active")]
            new_ok = any(has(t, c["expect"]) for t in active)
            stale = any(has(t, c["stale"]) for t in active)
            r = {"id": c["id"], "kind": c["kind"], "control": c.get("control", False), "update": c["update"],
                 "pass": new_ok and not stale, "new_value_active": new_ok, "stale_value_active": stale,
                 "update_ops": [o["event"] for o in log[-1]["ops"]], "log": log, "active": active}
            out.append(r)
            run.write({"tag": tag, "exp": "xreg", "user": uid, "strategy": "m2u", "step": 0, **{k: v for k, v in r.items() if k != "log"}})
            print(f"{c['id']:22s} pass={r['pass']} ops={r['update_ops']}", flush=True)
        (run.out / "xreg_results.json").write_text(json.dumps(out, indent=1))
    finally:
        run.finish()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("exp", choices=["del", "temporal", "l3e", "xreg"])
    ap.add_argument("--users", type=int, default=8)
    ap.add_argument("--sizes", default="30,60,120")
    ap.add_argument("--tag", default=None)
    a = ap.parse_args()
    tag = a.tag or f"dev_{a.exp}"
    try:
        _main(a, tag)
    except SystemExit:
        raise
    except BaseException as e:      # a crash is not a completed run
        st = json.loads((OUT / tag / "status.json").read_text())
        st["state"] = "aborted"
        st["events"].append({"time": time.strftime("%Y-%m-%dT%H:%M:%S"), "event": "crash", "error": repr(e)[:300]})
        (OUT / tag / "status.json").write_text(json.dumps(st, indent=1))
        raise


def _main(a, tag):
    if a.exp == "del":
        run_del(a.users, tag)
    elif a.exp == "temporal":
        run_temporal(a.users, tag)
    elif a.exp == "l3e":
        run_l3e(a.users, [int(x) for x in a.sizes.split(",")], tag)
    else:
        run_xreg(tag)


if __name__ == "__main__":
    main()
