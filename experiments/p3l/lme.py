"""P3-L external evaluation on LongMemEval-S: supported current (knowledge-update) and historical (temporal-reasoning)
questions under the carried update-handling strategies and temporal arms.

  allocate --split heldout   recompute the never-used held-out ids (scan of every dataset and result file), keep the
                             eligible ones (rule below), write datasets/p3l/lme_heldout.json (+ MANIFEST entry)
  allocate --split dev       6 users (3 knowledge-update, 3 temporal-reasoning) from the P3-C development pool
                             (the P3-A held-out users, already used); pipeline check only
  build    --split S         memory store per user: the P2-E update-aware extractor (M2u, Gemma 4 E4B) ingests the
                             user turns of the reduced haystack (evidence sessions + 2 seeded distractors, as in P2-B /
                             P3-C), session by session in date order. Resumable (preparation, like the P3-C index step).
  run      --split S         one question per user and arm, arms in a rotated order per user

Eligibility (held-out): id in datasets/longmemeval/heldout_ids.json; referenced by no dataset or result file other
than the id registries; question_type knowledge-update or temporal-reasoning; not an abstention question. All eligible
ids are used, in a seeded order.

Lifecycle store from extraction: the extractor's history log (ADD / UPDATE / DELETE, in order) is replayed into a
LifecycleStore. A memory lineage is a slot; UPDATE supersedes the lineage's current version; DELETE is a logical
deletion of the lineage. valid_from = recorded_at = the session date (LongMemEval gives no separate validity time).
Extraction is upstream and identical for every arm; its quality is reported, not gated.

Arms (same raw excerpts for all: top-2 rounds of the reduced haystack by similarity to the question, 2,000 chars each):
  rebuild | patch | append | append_cb | retrieve     update handling (block evolves session by session)
  gen_only | meta | resolver                           temporal display / code-side resolution (final store)
Scoring: the deterministic LongMemEval scorer used since P2-D (strict, and the P2-D normalized match). No answer labels
are inputs; the resolver sees only the question, the question date and the store.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import random
import re
import shutil
import sys
import time
import uuid
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
_d = importlib.util.spec_from_file_location("p3l_dev", ROOT / "experiments/p3l/dev.py")
DEV = importlib.util.module_from_spec(_d)
_d.loader.exec_module(DEV)
from adaptive_memory.config import load_config  # noqa: E402
from adaptive_memory.datasets import longmemeval as L  # noqa: E402
from adaptive_memory.eval.facts import ABSTAIN_RE  # noqa: E402
from adaptive_memory.memory.lifecycle import LifecycleStore  # noqa: E402
from adaptive_memory.memory.pipeline import op_to_dict  # noqa: E402
from adaptive_memory.memory.store import SQLiteStore  # noqa: E402
from adaptive_memory.policies import lifecycle_context as LC  # noqa: E402
from adaptive_memory.policies import temporal as T  # noqa: E402

_f = importlib.util.spec_from_file_location("p3l_freeze", ROOT / "experiments/p3l/freeze.py")
FZ = importlib.util.module_from_spec(_f)
_f.loader.exec_module(FZ)
check_frozen = FZ.check

OUT = DEV.OUT
DS = ROOT / "datasets" / "p3l"
TYPES = ["knowledge-update", "temporal-reasoning"]
SEED = {"heldout": 7801, "dev": 7802}
K_RAW, EXC_CHARS, K_MEM = 2, 2000, 12
UPDATE_ARMS = ["rebuild", "patch", "append", "append_cb", "retrieve"]
TEMPORAL_ARMS = ["gen_only", "meta", "resolver"]
ARMS = UPDATE_ARMS + TEMPORAL_ARMS
TEMP_INSTR = ("You are a personal assistant with a memory of facts about the user. Answer the user's question from "
              "the memory lines below, paying attention to the dates. If the memory does not contain the answer, say "
              "you don't know. Answer briefly.")
ID_RE = re.compile(r"(?:gpt4_)?[0-9a-f]{8}(?:_abs)?")
REGISTRIES = {"datasets/longmemeval/heldout_ids.json", "datasets/longmemeval/PILOT_MANIFEST.json",
              "datasets/p3l/lme_eligibility.json", "datasets/p3l/lme_heldout.json", "datasets/p3l/MANIFEST.json"}


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def load_S():
    return L.load(ROOT / "data/longmemeval/longmemeval_s_cleaned.json")


def iso(d: str) -> str:
    return datetime.strptime(d[:10], "%Y/%m/%d").date().isoformat()


# ------------------------------------------------------------------ allocation
def used_ids(candidates: set[str]) -> dict[str, list[str]]:
    """Every candidate id referenced by a dataset or result file (registries excluded). Stores/indexes are skipped:
    they only hold ids that are also in their run's result files."""
    hits: dict[str, set] = {}
    for top in ("datasets", "results"):
        for p in (ROOT / top).rglob("*"):
            rel = p.relative_to(ROOT).as_posix()
            if not p.is_file() or rel in REGISTRIES or "/stores/" in rel or "/lance/" in rel or "/index/" in rel:
                continue
            if p.suffix not in (".json", ".jsonl", ".md", ".csv", ".txt", ".log"):
                continue
            try:
                txt = p.read_text(errors="ignore")
            except OSError:
                continue
            for m in set(ID_RE.findall(txt)) & candidates:
                hits.setdefault(m, set()).add("/".join(rel.split("/")[:2]))
    return {k: sorted(v) for k, v in hits.items()}


