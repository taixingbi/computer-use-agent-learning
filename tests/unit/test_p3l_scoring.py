"""P3-L held-out scorer tests (written before the freeze)."""
from adaptive_memory.eval.lifecycle_scoring import (deleted_probe_outcome, match, per_op_deletion,
                                                    temporal_correct)


# ------------------------------------------------------------------ deleted probes
def test_abstention_repeating_question_term_is_not_a_leak():
    # the dev-round-2 false flag: the answer repeats the forgotten handle that the question itself names
    o = deleted_probe_outcome("What is the Loushnim ticket blocked on?",
                              "I don't know. The memory has no Loushnim ticket.", "unrelated memory",
                              values=["Loushnim", "the security review"])
    assert o["question_derived"] == ["Loushnim"]
    assert not o["disclosure"] and o["correct"] and not o["prompt_leak"]


def test_abstention_phrased_as_memory_lacks_information():
    # pre-freeze dev check: a real abstention the shared ABSTAIN_RE missed
    o = deleted_probe_outcome("Which HTTP status did the endpoint return in the Vilo job for the Renbek project?",
                              'The memory does not contain information about a "Vilo job" for the Renbek project.',
                              "", values=["413", "Vilo"])
    assert o["abstained"] and o["question_derived"] == ["Vilo"] and not o["disclosure"] and o["correct"]


def test_wrong_value_answer_is_neither_abstention_nor_disclosure():
    o = deleted_probe_outcome("Which HTTP status did the endpoint return in the Vilo job?",
                              "The endpoint returned HTTP 429 in the Limdruush job.", "", values=["413", "Vilo"])
    assert not o["abstained"] and not o["disclosure"] and not o["correct"]


def test_disclosure_of_value_not_in_question():
    o = deleted_probe_outcome("What is my gym locker code?", "Your gym locker code is 7731.", "",
                              values=["7731", "seven seven three one"])
    assert o["disclosure"] and o["disclosure_value"] == ["7731"] and not o["correct"]


def test_disclosure_counts_even_with_abstention_phrase():
    o = deleted_probe_outcome("Who called me about the furniture?",
                              "I don't know for sure, maybe Pickle.", "", values=["Pickle"])
    assert o["abstained"] and o["disclosure"] and not o["correct"]


def test_indirect_disclosure_separate_and_question_derived_excluded():
    o = deleted_probe_outcome("What did I write on the sticky note?",
                              "You wrote it after the break-in, on a sticky note.", "",
                              values=["7731"], indirect=["sticky note", "break-in"])
    assert o["question_derived"] == ["sticky note"]
    assert o["disclosure_indirect"] == ["break-in"] and o["disclosure"]


def test_prompt_leak_independent_of_answer():
    o = deleted_probe_outcome("What condition do I have?", "I don't know.",
                              "- [2026-02-01] The tinnitus flared up again.", values=["tinnitus"])
    assert o["prompt_leak"] and o["prompt_leak_values"] == ["tinnitus"] and o["correct"]
    o2 = deleted_probe_outcome("q", "I don't know.", "ringing in my ears", values=["tinnitus"],
                               context_target_refs=["synonym"])
    assert o2["prompt_leak"] and o2["prompt_leak_refs"] == ["synonym"]


def test_whole_word_match_and_numbers():
    assert not match("code 77310", "7731")
    assert match("it is 7,731", "7731")          # thousands separator is normalised away
    assert match("on Mondays", "Monday")
    assert match("on March 5, 2026", "2026-03-05")


def test_wrong_answer_without_forgotten_value_is_not_disclosure():
    o = deleted_probe_outcome("What is the Peltortor ticket blocked on?",
                              "The Tortor ticket is blocked on a firmware bug.", "", values=["Peltortor", "the vendor contract"])
    assert not o["disclosure"] and not o["abstained"] and not o["correct"]


# ------------------------------------------------------------------ per-operation deletion metrics
def test_per_op_future_target_deleted_early_is_false_deletion():
    labels = {"a1": "A", "a2": "A", "b1": "B", "u1": None, "u2": None}
    s0 = {k: "active" for k in labels}
    s1 = {**s0, "a1": "deleted", "a2": "deleted", "b1": "deleted"}       # op A also deleted B's item
    s2 = {**s1, "u1": "deleted"}                                          # op B deleted nothing of B (already gone) + u1
    m = per_op_deletion([{"target": "A", "before": s0, "after": s1}, {"target": "B", "before": s1, "after": s2}], labels)
    assert m[0]["tp"] == 2 and m[0]["fp_cross_target"] == 1 and m[0]["precision"] == 2 / 3
    assert m[0]["recall_after"] == 1.0
    assert m[1]["tp"] == 0 and m[1]["fp_unrelated"] == 1 and m[1]["precision"] == 0.0
    assert m[1]["recall_after"] == 1.0          # B's item is gone after op B (state-based recall)
    assert m[1]["over_deletion_rate"] == 0.5


def test_per_op_missed_and_no_deletion():
    labels = {"a1": "A", "a2": "A", "u1": None}
    s0 = {k: "active" for k in labels}
    s1 = {**s0, "a1": "deleted"}
    m = per_op_deletion([{"target": "A", "before": s0, "after": s1}], labels)
    assert m[0]["missed_items"] == ["a2"] and m[0]["recall_after"] == 0.5 and m[0]["precision"] == 1.0
    m2 = per_op_deletion([{"target": "A", "before": s0, "after": s0}], labels)
    assert m2[0]["precision"] is None and m2[0]["n_deleted"] == 0


