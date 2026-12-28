from adaptive_memory.datasets import longmemeval as L
from adaptive_memory.datasets.longmemeval import make_pilot, reduced_haystack, rounds, score_lme
from adaptive_memory.eval.facts import ABSTAIN_RE


def q(ans, qtype="single-session-user", qid="x1"):
    return {"question_id": qid, "question_type": qtype, "answer": ans}


def test_strict_and_lenient():
    assert score_lme("You bought it at Trader Joe's.", q("Trader Joe's"), ABSTAIN_RE)["strict"]
    r = score_lme("The degree was in business administration", q("Business Administration"), ABSTAIN_RE)
    assert r["strict"] and r["lenient"]
    assert not score_lme("I don't know.", q("Memrise"), ABSTAIN_RE)["lenient"]


def test_numeric_and_temporal_off_by_one():
    assert score_lme("You spent $300 in total.", q("$300", "multi-session"), ABSTAIN_RE)["lenient"]
    assert score_lme("It took 8 days.", q("7 days. 8 days (including the last day) is also acceptable.",
                                           "temporal-reasoning"), ABSTAIN_RE)["lenient"]
    assert not score_lme("It took 9 days.", q("7 days", "temporal-reasoning"), ABSTAIN_RE)["lenient"]
    assert not score_lme("3", q("2", "multi-session"), ABSTAIN_RE)["lenient"]
    assert score_lme("two times", q("2", "multi-session"), ABSTAIN_RE)["lenient"]


def test_abstention():
    a = q("You did not mention this information.", qid="x_abs")
    assert score_lme("I don't know.", a, ABSTAIN_RE)["strict"]
    assert not score_lme("Your hamster is Luna.", a, ABSTAIN_RE)["strict"]


def _fake(n=6):
    S = {}
    for i in range(60):
        t = ["temporal-reasoning", "multi-session", "knowledge-update", "single-session-user",
             "single-session-assistant", "single-session-preference"][i % 6]
        S[f"q{i}" + ("_abs" if i < 4 else "")] = {"question_id": f"q{i}" + ("_abs" if i < 4 else ""), "question_type": t}
    return S


def test_pilot_split_deterministic_and_disjoint():
    S = _fake()
    a, b = make_pilot(S, n_answerable=20), make_pilot(S, n_answerable=20)
    assert a["pilot_ids"] == b["pilot_ids"] and not set(a["pilot_ids"]) & set(a["heldout_ids"])
    assert sum(k.endswith("_abs") for k in a["pilot_ids"]) == 4 and len(a["pilot_ids"]) == 24
    assert not any(S[k]["question_type"] == "single-session-preference" and not k.endswith("_abs") for k in a["pilot_ids"])


def test_reduced_haystack_contains_evidence_and_rounds():
    sess = [[{"role": "user", "content": f"u{i}", "has_answer": i == 3}, {"role": "assistant", "content": "a"}]
            for i in range(10)]
    qq = {"question_id": "z", "haystack_session_ids": [f"s{i}" for i in range(10)], "answer_session_ids": ["s3"],
          "haystack_sessions": sess, "haystack_dates": [f"2023/01/{i + 1:02d} (Mon) 10:00" for i in range(10)]}
    idx = reduced_haystack(qq)
    assert 3 in idx and len(idx) == 3 and idx == sorted(idx) and idx == reduced_haystack(qq)
    rr = rounds(qq, idx)
    assert len(rr) == 3 and sum(r["has_answer"] for r in rr) == 1


def test_score_normalized_numwords_primary_gold_and_boundaries():
    from adaptive_memory.eval.facts import ABSTAIN_RE
    q = {"question_type": "multi-session", "answer": "5 days. 6 days (including the last day) is also acceptable.",
         "question_id": "x"}
    assert L.score_normalized("It took five days.", q, ABSTAIN_RE)
    assert not L.score_normalized("It took 6 days", q, ABSTAIN_RE)   # only the primary gold
    q = {"question_type": "multi-session", "answer": "$120", "question_id": "x"}
    assert L.score_normalized("You made $120 from eggs.", q, ABSTAIN_RE)
    assert not L.score_normalized("You made 1,120 dollars", q, ABSTAIN_RE)
    assert not L.score_normalized("I don't know.", q, ABSTAIN_RE)
