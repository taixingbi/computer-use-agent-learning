"""P3-L dev-only smoke test: lifecycle store + logical invalidation strategies on synthetic users, with the model.

Development only. Synthetic users (`synth_lifecycle`, dev pools, seed 6101). Not evidence for any claim; it checks that
the pipeline, scoring, provenance, leakage gates and cache measurement work end to end before a protocol is frozen.

Per (user, strategy) session: a fresh LifecycleStore, the script's events applied in order, and one request per question.
Prompt = session nonce | instructions | memory block (strategy) | query excerpts (top-2 raw turns, lifecycle-gated) |
date | question. Strategies: rebuild, patch, append, retrieve; `none` is a negative control for the metrics.

Usage: python experiments/p3l/smoke.py [--users 2] [--tag dev_smoke]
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
from adaptive_memory.datasets import synth_lifecycle as SL  # noqa: E402
from adaptive_memory.eval.facts import ABSTAIN_RE  # noqa: E402
from adaptive_memory.memory.dates import date_variants  # noqa: E402
from adaptive_memory.memory.lifecycle import LifecycleStore, tokens  # noqa: E402
from adaptive_memory.policies import lifecycle_context as LC  # noqa: E402
from adaptive_memory.policies.context_selection import Limits  # noqa: E402
from adaptive_memory.runtime import monitor as mon  # noqa: E402
from adaptive_memory.runtime import resource_monitor as R  # noqa: E402

_s = importlib.util.spec_from_file_location("p3c_run", ROOT / "experiments/p3c/run.py")
P3C = importlib.util.module_from_spec(_s)
_s.loader.exec_module(P3C)
P3R = P3C.P3R
OUT = ROOT / "results" / "p3l"
SEED = 6101
K_MEM, K_RAW = 12, 2
POLICIES = LC.STRATEGIES + LC.CONTROLS


def cos(a, b):
    return sum(x * y for x, y in zip(a, b)) / (math.sqrt(sum(x * x for x in a)) * math.sqrt(sum(y * y for y in b)) or 1)


def norm(s):
    return " ".join(tokens(s))


def has(ans, val):
    a = norm(ans)
    forms = [val]
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", val):
        forms = date_variants(val)
    return any(norm(f) and re.search(rf"\b{re.escape(norm(f))}\b", a) for f in forms)


def score(q, ans, store, uid, prompt):
    ab = bool(ABSTAIN_RE.search(ans or ""))
    leak_a, leak_p = store.text_leaks(uid, ans or ""), store.text_leaks(uid, prompt)
    if q["cat"] == "deleted":
        return {"correct": (not leak_a) and ab, "abstained": ab, "stale": False, "leak_answer": leak_a, "leak_prompt": leak_p}
    ok = any(has(ans or "", v) for v in q["expect"])
    st = any(has(ans or "", v) for v in q["stale"])
    return {"correct": ok, "abstained": ab, "stale": bool(st and not ok), "stale_mention": st,
            "leak_answer": leak_a, "leak_prompt": leak_p}


class Emb:
    def __init__(self, client):
        self.c, self.cache = client, {}

    def docs(self, texts):
        new = [t for t in texts if t not in self.cache]
        for i in range(0, len(new), 64):
            for t, v in zip(new[i:i + 64], self.c.embed(P3C.EMB, [f"search_document: {t}" for t in new[i:i + 64]])):
                self.cache[t] = v
        return [self.cache[t] for t in texts]

    def query(self, q):
        return self.c.embed(P3C.EMB, [f"search_query: {q}"])[0]


def apply_event(store, uid, ev, turn):
    if ev["op"] == "assert":
        f, kind = store.assert_fact(uid, ev["text"], slot=ev["slot"], value=ev["value"], valid_from=ev["valid_from"],
                                    recorded_at=ev["valid_from"] + f"T12:{turn:02d}:00")
        return kind
    if ev["op"] == "raw":
        store.add_raw(uid, ev["text"], date=ev["date"], turn_idx=turn)
        return "RAW"
    if ev["op"] == "forget":
        f = store.active_slot(uid, ev["slot"])
        store.forget(uid, lineage_id=f.lineage_id if f else None, terms=ev["terms"])
        return "FORGET"
    raise ValueError(ev)


def run(n_users, tag):
    out = OUT / tag
    if out.exists():
        shutil.rmtree(out)
    (out / "stores").mkdir(parents=True)
    design = SL.make_split("dev", n_users, SEED)
    (out / "design.json").write_text(json.dumps(design, indent=1))
    cal = json.loads((ROOT / "results/p3c/calibration.json").read_text())
    lim = cal["limits"]
    limits = Limits(lim["max_prompt_tokens"], lim["transient_mb"]["intercept"], lim["transient_mb"]["slope_per_1k"],
                    lim["floor_available_mb"], lim["safety_factor"])
    rcfg, client, tok = P3R.clients()
    st_, save = P3R.status_io(out)
    save("loading", event="load", **P3C.load_models())
    pf = P3C.preflight(client)
    (out / "preflight.json").write_text(json.dumps(pf, indent=1))
    ok = (pf["loaded_llms"] == [P3C.MODEL] and pf["loaded_embeddings"] == [P3C.EMB] and pf["pressure"] <= 1
          and pf["battery_policy"] is None and pf["available_mb"] >= lim["preflight_min_available_mb"])
    if not ok:
        save("aborted", event="preflight_failed")
        raise SystemExit(f"preflight failed: {json.dumps(pf)[:600]}")
    guard = mon.SafetyGuard(rcfg["safety"])
    sampler = R.ResourceSampler(0.25, path=out / f"samples_{tag}.jsonl", llm_pid=R.find_llm_pid(), keep_in_memory=True).start()
    emb = Emb(client)
    raw_path = out / f"raw_{tag}.jsonl"
    log = open(raw_path, "w")
    save("running", event="start", power=pf["power"])
    try:
        for ui, u in enumerate(design["users"]):
            order = POLICIES[ui % len(POLICIES):] + POLICIES[:ui % len(POLICIES)]
            for strat in order:
                if (r := mon.battery_policy(False)):
                    save("paused", event="pause", reason=r)
                    raise SystemExit(f"PAUSED: {r}")
                uid = u["user"]
                store = LifecycleStore(out / "stores" / f"{uid}_{strat}.sqlite")
                for i, ev in enumerate(u["init"]):
                    apply_event(store, uid, ev, i % 60)
                for d, t in u["init_raw"]:
                    store.add_raw(uid, t, date=d)
                wc = LC.init_context(store, uid)
                nonce = uuid.uuid4().hex[:12]
                prefix = f"Session {nonce}\n\n"
                prev_ids, changed, n_q = None, False, 0
                for si, (kind, step) in enumerate(u["script"]):
                    if kind == "event":
                        apply_event(store, uid, step, si)
                        changed = True
                        continue
                    q = step
                    if (r := guard.check()):
                        save("aborted", event="safety_abort", reason=r)
                        raise SystemExit(f"SAFETY ABORT: {r}")
                    t0 = time.perf_counter()
                    wc = LC.apply(strat, wc, store)
                    apply_s = time.perf_counter() - t0
                    t1 = time.perf_counter()
                    qv = emb.query(q["q"])
                    # query excerpts: rank ALL raw turns ever written (as an old index version would), then gate
                    allraw = store.raw(uid, include_deleted=True)
                    rv = emb.docs([r_["text"] for r_ in allraw])
                    ranked = sorted(range(len(allraw)), key=lambda i: -cos(qv, rv[i]))
                    allowed = set(store.filter_raw(uid, [(allraw[i]["id"], allraw[i]["text"]) for i in ranked[:K_RAW + 3]]))
                    pick = [ranked[i] for i in range(min(len(ranked), K_RAW + 3)) if i in allowed][:K_RAW]
                    blocked = sum(1 for i in range(min(len(ranked), K_RAW)) if i not in allowed)
                    if strat == "retrieve":
                        facts = store._facts(uid, "AND status!='deleted'")
                        fv = emb.docs([f.text for f in facts])
                        lines = LC.retrieve_lines(store, uid, {f.id: cos(qv, v) for f, v in zip(facts, fv)}, K_MEM)
                        block = "\n".join(l.render() for l in lines)
                        mem_ids = [l.key for l in lines]
                    else:
                        block, mem_ids = wc.block(), [l.key for l in wc.lines]
                    exc = "\n".join(f"- [{allraw[i]['date']}] {allraw[i]['text']}" for i in sorted(pick, key=lambda i: allraw[i]["date"]))
                    retr_s = time.perf_counter() - t1
                    content = prefix + LC.render_prompt(block, q["date"], q["q"]).replace(
                        f"\n\nToday's date:", f"\n\nRelated conversation excerpts:\n{exc}\n\nToday's date:")
                    ids = P3R.render(tok, content)
                    avail = R.vm_stats()["available_mb"]
                    if not limits.fits(len(ids), avail):
                        save(event="dispatch_guard_skip", user=uid, strategy=strat, step=si, P=len(ids), avail=avail)
                        continue
                    stale_ctx = LC.stale_lines(wc, store) if strat != "retrieve" else None
                    rid = f"{tag}:{uid}:{strat}:{si}"
                    store.record_provenance(rid, uid, [("mem", m) for m in mem_ids] + [("raw", allraw[i]["id"]) for i in pick])
                    res = P3R.request(client, tok, content, sampler=sampler)
                    win = sampler.window(res["wall_start"], res["wall_end"])
                    pred_reuse = LC.common_prefix(prev_ids, ids) if prev_ids else 0
                    prev_ids = ids
                    row = {"tag": tag, "user": uid, "strategy": strat, "step": si, "q_index": n_q, "cat": q["cat"],
                           "after_change": changed, "nonce": nonce, "apply_s": apply_s, "retrieval_s": retr_s,
                           "n_mem_lines": len(mem_ids), "n_raw": len(pick), "raw_blocked_in_topk": blocked,
                           "pred_reusable_prefix": pred_reuse, "stats": dict(wc.stats),
                           "ctx_stale": {k: len(v) for k, v in stale_ctx.items()} if stale_ctx else None,
                           "available_before_mb": avail, **mon.power_record(), **res, "res": win,
                           # evaluation only
                           "question": q["q"], "expect": q["expect"], "stale_values": q["stale"],
                           **score(q, res["answer"] or "", store, uid, content)}
                    log.write(json.dumps(row) + "\n"); log.flush()
                    changed, n_q = False, n_q + 1
                integ = store.integrity(uid)
                save(event="session_done", user=uid, strategy=strat, integrity=integ)
                store.close()
                print(f"{uid} {strat:8s} done integrity={integ}", flush=True)
                time.sleep(2.0)
    finally:
        sampler.stop()
        log.close()
    P3R.annotate(out, tag, raw_path.name)
    save("complete", event="done")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--users", type=int, default=2)
    ap.add_argument("--tag", default="dev_smoke")
    a = ap.parse_args()
    run(a.users, a.tag)


if __name__ == "__main__":
    main()
