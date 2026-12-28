"""P3-K6 conversation-history invalidation: offline DEV check (no generation, no held-out data).

Replays the recorded answers of the dev K6-gen runs (results/p3k/k6gen_dev, every arm without STM scrub, so every
history entry is still present) over a re-created knowledge store (same corpus seed, same chunk ids; hash embedder:
chunk ids and labels do not depend on the embedder) and applies, at each document event, to every history entry:

  old_scrub    the dev rule of k6gen_scrub: drop an entry citing any chunk id no longer live (or never shown)
  remove       history_invalidation, ordinary removal/update mode
  forget       history_invalidation, explicit-forget mode (at the removal event; update events use remove)

Ground truth per entry and event (from the workload, not used by any rule):
  carries   the answer contains, as a whole word, a changed value (update: the old port; removal: a fact value of the
            removed document that no other document states)
  related   the entry's question asks for the changed fact (update: same document and attribute; removal: same document)
  unrelated neither -> dropping it is a FALSE invalidation

  python experiments/p3k/k6_invalidation_dev.py   -> results/p3k/k6_invalidation_dev/results.json
"""
from __future__ import annotations

import json
import shutil
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from adaptive_memory.datasets import synth_kmem as KM  # noqa: E402
from adaptive_memory.knowledge.store import KnowledgeStore  # noqa: E402
from adaptive_memory.memory.embedder import HashEmbedder  # noqa: E402
from adaptive_memory.policies import history_invalidation as HI  # noqa: E402
from adaptive_memory.policies import knowledge_context as KC  # noqa: E402

OUT = ROOT / "results/p3k/k6_invalidation_dev"
WORK = OUT / "work"
EMB = HashEmbedder(128)


def carries(ans: str, values: list[str]) -> bool:
    """Whole-word match (escapes removed) of any changed value."""
    import re
    a = (ans or "").lower().replace("\\", "")
    return any(re.search(r"(?<![\w/.])" + re.escape(v.lower()) + r"(?![\w/])", a) for v in values)


def replay(user, meta, rows, corpus_seed=8541):
    """rows: recorded answers of one arm for one user, keyed by turn."""
    d = WORK / user["uid"]
    shutil.rmtree(d, ignore_errors=True)
    meta = KM.make_corpus(d / "corpus", seed=corpus_seed)
    ks = KnowledgeStore(d / "store", EMB, d / "corpus", backend="faiss")
    ks.sync()
    support = [e["text"] for e in user["events"]] + [e["raw"] for e in user["events"]]
    vals = {x["source"]: x["values"] for x in meta["docs"]}
    hist, out, shown = [], [], {}
    gone_by = {"old_scrub": set(), "remove": set(), "forget": set()}
    for t, it in enumerate(user["k6_session"]):
        if "q" in it:
            r = rows.get(t)
            if r is None:
                continue
            q = it["q"]
            hist.append(HI.Entry(q["q"], (r["answer"] or "")[:300], [c for c in r.get("cited", []) if c.startswith("d:")],
                                 {"qid": q["id"], "doc": q.get("doc", []), "turn": t}))
            continue
        de = it["doc_event"]
        before = HI.snapshot(ks)
        shown.update({KC.label("d", c): rec for c, rec in before.items()})   # replay: every live chunk counts as shown
        if de["op"] == "update":
            p = d / "corpus" / de["source"]
            p.write_text(p.read_text().replace(f"port {de['old']}.", f"port {de['new']}."))
            ks.ingest_file(p)
            changed_vals = [de["old"]]
        else:
            ks.remove(de["source"])
            others = {v for src, vs in vals.items() if src != de["source"] for v in vs.values()}
            changed_vals = [v for v in vals[de["source"]].values() if v not in others]   # unique to the removed doc
        ks.flush()
        modes = {"remove": HI.describe_change(ks, before, support, "remove")}
        modes["forget"] = HI.describe_change(ks, before, support, "forget") if de["op"] == "remove" else modes["remove"]
        for rule in ("old_scrub", "remove", "forget"):
            ch = None if rule == "old_scrub" else modes[rule]
            for e in hist:
                if e.meta["turn"] in gone_by[rule]:          # already dropped by this rule at an earlier event
                    continue
                related = any(s["source"] == de["source"] and (de["op"] == "remove" or s["attr"] == de["attr"])
                              for s in e.meta["doc"])
                car = carries(e.answer, changed_vals)
                if rule == "old_scrub":
                    why = ["cites_nonlive"] if any((shown.get(c) or {}).get("chunk_id") not in ks._live
                                                   for c in e.cited) else []
                else:
                    why = HI.dependencies(e, ch, shown, ks)
                if why:
                    gone_by[rule].add(e.meta["turn"])
                out.append({"user": user["uid"], "event": de["op"], "rule": rule, "qid": e.meta["qid"],
                            "turn": e.meta["turn"], "carries": car, "related": related,
                            "unrelated": not car and not related, "drop": bool(why), "why": why,
                            "n_unsupported_tokens": len(modes["remove"].unsupported)})
    ks.close()
    return out


def summarize(rows):
    s = {}
    for rule in ("old_scrub", "remove", "forget"):
        for ev in ("update", "remove"):
            rs = [r for r in rows if r["event"] == ev and r["rule"] == rule]
            car = [r for r in rs if r["carries"]]
            unr = [r for r in rs if r["unrelated"]]
            rel = [r for r in rs if r["related"] and not r["carries"]]
            s[f"{rule}|{ev}"] = {
                "entries_present": len(rs),
                "carrying": len(car), "carrying_kept": sum(not r["drop"] for r in car),
                "unrelated": len(unr), "unrelated_dropped": sum(r["drop"] for r in unr),
                "related_not_carrying": len(rel), "related_not_carrying_dropped": sum(r["drop"] for r in rel),
                "reasons": dict(Counter(w for r in rs for w in r["why"]))}
    return s


def main():
    shutil.rmtree(OUT, ignore_errors=True)
    WORK.mkdir(parents=True)
    raw = [json.loads(line) for line in open(ROOT / "results/p3k/k6gen_dev/annotated_k6gen_dev.jsonl")]
    arms = defaultdict(lambda: defaultdict(dict))
    for r in raw:
        if "answer" in r and not r.get("stm_scrub"):
            arms[f"{r['strategy']}|{int(r['rebuild_rule'])}"][r["user"]][r["turn"]] = r
    meta = None
    res = {"source": "results/p3k/k6gen_dev (dev users k-00..k-07, recorded answers)", "arms": {}}
    for arm, users in sorted(arms.items()):
        rows = []
        for u in range(8):
            user = KM.make_user(u, KM.make_corpus(WORK / "_m", seed=8541))
            rows += replay(user, meta, users[user["uid"]])
        res["arms"][arm] = {"summary": summarize(rows), "rows": rows}
        print(arm, json.dumps(res["arms"][arm]["summary"], indent=None)[:1500], flush=True)
    (OUT / "results.json").write_text(json.dumps(res, indent=1))
    shutil.rmtree(WORK, ignore_errors=True)


if __name__ == "__main__":
    main()