def allocate(split):
    S = load_S()
    if split == "heldout":
        held = json.loads((ROOT / "datasets/longmemeval/heldout_ids.json").read_text())["heldout"]
        used = used_ids(set(held))
        unused = [q for q in held if q not in used]
        elig = [q for q in unused if S[q]["question_type"] in TYPES and not L.is_abs(S[q])]
        rng = random.Random(SEED[split])
        order = sorted(elig)
        rng.shuffle(order)
        d = {"split": split, "seed": SEED[split], "rule": "heldout_ids minus every id referenced by a dataset or result "
             "file (registries excluded); question_type in TYPES; not abstention", "types": TYPES,
             "n_heldout_list": len(held), "n_used": len(used), "n_unused": len(unused),
             "unused_by_type": {t: sum(S[q]["question_type"] == t for q in unused) for t in sorted({S[q]["question_type"] for q in unused})},
             "ids": order, "by_type": {t: sum(S[q]["question_type"] == t for q in order) for t in TYPES},
             "allocated_at": datetime.now().isoformat(timespec="seconds")}
    else:
        p3a = json.loads((ROOT / "datasets/p3a/heldout_protocol.json").read_text())
        dev = sorted({s["user"] for s in p3a["sessions"]})
        rng = random.Random(SEED[split])
        ids = []
        for t in TYPES:
            ids += rng.sample([q for q in dev if S[q]["question_type"] == t and not L.is_abs(S[q])], 3)
        d = {"split": split, "seed": SEED[split], "rule": "3 per type from the P3-C development pool (P3-A held-out users)",
             "types": TYPES, "ids": ids, "by_type": {t: 3 for t in TYPES}}
    p = DS / f"lme_{split}.json"
    p.write_text(json.dumps(d, indent=1))
    man_p = DS / "MANIFEST.json"
    man = json.loads(man_p.read_text()) if man_p.exists() else {}
    man[f"lme_{split}"] = {"file": p.name, "sha256": sha(p), "n": len(d["ids"]), "by_type": d["by_type"]}
    man_p.write_text(json.dumps(man, indent=1))
    print(p, len(d["ids"]), d["by_type"], d.get("unused_by_type"))


def design(split):
    d = json.loads((DS / f"lme_{split}.json").read_text())
    if split == "heldout":
        check_frozen()
    return d


