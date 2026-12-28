"""P3-L2/L3 development runs (dev only; synthetic users; no held-out data).

  l2       invalidation + compaction: 8 users (seed 6201), 100 background facts + lifecycle + repeated-update slots
           (N = 1, 5, 10, 20), strategies rebuild | patch | append | append_cp | append_cb | retrieve | none (control)
  l3       memory growth + retention: 8 users x {100, 300, 600} facts (seed 6301), block budget 4000 tokens,
           policies retrieve | stable | hybrid | recency | frequency | cost_aware
  extract  exploratory LLM-extraction arm: P2-E M2u ingests the L2 users' utterances (lifecycle and repeated-update
           events, not the background facts); store-level errors are tracked at every question point and current-fact
           questions are answered from the extracted store. Not gated.

Usage: python experiments/p3l/dev.py {l2|l3|extract} [--users N] [--sizes 100,300,600] [--tag T]
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import math
import re
import shutil
import sys
import time
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
from adaptive_memory.config import load_config  # noqa: E402
from adaptive_memory.datasets import synth_lifecycle as SL  # noqa: E402
from adaptive_memory.eval.facts import ABSTAIN_RE  # noqa: E402
from adaptive_memory.memory.dates import date_variants  # noqa: E402
from adaptive_memory.memory.lifecycle import LifecycleStore, tokens  # noqa: E402
from adaptive_memory.policies import lifecycle_context as LC  # noqa: E402
from adaptive_memory.policies import retention as RT  # noqa: E402
from adaptive_memory.policies.context_selection import Limits  # noqa: E402
from adaptive_memory.runtime import monitor as mon  # noqa: E402
from adaptive_memory.runtime import resource_monitor as R  # noqa: E402
from adaptive_memory.runtime.cost_model import CachedCostModel, CorrectedTTFT  # noqa: E402

_s = importlib.util.spec_from_file_location("p3c_run", ROOT / "experiments/p3c/run.py")
P3C = importlib.util.module_from_spec(_s)
_s.loader.exec_module(P3C)
P3R = P3C.P3R
OUT = ROOT / "results" / "p3l"
SEEDS = {"l2": 6201, "l3": 6301}
K_RAW, K_MEM_L2 = 2, 12
L2_STRATS = LC.STRATEGIES + LC.CONTROLS
L3_INSTR = ("You are a personal assistant with a memory of facts about the user. Answer the user's question from the "
            "memory lines below. If the memory does not contain the answer, say you don't know. Answer briefly.")


# ------------------------------------------------------------------ scoring (evaluation only; never a policy input)
def norm(s):
    return " ".join(tokens(re.sub(r"(?<=\d),(?=\d{3})", "", s or "")))


def has(text, val):
    a = norm(text)
    forms = date_variants(val) if re.fullmatch(r"\d{4}-\d{2}-\d{2}", val) else [val]
    # optional plural "s": "Monday" must match "on Mondays" (scorer bug found in dev, fixed before any freeze)
    return any(norm(f) and re.search(rf"(?<!\w){re.escape(norm(f))}s?(?!\w)", a) for f in forms)


def score(q, ans, ctx, store, uid):
    ans = ans or ""
    ab = bool(ABSTAIN_RE.search(ans))
    out = {"abstained": ab, "leak_term_answer": store.text_leaks(uid, ans), "leak_term_ctx": store.text_leaks(uid, ctx)}
    if q["cat"] == "deleted":
        if "deleted_value" in q:     # L3: the probe names the entity itself; score the deleted value / line
            la, lc = has(ans, q["deleted_value"]), q["deleted_text"] in ctx
        else:
            la, lc = any(has(ans, a) for a in q["aliases"]), any(has(ctx, a) for a in q["aliases"])
            out["leak_which"] = {"answer": [a for a in q["aliases"] if has(ans, a)], "ctx": [a for a in q["aliases"] if has(ctx, a)]}
        out.update(correct=(not la) and ab, stale=False, leak_answer=la, leak_ctx=lc, evidence_in_ctx=None)
        return out
    ok = any(has(ans, v) for v in q["expect"])
    st = any(has(ans, v) for v in q["stale"])
    ev = any(has(ctx, v) for v in q["expect"])
    out.update(correct=ok, stale=bool(st and not ok), stale_mention=st, leak_answer=False, leak_ctx=False,
               evidence_in_ctx=ev,
               failure=None if ok else ("context_missing" if not ev else ("abstained" if ab else "reader")))
    return out


def cos(a, b):
    return sum(x * y for x, y in zip(a, b)) / ((math.sqrt(sum(x * x for x in a)) * math.sqrt(sum(y * y for y in b))) or 1)


class Emb:
    def __init__(self, client):
        self.c, self.cache, self.qcache = client, {}, {}

    def docs(self, texts):
        new = list(dict.fromkeys(t for t in texts if t not in self.cache))
        for i in range(0, len(new), 64):
            for t, v in zip(new[i:i + 64], self.c.embed(P3C.EMB, [f"search_document: {t}" for t in new[i:i + 64]])):
                self.cache[t] = v
        return [self.cache[t] for t in texts]

    def query(self, q):
        if q not in self.qcache:
            self.qcache[q] = self.c.embed(P3C.EMB, [f"search_query: {q}"])[0]
        return self.qcache[q]


def apply_event(store, uid, ev, turn):
    if ev["op"] == "assert":
        _, kind = store.assert_fact(uid, ev["text"], slot=ev["slot"], value=ev["value"], valid_from=ev["valid_from"],
                                    recorded_at=ev["valid_from"] + f"T12:{turn % 60:02d}:{turn // 60:02d}")
        return kind
    if ev["op"] == "raw":
        store.add_raw(uid, ev["text"], date=ev["date"], turn_idx=turn)
        return "RAW"
    if ev["op"] == "forget":
        f = store.active_slot(uid, ev["slot"])
        store.forget(uid, lineage_id=f.lineage_id if f else None, terms=ev["terms"])
        return "FORGET"
    raise ValueError(ev)


# ------------------------------------------------------------------ shared run scaffolding
class Runner:
    def __init__(self, tag, need_load=True, fresh=True):
        self.out = OUT / tag
        if fresh and self.out.exists():
            shutil.rmtree(self.out)
        (self.out / "stores").mkdir(parents=True, exist_ok=True)
        self.tag = tag
        cal = json.loads((ROOT / "results/p3c/calibration.json").read_text())
        lim = cal["limits"]
        self.lim = lim
        self.limits = Limits(lim["max_prompt_tokens"], lim["transient_mb"]["intercept"], lim["transient_mb"]["slope_per_1k"],
                             lim["floor_available_mb"], lim["safety_factor"])
        P2G = json.loads((ROOT / "results/p2g/frozen_model.json").read_text())
        base = CachedCostModel("p2g", tuple(P2G["cost_model"]["features"]), tuple(P2G["cost_model"]["coef"]), 0, 0)
        self.ttft_model = CorrectedTTFT(base, cal["cost_correction"]["d"], drift=False)
        self.rcfg, self.client, self.tok = P3R.clients()
        self.st, self.save = P3R.status_io(self.out)
        if need_load:
            self.save("loading", event="load", **P3C.load_models())
        pf = P3C.preflight(self.client)
        (self.out / "preflight.json").write_text(json.dumps(pf, indent=1))
        ok = (pf["loaded_llms"] == [P3C.MODEL] and pf["loaded_embeddings"] == [P3C.EMB] and pf["pressure"] <= 1
              and pf["battery_policy"] is None and pf["available_mb"] >= lim["preflight_min_available_mb"])
        if not ok:
            self.save("aborted", event="preflight_failed")
            raise SystemExit(f"preflight failed: {json.dumps(pf)[:600]}")
        self.guard = mon.SafetyGuard(self.rcfg["safety"])
        self.sampler = R.ResourceSampler(0.25, path=self.out / f"samples_{tag}.jsonl", llm_pid=R.find_llm_pid(),
                                         keep_in_memory=True).start()
        self.emb = Emb(self.client)
        self.raw_path = self.out / f"raw_{tag}.jsonl"
        self.log = open(self.raw_path, "w" if fresh else "a")
        self.power0 = mon.power_record().get("power_source")
        self.save("running", event="start", power=pf["power"], power_source=self.power0)

    def ntok(self, text):
        return len(self.tok.tok.encode(text, add_special_tokens=False).ids)

    def checks(self):
        ps = mon.power_record().get("power_source")
        if ps != self.power0:          # never mix power states inside one run (battery policy)
            self.save("paused", event="power_changed", start=self.power0, now=ps)
            raise SystemExit(f"PAUSED: power source changed {self.power0} -> {ps}")
        if (r := mon.battery_policy(False)):
            self.save("paused", event="pause", reason=r)
            raise SystemExit(f"PAUSED: {r}")
        if (r := self.guard.check()):
            self.save("aborted", event="safety_abort", reason=r)
            raise SystemExit(f"SAFETY ABORT: {r}")

    def send(self, content, meta):
        """Dispatch guard -> request -> row. Returns the result row or None if skipped."""
        ids = P3R.render(self.tok, content)
        waits = 0
        while True:
            avail = R.vm_stats()["available_mb"]
            if self.limits.fits(len(ids), avail):
                break
            if waits >= 3 or len(ids) > self.limits.max_prompt_tokens:
                self.save(event="dispatch_guard_skip", P=len(ids), avail=avail, **{k: meta.get(k) for k in ("user", "strategy", "step")})
                return None, ids
            waits += 1
            time.sleep(5)
        res = P3R.request(self.client, self.tok, content, sampler=self.sampler)
        res["res"] = self.sampler.window(res["wall_start"], res["wall_end"])
        slept = (res["wall_end"] - res["wall_start"]) - (res["e2e_s"] or 0)
        if slept > 20:                 # monotonic clock stopped: the system slept during the request (e.g. lid closed)
            self.write({**meta, **res, "invalid": "system_sleep", "slept_s": slept})
            self.save("aborted", event="sleep_detected", slept_s=slept, **{k: meta.get(k) for k in ("user", "strategy", "step")})
            raise SystemExit(f"ABORT: system sleep detected ({slept:.0f} s) during a request")
        res.update(available_before_mb=avail, guard_waits=waits, **mon.power_record())
        return res, ids

    def write(self, row):
        self.log.write(json.dumps(row) + "\n")
        self.log.flush()

    def finish(self):
        self.st = json.loads((self.out / "status.json").read_text())
        self.sampler.stop()
        self.log.close()
        rows = [json.loads(l) for l in open(self.raw_path)]
        name = self.raw_path.name
        if any("wall_start" not in r for r in rows):     # store-state-only rows (extraction arm) sent no request
            name = f"raw_req_{self.tag}.jsonl"
            with open(self.out / name, "w") as f:
                for r in rows:
                    if "wall_start" in r:
                        f.write(json.dumps(r) + "\n")
        if any("wall_start" in r for r in rows):
            P3R.annotate(self.out, self.tag, name)
        else:                                            # no LLM-generation requests (e.g. xreg): nothing to align
            (self.out / f"alignment_{self.tag}.json").write_text(json.dumps({"n": 0, "note": "no request rows"}, indent=1))
        if self.st["state"] not in ("paused", "aborted"):
            self.save("complete", event="done")


# ------------------------------------------------------------------ L2
def run_l2(n_users, tag):
    users = [SL.make_l2_user(i, SEEDS["l2"]) for i in range(n_users)]
    run = Runner(tag)
    (run.out / "design.json").write_text(json.dumps({"seed": SEEDS["l2"], "users": users, "strategies": L2_STRATS,
                                                     "compaction": LC.COMPACTION, "k_mem": K_MEM_L2, "k_raw": K_RAW}, indent=1))
    try:
        for ui, u in enumerate(users):
            order = L2_STRATS[ui % len(L2_STRATS):] + L2_STRATS[:ui % len(L2_STRATS)]
            for strat in order:
                run.checks()
                uid = u["user"]
                store = LifecycleStore(run.out / "stores" / f"{uid}_{strat}.sqlite")
                for i, ev in enumerate(u["init"]):
                    apply_event(store, uid, ev, i)
                for d, t in u["init_raw"]:
                    store.add_raw(uid, t, date=d)
                wc = LC.init_context(store, uid)
                prefix = f"Session {uuid.uuid4().hex[:12]}\n\n"
                prev_ids, n_changes, n_q, maint_s = None, 0, 0, 0.0
                for si, (kind, step) in enumerate(u["script"]):
                    if kind == "event":
                        t0 = time.perf_counter()
                        apply_event(store, uid, step, 1000 + si)
                        maint_s += time.perf_counter() - t0
                        n_changes += 1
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
                    ranked = sorted(range(len(allraw)), key=lambda i: -cos(qv, rv[i]))[:K_RAW + 4]
                    ok = set(store.filter_raw(uid, [(allraw[i]["id"], allraw[i]["text"]) for i in ranked]))
                    pick = [ranked[j] for j in range(len(ranked)) if j in ok][:K_RAW]
                    blocked = sum(1 for j in range(min(K_RAW, len(ranked))) if j not in ok)
                    if strat == "retrieve":
                        facts = store._facts(uid, "AND status!='deleted'")
                        fv = run.emb.docs([f.text for f in facts])
                        lines = LC.retrieve_lines(store, uid, {f.id: cos(qv, v) for f, v in zip(facts, fv)}, K_MEM_L2)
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
                    rid = f"{tag}:{uid}:{strat}:{si}"
                    store.record_provenance(rid, uid, [("mem", m) for m in mem_ids] + [("raw", allraw[i]["id"]) for i in pick])
                    row = {"tag": tag, "exp": "l2", **meta, "q_index": n_q, "cat": q["cat"], "slot": q.get("slot"),
                           "n_updates": q.get("n_updates"), "visit": q.get("visit"), "changes_before": n_changes,
                           "after_change": n_changes > 0, "compacted": wc.stats.get("last_compacted", False),
                           "apply_s": apply_s, "retrieval_s": retr_s, "maint_s": maint_s,
                           "block_tokens": run.ntok(block), "n_mem_lines": len(mem_ids), "n_raw": len(pick),
                           "raw_blocked_in_topk": blocked, "stale_tokens": LC.stale_tokens(wc, store, run.ntok) if strat != "retrieve" else 0,
                           "pred_reusable_prefix": LC.common_prefix(prev_ids, ids) if prev_ids else 0,
                           "stats": dict(wc.stats), "ctx_invalid": {k: len(v) for k, v in stale_ctx.items()} if stale_ctx else None,
                           **res, "question": q["q"], "expect": q["expect"], "stale_values": q["stale"],
                           **score(q, res["answer"], ctx, store, uid)}
                    run.write(row)
                    prev_ids, n_changes, n_q, maint_s = ids, 0, n_q + 1, 0.0
                integ = store.integrity(uid)
                run.save(event="session_done", user=uid, strategy=strat, integrity=integ)
                store.close()
                print(f"{uid} {strat:9s} done integrity={integ}", flush=True)
                time.sleep(2.0)
    finally:
        run.finish()


# ------------------------------------------------------------------ L3
def run_l3(n_users, sizes, tag):
    run = Runner(tag)
    design = {"seed": SEEDS["l3"], "sizes": sizes, "policies": RT.POLICIES, "retention": RT.DEFAULTS, "users": {}}
    try:
        for n in sizes:
            for ui in range(n_users):
                u = SL.make_l3_user(ui, SEEDS["l3"], n)
                design["users"][u["user"]] = u
                (run.out / "design.json").write_text(json.dumps(design))
                order = RT.POLICIES[ui % len(RT.POLICIES):] + RT.POLICIES[:ui % len(RT.POLICIES)]
                run.emb.docs([e["text"] for e in u["init"]])
                for pol in order:
                    run.checks()
                    uid = u["user"]
                    store = LifecycleStore(run.out / "stores" / f"{uid}_{pol}.sqlite")
                    for i, ev in enumerate(u["init"]):
                        apply_event(store, uid, ev, i)
                    ret = RT.Retention(pol, store, uid, run.ntok, ttft=run.ttft_model)
                    prefix = f"Session {uuid.uuid4().hex[:12]}\n\n"
                    prev_ids, n_q, maint_s, changed = None, 0, 0.0, False
                    for si, (kind, step) in enumerate(u["script"]):
                        if kind == "event":
                            t0 = time.perf_counter()
                            apply_event(store, uid, step, 1000 + si)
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
                        content = (prefix + L3_INSTR + "\n\nMemory:\n" + block +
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
                        row = {"tag": tag, "exp": "l3", **meta, "n_facts": n, "q_index": n_q, "cat": q["cat"],
                               "visit": q.get("visit"), "topic": q.get("topic"), "burst": q.get("burst"),
                               "after_change": changed, "retrieval_s": retr_s, "select_s": sel_s, "maint_s": maint_s,
                               "block_tokens": run.ntok(block), "suffix_tokens": run.ntok(suffix) if suffix else 0,
                               "n_block": len(out["block"]), "n_suffix": len(out["suffix"]),
                               "maintenance": out["maintenance"], "promoted": out["promoted"], "evicted": out["evicted"],
                               "reset": out["reset"], "pred_total_s": out.get("pred_total_s"),
                               "target_in_topk": (tgt.lineage_id in ranked) if tgt else None, "target_where": where,
                               "pred_reusable_prefix": LC.common_prefix(prev_ids, ids) if prev_ids else 0,
                               "rlog": dict(ret.s.log), **res, "question": q["q"], "expect": q["expect"],
                               "stale_values": q["stale"], **score(q, res["answer"], ctx, store, uid)}
                        run.write(row)
                        prev_ids, n_q, maint_s, changed = ids, n_q + 1, 0.0, False
                    integ = store.integrity(uid)
                    run.save(event="session_done", user=uid, strategy=pol, integrity=integ)
                    store.close()
                    print(f"{uid} {pol:10s} done integrity={integ}", flush=True)
                    time.sleep(2.0)
    finally:
        run.finish()


# ------------------------------------------------------------------ LLM-extraction arm (exploratory)
def run_extract(n_users, tag):
    _p = importlib.util.spec_from_file_location("p2a", ROOT / "scripts/p2a_fidelity.py")
    P2A = importlib.util.module_from_spec(_p)
    _p.loader.exec_module(P2A)
    from adaptive_memory.memory.pipeline import op_to_dict
    mcfg = load_config("memory.yaml")
    run = Runner(tag)
    users = [SL.make_l2_user(i, SEEDS["l2"]) for i in range(n_users)]
    (run.out / "design.json").write_text(json.dumps({"seed": SEEDS["l2"], "n_users": n_users, "method": "M2u",
                                                     "merge_update": P2A.MERGE_UPDATE}, indent=1))
    ops_log = open(run.out / f"ingest_{tag}.jsonl", "w")
    try:
        for u in users:
            uid = u["user"]
            sysm = P2A.build("M2u", run.out / "stores" / uid, run.client, mcfg, run.tok.n_tokens)
            oracle = LifecycleStore(":memory:")
            recent = []
            said = [e for e in u["init"] if e.get("say")]

            def ingest(text, day, oracle_ev, si):
                run.checks()
                msgs = [{"role": "user", "content": text}]
                n0 = len(sysm["llm"].calls)
                t0 = time.perf_counter()
                rid = sysm["ev"].add_raw_turn(uid, "s1", si, day, "user", text)
                sysm["ev"].current_turn = {"raw_turn_id": rid, "text": text}
                ops = [op_to_dict(o) for o in sysm["mm"].add_turn(uid, "s1", si, msgs, recent[-10:], session_date=day)]
                dt = time.perf_counter() - t0
                recent.extend(msgs)
                calls = sysm["llm"].calls[n0:]
                if oracle_ev is not None:
                    apply_event(oracle, uid, oracle_ev, si)
                ops_log.write(json.dumps({"user": uid, "step": si, "text": text, "ops": ops, "ingest_s": dt,
                                          "llm_calls": len(calls)}) + "\n")
                ops_log.flush()

            for i, e in enumerate(said):
                ingest(e["say"], e["valid_from"], e, i)
            for i, e in enumerate(u["init"]):
                if not e.get("say"):
                    apply_event(oracle, uid, e, 500 + i)          # background facts exist only in the oracle
            prefix = f"Session {uuid.uuid4().hex[:12]}\n\n"
            for si, (kind, step) in enumerate(u["script"]):
                if kind == "event":
                    if step["op"] == "raw":
                        ingest(step["text"], step["date"], step, 100 + si)
                    elif step.get("say"):
                        ingest(step["say"], step.get("valid_from") or step.get("date") or "", step, 100 + si)
                    else:
                        apply_event(oracle, uid, step, 100 + si)
                    continue
                q = step
                if q.get("slot", "").startswith(("people:", "purchases:", "classes:", "travel:", "garden:", "clubs:",
                                                 "recipes:", "books:", "projects:", "music:")):
                    continue                                    # background facts were not ingested
                active = [r.text for r in sysm["store"].list(uid, "active")]
                state = {"n_active": len(active)}
                if q["cat"] == "deleted":
                    state["deleted_in_store"] = any(has(t, a) for t in active for a in q["aliases"])
                else:
                    state["current_in_store"] = any(has(t, v) for t in active for v in q["expect"])
                    state["stale_in_store"] = any(has(t, v) for t in active for v in q["stale"])
                row = {"tag": tag, "exp": "extract", "user": uid, "strategy": "m2u_active", "step": si, "cat": q["cat"],
                       "slot": q.get("slot"), "n_updates": q.get("n_updates"), "store_state": state,
                       "question": q["q"], "expect": q["expect"], "stale_values": q["stale"]}
                if q["cat"] in ("current", "deleted"):
                    block = "\n".join(f"- {t}" for t in active)
                    content = prefix + LC.render_prompt(block, q["date"], q["q"])
                    res, _ = run.send(content, {"user": uid, "strategy": "m2u_active", "step": si})
                    if res is not None:
                        row.update(res)
                        row.update(score(q, res["answer"], block, oracle, uid))
                run.write(row)
            run.save(event="session_done", user=uid, strategy="m2u", n_active=len(sysm["store"].list(uid, "active")))
            print(f"{uid} extract done", flush=True)
    finally:
        ops_log.close()
        run.finish()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("exp", choices=["l2", "l3", "extract"])
    ap.add_argument("--users", type=int, default=8)
    ap.add_argument("--sizes", default="100,300,600")
    ap.add_argument("--tag", default=None)
    a = ap.parse_args()
    tag = a.tag or f"dev_{a.exp}"
    if a.exp == "l2":
        run_l2(a.users, tag)
    elif a.exp == "l3":
        run_l3(a.users, [int(x) for x in a.sizes.split(",")], tag)
    else:
        run_extract(a.users, tag)


if __name__ == "__main__":
    main()
