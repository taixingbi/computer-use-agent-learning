"""Phase 3: false-success fix (strict finish, evidence check), cheaper state approaches (D, S, K).

No model needed: scripted planners and mocked auxiliary calls. B3 itself stays frozen (its tests are in
test_orchestrator.py and must keep passing unchanged).
"""

import pytest

from computer_use import workflows as wf
from computer_use.agent.loop import AgentLoop, Budget
from computer_use.agent.mcp_client import Observation
from computer_use.agent.orchestrator import (
    VARIANTS,
    AgentState,
    OrchestratorConfig,
    evidence_check,
    is_list_page,
    render_inventory,
)

from test_orchestrator import Scripted, page_obs

pytestmark = pytest.mark.filterwarnings("ignore::pytest.PytestWarning")
async_mark = pytest.mark.asyncio(loop_scope="module")
call, finish = wf.call, wf.finish
B = "http://127.0.0.1:9"


def results_page(st, step=1):
    st.update(step, "browser_get_page", {}, page_obs(
        f"{B}/kb/search?q=sourdough", "KB search: sourdough",
        "Results for 'sourdough' Sourdough starter basics A starter is flour and water colonized by wild yeast... "
        "Shaping and proofing sourdough After bulk fermentation, shape the dough into a tight ball to build surface tension.",
        [("e3", "Sourdough starter basics", "/kb/doc/4"), ("e4", "Shaping and proofing sourdough", "/kb/doc/5"),
         ("e5", "Baking sourdough in a Dutch oven", "/kb/doc/6")]))


def doc4(st, step=2):
    st.update(step, "browser_get_page", {}, page_obs(
        f"{B}/kb/doc/4", "Sourdough starter basics",
        "A sourdough starter is flour and water colonized by wild yeast and lactic acid bacteria. Feed it equal weights "
        "daily; it doubles within six hours.", [("e9", "Back to knowledge base", "/kb")]))


# ---------------------------------------------------------------- variants
def test_phase3_variants_include_fix_and_b3_is_unchanged():
    b3 = VARIANTS["B3"]
    assert not (b3.strict_finish or b3.evidence_check or b3.stall_counts_invalid or b3.link_inventory)
    assert b3.state_mode == "llm" and b3.name == "B3"
    for k in ("B3F", "D", "S", "K"):
        v = VARIANTS[k]
        assert v.strict_finish and v.evidence_check and v.stall_counts_invalid and v.verifier and v.name == k
    assert not VARIANTS["D"].state_manager and VARIANTS["D"].link_inventory
    assert VARIANTS["S"].state_mode == "selective" and VARIANTS["K"].state_mode == "compact"


# ---------------------------------------------------------------- evidence check
def test_summary_of_unopened_page_is_rejected_even_if_snippet_supports_it():
    st = AgentState(max_steps=20)
    results_page(st)
    doc4(st)
    ans = ("The top result is 'Sourdough starter basics,' a starter of flour and water with wild yeast that doubles. "
           "The second result is 'Shaping and proofing sourdough,' which details dough shaping and proofing steps "
           "after bulk fermentation.")
    msg = evidence_check(st, ans, "search for 'sourdough', open the top 2 results and summarize them")
    assert msg and "Shaping and proofing sourdough" in msg and "/kb/doc/5" in msg and "never opened" in msg


def test_summary_of_opened_pages_passes():
    st = AgentState(max_steps=20)
    results_page(st)
    doc4(st)
    ans = "'Sourdough starter basics': a starter is flour and water with wild yeast; feed equal weights daily, it doubles."
    assert evidence_check(st, ans, "open the top result and summarize it") is None


def test_naming_an_unopened_link_with_a_value_is_allowed():
    st = AgentState(max_steps=20)
    st.update(1, "browser_get_page", {}, page_obs(f"{B}/catalog", "Catalog", "Ridge Tent 2P $189.00 Kettle 1L $24.95",
                                                  [("e1", "Ridge Tent 2P", "/item/1"), ("e2", "Kettle 1L", "/item/5"),
                                                   ("e3", "Summit Sleeping Bag", "/item/2")]))
    ans = "The 'Kettle 1L' is cheaper at $24.95 compared to the 'Ridge Tent 2P' at $189.00."
    assert evidence_check(st, ans, "find the prices of 'Ridge Tent 2P' and 'Kettle 1L' and say which one is cheaper") is None


def test_unobserved_value_is_rejected():
    st = AgentState(max_steps=20)
    st.update(1, "browser_get_page", {}, page_obs(f"{B}/item/11", "Trail Lantern X2", "Price $58.75 Rating 4.8 / 5"))
    assert evidence_check(st, "Price $58.75, rating 4.8 / 5", "t") is None
    msg = evidence_check(st, "Price $58.75, warranty 24 months", "t")
    assert msg and "24" in msg and "values" in msg
    assert evidence_check(st, "1. Price $58.75\n2. Rating 4.8 / 5", "t") is None  # list markers are not values
    assert evidence_check(st, "the top 2 results", "open the top 2 results") is None  # value from the task


