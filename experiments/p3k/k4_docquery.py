"""P3-K4 document-query diagnostic (retrieval only, no generation) on the 4 CALIBRATION users (k-100..k-103), not the
dev users: for document-needing questions (D, MD), is every gold fact chunk among the chunks that fit in the K4
document allocation (4096 x 0.5 = 2048 tokens, approximated as chars/4), per document-query variant?

  python experiments/p3k/k4_docquery.py      (needs only the embedding model)
"""
import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "experiments" / "p3k"))
import smoke as SM  # noqa: E402

from adaptive_memory.datasets import synth_docs as SD  # noqa: E402
from adaptive_memory.datasets import synth_kmem as KM  # noqa: E402
from adaptive_memory.knowledge.store import KnowledgeStore  # noqa: E402
from adaptive_memory.memory.lifecycle import LifecycleStore  # noqa: E402
from adaptive_memory.policies import knowledge_context as KC  # noqa: E402

OUT = ROOT / "results/p3k/k4_docquery"
VARIANTS = [("plain", 3), ("expand", 1), ("expand", 3), ("expand", 5), ("multi", 1), ("multi", 3)]
ntok = lambda s: len(s) // 4  # noqa: E731


def main():
    if OUT.exists():
        shutil.rmtree(OUT)
    (OUT / "work").mkdir(parents=True)
    emb = SM.make_embedder()
    qcache = {}
    eq = lambda t: qcache.setdefault(t, emb.embed_query(t))  # noqa: E731
    meta = KM.make_corpus(OUT / "work/corpus")
    ks = KnowledgeStore(OUT / "work/store", emb, OUT / "work/corpus", backend="faiss")
    ks.sync()
    rows = []
    for u in range(100, 104):
        user = KM.make_user(u, meta)
        st = LifecycleStore(OUT / f"work/{u}.db")
        for i, ev in enumerate(user["events"]):
            st.assert_fact(user["uid"], ev["text"], slot=ev["slot"], value=ev["value"], valid_from=ev["valid_from"],
                           recorded_at=ev["valid_from"] + f"T12:{i:02d}:00")
        src = KC.Sources(st, user["uid"], ks, emb.embed_documents, eq, ntok, ks_mode="dense")
        for q in user["questions"]:
            if not q["doc"]:
                continue
            gold = [set(KC.label("d", c) for c in SD.gold_chunks(ks, d)) for d in q["doc"]]
            for v, k in VARIANTS:
                b = KC.ContextBuilder("retrieve", src, 4096, .5, doc_query=v, k_expand=k)
                ctx = b.build(q["q"], eq(q["q"]), [], user["today"], q)
                labs = {i.label for i in ctx.docs}
                rows.append({"user": user["uid"], "qid": q["id"], "cat": q["cat"], "variant": f"{v}{k if v != 'plain' else ''}",
                             "doc_cov": all(g & labs for g in gold), "n_docs": len(ctx.docs)})
        st.close()
    summ = {}
    for r in rows:
        s = summ.setdefault(r["variant"], {}).setdefault(r["cat"], [0, 0])
        s[0] += r["doc_cov"]
        s[1] += 1
    (OUT / "rows.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    (OUT / "summary.json").write_text(json.dumps(summ, indent=1))
    shutil.rmtree(OUT / "work")
    for v, s in summ.items():
        print(v, {c: f"{a}/{n}" for c, (a, n) in s.items()})


if __name__ == "__main__":
    main()
