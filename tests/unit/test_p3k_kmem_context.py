"""P3-K4/K5/K6 synthetic users + knowledge context builder (offline: hash embedder, whitespace token counter)."""
import pytest

from adaptive_memory.datasets import synth_docs as SD
from adaptive_memory.datasets import synth_kmem as KM
from adaptive_memory.knowledge.store import KnowledgeStore
from adaptive_memory.memory.embedder import HashEmbedder
from adaptive_memory.memory.lifecycle import LifecycleStore
from adaptive_memory.policies import knowledge_context as KC

pytestmark = pytest.mark.filterwarnings("ignore::DeprecationWarning")
EMB = HashEmbedder(256)
ntok = lambda s: len(s.split())  # noqa: E731


@pytest.fixture(scope="module")
def world(tmp_path_factory):
    root = tmp_path_factory.mktemp("k45")
    meta = KM.make_corpus(root / "corpus")
    ks = KnowledgeStore(root / "store", EMB, root / "corpus", backend="faiss")
    ks.sync()
    return root, meta, ks


def ltm_for(path, user):
    st = LifecycleStore(path)
    for i, ev in enumerate(user["events"]):
        st.assert_fact(user["uid"], ev["text"], slot=ev["slot"], value=ev["value"], valid_from=ev["valid_from"],
                       recorded_at=ev["valid_from"] + f"T12:{i:02d}:00")
        st.add_raw(user["uid"], ev["raw"], date=ev["valid_from"], turn_idx=i)
    return st


def src_for(st, user, ks):
    return KC.Sources(st, user["uid"], ks, EMB.embed_documents, EMB.embed_query, ntok)


def test_user_mix_and_determinism(world):
    _, meta, _ = world
    for u in range(8):
        a, b = KM.make_user(u, meta), KM.make_user(u, meta)
        assert a == b
        cats = [q["cat"] for q in a["questions"]]
        assert (cats.count("M"), cats.count("D"), cats.count("MD"), cats.count("N")) == (5, 5, 8, 2)
        assert len([s for s in a["session"] if "q" in s]) == 24 and sum("event" in s for s in a["session"]) == 1
        assert len(set(a["roles"].values())) == 6
        prod = next(d for d in meta["docs"] if d["source"] == a["roles"]["prod"])
        assert prod["kind"] != "pdf"
        # historical and current facts both asked
        assert {"current", "former"} <= {need for q in a["questions"] for _, need in q["mem"]}


def test_gold_docs_exist_and_not_in_ltm(world, tmp_path):
    _, meta, ks = world
    user = KM.make_user(0, meta)
    for q in user["questions"]:
        for dq in q["doc"]:
            assert SD.gold_chunks(ks, dq), (q["id"], dq)
    st = ltm_for(tmp_path / "m.db", user)
    texts = " ".join(f.text for f in st._facts(user["uid"]))
    for d in meta["docs"]:
        for v in d["values"].values():
            if len(str(v)) > 4:
                assert str(v) not in texts          # no document content copied into LTM


@pytest.mark.parametrize("policy", KC.POLICIES)
@pytest.mark.parametrize("budget,fm", [(2048, .25), (4096, .75)])
def test_policies_respect_budget_and_label_sources(world, tmp_path, policy, budget, fm):
    _, meta, ks = world
    user = KM.make_user(1, meta)
    st = ltm_for(tmp_path / "m.db", user)
    b = KC.ContextBuilder(policy, src_for(st, user, ks), budget, fm)
    prev = None
    for it in user["session"]:
        if "event" in it:
            ev = it["event"]
            f, _ = st.assert_fact(user["uid"], ev["text"], slot=ev["slot"], value=ev["value"], valid_from=ev["valid_from"])
            b.on_memory_update(f)
            continue
        q = it["q"]
        ctx = b.build(q["q"], EMB.embed_query(q["q"]), [], user["today"], q)
        ev_tok = ctx.sections["memory"] + ctx.sections["raw"] + ctx.sections["docs"]
        assert ev_tok <= budget
        if policy != "retrieve_reassign":
            assert ctx.sections["memory"] + ctx.sections["raw"] <= round(budget * fm)
            assert ctx.sections["docs"] <= budget - round(budget * fm)
        assert all(i.kind in ("mem", "raw") for i in ctx.personal) and all(i.kind == "doc" for i in ctx.docs)
        assert all(i.label.startswith(("m:", "r:")) for i in ctx.personal) and all(i.label.startswith("d:") for i in ctx.docs)
        assert all(i.key in ks._live for i in ctx.docs)
        if policy.startswith("stable") and prev is not None and b.st["mem_compactions"] == 0:
            pm = prev.split("Documents:")[0].split("Recent conversation:")[0].split("Today's date")[0]
            assert ctx.prompt.startswith(pm[:len(pm) - 50])   # stable personal prefix
        prev = ctx.prompt
    if policy.startswith("stable") or policy == "hybrid":
        assert b.st["mem_appends"] + b.st["mem_compactions"] == 1


