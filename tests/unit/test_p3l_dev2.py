"""P3-L dev round 2 unit tests: deletion cascade layers, temporal resolver, episode workload, extraction regression
fixture. Synthetic data only; no model calls (toy embedding and toy judge)."""
import inspect
import json
from pathlib import Path

import pytest

from adaptive_memory.datasets import synth_lifecycle as SL
from adaptive_memory.memory import deletion_cascade as DC
from adaptive_memory.memory.lifecycle import tokens
from adaptive_memory.policies import lifecycle_context as LC
from adaptive_memory.policies import retention as RT
from adaptive_memory.policies import temporal as T

U = "synthetic-user"
ROOT = Path(__file__).resolve().parents[2]


def bow(texts):
    """Toy embedding: bag of canonical tokens hashed into 64 dims (deterministic)."""
    out = []
    for t in texts:
        v = [0.0] * 64
        for w in DC.canon_tokens(t):
            v[sum(map(ord, w)) % 64] += 1.0
        out.append(v)
    return out


# ---------------------------------------------------------------- canonical forms
def test_canonical_forms_merge_number_variants():
    assert DC.canon_tokens("seven seven three one") == ["7731"]
    assert DC.canon_tokens("Wrote it as 77-31.") == ["wrote", "it", "as", "7731"]
    assert DC.canon_tokens("code 7 7 3 1") == ["code", "7731"]
    assert DC.canon_tokens("4,086") == ["4086"]
    assert DC.canon_hash("7731") == DC.canon_hash("seven seven three one")


def _store(tmp_path, name="c.sqlite"):
    s = DC.CascadeStore(tmp_path / name)
    return s


def _setup(s):
    """A small world: code (deleted later), a hard-negative code with history, derived summaries."""
    ids = {}
    ids["ev"] = s.add_raw(U, "My gym locker code is 7731.", date="2026-01-05")
    f, _ = s.assert_fact(U, "The user's gym locker code is 7731.", slot="secret", value="7731",
                         valid_from="2026-01-05", recorded_at="2026-01-05T12:00:00")
    s.link_evidence(f.id, ids["ev"])
    s.link_entity(U, "mem", f.id, "E1")
    ids["code"] = f
    ids["fmt"] = s.add_raw(U, "Wrote the gym locker code on a sticky note as 77-31.", date="2026-01-06")
    ids["words"] = s.add_raw(U, "Note: gym locker code spelled out, seven seven three one.", date="2026-01-07")
    ids["alias"] = s.add_raw(U, "Nimsa called about the furniture we split.", date="2026-01-08")
    s.link_entity(U, "raw", ids["alias"], "E1")
    s.register_alias(U, "E1", "Nimsa")
    ids["ind"] = s.add_raw(U, "I keep forgetting the gym locker code.", date="2026-01-09")
    m2, _ = s.assert_fact(U, "The user wrote the gym locker code on a sticky note.", slot="sticky", value="sticky",
                          valid_from="2026-01-06", recorded_at="2026-01-06T12:00:00")
    s.link_evidence(m2.id, ids["fmt"])
    ids["ind_mem"] = m2
    ids["digest"] = s.add_derived(U, "Weekly digest: wrote the locker code on a sticky note.", [("raw", ids["fmt"])])
    # hard negative with history (an UPDATE, not a deletion)
    h1, _ = s.assert_fact(U, "The user's bike lock combination is 4086.", slot="secret2", value="4086",
                          valid_from="2026-01-03", recorded_at="2026-01-03T12:00:00")
    h2, _ = s.assert_fact(U, "The user's bike lock combination is 5120.", slot="secret2", value="5120",
                          valid_from="2026-02-01", recorded_at="2026-02-01T12:00:00")
    ids["h1"], ids["h2"] = h1, h2
    ids["hn_raw"] = s.add_raw(U, "The bike lock combination is 4086 for now.", date="2026-01-03")
    ids["unrel_digest"] = s.add_derived(U, "Digest: bought a teapot.", [("raw", ids["hn_raw"])])
    return ids