# ------------------------------------------------------------------ build (extraction; resumable)
def build(split):
    d = design(split)
    S = load_S()
    _p = importlib.util.spec_from_file_location("p2a", ROOT / "scripts/p2a_fidelity.py")
    P2A = importlib.util.module_from_spec(_p)
    _p.loader.exec_module(P2A)
    mcfg = load_config("memory.yaml")
    run = DEV.Runner(f"lme_{split}_build", fresh=False)
    idx_p = run.out / "build.jsonl"
    done = {json.loads(l)["qid"] for l in open(idx_p)} if idx_p.exists() else set()
    try:
        for qid in d["ids"]:
            if qid in done:
                continue
            run.checks()
            q = S[qid]
            sdir = run.out / "stores" / qid
            if sdir.exists():
                shutil.rmtree(sdir)               # partial store from an interrupted user: redo it
            sdir.mkdir(parents=True)
            sysm = P2A.build("M2u", sdir, run.client, mcfg, run.tok.n_tokens)
            red = L.reduced_haystack(q)
            n_turn, n_ops, ops_ct, t_ing, slept = 0, 0, {}, 0.0, 0.0
            for si in red:
                sess, sid, day = q["haystack_sessions"][si], q["haystack_session_ids"][si], iso(q["haystack_dates"][si])
                recent = []
                for ti, turn in enumerate(sess):
                    if turn["role"] != "user":
                        recent.append({"role": turn["role"], "content": turn["content"][:2000]})
                        continue
                    run.checks()
                    text = turn["content"][:2000]
                    msgs = [{"role": "user", "content": text}]
                    rid = sysm["ev"].add_raw_turn(qid, sid, ti, day, "user", text)
                    sysm["ev"].current_turn = {"raw_turn_id": rid, "text": text}
                    w0, m0 = time.time(), time.monotonic()
                    ops = [op_to_dict(o) for o in sysm["mm"].add_turn(qid, sid, ti, msgs, recent[-10:], session_date=day)]
                    dw, dm = time.time() - w0, time.monotonic() - m0
                    if dw - dm > 20:              # the monotonic clock stopped: the system slept during extraction
                        run.save("aborted", event="sleep_detected", qid=qid, slept_s=dw - dm)
                        raise SystemExit(f"ABORT: system sleep detected ({dw - dm:.0f} s) during extraction")
                    t_ing += dm
                    n_turn += 1
                    for o in ops:
                        ops_ct[o.get("event")] = ops_ct.get(o.get("event"), 0) + 1
                    n_ops += len(ops)
                    recent.extend(msgs)
            st = sysm["store"]
            lin = st.db.execute("SELECT lineage_id, COUNT(*) FROM memories WHERE user_id=? GROUP BY lineage_id",
                                (qid,)).fetchall()
            row = {"qid": qid, "type": q["question_type"], "n_sessions": len(red), "n_user_turns": n_turn,
                   "ops": ops_ct, "n_lineages": len(lin), "n_multi_version": sum(1 for r in lin if r[1] > 1),
                   "ingest_s": t_ing, "llm_calls": len(sysm["llm"].calls), "power": DEV.mon.power_record().get("power_source")}
            with open(idx_p, "a") as f:
                f.write(json.dumps(row) + "\n")
            run.save(event="user_built", qid=qid)
            print(f"{qid} {q['question_type']:18s} turns={n_turn} ops={ops_ct} lineages={len(lin)} "
                  f"multi={row['n_multi_version']} {t_ing:.0f}s", flush=True)
    finally:
        run.finish()


# ------------------------------------------------------------------ run
def lifecycle_replay(src_db: Path, qid: str, dates: dict[str, str]):
    """Yields (session_id, LifecycleStore) after each session's extracted operations, replayed in order."""
    src = SQLiteStore(src_db)
    hist = [dict(r) for r in src.db.execute("SELECT * FROM history WHERE user_id=? ORDER BY event_id", (qid,))]
    mem = {r["id"]: dict(r) for r in src.db.execute("SELECT * FROM memories WHERE user_id=?", (qid,))}
    dst = LifecycleStore(":memory:")
    n = 0
    sessions = list(dict.fromkeys(h["session_id"] for h in hist if h["event"] in ("ADD", "UPDATE", "DELETE")))
    for sid in sessions:
        for h in hist:
            if h["session_id"] != sid or h["event"] not in ("ADD", "UPDATE", "DELETE"):
                continue
            m = mem.get(h["memory_id"])
            if m is None:
                continue
            day = dates.get(sid) or sorted(dates.values())[0]
            n += 1
            if h["event"] in ("ADD", "UPDATE"):
                dst.assert_fact(qid, m["text"] if h["event"] == "ADD" else (h["new_text"] or m["text"]),
                                slot=m["lineage_id"], value=(h["new_text"] or m["text"])[:200],
                                valid_from=day, recorded_at=f"{day}T12:{(n // 60) % 60:02d}:{n % 60:02d}")
            else:
                cur = dst.active_slot(qid, m["lineage_id"])
                if cur is not None:
                    dst.forget(qid, lineage_id=cur.lineage_id, terms=[])
        yield sid, dst
    src.close()