def test_update_appended_and_marked(world, tmp_path):
    _, meta, ks = world
    user = KM.make_user(2, meta)
    st = ltm_for(tmp_path / "m.db", user)
    b = KC.ContextBuilder("stable_m+dyn_d", src_for(st, user, ks), 4096, .5)
    b.build("x", EMB.embed_query("x"), [], user["today"])
    ev = next(s["event"] for s in user["session"] if "event" in s)
    f, kind = st.assert_fact(user["uid"], ev["text"], slot=ev["slot"], value=ev["value"], valid_from=ev["valid_from"])
    b.on_memory_update(f)
    ctx = b.build("How much memory does my laptop have?", EMB.embed_query("laptop"), [], user["today"])
    assert "(UPDATE (current)) The user's laptop has 64 GB" in ctx.prompt
    assert ctx.personal[-1].key == f.id


def test_routing_oracle_and_gate(world, tmp_path):
    _, meta, ks = world
    user = KM.make_user(3, meta)
    st = ltm_for(tmp_path / "m.db", user)
    s = src_for(st, user, ks)
    q = next(q for q in user["questions"] if q["cat"] == "N")
    o = KC.ContextBuilder("retrieve", s, 4096, .5, routing="oracle").build(q["q"], EMB.embed_query(q["q"]), [], user["today"], q)
    assert not o.personal and not o.docs
    g = KC.ContextBuilder("retrieve", s, 4096, .5, routing="gate", gate={"mem": 2.0, "docs": 2.0})
    ctx = g.build(q["q"], EMB.embed_query(q["q"]), [], user["today"])     # gate never sees q
    assert not ctx.personal and not ctx.docs and "best_mem" in ctx.routing


@pytest.mark.parametrize("rebuild", [True, False])
def test_doc_removal_rebuild_vs_naive(tmp_path, rebuild):
    meta = KM.make_corpus(tmp_path / "corpus")
    ks = KnowledgeStore(tmp_path / "store", EMB, tmp_path / "corpus", backend="faiss")
    ks.sync()
    user = KM.make_user(4, meta)
    st = ltm_for(tmp_path / "m.db", user)
    s = src_for(st, user, ks)
    s.ks_mode = "lexical"
    b = KC.ContextBuilder("stable_m+reuse_d", s, 4096, .5, rebuild_on_doc_change=rebuild)
    qq = f"Where are the logs of {user['role_systems']['mig']} written?"
    c1 = b.build(qq, EMB.embed_query(qq), [], user["today"])
    mig = ks.doc_id(user["roles"]["mig"])
    assert any(i.meta["doc_id"] == mig for i in c1.docs)
    ks.remove(user["roles"]["mig"])
    ks.flush()
    b.on_doc_change()
    c2 = b.build("unrelated question about pets", EMB.embed_query("pets"), [], user["today"])
    stale = [i for i in c2.docs if i.key not in ks._live]
    assert (len(stale) == 0) if rebuild else (len(stale) > 0 and b.st["stale_doc_items_kept"] > 0)
    assert ks.verify()["ok"]


def test_doc_update_gold_tracks_new_version(tmp_path):
    meta = KM.make_corpus(tmp_path / "corpus")
    ks = KnowledgeStore(tmp_path / "store", EMB, tmp_path / "corpus", backend="faiss")
    ks.sync()
    user = KM.make_user(5, meta)
    de = next(s["doc_event"] for s in user["k6_session"] if s.get("doc_event", {}).get("op") == "update")
    p = tmp_path / "corpus" / de["source"]
    txt = p.read_text()
    assert f"port {de['old']}." in txt
    p.write_text(txt.replace(f"port {de['old']}.", f"port {de['new']}."))
    ks.ingest_file(p)
    ks.flush()
    md1u = next(s["q"] for s in user["k6_session"] if s.get("q", {}).get("id") == "MD1u")
    old = next(q for q in user["questions"] if q["id"] == "MD1")
    assert SD.gold_chunks(ks, md1u["doc"][0]) and not SD.gold_chunks(ks, old["doc"][0])


def test_citations_parse():
    assert KC.citations("Port 8080 [d:1a2b] and [m:00ff], r:abcd; not x:1234 or d:zzzz") == {"d:1a2b", "m:00ff", "r:abcd"}


def test_expanded_doc_query_uses_memory_not_gold(world, tmp_path):
    _, meta, ks = world
    user = KM.make_user(6, meta)
    st = ltm_for(tmp_path / "m.db", user)
    s = src_for(st, user, ks)
    q = next(q for q in user["questions"] if q["id"] == "MD1")
    plain = KC.ContextBuilder("retrieve", s, 4096, .5).build(q["q"], EMB.embed_query(q["q"]), [], user["today"])
    exp = KC.ContextBuilder("retrieve", s, 4096, .5, doc_query="expand").build(q["q"], EMB.embed_query(q["q"]), [],
                                                                                 user["today"])
    assert plain.stats["doc_query_text"] == q["q"]
    added = exp.stats["doc_query_text"][len(q["q"]):]
    assert added and all(f.text in added for f in st._facts(user["uid"]) if f.text in added)
    assert user["role_systems"]["prod"] not in q["q"]
