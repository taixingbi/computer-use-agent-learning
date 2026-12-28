"""P3-K1/K2 knowledge store: extraction, chunking, BM25, vector backends, ingestion lifecycle, integrity."""
import json
import random
import shutil

import numpy as np
import pytest

from adaptive_memory.datasets import synth_docs as SD
from adaptive_memory.knowledge.chunk import ChunkParams, chunk
from adaptive_memory.knowledge.extract import Extracted, Page, discover, extract
from adaptive_memory.knowledge.lexical import BM25, tokenize
from adaptive_memory.knowledge.pdfgen import write_pdf
from adaptive_memory.knowledge.store import KnowledgeStore
from adaptive_memory.knowledge.vectors import BACKENDS
from adaptive_memory.memory.embedder import HashEmbedder

pytestmark = pytest.mark.filterwarnings("ignore::DeprecationWarning")


class CountingEmbedder(HashEmbedder):
    def __init__(self, dim=128):
        super().__init__(dim)
        self.n_docs = 0

    def embed_documents(self, texts):
        self.n_docs += len(texts)
        return super().embed_documents(texts)


def mk(tmp_path, backend="faiss", emb=None):
    corpus = tmp_path / "corpus"
    corpus.mkdir(exist_ok=True)
    return corpus, KnowledgeStore(tmp_path / "store", emb or CountingEmbedder(), corpus, backend=backend)


LONG = "\n\n".join(f"Paragraph {i} about deployment. " + "Filler words follow here. " * 8 for i in range(8))


# ------------------------------------------------------------------ extraction
def test_extract_txt_md_pdf(tmp_path):
    (tmp_path / "a.txt").write_text("Plain text.\r\nSecond line.\n")
    (tmp_path / "b.md").write_text("# Title B\n\nBody.\n")
    write_pdf(tmp_path / "c.pdf", ["First page (port 7311).", "Second page."], title="C doc")
    (tmp_path / ".hidden.md").write_text("# no")
    (tmp_path / "d.docx").write_text("unsupported")
    assert [p.name for p in discover(tmp_path)] == ["a.txt", "b.md", "c.pdf"]
    a, b, c = (extract(tmp_path / n) for n in ("a.txt", "b.md", "c.pdf"))
    assert a.text == "Plain text.\nSecond line." and a.pages[0].page is None
    assert b.title == "Title B"
    assert c.kind == "pdf" and c.title == "C doc" and [p.page for p in c.pages] == [1, 2]
    assert "port 7311" in c.pages[0].text


def test_pdf_without_text_layer_is_flagged_not_guessed(tmp_path):
    write_pdf(tmp_path / "scan.pdf", [""])
    assert "no_text" in extract(tmp_path / "scan.pdf").warnings


# ------------------------------------------------------------------ chunking
def test_chunks_respect_size_headings_and_offsets():
    text = "# Guide\n\nIntro.\n\n## Deploy\n\n" + LONG + "\n\n## Tail\n\nShort tail."
    doc = Extracted("md", [Page(None, text)], "Guide")
    cs = chunk(doc, ChunkParams(max_chars=500, min_chars=100))
    assert all(len(c.text) <= 500 for c in cs)
    assert all(text[c.char_start:c.char_end] == c.text for c in cs)
    assert {c.section for c in cs} == {"Guide", "Guide > Deploy", "Guide > Tail"}
    deploy = [c for c in cs if c.section == "Guide > Deploy"]
    assert not any("Short tail" in c.text for c in deploy)          # never crosses a heading
    assert [c.ordinal for c in cs] == list(range(len(cs)))


def test_chunks_never_cross_pdf_pages_and_carry_page_numbers():
    doc = Extracted("pdf", [Page(1, "Alpha. " * 30), Page(2, "Beta. " * 30)], "P")
    cs = chunk(doc, ChunkParams(max_chars=120, min_chars=20))
    assert {c.page for c in cs} == {1, 2}
    assert all(("Alpha" in c.text) != ("Beta" in c.text) for c in cs)


def test_long_sentence_is_hard_split():
    doc = Extracted("txt", [Page(None, "x" * 2500)], "t")
    cs = chunk(doc, ChunkParams(max_chars=1000, min_chars=100))
    assert all(len(c.text) <= 1000 for c in cs) and "".join(c.text for c in cs) == "x" * 2500