# ---------------------------------------------------------------- strict finish
@async_mark
async def test_strict_finish_never_accepts_after_rejections_run_out(server, site):
    sess, _ = server
    bad = "Quantum flux capacitor warranty ninety years"
    p = Scripted([call("browser_open", url=site.base + "/item/11"), call("browser_get_page"), finish(bad), finish(bad), finish(bad)])
    cfg = OrchestratorConfig(progress_tracker=True, verifier=True, strict_finish=True, evidence_check=True)
    rep = await AgentLoop(sess, p, Budget(max_steps=10), orch=cfg).run("t")
    assert rep.finish_rejections == 2 and rep.stop_reason == "unverified_finish"
    assert rep.success_claimed is False and rep.answer == bad and rep.verifier_flagged


@async_mark
async def test_llm_check_is_advisory_but_deterministic_checks_bind(server, site):
    sess, _ = server
    ans = "Trail Lantern X2 costs $58.75"
    never = [{"subgoals": ["open item", "answer"]}, {"completed": [1], "facts": "price 58.75"}] + [{"complete": False, "missing": "SKU"}] * 3
    p = Scripted([call("browser_open", url=site.base + "/item/11"), call("browser_get_page")] + [finish(ans)] * 3, aux=list(never))
    rep = await AgentLoop(sess, p, Budget(max_steps=10), orch=VARIANTS["B3F"]).run("Report SKU and price of Trail Lantern X2")
    # LLM objections are fed back twice; deterministic evidence passes, so the answer is accepted (not unverified)
    assert rep.finish_rejections == 2 and rep.stop_reason == "finished" and rep.success_claimed and rep.aux_calls == 4
    # a binding LLM check (configurable) would end the run as unverified instead
    from dataclasses import replace
    p = Scripted([call("browser_open", url=site.base + "/item/11"), call("browser_get_page")] + [finish(ans)] * 3, aux=list(never))
    rep = await AgentLoop(sess, p, Budget(max_steps=10), orch=replace(VARIANTS["B3F"], semantic_binding=True)).run("Report SKU")
    assert rep.stop_reason == "unverified_finish" and not rep.success_claimed and rep.aux_calls == 5


@async_mark
async def test_answer_only_finish_text_parsed_only_when_lenient():
    import httpx
    from computer_use.agent.planner import LMStudioPlanner
    msg = {"role": "assistant", "content": 'finish.answer="The first result is \'A\'.\nThe second is \'B\'."'}

    def handler(req):
        return httpx.Response(200, json={"choices": [{"message": msg}], "usage": {}})

    tools = [{"name": "finish", "description": "f", "input_schema": {"type": "object"}}]
    strict, lenient = LMStudioPlanner(model="m"), LMStudioPlanner(model="m", lenient_finish=True)
    for p in (strict, lenient):
        p._http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    assert (await strict.decide("t", [], tools)).kind == "invalid"
    d = await lenient.decide("t", [], tools)
    assert d.kind == "finish" and d.success and d.answer.startswith("The first result") and d.parsed_from_text


@async_mark
async def test_strict_finish_accepts_a_verified_answer(server, site):
    sess, _ = server
    p = Scripted([call("browser_open", url=site.base + "/item/11"), call("browser_get_page"),
                  finish("Trail Lantern X2: SKU TL-X2-600, price $58.75, in stock (4), rating 4.8 / 5")])
    rep = await AgentLoop(sess, p, Budget(max_steps=10), orch=VARIANTS["D"]).run("Find Trail Lantern X2")
    assert rep.stop_reason == "finished" and rep.success_claimed and rep.finish_rejections == 0 and rep.aux_calls == 0


@async_mark
async def test_honest_failure_is_never_blocked(server, site):
    sess, _ = server
    p = Scripted([call("browser_open", url=site.base + "/item/11"), call("browser_get_page"),
                  finish("The page does not mention a warranty.", False)])
    rep = await AgentLoop(sess, p, Budget(max_steps=10), orch=VARIANTS["D"]).run("report the warranty")
    assert rep.stop_reason == "planner_gave_up" and rep.finish_rejections == 0


# ---------------------------------------------------------------- invalid replies count as stall
@async_mark
async def test_invalid_replies_count_toward_stall(server, site):
    sess, _ = server
    from computer_use.agent.planner import Decision
    inv = Decision("invalid", error="reply contained no tool call", raw="text")
    seq = [call("browser_open", url=site.base + "/"), call("browser_get_page")] + [inv, call("browser_get_page")] * 9
    cfg = OrchestratorConfig(verifier=True, stall_counts_invalid=True)
    rep = await AgentLoop(sess, Scripted(seq), Budget(max_steps=20, max_invalid=3), orch=cfg).run("t")
    assert rep.stop_reason == "no_progress" and rep.steps < 20
    rep0 = await AgentLoop(sess, Scripted(seq), Budget(max_steps=20, max_invalid=3), orch=VARIANTS["B3"]).run("t")
    assert rep0.stop_reason != "no_progress" or rep0.steps >= rep.steps  # frozen B3 unaffected


