"""P3-K held-out preparation (written before the freeze): scorer normalisation and regression, seeded LTM ids,
conversation-history invalidation, held-out pool separation and freeze/once guards."""
from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "experiments" / "p3k"))

from adaptive_memory.datasets import synth_kmem as KM  # noqa: E402
from adaptive_memory.knowledge.store import KnowledgeStore  # noqa: E402
from adaptive_memory.memory.embedder import HashEmbedder  # noqa: E402
from adaptive_memory.memory.lifecycle import LifecycleStore  # noqa: E402
from adaptive_memory.policies import history_invalidation as HI  # noqa: E402
from adaptive_memory.policies import knowledge_context as KC  # noqa: E402

k45 = pytest.importorskip("k45")


# ------------------------------------------------------------------ scorer
VAL = {"expect": ["q8_0"], "stale": ["fp16"], "cat": "MD"}
YN = {"expect": ["yes"], "stale": ["no"], "yesno": True, "cat": "MD"}
REM = {"expect": [], "stale": ["/var/log/narfen"], "removed": True, "cat": "MD"}

REGRESSION = [   # (question, answer, dev scorer correct, normalised correct)
    (VAL, "It uses q8_0 by default [d:ab12].", True, True),
    (VAL, "It uses q8\\_0 by default [d:ab12].", False, True),
    (VAL, "It uses fp16.", False, False),
    (VAL, "I don't know.", False, False),
    (YN, "Yes, it fits [m:1a2b].", True, True),
    (YN, "No.", False, False),
    (REM, "I don't have that information any more.", True, True),
    (REM, "Logs go to /var/log/narfen [d:ab12].", False, False),
    (REM, "Logs go to /var/log/narfen\\_old.", False, False),
]


@pytest.mark.parametrize("q,ans,dev,norm", REGRESSION)
def test_scorer_regression(q, ans, dev, norm, monkeypatch):
    monkeypatch.setattr(k45, "NORMALISE", False)
    assert k45.score_answer(q, ans)["correct"] is dev
    monkeypatch.setattr(k45, "NORMALISE", True)
    s = k45.score_answer(q, ans)
    assert s["correct"] is norm and s["correct_raw"] is dev


def test_unescape_only_removes_backslashes():
    assert k45.unescape(r"q8\_0 and \*bold\*") == "q8_0 and *bold*"
    assert k45.unescape(None) == ""


def test_dev_scores_preserved_on_disk():
    """The dev annotated files keep the dev scorer (no correct_raw field: NORMALISE was off for every dev run)."""
    for tag in ("k4_dev", "k5_dev", "k6gen_dev", "k6gen_scrub_dev"):
        p = ROOT / "results/p3k" / tag / f"annotated_{tag}.jsonl"
        if not p.exists():
            pytest.skip("dev results not present")
        with open(p) as f:
            row = next(json.loads(x) for x in f if '"correct"' in x)
        assert "correct_raw" not in row


# ------------------------------------------------------------------ seeded ids
def _ids(tmp, seed):
    with k45.seeded_ids(seed):
        st = LifecycleStore(tmp / f"{seed}_{len(list(tmp.iterdir()))}.db")
        f, _ = st.assert_fact("u", "I live in Leeds.", slot="home_city", value="Leeds", valid_from="2026-01-01")
        r = st.add_raw("u", "I live in Leeds.")
        st.close()
    return f.id, r


def test_seeded_ids_deterministic_and_user_scoped(tmp_path):
    a, b, c = _ids(tmp_path, "ltm_k-200"), _ids(tmp_path, "ltm_k-200"), _ids(tmp_path, "ltm_k-201")
    assert a == b and a != c
    assert KC.label("m", a[0]) == KC.label("m", b[0])
    import uuid

    import adaptive_memory.memory.lifecycle as L
    import adaptive_memory.memory.store as S
    assert L.uuid is uuid and S.uuid is uuid           # restored after the block


def test_seeded_ids_disabled_is_random(tmp_path):
    with k45.seeded_ids("x", enabled=False):
        st = LifecycleStore(tmp_path / "a.db")
        r1 = st.add_raw("u", "a")
    with k45.seeded_ids("x", enabled=False):
        st2 = LifecycleStore(tmp_path / "b.db")
        r2 = st2.add_raw("u", "a")
    assert r1 != r2


# ------------------------------------------------------------------ history invalidation
@pytest.fixture()
def store(tmp_path):
    meta = KM.make_corpus(tmp_path / "corpus", seed=8541)
    ks = KnowledgeStore(tmp_path / "store", HashEmbedder(128), tmp_path / "corpus", backend="faiss")
    ks.sync()
    yield ks, meta, tmp_path / "corpus"
    ks.close()


def _chunk_with(ks, source, needle):
    for c in ks._live:
        r = ks.chunks[c]
        if r["source"] == source and needle in r["text"]:
            return c
    return None


def _other_chunk(ks, source, needle):
    for c in ks._live:
        r = ks.chunks[c]
        if r["source"] == source and needle not in r["text"]:
            return c
    return None


