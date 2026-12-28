"""P3-K integration: a synthetic corpus through discovery -> ingest -> retrieval -> lifecycle -> reopen -> compact.

Synthetic documents only. Uses the deterministic HashEmbedder (no model server), so it checks the pipeline and its
integrity guarantees, not retrieval quality.
"""
import shutil

import pytest

from adaptive_memory.datasets import synth_docs as SD
from adaptive_memory.knowledge.store import KnowledgeStore
from adaptive_memory.memory.embedder import HashEmbedder

pytestmark = pytest.mark.filterwarnings("ignore::DeprecationWarning")


def recall(ks, qs, mode, k=5):
    ok = 0
    for q in qs:
        gold = set(SD.gold_chunks(ks, q))
        ok += bool(gold & {h.chunk_id for h in ks.search(q["question"], k, mode)})
    return ok / len(qs)


@pytest.mark.parametrize("backend", ["faiss", "lance"])
def test_document_lifecycle_end_to_end(tmp_path, backend):
    corpus, root = tmp_path / "corpus", tmp_path / "store"
    meta = SD.make_corpus(corpus, 12, seed=3)
    emb = HashEmbedder(256)
    ks = KnowledgeStore(root, emb, corpus, backend=backend)
    r = ks.sync()
    assert r["events"] == {"added": 12} and ks.verify()["ok"]
    n0 = ks.stats()["live_chunks"]
    assert recall(ks, [q for q in meta["questions"] if q["form"] == "lexical"], "lexical") > 0.6

    # 1. add a new document
    extra = SD.make_corpus(corpus, 1, seed=99, start=12)
    assert ks.sync()["events"] == {"unchanged": 12, "added": 1}
    q_new = extra["questions"][0]
    assert SD.gold_chunks(ks, q_new)

    # 2. update an existing document: change one fact value; the old value must never be retrieved again
    d0, q_port = meta["docs"][0], next(q for q in meta["questions"] if q["source"] == meta["docs"][0]["source"]
                                       and q["attr"] == "port" and q["form"] == "lexical")
    p = corpus / d0["source"]
    old_port, new_port = d0["values"]["port"], "65000"
    if p.suffix == ".pdf":
        rng_doc = SD.random.Random(0)                 # PDFs are regenerated to keep a valid text layer
        secs = SD.document(rng_doc, {**d0, "values": {**d0["values"], "port": new_port}})
        SD.write_doc(corpus, d0["source"], "pdf", d0, secs)
    else:
        p.write_text(p.read_text().replace(f"port {old_port}.", f"port {new_port}."))
    r = ks.sync()
    assert r["events"].get("updated") == 1
    for mode in ("lexical", "dense", "hybrid"):
        for h in ks.search(f"{d0['system']} port {old_port}", 30, mode):
            assert not (h.source == d0["source"] and f"port {old_port}." in h.text)
    assert ks.doc_by_source(d0["source"])["version"] == 2

    # 3. remove an outdated document
    gone = meta["docs"][1]["source"]
    (corpus / gone).unlink()
    assert ks.sync()["events"].get("removed") == 1
    assert all(h.source != gone for m in ("lexical", "dense", "hybrid")
               for h in ks.search(meta["docs"][1]["system"], 30, m))

    # 4. conflicting versions in two documents: both stay retrievable, each hit carries its own provenance
    d2 = meta["docs"][2]
    note = corpus / "notes" / "errata.md"
    note.write_text(f"# Errata\n\nCorrection: by default, the {d2['system']} service listens on port 4444.\n")
    ks.sync()
    hits = ks.search(f"default port {d2['system']}", 10, "hybrid")
    srcs = {h.source for h in hits}
    assert "notes/errata.md" in srcs and d2["source"] in srcs
    assert all(h.content_hash and h.doc_version >= 1 for h in hits)

    # 5-7. repeated questions, switching documents and returning give identical results (no hidden state)
    qa, qb = meta["questions"][40], meta["questions"][80]
    first = [h.chunk_id for h in ks.search(qa["question"], 5)]
    _ = ks.search(qb["question"], 5)
    assert [h.chunk_id for h in ks.search(qa["question"], 5)] == first

    # duplicate file, reopen, compact
    shutil.copy(corpus / meta["docs"][3]["source"], corpus / "notes" / "copy_of_doc3.dup.md"
                if meta["docs"][3]["kind"] == "md" else corpus / ("notes/copy." + meta["docs"][3]["kind"]))
    assert ks.sync()["events"].get("duplicate") == 1
    ks.close()
    ks2 = KnowledgeStore(root, emb, corpus, backend=backend)
    assert ks2.verify()["ok"]
    assert ks2.sync()["events"] == {"unchanged": ks2.stats()["docs"]["active"] + 1}
    before = ks2.stats()["chunks_jsonl_bytes"]
    c = ks2.compact()
    assert c["chunks_bytes_after"] < before
    ks3 = KnowledgeStore(root, emb, corpus, backend=backend)
    assert ks3.verify()["ok"] and ks3.stats()["live_chunks"] == ks2.stats()["live_chunks"]
    assert ks3.stats()["live_chunks"] > n0 * 0.8
