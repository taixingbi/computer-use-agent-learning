from conftest import LLMError, decision, facts

TURN = [{"role": "user", "content": "x"}, {"role": "assistant", "content": "ok"}]


def active_texts(mm, u="u"):
    return sorted(r.text for r in mm.store.list(u, "active"))


def seed(mm, llm, text):
    llm.push(facts(text), decision("ADD", text=text))
    ops = mm.add_turn("u", "s0", 0, TURN)
    assert ops[0].event == "ADD"
    return ops[0].memory_id


# ---------------------------------------------------------------- the four operations
def test_add(make_mm):
    mm, llm = make_mm()
    llm.push(facts("User's cat is named Miso"), decision("ADD", text="User's cat is named Miso"))
    ops = mm.add_turn("u", "s1", 0, TURN, session_date="2026-03-01")
    assert [o.event for o in ops] == ["ADD"]
    rec = mm.store.get(ops[0].memory_id)
    assert rec.source_session == "s1" and rec.source_turn == 0 and rec.created_at.startswith("2026-03-01")
    assert mm.index.ids("u") == {rec.id}


def test_update_supersedes_and_reindexes(make_mm):
    mm, llm = make_mm()
    old = seed(mm, llm, "User lives in Lyon")
    llm.push(facts("User moved to Paris"), decision("UPDATE", 0, "User lives in Paris"))
    ops = mm.add_turn("u", "s1", 1, TURN)
    assert ops[0].event == "UPDATE" and ops[0].conflict and ops[0].old_text == "User lives in Lyon"
    assert active_texts(mm) == ["User lives in Paris"]
    assert mm.store.get(old).status == "superseded"
    assert mm.index.ids("u") == {ops[0].memory_id}
    # superseded memory never appears in context
    ctx, kept = mm.build_context("u", "Where does the user live?")
    assert "Lyon" not in ctx and "Paris" in ctx


def test_delete_explicit_forget(make_mm):
    mm, llm = make_mm()
    mid = seed(mm, llm, "User's home address is 12 Elm Street")
    llm.push(facts(("User's home address", "forget_request", None)), decision("DELETE", 0))
    ops = mm.add_turn("u", "s1", 1, TURN)
    assert ops[0].event == "DELETE" and ops[0].fact_kind == "forget_request" and not ops[0].conflict
    assert mm.store.get(mid).status == "deleted" and active_texts(mm) == [] and mm.index.ids("u") == set()
    ctx, _ = mm.build_context("u", "home address")
    assert "Elm" not in ctx


def test_delete_purge_mode(make_mm):
    mm, llm = make_mm({"delete_mode": "purge"})
    mid = seed(mm, llm, "User's therapist is Dr. Hale")
    llm.push(facts(("therapist", "forget_request", None)), decision("DELETE", 0))
    mm.add_turn("u", "s1", 1, TURN)
    assert mm.store.get(mid).text == "[purged]"
    assert not any("Hale" in (h["new_text"] or "") + (h["old_text"] or "") + (h["fact_text"] or "")
                   for h in mm.store.history("u") if h["memory_id"] == mid)


def test_noop_by_llm(make_mm):
    mm, llm = make_mm()
    seed(mm, llm, "User is allergic to peanuts")
    llm.push(facts("User has a peanut allergy"), decision("NOOP", 0))
    ops = mm.add_turn("u", "s1", 1, TURN)
    assert ops[0].event == "NOOP" and ops[0].decided_by == "llm"
    assert active_texts(mm) == ["User is allergic to peanuts"]


def test_exact_duplicate_skips_llm_decision(make_mm):
    mm, llm = make_mm()
    seed(mm, llm, "User lives in Porto")
    llm.push(facts("user lives in porto."))  # only extraction is queued: a decision call would fail the test
    ops = mm.add_turn("u", "s1", 1, TURN)
    assert ops[0].event == "NOOP" and ops[0].decided_by == "dedupe_exact"
    assert len(mm.store.list("u")) == 1


def test_semantic_duplicate_threshold(make_mm):
    mm, llm = make_mm({"duplicate_cosine_threshold": 0.99})
    seed(mm, llm, "User lives in Porto")
    llm.push(facts("User lives in Porto!!"))  # same tokens -> cosine 1.0 with hash embedder, hash differs? no: same norm
    ops = mm.add_turn("u", "s1", 1, TURN)
    assert ops[0].event == "NOOP" and ops[0].decided_by in ("dedupe_exact", "dedupe_semantic")
    llm.push(facts("Porto lives in user"))  # same bag of words, different normalized hash -> semantic dedupe
    ops = mm.add_turn("u", "s1", 2, TURN)
    assert ops[0].decided_by == "dedupe_semantic"


def test_irrelevant_turn_produces_no_ops(make_mm):
    mm, llm = make_mm()
    llm.push(facts())
    assert mm.add_turn("u", "s1", 0, TURN) == []
    assert mm.store.list("u", None) == []


def test_multiple_facts_processed_sequentially(make_mm):
    mm, llm = make_mm()
    llm.push(facts("User is a nurse", "User has a son named Leo"),
             decision("ADD", text="User is a nurse"), decision("ADD", text="User has a son named Leo"))
    ops = mm.add_turn("u", "s1", 0, TURN)
    assert [o.event for o in ops] == ["ADD", "ADD"] and len(active_texts(mm)) == 2
    # second decision call must see the first fact as a candidate
    assert "User is a nurse" in llm.calls[2]["messages"][1]["content"]