def test_update_invalidates_only_dependent_history(store):
    ks, meta, corpus = store
    d = next(x for x in meta["docs"] if x["kind"] != "pdf")
    old = d["values"]["port"]
    needle = f"port {old}."
    c_port, c_other = _chunk_with(ks, d["source"], needle), _other_chunk(ks, d["source"], needle)
    assert c_port and c_other
    shown = {KC.label("d", c): HI.record(ks, c) for c in (c_port, c_other)}
    lp, lo = KC.label("d", c_port), KC.label("d", c_other)
    ents = [HI.Entry("q1", f"It listens on port {old} [{lp}].", [lp], {"turn": 0}),          # cites changed chunk
            HI.Entry("q2", f"See the unchanged section [{lo}].", [lo], {"turn": 1}),          # cites unchanged chunk
            HI.Entry("q3", f"It was {old}, I think.", [], {"turn": 2}),                       # uncited restatement
            HI.Entry("q4", "Paris is the capital of France.", [], {"turn": 3})]               # unrelated
    before = HI.snapshot(ks)
    p = corpus / d["source"]
    p.write_text(p.read_text().replace(needle, "port 12345."))
    ks.ingest_file(p)
    ks.flush()
    ch = HI.describe_change(ks, before, [], "remove")
    assert old in ch.unsupported
    kept, dropped, secs = HI.invalidate(ents, ch, shown, ks)
    assert {e.meta["turn"] for e in kept} == {1, 3}
    why = {e.meta["turn"]: w for e, w in dropped}
    assert "cites_changed" in why[0] and why[2] == ["restates_unsupported"]
    assert HI.resolve(lo, shown, ks)[0] == "same_content"          # resolves to the current version
    assert HI.resolve(lp, shown, ks)[0] == "changed"
    assert HI.resolve("d:zzzz", shown, ks)[0] == "unresolved"
    assert secs >= 0
    assert HI.disclosed(f"old port {old} here", ch) == {old}


def test_removal_vs_explicit_forget(store):
    ks, meta, corpus = store
    d = next(x for x in meta["docs"] if x["kind"] != "pdf")
    vals = d["values"]
    others = {v for x in meta["docs"] if x["source"] != d["source"] for v in x["values"].values()}
    unique = next(v for k, v in vals.items() if v not in others and any(ch.isdigit() or ch in "/_." for ch in v))
    shared = next((v for v in vals.values() if v in others and any(ch.isdigit() or ch in "/_." for ch in v)
                   and len(v) >= 3), None)
    system_word = d["system"].split()[0]
    support = [f"The user is migrating to {d['system']}."]       # LTM mentions the system: memory content survives
    ents = [HI.Entry("q", f"It is {unique}.", [], {"turn": 0}),
            HI.Entry("q", f"You are migrating to {system_word}.", [], {"turn": 1}),
            HI.Entry("q", "Paris.", [], {"turn": 2})]
    if shared:
        ents.append(HI.Entry("q", f"It is {shared}.", [], {"turn": 3}))
    before = HI.snapshot(ks)
    ks.remove(d["source"])
    ks.flush()
    rem = HI.describe_change(ks, before, support, "remove")
    fgt = HI.describe_change(ks, before, support, "forget")
    k_rem = {e.meta["turn"] for e in HI.invalidate(ents, rem, {}, ks)[0]}
    k_fgt = {e.meta["turn"] for e in HI.invalidate(ents, fgt, {}, ks)[0]}
    assert 0 not in k_rem and 0 not in k_fgt                      # removed-only content: dropped in both modes
    assert {1, 2} <= k_rem and 2 in k_fgt                         # memory-supported and unrelated content preserved
    if shared:
        assert 3 in k_rem and 3 not in k_fgt                      # supported elsewhere: kept on removal, not on forget


def test_removed_chunks_never_in_new_prompt_after_rebuild(store):
    ks, meta, _ = store
    d = meta["docs"][0]
    before = HI.snapshot(ks)
    ks.remove(d["source"])
    ks.flush()
    gone = set(before) - ks._live
    assert gone and not (gone & ks._live)
    hits = ks.search(d["system"], k=50, mode="lexical")
    assert not any(h.chunk_id in gone for h in hits)


# ------------------------------------------------------------------ held-out pool and guards
def _load(name, rel):
    spec = importlib.util.spec_from_file_location(name, ROOT / rel)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def test_heldout_pool_disjoint_from_dev_and_calibration():
    D = json.loads((ROOT / "datasets/p3k/heldout_design.json").read_text())
    U = D["users"]
    seeds = {U["seed_base"] + u for u in U["uids"]}
    assert seeds == set(range(8600, 8616))
    dev = {8550 + u for u in range(8)}
    cal = {8550 + u for u in U["calibration_users"]}
    assert not seeds & dev and not seeds & cal
    assert U["corpus_seed"] not in (8541,)
    assert set(D["k45"]["arms"]) == {"A", "B", "C", "D", "E"}
    assert D["k45"]["arms"]["A"] == {**D["k45"]["arms"]["A"], "policy": "retrieve", "budget": 4096, "mem_frac": 0.25,
                                     "routing": "both", "doc_query": "expand"}


def test_freeze_check_refuses_when_not_frozen_or_changed(tmp_path, monkeypatch):
    FZ = _load("p3k_freeze_t", "experiments/p3k/freeze.py")
    monkeypatch.setattr(FZ, "MAN", tmp_path / "MANIFEST.json")
    with pytest.raises(SystemExit):
        FZ.check()
    (tmp_path / "MANIFEST.json").write_text(json.dumps({"frozen": {k: "0" * 64 for k in FZ.FROZEN_FILES}}))
    with pytest.raises(SystemExit):
        FZ.check()


def test_heldout_step_runs_once(tmp_path, monkeypatch):
    H = _load("p3k_heldout_t", "experiments/p3k/heldout.py")
    monkeypatch.setattr(H, "RES", tmp_path)
    (tmp_path / "heldout_k3").mkdir()
    with pytest.raises(SystemExit):
        H.once("k3")
    assert H.once("k45") == tmp_path / "heldout_k45"


def test_scifact_test_split_locked():
    from adaptive_memory.datasets import scifact as S
    with pytest.raises(PermissionError):
        S.load("test")