# ------------------------------------------------------------------ lexical
def test_bm25_incremental_equals_rebuild():
    rng = random.Random(0)
    docs = {f"c{i}": " ".join(rng.choice("port memory batch latency team config edge log".split())
                              for _ in range(20)) for i in range(40)}
    inc = BM25()
    for c, t in docs.items():
        inc.add(c, t)
    for c in list(docs)[:10]:
        inc.remove(c, docs[c])
    full = BM25()
    for c, t in list(docs.items())[10:]:
        full.add(c, t)
    q = "port latency team"
    assert [c for c, _ in inc.search(q, 10)] == [c for c, _ in full.search(q, 10)]
    a, b = dict(inc.search(q, 40)), dict(full.search(q, 40))
    assert all(abs(a[k] - b[k]) < 1e-9 for k in a)


def test_tokenizer_keeps_versions_and_identifiers():
    assert tokenize("uses q4_k_m via vy.toml") == ["uses", "q4_k_m", "via", "vy.toml"]
    assert {"2.5", "gb"} <= set(tokenize("needs 2.5 GB"))


# ------------------------------------------------------------------ vector backends
@pytest.mark.parametrize("backend", ["faiss", "lance"])
def test_backend_add_remove_persist(tmp_path, backend):
    rng = np.random.default_rng(0)
    V = rng.normal(size=(30, 16)).astype("float32")
    b = BACKENDS[backend](tmp_path / "v", 16)
    b.add([f"c{i}" for i in range(30)], V)
    b.save()
    assert b.search(V[4], 1)[0][0] == "c4"
    b.remove(["c4"])
    b.save()
    b2 = BACKENDS[backend](tmp_path / "v", 16)
    assert len(b2) == 29 and "c4" not in b2.ids()
    assert all(c != "c4" for c, _ in b2.search(V[4], 29))
    v5 = V[5] / np.linalg.norm(V[5])
    assert np.allclose(b2.get(["c5"])["c5"], v5, atol=1e-5)


# ------------------------------------------------------------------ store lifecycle
@pytest.mark.parametrize("backend", ["faiss", "lance"])
def test_ingest_search_cite(tmp_path, backend):
    corpus, ks = mk(tmp_path, backend)
    (corpus / "guide.md").write_text("# Varnok guide\n\n## Config\n\nBy default Varnok listens on port 7311.\n")
    write_pdf(corpus / "spec.pdf", ["Intro page.", "The Telbri cache proxy needs 12 GB of memory."], title="Telbri")
    r = ks.sync()
    assert r["events"] == {"added": 2}
    h = ks.search("Which port does Varnok listen on?", 1, "hybrid")[0]
    assert h.source == "guide.md" and "7311" in h.text and h.section == "Varnok guide > Config"
    assert h.citation().startswith("guide.md, § Varnok guide > Config [v1, chunk 0")
    p = ks.search("Telbri memory", 1, "lexical")[0]
    assert p.source == "spec.pdf" and p.page == 2 and "p. 2" in p.citation()
    assert ks.verify()["ok"]


@pytest.mark.parametrize("backend", ["faiss", "lance"])
def test_update_reindexes_and_old_version_never_returns(tmp_path, backend):
    emb = CountingEmbedder()
    corpus, ks = mk(tmp_path, backend, emb)
    f = corpus / "g.md"
    f.write_text("# G\n\n" + LONG + "\n\nThe Varnok port is 7311.\n")
    ks.sync()
    n_first = emb.n_docs
    f.write_text("# G\n\n" + LONG + "\n\nThe Varnok port is 8822.\n")
    r = ks.sync()
    assert r["events"] == {"updated": 1}
    assert r["reused_embeddings"] >= 1 and emb.n_docs - n_first < n_first      # unchanged chunks reuse vectors
    for mode in ("lexical", "dense", "hybrid"):
        hits = ks.search("Varnok port 7311", 20, mode)
        assert all("7311" not in h.text for h in hits), mode
        assert all(h.doc_version == 2 for h in hits)
    d = ks.doc_by_source("g.md")
    assert d["version"] == 2 and d["history"][0]["version"] == 1
    v = ks.verify()
    assert v["ok"] and v["superseded_or_removed_in_vectors"] == 0


@pytest.mark.parametrize("backend", ["faiss", "lance"])
def test_remove_and_reopen(tmp_path, backend):
    corpus, ks = mk(tmp_path, backend)
    (corpus / "a.md").write_text("# A\n\nAlpha unique zebracorn term.\n")
    (corpus / "b.md").write_text("# B\n\nBeta content.\n")
    ks.sync()
    (corpus / "a.md").unlink()
    r = ks.sync()
    assert r["events"] == {"unchanged": 1, "removed": 1}
    ks.close()
    ks2 = KnowledgeStore(tmp_path / "store", CountingEmbedder(), corpus, backend=backend)
    for mode in ("lexical", "dense", "hybrid"):
        assert all(h.source != "a.md" for h in ks2.search("zebracorn alpha", 10, mode))
    assert ks2.doc_by_source("a.md")["status"] == "removed"
    assert ks2.verify()["ok"] and ks2.stats()["live_chunks"] == 1