def test_candidate_ids_are_integer_indices_not_uuids(make_mm):
    mm, llm = make_mm()
    mid = seed(mm, llm, "User likes jazz")
    llm.push(facts("User likes blues"), decision("ADD", text="User likes blues"))
    mm.add_turn("u", "s1", 1, TURN)
    prompt = llm.calls[-1]["messages"][1]["content"]
    assert "[0] User likes jazz" in prompt and mid not in prompt


# ---------------------------------------------------------------- mocked LLM failures
def test_invalid_json_then_retry_succeeds(make_mm):
    mm, llm = make_mm()
    llm.push("not json {", facts("User likes tea"), decision("ADD", text="User likes tea"))
    ops = mm.add_turn("u", "s1", 0, TURN)
    assert ops[0].event == "ADD" and active_texts(mm) == ["User likes tea"]
    assert "invalid" in llm.calls[1]["messages"][-1]["content"]


def test_extraction_fails_twice_no_writes(make_mm):
    mm, llm = make_mm()
    llm.push("garbage", '{"facts": "nope"}')
    ops = mm.add_turn("u", "s1", 0, TURN)
    assert ops[0].decided_by == "extract_failed" and mm.store.list("u", None) == []
    assert mm.store.history("u")[-1]["event"] == "EXTRACT_FAILED"


def test_decision_schema_violation_fallback_noop(make_mm):
    mm, llm = make_mm()
    seed(mm, llm, "User lives in Lyon")
    llm.push(facts("User lives in Paris"),
             decision("UPDATE", 0, None),          # UPDATE without text -> pydantic error
             {"event": "MERGE", "target": 0, "text": "x", "reason": ""})  # unknown op
    ops = mm.add_turn("u", "s1", 1, TURN)
    assert ops[0].event == "NOOP" and ops[0].decided_by == "fallback" and len(ops[0].errors) == 2
    assert active_texts(mm) == ["User lives in Lyon"]


def test_hallucinated_target_index_rejected(make_mm):
    mm, llm = make_mm()
    seed(mm, llm, "User lives in Lyon")
    llm.push(facts("User lives in Paris"), decision("DELETE", 7), decision("UPDATE", 0, "User lives in Paris"))
    ops = mm.add_turn("u", "s1", 1, TURN)
    assert ops[0].event == "UPDATE" and any("not in candidate range" in e for e in ops[0].errors)


def test_forget_request_cannot_add(make_mm):
    mm, llm = make_mm()
    llm.push(facts(("User's address", "forget_request", None)),
             decision("ADD", text="User's address"), decision("ADD", text="User's address"))
    ops = mm.add_turn("u", "s1", 0, TURN)
    assert ops[0].decided_by == "fallback" and mm.store.list("u", None) == []


def test_llm_transport_error_fallback(make_mm):
    mm, llm = make_mm()
    llm.push(LLMError("timeout"), LLMError("timeout"))
    ops = mm.add_turn("u", "s1", 0, TURN)
    assert ops[0].decided_by == "extract_failed"


def test_truncated_output_error_then_success(make_mm):
    mm, llm = make_mm()
    llm.push(LLMError("output truncated (finish_reason=length)"), facts("User likes tea"),
             decision("ADD", text="User likes tea"))
    assert mm.add_turn("u", "s1", 0, TURN)[0].event == "ADD"


def test_apply_failure_rolls_back_and_reconciles(make_mm, monkeypatch):
    mm, llm = make_mm()
    seed(mm, llm, "User lives in Lyon")
    def boom(*a, **k):
        raise RuntimeError("vector store down")
    monkeypatch.setattr(mm.index, "upsert", boom)
    llm.push(facts("User lives in Paris"), decision("UPDATE", 0, "User lives in Paris"))
    ops = mm.add_turn("u", "s1", 1, TURN)
    monkeypatch.undo()
    assert ops[0].decided_by == "fallback" and active_texts(mm) == ["User lives in Lyon"]
    assert len(mm.store.list("u", None)) == 1
    assert mm.index.ids("u") == {r.id for r in mm.store.list("u")}


# ---------------------------------------------------------------- persistence / context / api
def test_cross_session_persistence(make_mm, tmp_path):
    mm, llm = make_mm(path=tmp_path / "db")
    seed(mm, llm, "User's cat is named Miso")
    mm.store.close()
    mm2, llm2 = make_mm(path=tmp_path / "db")
    ctx, kept = mm2.build_context("u", "cat name")
    assert "Miso" in ctx and len(kept) == 1


def test_api_forget_and_user_isolation(make_mm):
    mm, llm = make_mm()
    mid = seed(mm, llm, "User likes tea")
    assert mm.forget("other-user", mid) is False
    assert mm.forget("u", mid) is True and mm.forget("u", mid) is False
    assert mm.store.list("u") == [] and mm.index.ids("u") == set()


def test_context_budget_and_answer(make_mm):
    mm, llm = make_mm({"context_token_budget": 15})
    seed(mm, llm, "User likes tea very much indeed")
    seed(mm, llm, "User likes green tea from Japan")
    ctx, kept = mm.build_context("u", "tea")
    assert len(kept) == 1
    llm.push({"answer": "Tea", "used_memory_indices": [0]})
    out = mm.answer("u", "What does the user like?")
    assert out["answer"] == "Tea" and out["ok"]


def test_answer_failure_abstains(make_mm):
    mm, llm = make_mm()
    llm.push("bad", "bad")
    out = mm.answer("u", "anything?")
    assert out["answer"] == "I don't know." and not out["ok"]


def test_context_has_no_memories_marker(make_mm):
    mm, _ = make_mm()
    ctx, kept = mm.build_context("u", "anything")
    assert ctx == "(no relevant memories)" and kept == []