def run_arms(split, tag):
    d = design(split)
    S = load_S()
    bdir = OUT / f"lme_{split}_build"
    built = {json.loads(l)["qid"]: json.loads(l) for l in open(bdir / "build.jsonl")}
    missing = [q for q in d["ids"] if q not in built]
    if missing:
        raise SystemExit(f"build incomplete: {len(missing)} users missing")
    run = DEV.Runner(tag)
    (run.out / "design.json").write_text(json.dumps({"split": split, "ids": d["ids"], "arms": ARMS, "k_raw": K_RAW,
                                                     "exc_chars": EXC_CHARS, "k_mem": K_MEM, "compaction": LC.COMPACTION}, indent=1))
    try:
        for ui, qid in enumerate(d["ids"]):
            q = S[qid]
            dates = {q["haystack_session_ids"][i]: iso(q["haystack_dates"][i]) for i in range(len(q["haystack_session_ids"]))}
            today = iso(q["question_date"])
            # update-handling blocks evolve session by session
            wcs, store = {}, None
            for sid, store in lifecycle_replay(bdir / "stores" / qid / "meta.sqlite", qid, dates):
                for a in UPDATE_ARMS:
                    wcs[a] = LC.init_context(store, qid) if a not in wcs else LC.apply(a, wcs[a], store, ntok=run.ntok)
            if store is None:
                store = LifecycleStore(":memory:")
                wcs = {a: LC.init_context(store, qid) for a in UPDATE_ARMS}
            facts = store._facts(qid, "AND status!='deleted'")
            fv = dict(zip([f.id for f in facts], run.emb.docs([f.text for f in facts]))) if facts else {}
            rr = L.rounds(q, L.reduced_haystack(q))
            rv = run.emb.docs([r["text"][:2000] for r in rr])
            qv = run.emb.query(q["question"])
            pick = sorted(sorted(range(len(rr)), key=lambda i: -DEV.cos(qv, rv[i]))[:K_RAW], key=lambda i: rr[i]["round"])
            exc = "\n".join(f"- [{iso(rr[i]['date'])}] {rr[i]['text'][:EXC_CHARS]}" for i in pick)
            ev_in_exc = any(rr[i]["has_answer"] for i in pick)
            scorer = lambda qq, texts: [DEV.cos(run.emb.query(qq), v) for v in run.emb.docs(texts)]  # noqa: E731
            t0 = time.perf_counter()
            res_t = T.resolve(q["question"], today, store, qid, scorer) if facts else None
            resolve_s = time.perf_counter() - t0
            order = ARMS[ui % len(ARMS):] + ARMS[:ui % len(ARMS)]
            for arm in order:
                run.checks()
                prefix = f"Session {uuid.uuid4().hex[:12]}\n\n"
                if arm in UPDATE_ARMS:
                    if arm == "retrieve":
                        lines = LC.retrieve_lines(store, qid, {f.id: DEV.cos(qv, fv[f.id]) for f in facts}, K_MEM)
                        block = "\n".join(l.render() for l in lines)
                    else:
                        block = wcs[arm].block()
                    content = prefix + LC.render_prompt(block, today, q["question"]).replace(
                        "\n\nToday's date:", f"\n\nRelated conversation excerpts:\n{exc}\n\nToday's date:")
                else:
                    if arm == "gen_only":
                        block, extra = "\n".join(T.gen_only_lines(store, qid)), ""
                    else:
                        block = "\n".join(T.meta_lines(store, qid))
                        extra = (f"\n\nResolved for this question (from the memory records):\n- {res_t.statement}"
                                 if arm == "resolver" and res_t is not None and res_t.statement else "")
                    content = (prefix + TEMP_INSTR + "\n\nMemory:\n" + block + extra +
                               f"\n\nRelated conversation excerpts:\n{exc}\n\nToday's date: {today}\nQuestion: {q['question']}")
                meta = {"user": qid, "strategy": arm, "step": 0}
                res, _ = run.send(content, meta)
                if res is None:
                    run.write({"tag": tag, "exp": "lme", **meta, "skipped": True})
                    continue
                ans = res["answer"] or ""
                row = {"tag": tag, "exp": "lme", **meta, "qtype": q["question_type"], "question": q["question"],
                       "gold": str(q["answer"]), "n_facts": len(facts),
                       "n_multi_version": built[qid]["n_multi_version"], "block_tokens": run.ntok(block),
                       "evidence_in_excerpts": ev_in_exc, "resolve_s": resolve_s,
                       "parsed_kind": res_t.tq.kind if res_t else None,
                       "resolver_status": res_t.status if res_t else "no_store",
                       "statement": res_t.statement if res_t else None, **res,
                       **{f"lme_{k}": v for k, v in L.score_lme(ans, q, ABSTAIN_RE).items()},
                       "normalized": L.score_normalized(ans, q, ABSTAIN_RE)}
                run.write(row)
            run.save(event="session_done", user=qid)
            print(f"{qid} {q['question_type']:18s} done facts={len(facts)}", flush=True)
            time.sleep(1.0)
    finally:
        run.finish()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["allocate", "build", "run"])
    ap.add_argument("--split", choices=["dev", "heldout"], required=True)
    ap.add_argument("--tag", default=None)
    a = ap.parse_args()
    if a.cmd == "allocate":
        allocate(a.split)
    elif a.cmd == "build":
        build(a.split)
    else:
        run_arms(a.split, a.tag or f"lme_{a.split}")


if __name__ == "__main__":
    main()