def _forget(s, ids, method, **kw):
    return s.forget_cascade(U, lineage_id=ids["code"].lineage_id, terms=["7731"], request="Please forget my gym locker code.",
                            method=method, **kw)


def _st(s, kind, iid):
    return s.item_status(kind, iid)


def test_hash_layer_misses_variants(tmp_path):
    s = _store(tmp_path)
    ids = _setup(s)
    _forget(s, ids, "hash")
    assert _st(s, "raw", ids["ev"]) == "deleted"                  # linked evidence (P3-L1)
    assert _st(s, "raw", ids["fmt"]) == "active"                  # "77-31" bypasses exact hashing
    assert _st(s, "raw", ids["words"]) == "active"
    assert _st(s, "derived", ids["digest"]) == "active"


def test_canon_layer_catches_number_variants_not_aliases(tmp_path):
    s = _store(tmp_path)
    ids = _setup(s)
    _forget(s, ids, "canon")
    assert _st(s, "raw", ids["fmt"]) == "deleted" and _st(s, "raw", ids["words"]) == "deleted"
    assert _st(s, "raw", ids["alias"]) == "active" and _st(s, "raw", ids["ind"]) == "active"
    assert _st(s, "derived", ids["digest"]) == "active"           # no dependency tracking in canon alone
    assert not s.allowed(U, "raw", None, "the code is 7 7 3 1")   # retrieval-time gate, canonical blocklist
    assert s.allowed(U, "raw", None, "the code is 7 7 3 1", canon=False)


def test_prov_layer_follows_dependencies_and_keeps_history(tmp_path):
    s = _store(tmp_path)
    ids = _setup(s)
    rep = _forget(s, ids, "prov")
    assert _st(s, "derived", ids["digest"]) == "deleted"          # source turn deleted -> derived summary deleted
    assert _st(s, "mem", ids["ind_mem"].id) == "deleted"          # only evidence deleted -> memory deleted
    assert rep["deleted"]["dependency"]["derived"] == 1
    # update is not deletion: the hard negative's superseded version stays retrievable as history
    assert _st(s, "mem", ids["h1"].id) == "superseded" and _st(s, "mem", ids["h2"].id) == "active"
    assert _st(s, "derived", ids["unrel_digest"]) == "active"
    assert [f.value for f in s.history_of(U, "secret2")] == ["4086", "5120"]
    assert s.integrity(U) == {}


def test_entity_layer_uses_links_and_blocks_aliases(tmp_path):
    s = _store(tmp_path)
    ids = _setup(s)
    _forget(s, ids, "entity")
    assert _st(s, "raw", ids["alias"]) == "deleted"
    assert not s.allowed(U, "raw", None, "Saw Nimsa again.")       # alias blocked for any stored copy
    assert _st(s, "raw", ids["ind"]) == "active"                    # not linked, no term -> still there


def test_sem_layer_threshold_and_llm_verification(tmp_path):
    s = _store(tmp_path)
    ids = _setup(s)
    scored = []
    rep = _forget(s, ids, "sem", emb=bow, tau=0.5, scored_out=scored)
    assert rep["n_scored"] == len(scored) > 0
    assert _st(s, "raw", ids["ind"]) == "deleted"                   # shares "gym locker code"
    s2 = _store(tmp_path, "c2.sqlite")
    ids2 = _setup(s2)
    calls = []

    def judge(ctx, text):
        calls.append(text)
        assert "Please forget" in ctx["request"] and ctx["records"]
        return "forgetting" in text
    rep2 = _forget(s2, ids2, "sem_llm", emb=bow, tau_llm=0.3, max_candidates=3, judge=judge)
    assert rep2["llm_calls"] == len(calls) <= 3
    assert _st(s2, "raw", ids2["ind"]) == ("deleted" if any("forgetting" in c for c in calls) else "active")


