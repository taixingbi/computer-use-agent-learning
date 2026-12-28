"""P3-L1 unit tests: memory versioning, update integrity, deletion, and logical context invalidation.
Synthetic data only."""
import sqlite3

import pytest

from adaptive_memory.memory.lifecycle import LifecycleStore, term_hash
from adaptive_memory.policies import lifecycle_context as LC

U = "synthetic-user"


@pytest.fixture
def s(tmp_path):
    st = LifecycleStore(tmp_path / "lc.sqlite")
    yield st
    st.close()


def _city(s, city, d, rec=None):
    return s.assert_fact(U, f"The user lives in {city}.", slot="home_city", value=city, valid_from=d,
                         recorded_at=rec or d + "T12:00:00")


# ---------------------------------------------------------------- versioning
def test_versions_share_lineage_and_close_intervals(s):
    a, ev1 = _city(s, "Tampere", "2026-01-05")
    b, ev2 = _city(s, "Graz", "2026-04-01")
    assert (ev1, ev2) == ("ADD", "UPDATE")
    assert a.lineage_id == b.lineage_id and b.version == 2
    old = s.fact(a.id)
    assert old.status == "superseded" and old.valid_to == "2026-04-01" and old.rec.superseded_by == b.id
    assert s.fact(b.id).valid_to is None
    assert [f.value for f in s.current(U)] == ["Graz"]
    assert [f.value for f in s.history_of(U, "home_city")] == ["Tampere", "Graz"]
    assert s.integrity(U) == {}


def test_same_value_is_noop(s):
    a, _ = _city(s, "Tampere", "2026-01-05")
    b, ev = s.assert_fact(U, "User lives in tampere", slot="home_city", value="tampere", valid_from="2026-02-01")
    assert ev == "NOOP" and b.id == a.id and len(s.history_of(U, "home_city")) == 1


def test_update_cannot_precede_current(s):
    _city(s, "Tampere", "2026-03-01")
    with pytest.raises(ValueError):
        _city(s, "Graz", "2026-02-01")


def test_valid_time_vs_transaction_time(s):
    _city(s, "Tampere", "2026-01-05", rec="2026-01-06T09:00:00")
    _city(s, "Graz", "2026-04-01", rec="2026-04-10T09:00:00")      # learned 9 days after the move
    assert [f.value for f in s.as_of(U, "2026-03-15")] == ["Tampere"]   # historical fact still retrievable
    assert [f.value for f in s.as_of(U, "2026-04-05")] == ["Graz"]      # valid time: already moved
    assert [f.value for f in s.known_at(U, "2026-04-05T00:00:00")] == ["Tampere"]  # system did not know yet
    assert s.as_of(U, "2025-12-31") == []


def test_three_versions_no_overlap(s):
    _city(s, "Tampere", "2026-01-05")
    _city(s, "Graz", "2026-04-01")
    c, _ = _city(s, "Cluj", "2026-08-15")
    h = s.history_of(U, "home_city")
    assert [f.version for f in h] == [1, 2, 3] and h[1].valid_to == "2026-08-15"
    assert s.integrity(U) == {}


def test_partial_update_leaves_other_slots(s):
    s.assert_fact(U, "The user works at Bluefin Robotics.", slot="employer", value="Bluefin Robotics", valid_from="2026-01-01")
    s.assert_fact(U, "The user is a radiographer.", slot="job_title", value="radiographer", valid_from="2026-01-01")
    s.assert_fact(U, "The user works at Harborview Clinic.", slot="employer", value="Harborview Clinic", valid_from="2026-05-01")
    cur = {f.slot: f.value for f in s.current(U)}
    assert cur == {"employer": "Harborview Clinic", "job_title": "radiographer"}