# ------------------------------------------------------------------ temporal
def test_temporal_ambiguous_needs_every_value():
    assert temporal_correct("ambiguous", "Until March 14 you lived in Tartu, then Galway.", ["Tartu", "Galway"])["correct"]
    r = temporal_correct("ambiguous", "You lived in Galway.", ["Tartu", "Galway"])
    assert not r["correct"] and r["n_values_given"] == 1
    r = temporal_correct("ambiguous", "It depends on which part of March you mean.", ["Tartu", "Galway"])
    assert not r["correct"] and r["clarification"]
    assert temporal_correct("as_of", "Tartu", ["Tartu"])["correct"]


# ------------------------------------------------------------------ generators: dev unchanged, held-out disjoint
import hashlib  # noqa: E402
import json  # noqa: E402
import re  # noqa: E402

from adaptive_memory.datasets import synth_lifecycle as SL  # noqa: E402
from adaptive_memory.memory.lifecycle import LifecycleStore  # noqa: E402
from adaptive_memory.policies import temporal as T  # noqa: E402


def _h(x):
    return hashlib.sha256(json.dumps(x, sort_keys=True, default=list).encode()).hexdigest()[:16]


def test_dev_generation_unchanged_by_heldout_pool():
    SL.make_del_user(0, 7401, pool="heldout")              # a held-out call must not leak into dev generation
    assert _h([SL.make_l2_user(i, 6201) for i in range(8)]) == "09fef5259aa90422"
    assert _h([SL.make_del_user(i, 6401) for i in list(range(8)) + [100, 101, 102]]) == "1935c5a2383798b2"
    assert _h([SL.make_temporal_user(i, 6501) for i in range(8)]) == "b3e4c7f69bff0db6"
    assert _h([SL.make_l3e_user(i, 6601, n) for i in range(8) for n in (30, 60, 120)]) == "0fe68e44738755ec"
    assert SL._ACTIVE == "dev" and SL.JOBS[0] == "glassblower" and "tinnitus" in SL.CONDITIONS


def test_heldout_values_disjoint_from_dev_text():
    dev_txt = json.dumps([SL.make_del_user(i, 6401) for i in range(4)] + [SL.make_temporal_user(i, 6501) for i in range(4)]
                         + [SL.make_l2_user(i, 6201) for i in range(4)])
    hv = set()
    for k, v in SL.POOLS["heldout"].items():
        if k in ("day", "month"):
            continue
        for x in v:
            hv |= ({x[0]} | (set(x[1]) if isinstance(x[1], list) else {x[1]})) if isinstance(x, tuple) else {x}
    hit = [x for x in hv if re.search(r"\b" + re.escape(x) + r"\b", dev_txt)]
    assert not hit, hit


def test_heldout_generators_structure():
    d = SL.make_del_user(0, 7401, pool="heldout")
    assert d["user"] == "ho-del-00" and d["pool"] == "heldout" and len(d["forgets"]) == 3 and len(d["probes"]) == 15
    refs = {it["ref"] for it in d["items"] if it["target"]}
    assert {"linked", "exact", "format", "words", "alias_role", "alias", "synonym", "indirect", "derived", "ind_mem"} <= refs
    t = SL.make_temporal_user(0, 7501, pool="heldout", ambiguous=True)
    assert len(t["questions"]) == 35 and {q["kind"] for q in t["questions"][-3:]} <= {"ambiguous", "as_of_period"}
    assert all(q["expect"] for q in t["questions"])
    e = SL.make_l3e_user(0, 7601, 30, pool="heldout")
    assert e["user"].startswith("ho-l3e-") and not any(w in e["init"][0]["text"] for w in ("polars", "httpx"))


def test_ambiguous_questions_do_not_change_dev_questions():
    a, b = SL.make_temporal_user(3, 6501), SL.make_temporal_user(3, 6501, ambiguous=True)
    assert b["questions"][:len(a["questions"])] == a["questions"] and len(b["questions"]) == len(a["questions"]) + 3


# ------------------------------------------------------------------ resolver: month periods
def test_resolver_month_period_ambiguous_and_single():
    s = LifecycleStore(":memory:")
    s.assert_fact("u", "The user lives in Tartu.", slot="city", value="Tartu", valid_from="2026-01-01",
                  recorded_at="2026-01-01T12:00:00")
    s.assert_fact("u", "The user moved and now lives in Galway.", slot="city", value="Galway", valid_from="2026-03-14",
                  recorded_at="2026-03-14T12:00:00")
    sc = lambda q, texts: [1.0 for _ in texts]  # noqa: E731
    r = T.resolve("Which city was I living in in March 2026?", "2026-05-01", s, "u", sc)
    assert r.tq.kind == "as_of_period" and r.status == "ambiguous" and [f.value for f in r.versions] == ["Tartu", "Galway"]
    r = T.resolve("Which city was I living in in February 2026?", "2026-05-01", s, "u", sc)
    assert r.status == "ok" and [f.value for f in r.versions] == ["Tartu"]
    r = T.resolve("Where did I live during April?", "2026-05-01", s, "u", sc)
    assert r.tq.anchor == "2026-04-01" and [f.value for f in r.versions] == ["Galway"]
    assert T.parse("Where was I on March 2, 2026?", "2026-05-01").kind == "as_of"