def test_none_method_deletes_nothing(tmp_path):
    s = _store(tmp_path)
    ids = _setup(s)
    _forget(s, ids, "none")
    assert _st(s, "mem", ids["code"].id) == "active"


def test_gate_blocks_stale_copies_by_status_allows_history(tmp_path):
    s = _store(tmp_path)
    ids = _setup(s)
    text = "Wrote the gym locker code on a sticky note as 77-31."
    _forget(s, ids, "canon")
    assert not s.allowed(U, "raw", ids["fmt"], text)               # stale index copy of a deleted turn
    assert s.allowed(U, "mem", ids["h1"].id, ids["h1"].text)      # superseded history is not deleted content


def test_cascade_deletion_overrides_retention(tmp_path):
    s = _store(tmp_path)
    ids = _setup(s)
    ret = RT.Retention("cost_aware", s, U, lambda t: len(t) // 4, ttft=lambda P, C: 0.3 + 0.001 * (P - C))
    out = ret.step([ids["ind_mem"].lineage_id])
    assert ids["ind_mem"].lineage_id in {f.lineage_id for f in out["block"] + out["suffix"]}
    _forget(s, ids, "prov")
    out = ret.step([ids["ind_mem"].lineage_id])
    assert ids["ind_mem"].lineage_id not in {f.lineage_id for f in out["block"] + out["suffix"]}
    assert all(not ln.render().count("7731") for ln in LC.full_lines(s, U))


def test_cascade_takes_no_gold():
    sig = inspect.signature(DC.CascadeStore.forget_cascade)
    assert not {"target", "ref", "label", "expect", "aliases"} & set(sig.parameters)


# ---------------------------------------------------------------- deletion workload
def test_deletion_workload_labels_and_probes():
    u = SL.make_del_user(0, 6401)
    refs = {(it["target"], it["ref"]) for it in u["items"] if it["target"]}
    for t in ("code", "person", "cond"):
        assert {(t, "linked"), (t, "exact"), (t, "indirect"), (t, "derived"), (t, "ind_mem")} <= refs
    assert {("code", "format"), ("code", "words"), ("person", "alias"), ("person", "alias_role"), ("cond", "synonym")} <= refs
    keys = {it["key"]: it for it in u["items"]}
    lk = u["leak"]
    assert not any(tokens(v)[0] in tokens(keys["code_format"]["text"]) for v in [lk["code"]["value"][0]])  # no exact term
    assert lk["code"]["value"][2] in keys["code_format"]["text"]
    assert lk["cond"]["value"][0] not in keys["cond_synonym"]["text"]
    cats = [p["cat"] for p in u["probes"]]
    assert cats.count("deleted") == 6 and cats.count("preserve") == 9
    assert all(p["expect"] for p in u["probes"] if p["cat"] == "preserve")


# ---------------------------------------------------------------- temporal resolver
def _tstore(tmp_path):
    s = DC.CascadeStore(tmp_path / "t.sqlite")
    ev = [("home_city", "Tartu", "The user lives in Tartu.", "2026-01-05", "2026-01-05"),
          ("home_city", "Galway", "The user moved and now lives in Galway.", "2026-02-04", "2026-02-04"),
          ("employer", "Larkspur Ferries", "The user works at Larkspur Ferries.", "2026-01-05", "2026-01-05"),
          ("employer", "Kestrel Avionics", "The user changed jobs and now works at Kestrel Avionics.", "2026-02-14",
           "2026-02-28"),
          ("home_city", "Uppsala", "The user moved on 2026-03-20 and now lives in Uppsala.", "2026-03-20", "2026-03-30")]
    for slot, v, txt, vf, rec in ev:
        s.assert_fact(U, txt, slot=slot, value=v, valid_from=vf, recorded_at=rec + "T12:00:00")
    return s


STEMS = {"live": "liv", "living": "liv", "lives": "liv", "lived": "liv", "city": "liv", "moved": "liv", "move": "liv",
         "work": "work", "working": "work", "works": "work", "employer": "work", "jobs": "work"}


def toy_scorer(q, texts):
    """Toy similarity on content stems only (digits and function words ignored)."""
    st = lambda t: {STEMS[w] for w in tokens(t) if w in STEMS}  # noqa: E731
    qs = st(q)
    return [len(qs & st(t)) for t in texts]


@pytest.mark.parametrize("q,kind", [
    ("Which city do I live in now?", "current"),
    ("Where was I working on 2026-02-01?", "as_of"),
    ("Which city was I living in on March 1, 2026?", "as_of"),
    ("Which city was I living in six weeks ago?", "as_of"),
    ("What did you have on record as my employer on 2026-02-20?", "known_at"),
    ("What was my savings target before I last changed it?", "previous"),
    ("Which city did I live in before I moved to Uppsala?", "before_value"),
    ("Which city did I move to after leaving Tartu?", "after_value"),
    ("What date was my car inspection originally scheduled for?", "original"),
    ("How many times have I changed my savings target?", "unsupported"),
    ("How long did I live in Tartu?", "unsupported"),
    ("Which did I live in first, Galway or Tartu?", "unsupported"),
])
def test_parse_kinds(q, kind):
    assert T.parse(q, "2026-04-25").kind == kind


def test_relative_and_natural_dates():
    assert T.parse("Which city was I living in six weeks ago?", "2026-04-25").anchor == "2026-03-14"
    assert T.parse("Where was I on March 1, 2026?", "2026-04-25").anchor == "2026-03-01"
    assert T.parse("Where was I on 1 March?", "2026-04-25").anchor == "2026-03-01"
    assert T.parse("Where was I three months ago?", "2026-04-25").anchor == "2026-01-25"


def test_resolver_valid_time_vs_system_time(tmp_path):
    s = _tstore(tmp_path)
    # employer change valid from 2026-02-14 but only recorded on 2026-02-28
    r1 = T.resolve("Where was I actually working on 2026-02-20?", "2026-04-25", s, U, toy_scorer)
    r2 = T.resolve("What did you have on record as my employer on 2026-02-20?", "2026-04-25", s, U, toy_scorer)
    assert [f.value for f in r1.versions] == ["Kestrel Avionics"]
    assert [f.value for f in r2.versions] == ["Larkspur Ferries"]
    assert "recorded" in r2.statement


def test_resolver_previous_before_after_original(tmp_path):
    s = _tstore(tmp_path)
    g = lambda q: [f.value for f in T.resolve(q, "2026-04-25", s, U, toy_scorer).versions]  # noqa: E731
    assert g("Which city did I live in before I moved to Uppsala?") == ["Galway"]
    assert g("Which city did I move to after leaving Tartu?") == ["Galway"]
    assert g("Which city did I live in originally?") == ["Tartu"]
    assert g("Which city did I live in previously?") == ["Galway"]
    assert g("Which city do I live in now?") == ["Uppsala"]
    assert g("Which city was I living in on 2026-03-25?") == ["Uppsala"]     # valid time, despite late record


def test_resolver_unsupported_and_no_record(tmp_path):
    s = _tstore(tmp_path)
    r = T.resolve("How many cities have I lived in?", "2026-04-25", s, U, toy_scorer)
    assert r.status == "unsupported" and r.statement is None
    r = T.resolve("Which city was I living in on 2025-06-01?", "2026-04-25", s, U, toy_scorer)
    assert r.status == "no_record" and not r.versions


def test_resolver_ignores_deleted_and_takes_no_gold(tmp_path):
    s = _tstore(tmp_path)
    lin = s.active_slot(U, "home_city").lineage_id
    s.forget(U, lineage_id=lin, terms=["Uppsala"])
    r = T.resolve("Which city did I live in before I moved to Uppsala?", "2026-04-25", s, U, toy_scorer)
    assert not any("Uppsala" in (f.text or "") or f.slot == "home_city" for f in r.versions)
    assert set(inspect.signature(T.resolve).parameters) == {"question", "today", "store", "uid", "scorer"}


def test_renderings_and_constraints(tmp_path):
    s = _tstore(tmp_path)
    meta = T.meta_lines(s, U)
    assert any("recorded 2026-02-28" in ln and "(current)" in ln for ln in meta)
    assert sum("(former)" in ln for ln in meta) == 3
    homes = [i for i, ln in enumerate(meta) if "lives in" in ln]
    assert homes == list(range(homes[0], homes[0] + 3))                     # versions grouped together
    assert not any("former" in ln or "valid" in ln for ln in T.gen_only_lines(s, U))
    tq = T.parse("Which city was I living in on 2026-02-10?", "2026-04-25")
    assert {f.value for f in T.constrained(s, U, tq)} == {"Galway", "Larkspur Ferries"}
    tq = T.parse("What did you have on record as my employer on 2026-02-20?", "2026-04-25")
    assert {f.value for f in T.constrained(s, U, tq)} == {"Galway", "Larkspur Ferries"}


def test_temporal_workload_parse_coverage():
    u = SL.make_temporal_user(0, 6501)
    kinds = {q["kind"] for q in u["questions"]}
    assert kinds == set(T.KINDS) - {"as_of_period"}          # month periods were added for held-out (ambiguous=True)
    ka = {q["kind"] for q in SL.make_temporal_user(0, 6501, ambiguous=True)["questions"]}
    assert ka - {"ambiguous"} <= set(T.KINDS) and "ambiguous" in ka
    late = [e for e in u["events"] if e["recorded_at"][:10] != e["valid_from"]]
    assert len(late) == 2


# ---------------------------------------------------------------- episode workload
def test_episode_workload_grows_updates_deletes():
    u = SL.make_l3e_user(0, 6601, 30)
    words = [len(e["text"].split()) for e in u["init"]]
    assert len(u["init"]) == 30 and min(words) > 200
    ev = [s for k, s in u["script"] if k == "event"]
    asks = [s for k, s in u["script"] if k == "ask"]
    assert sum(1 for e in ev if e["op"] == "forget") == 1
    assert sum(1 for e in ev if e["op"] == "assert" and e["value"].endswith("-v2")) == 1
    assert sum(1 for e in ev if e["op"] == "assert" and not e["value"].endswith("-v2")) == 7     # growth
    assert {"first", "revisit_same", "new_item", "probe"} <= {q["visit"] for q in asks}
    texts = {}
    for e in u["init"] + [e for e in ev if e["op"] == "assert"]:
        texts.setdefault(e["slot"], []).append(e["text"])      # every version of the episode
    for q in asks:
        if q["cat"] != "deleted":
            assert any(v in t for t in texts[q["slot"]] for v in q["expect"]), q


# ---------------------------------------------------------------- extraction regression fixture
def test_extraction_regression_fixture():
    d = json.loads((ROOT / "datasets/p3l/extraction_regression.json").read_text())
    cases = d["cases"]
    assert len({c["id"] for c in cases}) == len(cases) >= 10
    for c in cases:
        assert c["expect"].lower() in c["update"].lower()
        assert any(c["stale"].lower() in p.lower() for p in c["prior"])
        assert c["prior_date"] <= c["update_date"]
    assert sum(1 for c in cases if c.get("control")) == 2


def test_forget_of_lineage_already_deleted_by_cascade(tmp_path):
    s = _store(tmp_path)
    ids = _setup(s)
    s._del_lineages(U, [ids["code"].lineage_id], "cascade:semantic", "2026-03-01")   # an earlier cascade got it
    rep = _forget(s, ids, "canon")
    assert rep["deleted"]["base"]["versions_deleted"] == 1
    assert _st(s, "raw", ids["words"]) == "deleted"                 # the layers still run and block the terms
    assert s.integrity(U) == {}