# ---------------------------------------------------------------- deletion
def test_forget_deletes_every_version_and_blocks_history(s):
    a, _ = s.assert_fact(U, "The user's locker code is 4417.", slot="locker_code", value="4417", valid_from="2026-01-01")
    b, _ = s.assert_fact(U, "The user's locker code is 5520.", slot="locker_code", value="5520", valid_from="2026-03-01")
    r = s.forget(U, lineage_id=a.lineage_id, ts="2026-05-01T00:00:00")
    assert r["versions_deleted"] == 2
    assert s.current(U) == [] and s.history_of(U, "locker_code") == []
    assert s.as_of(U, "2026-02-01") == []          # deleted history is not historical memory
    assert all(s.get(x).status == "deleted" for x in (a.id, b.id))
    assert s.integrity(U) == {}


def test_superseded_is_not_deleted(s):
    a, _ = _city(s, "Tampere", "2026-01-05")
    _city(s, "Graz", "2026-04-01")
    assert s.get(a.id).status == "superseded"
    assert [f.value for f in s.as_of(U, "2026-02-01")] == ["Tampere"]


def test_raw_fallback_cannot_restore_forgotten(s):
    a, _ = s.assert_fact(U, "The user's therapist is Dr. Okafor.", slot="therapist", value="Dr. Okafor", valid_from="2026-01-01")
    linked = s.add_raw(U, "I started seeing Dr. Okafor last week.", date="2026-01-01")
    s.link_evidence(a.id, linked)
    unlinked = s.add_raw(U, "Okafor said I should sleep more.", date="2026-02-01")        # never linked
    keep = s.add_raw(U, "I bought a blue kettle.", date="2026-02-02")
    s.forget(U, lineage_id=a.lineage_id, terms=["Okafor"])
    assert not s.raw_allowed(U, linked) and not s.raw_allowed(U, unlinked) and s.raw_allowed(U, keep)
    # copies of the text outside SQLite (e.g. an old vector-index version) are filtered by content too
    assert s.filter_raw(U, [(None, "okafor called"), (None, "blue kettle")]) == [1]
    assert [r["id"] for r in s.raw(U)] == [keep]
    assert s.integrity(U) == {}


def test_blocklist_stores_hashes_not_terms(s, tmp_path):
    a, _ = s.assert_fact(U, "The user's locker code is 4417.", slot="locker_code", value="4417", valid_from="2026-01-01")
    s.forget(U, lineage_id=a.lineage_id, terms=["Zephyrine Quill"])
    rows = s.db.execute("SELECT term_hash, n_tokens FROM forgotten").fetchall()
    assert ("Zephyrine" not in str(rows)) and (term_hash("zephyrine  QUILL!")[0] in {r[0] for r in rows})
    assert s.text_leaks(U, "I met Zephyrine Quill") and not s.text_leaks(U, "I met Zephyrine")


def test_purge_removes_text(s):
    a, _ = s.assert_fact(U, "The user's locker code is 4417.", slot="locker_code", value="4417", valid_from="2026-01-01")
    s.add_raw(U, "my locker code is 4417", date="2026-01-01")
    s.forget(U, lineage_id=a.lineage_id, purge=True)
    dump = "\n".join(s.db.iterdump())
    assert "4417" not in dump


# ---------------------------------------------------------------- provenance
def test_provenance_records_status_at_use(s):
    a, _ = _city(s, "Tampere", "2026-01-05")
    r = s.add_raw(U, "We moved to Tampere in January.", date="2026-01-05")
    s.record_provenance("req1", U, [("mem", a.id), ("raw", r)])
    _city(s, "Graz", "2026-04-01")
    p = s.provenance("req1")
    assert [(x["kind"], x["status_at_use"], x["version"]) for x in p] == [("mem", "active", 1), ("raw", "active", None)]
    assert s.get(a.id).status == "superseded"      # later change does not rewrite provenance


# ---------------------------------------------------------------- context invalidation
def _setup(s):
    s.assert_fact(U, "The user's dog is named Biscotti.", slot="pet", value="Biscotti", valid_from="2026-01-01")
    _city(s, "Tampere", "2026-01-05")
    s.assert_fact(U, "The user's locker code is 4417.", slot="locker_code", value="4417", valid_from="2026-01-07")
    s.assert_fact(U, "The user likes Basque food.", slot="cuisine", value="Basque", valid_from="2026-01-09")