# ---------------------------------------------------------------- D: deterministic link inventory
def test_link_inventory_marks_opened_and_hides_navigation():
    st = AgentState(max_steps=20)
    results_page(st)
    doc4(st)
    inv = render_inventory(st)
    assert "LINKS on /kb/search?q=sourdough" in inv
    assert "1. 'Sourdough starter basics' -> /kb/doc/4 [opened]" in inv
    assert "2. 'Shaping and proofing sourdough' -> /kb/doc/5 [not opened]" in inv
    assert "Back to knowledge base" not in inv  # a content page with one link is not a list page
    assert is_list_page(st, f"{B}/kb/search?q=sourdough") and not is_list_page(st, f"{B}/kb/doc/4")


@async_mark
async def test_variant_d_makes_no_aux_calls_and_shows_inventory(server, site):
    sess, _ = server
    p = Scripted([call("browser_navigate", url=site.base + "/kb/search?q=sourdough"), call("browser_get_page"),
                  call("browser_navigate", url=site.base + "/kb/doc/4"), call("browser_get_page"), finish("x", False)])
    rep = await AgentLoop(sess, p, Budget(max_steps=10), orch=VARIANTS["D"]).run("t")
    assert rep.aux_calls == 0
    note = p.seen[-1][-1][0]
    assert "PROGRESS" in note and "[opened]" in note and "[not opened]" in note and "STATE:" not in note


# ---------------------------------------------------------------- S: selective facts, K: compact state
@async_mark
async def test_variant_s_extracts_facts_only_on_content_pages(server, site):
    sess, _ = server
    aux = [{"facts": "starter = flour + water, doubles in 6 h"}, {"complete": True, "missing": ""}]
    p = Scripted([call("browser_navigate", url=site.base + "/kb/search?q=sourdough"), call("browser_get_page"),
                  call("browser_navigate", url=site.base + "/kb/doc/4"), call("browser_get_page"),
                  finish("Sourdough starter basics: a starter is flour and water colonized by wild yeast and lactic acid bacteria.")],
                 aux=aux)
    rep = await AgentLoop(sess, p, Budget(max_steps=10), orch=VARIANTS["S"]).run("open the top result and summarize it")
    assert rep.subgoals == []  # no planning call
    assert len(p.aux_calls) == 2 and "Sourdough starter basics" in p.aux_calls[0][1]  # facts for the doc page only
    assert "FACTS from pages read" in p.seen[-1][-1][0]
    assert rep.success_claimed and rep.stop_reason == "finished"


@async_mark
async def test_variant_k_uses_compact_prompts(server, site):
    sess, _ = server
    aux = [{"subgoals": ["open item", "answer"]}, {"completed": [1], "facts": "price $58.75"}, {"complete": True}]
    p = Scripted([call("browser_open", url=site.base + "/item/11"), call("browser_get_page"),
                  finish("Trail Lantern X2 price $58.75")], aux=aux)
    rep = await AgentLoop(sess, p, Budget(max_steps=10), orch=VARIANTS["K"]).run("price of Trail Lantern X2")
    assert rep.aux_calls == 3 and rep.success_claimed
    assert "at most 8 words" in p.aux_calls[0][0] and "Pending:" in p.aux_calls[1][1]
    assert p.seen[-1][-1][0].count("STATE: pending=") == 1


def test_negative_answer_passes_grounding_only_in_phase3():
    from computer_use.agent.orchestrator import check_finish
    st = AgentState(max_steps=20)
    st.update(1, "browser_get_page", {}, page_obs(f"{B}/kb/search?q=volcano", "KB search: volcano", "Results for 'volcano' No results"))
    assert check_finish(st, VARIANTS["D"], "No results found for 'volcano'.", "search for 'volcano'") is None
    assert check_finish(st, VARIANTS["B3"], "No results found for 'volcano'.", "search for 'volcano'") is not None  # frozen


@async_mark
async def test_strict_variants_use_phase3_completeness_prompt(server, site):
    from computer_use.agent.orchestrator import CHECK_SYSTEM, CHECK_SYSTEM_P3
    sess, _ = server
    aux = [{"subgoals": ["open item", "answer"]}, {"completed": [1], "facts": "price"}, {"complete": True}]
    p = Scripted([call("browser_open", url=site.base + "/item/11"), call("browser_get_page"), finish("Trail Lantern X2 price $58.75")], aux=aux)
    await AgentLoop(sess, p, Budget(max_steps=10), orch=VARIANTS["B3F"]).run("price of Trail Lantern X2")
    assert p.aux_calls[-1][0] == CHECK_SYSTEM_P3 and "Never ask for proof" in CHECK_SYSTEM_P3
    p = Scripted([call("browser_open", url=site.base + "/item/11"), call("browser_get_page"), finish("Trail Lantern X2 price $58.75")], aux=list(aux))
    await AgentLoop(sess, p, Budget(max_steps=10), orch=VARIANTS["B3"]).run("price of Trail Lantern X2")
    assert p.aux_calls[-1][0] == CHECK_SYSTEM


def test_lenient_parser_only_for_phase3_variants():
    assert not VARIANTS["B3"].lenient_finish and all(VARIANTS[k].lenient_finish for k in ("B3F", "D", "S", "K"))