def test_unchanged_second_sync_embeds_nothing(tmp_path):
    emb = CountingEmbedder()
    corpus, ks = mk(tmp_path, emb=emb)
    SD.make_corpus(corpus, 3, seed=5)
    ks.sync()
    n = emb.n_docs
    assert ks.sync()["events"] == {"unchanged": 3} and emb.n_docs == n


def test_duplicate_detected_and_promoted_when_original_removed(tmp_path):
    corpus, ks = mk(tmp_path)
    (corpus / "orig.md").write_text("# Same\n\nIdentical body about quokkas.\n")
    shutil.copy(corpus / "orig.md", corpus / "copy.md")
    r = ks.sync()
    assert sorted(r["events"].items()) == [("added", 1), ("duplicate", 1)]
    assert ks.stats()["live_chunks"] == 1
    (corpus / "copy.md").rename(corpus / "zcopy.md")       # irrelevant rename keeps a duplicate around
    ks.sync()
    (corpus / "orig.md").unlink()
    ks.sync()
    hits = ks.search("quokkas", 5, "lexical")
    assert [h.source for h in hits] == ["zcopy.md"]
    assert ks.verify()["ok"]


def test_failed_or_textless_update_fails_closed(tmp_path):
    corpus, ks = mk(tmp_path)
    write_pdf(corpus / "d.pdf", ["Original text about wombats."])
    ks.sync()
    write_pdf(corpus / "d.pdf", [""])                      # new version has no text layer
    r = ks.sync()
    assert r["events"] == {"no_text": 1}
    assert ks.search("wombats", 5, "lexical") == []         # the stale old version is not served
    (corpus / "d.pdf").write_bytes(b"%PDF-1.4 garbage")
    assert ks.sync()["events"] == {"error": 1}
    assert ks.doc_by_source("d.pdf")["status"] == "error"


def test_crash_between_index_save_and_manifest_leaves_only_orphans(tmp_path, monkeypatch):
    import adaptive_memory.knowledge.store as S
    corpus, ks = mk(tmp_path)
    (corpus / "a.md").write_text("# A\n\nAlpha about narwhals.\n")
    ks.sync()
    ks.close()
    (corpus / "a.md").write_text("# A\n\nAlpha about narwhals, revised with pangolins.\n")

    def crash(path, text):                   # the index has been saved; the manifest write dies
        raise KeyboardInterrupt("simulated crash")
    monkeypatch.setattr(S, "_atomic_write_text", crash)
    with pytest.raises(KeyboardInterrupt):
        ks.sync()
    monkeypatch.undo()
    ks2 = KnowledgeStore(tmp_path / "store", CountingEmbedder(), corpus, repair_on_open=False)
    v = ks2.verify()
    assert v["chunks_missing_text"] == 0 and v["vectors_missing"] == 0 and v["vector_orphans"] >= 1
    assert all("pangolins" not in h.text for h in ks2.search("pangolins narwhals", 10, "dense"))
    assert all("pangolins" not in h.text for h in ks2.search("pangolins", 10, "lexical"))
    ks3 = KnowledgeStore(tmp_path / "store", CountingEmbedder(), corpus)          # repair on open
    assert ks3.load_stats["repair_on_open"]["orphans_removed"] >= 1 and ks3.verify()["ok"]
    assert ks3.sync()["events"] == {"updated": 1}                                 # file differs from manifest
    assert any("pangolins" in h.text for h in ks3.search("pangolins", 3, "lexical"))
    assert ks3.verify()["ok"]


def test_stale_index_entries_never_returned(tmp_path):
    corpus, ks = mk(tmp_path)
    (corpus / "a.md").write_text("# A\n\nAxolotl facts.\n")
    ks.sync()
    cid = next(iter(ks._live))
    ks.vec.add(["ghost:v1:0"], np.asarray(ks.embedder.embed_documents(["Axolotl facts."])))  # stale/orphan entry
    hits = ks.search("Axolotl facts", 5, "dense")
    assert [h.chunk_id for h in hits] == [cid]
    assert ks.verify()["vector_orphans"] == 1
    assert ks.repair()["orphans_removed"] == 1 and ks.verify()["ok"]


def test_compact_removes_superseded_text_from_chunk_file(tmp_path):
    corpus, ks = mk(tmp_path, "lance")
    f = corpus / "a.md"
    f.write_text("# A\n\nSecret-ish old text about capybaras.\n")
    ks.sync()
    f.write_text("# A\n\nNew text.\n")
    ks.sync()
    chunks_file = tmp_path / "store" / "chunks.jsonl"
    assert "capybaras" in chunks_file.read_text()                 # append-only log keeps it until compaction
    r = ks.compact()
    assert "capybaras" not in chunks_file.read_text()
    assert r["chunks_bytes_after"] < r["chunks_bytes_before"]
    assert r["vectors"]["versions_after"] <= r["vectors"]["versions_before"]
    ks2 = KnowledgeStore(tmp_path / "store", CountingEmbedder(), corpus, backend="lance")
    assert ks2.verify()["ok"]