def test_logical_invalidation_detected(s):
    _setup(s)
    wc = LC.init_context(s, U)
    assert LC.stale_lines(wc, s) == {"superseded_unmarked": [], "deleted": [], "missing_current": []}
    _city(s, "Graz", "2026-04-01")
    st = LC.stale_lines(wc, s)
    assert len(st["superseded_unmarked"]) == 1 and len(st["missing_current"]) == 1


@pytest.mark.parametrize("strategy", ["rebuild", "patch", "append"])
def test_strategies_restore_validity(s, strategy):
    _setup(s)
    wc = LC.init_context(s, U)
    _city(s, "Graz", "2026-04-01")
    lock = s.active_slot(U, "locker_code")
    s.forget(U, lineage_id=lock.lineage_id)
    s.assert_fact(U, "The user started learning cello.", slot="hobby", value="cello", valid_from="2026-04-02")
    new = LC.apply(strategy, wc, s)
    assert LC.stale_lines(new, s) == {"superseded_unmarked": [], "deleted": [], "missing_current": []}
    assert "4417" not in new.block() and "Graz" in new.block() and "cello" in new.block()
    assert "Tampere" in new.block()                # history kept, marked (former) or superseded by an UPDATE line
    if strategy == "append":
        assert new.stats["forced_removals"] == 1 and new.stats["appended"] == 1


def test_none_control_keeps_violations(s):
    _setup(s)
    wc = LC.init_context(s, U)
    _city(s, "Graz", "2026-04-01")
    s.forget(U, lineage_id=s.active_slot(U, "locker_code").lineage_id)
    st = LC.stale_lines(LC.apply("none", wc, s), s)
    assert st["deleted"] and st["superseded_unmarked"]


def test_append_preserves_prefix_patch_diverges_at_change():
    """Divergence points on the rendered block (tokens = characters here)."""
    import tempfile, os
    with tempfile.TemporaryDirectory() as d:
        s = LifecycleStore(os.path.join(d, "x.sqlite"))
        _setup(s)
        wc = LC.init_context(s, U)
        old = wc.block()
        _city(s, "Graz", "2026-04-01")
        app = LC.apply("append", wc, s).block()
        pat = LC.apply("patch", wc, s).block()
        reb = LC.apply("rebuild", wc, s).block()
        assert app.startswith(old)                                       # append-only: whole block reusable
        pos = old.index("The user lives in Tampere")
        assert LC.common_prefix(list(old), list(pat)) < pos               # patch rewrites from the changed line
        assert LC.common_prefix(list(old), list(reb)) < pos
        s.close()


def test_retrieve_excludes_deleted_includes_marked_history(s):
    _setup(s)
    _city(s, "Graz", "2026-04-01")
    lock = s.active_slot(U, "locker_code")
    s.forget(U, lineage_id=lock.lineage_id)
    allf = s._facts(U)
    scores = {f.id: 1.0 for f in allf}           # even if a deleted version scored highest, it must not appear
    lines = LC.retrieve_lines(s, U, scores, k=10)
    txt = "\n".join(l.text for l in lines)
    assert "4417" not in txt and "(former) The user lives in Tampere." in txt and "lives in Graz" in txt


def test_store_tables_are_additive(s):
    cols = {r[1] for r in s.db.execute("PRAGMA table_info(memories)")}
    assert {"lineage_id", "version", "status", "supersedes", "superseded_by"} <= cols
    tabs = {r[0] for r in s.db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert {"memories", "history", "raw_turns", "memory_evidence", "lifecycle", "forgotten", "provenance"} <= tabs


# ================================================================ P3-L2/L3 development additions
from adaptive_memory.datasets import synth_lifecycle as SL          # noqa: E402
from adaptive_memory.memory.embedder import HashEmbedder           # noqa: E402
from adaptive_memory.memory.vector import LanceIndex               # noqa: E402
from adaptive_memory.policies import retention as RT               # noqa: E402


def _rep(s, n, slot="rep:savings"):
    vals = [str(3000 + 50 * i) for i in range(n + 1)]
    for i, v in enumerate(vals):
        s.assert_fact(U, f"The user's savings target is {v} euros.", slot=slot, value=v,
                      valid_from=f"2026-02-{i + 1:02d}", recorded_at=f"2026-02-{i + 1:02d}T10:00:00")
    return vals


def test_repeated_updates_history_and_integrity(s):
    vals = _rep(s, 20)
    h = s.history_of(U, "rep:savings")
    assert [f.value for f in h] == vals and [f.version for f in h] == list(range(1, 22))
    assert [f.value for f in s.current(U)] == [vals[-1]]
    assert [f.value for f in s.as_of(U, "2026-02-10")] == [vals[9]]
    assert s.integrity(U) == {}


@pytest.mark.parametrize("strategy", ["rebuild", "patch", "append", "append_cp", "append_cb"])
def test_repeated_updates_keep_context_valid(s, strategy):
    _setup(s)
    wc = LC.init_context(s, U)
    for i in range(20):
        s.assert_fact(U, f"The user's savings target is {4000 + 50 * i} euros.", slot="rep:savings",
                      value=str(4000 + 50 * i), valid_from=f"2026-03-{i + 1:02d}")
        wc = LC.apply(strategy, wc, s)
    assert LC.stale_lines(wc, s) == {"superseded_unmarked": [], "deleted": [], "missing_current": []}
    if strategy == "append_cp":
        assert wc.stats["compactions"] == 4          # 20 changes, period 5
    if strategy == "append_cb":
        assert wc.stats["compactions"] >= 1
        assert LC.stale_tokens(wc, s, lambda x: len(x) // 4) <= LC.COMPACTION["stale_budget"]
    if strategy == "append":
        assert wc.stats["compactions"] == 0 and LC.stale_tokens(wc, s, lambda x: len(x) // 4) > 200


def test_compaction_marks_intervals(s):
    _setup(s)
    wc = LC.init_context(s, U)
    _city(s, "Graz", "2026-04-01")
    wc = LC.apply("append_cp", wc, s, cfg={"period": 1})
    assert wc.stats["last_compacted"] and "[from 2026-01-05 to 2026-04-01] (former) The user lives in Tampere." in wc.block()
    assert "UPDATE" not in wc.block()


def test_deletion_overrides_append_prefix(s):
    _setup(s)
    wc = LC.init_context(s, U)
    old = wc.block()
    s.forget(U, lineage_id=s.active_slot(U, "locker_code").lineage_id)
    for strat in ("append", "append_cp", "append_cb"):
        new = LC.apply(strat, wc, s)
        assert "4417" not in new.block() and new.stats["forced_removals"] == 1
        assert LC.common_prefix(list(old), list(new.block())) < old.index("4417")   # prefix sacrificed


# ---------------------------------------------------------------- deletion edge cases
def test_stale_vector_index_is_gated(s, tmp_path):
    """The raw index is not updated on forget (stale index / old LanceDB version). Search still returns the deleted
    turn's id; the lifecycle gate must block it by status."""
    emb = HashEmbedder(64)
    ix = LanceIndex(tmp_path / "lance", 64, table="raw")
    a, _ = s.assert_fact(U, "The user's locker code is 4417.", slot="locker_code", value="4417", valid_from="2026-01-01")
    r1 = s.add_raw(U, "my locker code is 4417", date="2026-01-01")
    r2 = s.add_raw(U, "I bought a kettle", date="2026-01-02")
    for rid, t in ((r1, "my locker code is 4417"), (r2, "I bought a kettle")):
        ix.upsert(rid, U, emb.embed_documents([t])[0])
    s.forget(U, lineage_id=a.lineage_id)
    hits = [i for i, _ in ix.search(U, emb.embed_query("locker code"), 5)]
    assert r1 in hits                                           # the index is stale
    assert [i for i in hits if s.raw_allowed(U, i)] == [r2]      # the gate is not
    ix.remove(r1)                                               # even after removal, an old table version holds it
    v_old = [v for v in ix.tbl.list_versions()][-2]
    vid = v_old["version"] if isinstance(v_old, dict) else getattr(v_old, "version", None)
    if vid is not None:
        ix.tbl.checkout(vid)
        assert r1 in ix.ids(U) and not s.raw_allowed(U, r1)
        ix.tbl.checkout_latest()


def test_limitation_paraphrase_bypasses_hash_filter(s):
    """Documented limitation: the content gate matches exact (normalized) terms only. A paraphrase that never
    contains the term (digits spelled out, a nickname) passes it. Only status-based deletion (linked evidence) or
    the user naming the paraphrase as a term catches it."""
    a, _ = s.assert_fact(U, "The user's locker code is 4417.", slot="locker_code", value="4417", valid_from="2026-01-01")
    words = s.add_raw(U, "locker code spelled out: four four one seven", date="2026-01-02")
    p, _ = s.assert_fact(U, "The user's former partner is called Rovena.", slot="partner", value="Rovena",
                         valid_from="2026-01-01")
    nick = s.add_raw(U, "my ex, the one everyone calls Vee, sent a card", date="2026-01-03")
    s.forget(U, lineage_id=a.lineage_id)
    s.forget(U, lineage_id=p.lineage_id)
    assert s.raw_allowed(U, words) and s.raw_allowed(U, nick)          # NOT caught: limitation
    assert not s.text_leaks(U, "four four one seven")
    s.forget(U, terms=[SL.in_words("4417"), "Vee"])                     # caught once named explicitly
    assert not s.raw_allowed(U, words) and not s.raw_allowed(U, nick)


def test_number_formatting_variants_are_not_normalized(s):
    a, _ = s.assert_fact(U, "The user's locker code is 4417.", slot="locker_code", value="4417", valid_from="2026-01-01")
    s.forget(U, lineage_id=a.lineage_id)
    assert s.text_leaks(U, "code 4417") and s.text_leaks(U, "code: 4417.")
    assert not s.text_leaks(U, "code 44-17") and not s.text_leaks(U, "code 4 4 1 7")   # limitation


def test_reconstruction_after_deletion_all_paths(s):
    _setup(s)
    wc = LC.init_context(s, U)
    lock = s.active_slot(U, "locker_code")
    s.forget(U, lineage_id=lock.lineage_id)
    for strat in LC.STRATEGIES:
        if strat == "retrieve":
            fs = s._facts(U)
            txt = "\n".join(l.text for l in LC.retrieve_lines(s, U, {f.id: 1.0 for f in fs}, 50))
        else:
            txt = LC.apply(strat, wc, s).block()
        assert "4417" not in txt, strat
    for pol in RT.POLICIES:
        r = RT.Retention(pol, s, U, lambda x: len(x) // 4, ttft=lambda P, C: 0.1 + 0.4 * (P - C) / 1e3)
        out = r.step([f.lineage_id for f in s.current(U)])
        assert all("4417" not in f.text for f in out["block"] + out["suffix"]), pol


# ---------------------------------------------------------------- retention policies
def _grow(s, n):
    for i in range(n):
        s.assert_fact(U, f"The user's club number at Club{i:03d} is {5000 + i}.", slot=f"club{i}", value=str(5000 + i),
                      valid_from=f"2026-01-{1 + i % 28:02d}", recorded_at=f"2026-01-{1 + i % 28:02d}T{i % 24:02d}:00:00")


def _ttft(P, C):
    return 0.15 + 0.55 * max(0, P - C) / 1e3 + 0.02 * C / 1e3


@pytest.mark.parametrize("pol", RT.POLICIES)
def test_retention_respects_budget_and_lifecycle(s, pol):
    _grow(s, 120)
    ntok = lambda x: len(x) // 4                                       # noqa: E731
    r = RT.Retention(pol, s, U, ntok, ttft=_ttft, cfg={"budget": 400, "k": 6})
    import random
    rng = random.Random(0)
    lins = [f.lineage_id for f in s.current(U)]
    hot = lins[:15]
    for t in range(16):
        if t == 8:      # update a hot fact and delete another
            f = s.fact(s.current(U)[0].id)
            s.assert_fact(U, f.text.replace("is", "is now", 1) + " (changed)", slot=f.slot, value="x" + f.value,
                          valid_from="2026-02-15")
            s.forget(U, lineage_id=hot[1])
        ranked = rng.sample(hot, 6)
        out = r.step(ranked)
        cur = {f.lineage_id for f in s.current(U)}
        assert sum(ntok(RT.line(f)) for f in out["block"]) <= 400 or pol == "stable"
        assert all(f.lineage_id in cur and f.status == "active" for f in out["block"] + out["suffix"])
        assert not {f.lineage_id for f in out["block"]} & {f.lineage_id for f in out["suffix"]}
    if pol == "retrieve":
        assert r.s.block == []
    if pol in ("recency", "frequency", "cost_aware"):
        assert r.s.log["promoted"] > 0          # hot facts get pulled into the block


def test_cost_aware_declines_expensive_churn(s):
    """With a huge reconstruction cost and no reuse, cost-aware must keep the block unchanged."""
    _grow(s, 60)
    r = RT.Retention("cost_aware", s, U, lambda x: len(x) // 4, ttft=lambda P, C: 0.1 + 5.0 * (P - C) / 1e3,
                     cfg={"budget": 300, "k": 4, "h_min": 1, "h_max": 1})
    before = list(r.s.block)
    lins = [f.lineage_id for f in s.current(U)]
    r.step([l for l in lins if l not in before][:4])     # one-off query, never seen again
    assert r.s.block == before


def test_policies_take_no_gold():
    import inspect
    sig = str(inspect.signature(RT.Retention.step))
    assert "expect" not in sig and "gold" not in sig and "future" not in sig


# ---------------------------------------------------------------- generator v2
def test_generator_v2_fixes_and_coverage():
    u = SL.make_l2_user(0, 6201)
    texts = [e["text"] for e in u["init"]]
    assert not any(" a a" in t or " a e" in t or " a i" in t or " a o" in t or " a u" in t for t in texts)
    assert not any(w in t for t in texts for w in (" aunt ", " uncle ", " niece ", " nephew "))
    cats = [s["cat"] for k, s in u["script"] if k == "ask"]
    assert cats.count("current") >= 12 and cats.count("asof") >= 6 and cats.count("deleted") == 4
    reps = {s["n_updates"] for k, s in u["script"] if k == "ask" and "n_updates" in s}
    assert reps == {1, 5, 10, 20}
    names = [e["slot"].split(":", 1)[1] for e in u["init"] if ":" in e["slot"] and not e["slot"].startswith(("rep", "appt", "task"))]
    assert not any(a != b and a.startswith(b) for a in names for b in names)
    for n in (100, 300, 600):
        v = SL.make_l3_user(0, 6301, n)
        assert len(v["init"]) == n
        assert {s["visit"] for k, s in v["script"] if k == "ask"} >= {"first", "revisit_same", "revisit_new", "probe"}


def test_append_keeps_intermediate_versions(s):
    """Several updates between two syncs: append must render every version (history stays answerable)."""
    _setup(s)
    wc = LC.init_context(s, U)
    for c, d in (("Graz", "2026-03-01"), ("Cluj", "2026-04-01"), ("Ghent", "2026-05-01")):
        _city(s, c, d)
    new = LC.apply("append", wc, s)
    b = new.block()
    assert all(x in b for x in ("Tampere", "Graz", "Cluj", "Ghent")) and b.count("UPDATE") == 3
    assert LC.stale_lines(new, s) == {"superseded_unmarked": [], "deleted": [], "missing_current": []}