def test_store_refuses_mismatched_embedder_or_params(tmp_path):
    corpus, ks = mk(tmp_path)
    (corpus / "a.md").write_text("# A\n\nx\n")
    ks.sync()
    with pytest.raises(ValueError):
        KnowledgeStore(tmp_path / "store", HashEmbedder(64), corpus)
    with pytest.raises(ValueError):
        KnowledgeStore(tmp_path / "store", CountingEmbedder(), corpus, params=ChunkParams(max_chars=500))


def test_manifest_is_valid_json_with_provenance(tmp_path):
    corpus, ks = mk(tmp_path)
    (corpus / "a.md").write_text("# A\n\nx\n")
    ks.sync()
    m = json.loads((tmp_path / "store" / "manifest.json").read_text())
    d = next(iter(m["docs"].values()))
    for k in ("doc_id", "source", "content_hash", "version", "status", "chunk_ids", "created_at", "updated_at"):
        assert k in d
    assert m["index_version"] >= 1 and m["embedder"]["dim"] == 128
    rec = json.loads((tmp_path / "store" / "chunks.jsonl").read_text().splitlines()[0])
    for k in ("chunk_id", "doc_id", "doc_version", "source", "page", "char_start", "char_end", "content_hash"):
        assert k in rec


def test_synthetic_corpus_has_gold_for_every_question(tmp_path):
    corpus, ks = mk(tmp_path)
    meta = SD.make_corpus(corpus, 6, seed=11)
    ks.sync()
    assert len(meta["questions"]) == 6 * 20
    assert all(SD.gold_chunks(ks, q) for q in meta["questions"])
    assert {d["kind"] for d in meta["docs"]} <= {"md", "txt", "pdf"}
    meta2 = SD.make_corpus(tmp_path / "c2", 6, seed=11)
    assert meta2["questions"] == meta["questions"]                 # deterministic


def test_knowledge_store_does_not_touch_personal_memory():
    import adaptive_memory.knowledge.store as S
    src = open(S.__file__).read()
    assert "adaptive_memory.memory.store" not in src and "SQLiteStore" not in src


def test_incremental_live_set_matches_manifest(tmp_path):
    corpus, ks = mk(tmp_path)
    SD.make_corpus(corpus, 5, seed=21)
    ks.sync()
    files = sorted(corpus.rglob("*.*"))
    files[0].write_text("# changed\n\nnew body text.\n")
    files[1].unlink()
    shutil.copy(files[2], corpus / "dupe.txt") if files[2].suffix == ".txt" else shutil.copy(files[2], corpus / ("dupe" + files[2].suffix))
    ks.sync()
    assert ks._live == ks.live_ids()
    assert ks._by_hash == {d["content_hash"]: d["doc_id"] for d in ks.m["docs"].values() if d["status"] == "active"}


def test_faiss_crash_between_index_and_id_map_is_reconciled(tmp_path, monkeypatch):
    """P3-K6 finding: index.faiss replaced, ids.json not -> unmapped vectors used to raise KeyError in search."""
    import adaptive_memory.knowledge.vectors as V
    corpus, ks = mk(tmp_path)
    (corpus / "a.md").write_text("# A\n\nAlpha about narwhals.\n")
    ks.sync()
    ks.close()
    (corpus / "b.md").write_text("# B\n\nBeta about pangolins.\n")
    orig = V._atomic_write_text

    def crash(path, text):
        if path.name == "ids.json":
            raise KeyboardInterrupt("simulated crash")
        return orig(path, text)
    monkeypatch.setattr(V, "_atomic_write_text", crash)
    with pytest.raises(KeyboardInterrupt):
        ks.sync()
    monkeypatch.undo()
    ks2 = KnowledgeStore(tmp_path / "store", CountingEmbedder(), corpus, repair_on_open=False)
    assert ks2.load_stats["vector_reconcile"]["unmapped_vectors"] >= 1
    assert ks2.search("pangolins narwhals", 10, "dense") and ks2.verify()["ok"]
    assert ks2.sync()["events"].get("added") == 1 and ks2.verify()["ok"]
    n = ks2.vec.next_id
    assert all(k < n for k in ks2.vec.i2s)
    assert any("pangolins" in h.text for h in ks2.search("pangolins", 3, "dense"))
