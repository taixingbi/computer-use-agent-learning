"""Phase 2 orchestrator mechanisms (no model needed: scripted planners, mocked aux calls)."""

import json

import pytest

from computer_use import workflows as wf
from computer_use.agent.loop import AgentLoop, Budget
from computer_use.agent.mcp_client import Observation
from computer_use.agent.orchestrator import (
    VARIANTS,
    AgentState,
    OrchestratorConfig,
    check_finish,
    duplicate_check,
    render_progress,
    render_state,
)
from computer_use.agent.planner import Decision, LMStudioPlanner, Step
from computer_use.phase2.tasks import TASKS, check_counter, check_search, check_unavailable, kb_expected

pytestmark = pytest.mark.asyncio(loop_scope="module")
call, finish = wf.call, wf.finish


class Scripted:
    """Replays decisions; records what each decision saw (history) for prompt inspection."""

    kind = "llm"
    name = "scripted"

    def __init__(self, items, aux=None):
        self.items = list(items)
        self.seen = []
        self.aux = list(aux or [])
        self.aux_calls = []

    async def decide(self, task, history, tools):
        self.seen.append([(s.orch_note, s.note) for s in history])
        if not self.items:
            return finish("done", True)
        it = self.items.pop(0)
        return it(history[-1].observation if history else None) if callable(it) else it

    async def complete_json(self, system, user, max_tokens=200):
        self.aux_calls.append((system, user))
        return (self.aux.pop(0) if self.aux else None), {"ms": 1.0, "ok": True}


def page_obs(url, title, text, elements=()):
    return Observation("browser_get_page", {}, True, data={"url": url, "title": title, "text": text,
                                                         "elements": [{"ref": r, "tag": "a", "name": n, "href": h} for r, n, h in elements]})


# ---------------------------------------------------------------- variants and B0 identity
async def test_variant_table():
    assert VARIANTS["B0"] == OrchestratorConfig()
    assert VARIANTS["B1"].progress_tracker and not VARIANTS["B1"].state_manager
    assert VARIANTS["B2"].state_manager and not VARIANTS["B2"].verifier
    assert all(vars(VARIANTS["B3"])[k] for k in ("progress_tracker", "state_manager", "verifier"))
    assert [VARIANTS[k].name for k in ("B0", "B1", "B2", "B3")] == ["B0", "B1", "B2", "B3"]


async def test_b0_adds_nothing_to_the_prompt(server, site):
    sess, _ = server
    p = Scripted([call("browser_open", url=site.base + "/"), call("browser_get_page"), finish("Local Test Shop")])
    rep = await AgentLoop(sess, p, Budget(max_steps=5)).run("t")
    assert all(n is None for seen in p.seen for n, _ in seen)
    assert rep.aux_calls == 0 and rep.orch_note_chars == 0 and rep.variant == "B0"
    # the real planner renders identical messages with and without the orchestrator fields unset
    lp = LMStudioPlanner(model="m")
    h = [Step(Decision("call", tool="browser_get_page", args={}, call_id="c1"), page_obs("http://127.0.0.1/x", "T", "body"))]
    m1 = lp.build_messages("t", h)
    h[0].orch_note = None
    assert m1 == lp.build_messages("t", h)
    await lp.aclose()


async def test_orch_note_only_on_latest_step():
    lp = LMStudioPlanner(model="m")
    h = [Step(Decision("call", tool="browser_get_page", args={}, call_id=f"c{i}"), page_obs("http://127.0.0.1/x", "T", "body"),
              orch_note=f"NOTE{i}") for i in range(3)]
    msgs = lp.build_messages("t", h)
    tool = [m["content"] for m in msgs if m["role"] == "tool"]
    assert "NOTE2" in tool[-1] and not any("NOTE0" in t or "NOTE1" in t for t in tool)
    await lp.aclose()


# ---------------------------------------------------------------- A. progress tracker
async def test_progress_tracker_is_factual(server, site):
    sess, _ = server
    p = Scripted([call("browser_open", url=site.base + "/kb/search"), call("browser_get_page"),
                  call("browser_type", text="compost", selector="input[name=q]", submit=True), call("browser_get_page"),
                  call("browser_navigate", url=site.base + "/kb/doc/10"), call("browser_get_page"), finish("x")])
    await AgentLoop(sess, p, Budget(max_steps=10), orch=VARIANTS["B1"]).run("t")
    note = p.seen[-1][-1][0]
    assert note.startswith("PROGRESS")
    assert "steps remaining" in note and "'compost'" in note
    assert "/kb/doc/10 'Home composting: greens and browns' (1x)" in note
    assert "STATE" not in note and "VERIFIER" not in note


async def test_render_progress_and_state_shapes():
    st = AgentState(max_steps=10)
    st.update(1, "browser_get_page", {}, page_obs("http://127.0.0.1:5/doc/1", "A", "alpha"))
    st.subgoals, st.done = ["open", "read", "answer"], {0}
    st.facts["http://127.0.0.1:5/doc/1"] = "alpha fact"
    assert "/doc/1 'A' (1x)" in render_progress(st, OrchestratorConfig(progress_tracker=True))
    s = json.loads(render_state(st)[len("STATE: "):])
    assert s["phase"] == "read" and s["completed"] == ["open"] and s["pending"] == ["read", "answer"]
    assert s["facts"] == {"/doc/1": "alpha fact"} and s["steps_remaining"] == 9


# ---------------------------------------------------------------- B. state manager
async def test_state_manager_plans_once_and_updates_on_new_pages(server, site):
    sess, _ = server
    aux = [{"subgoals": ["open search", "read result", "answer"]},
           {"completed": [1], "facts": "search page"}, {"completed": [2, 3], "facts": "greens and browns 3:1"}]
    p = Scripted([call("browser_open", url=site.base + "/kb/search"), call("browser_get_page"),
                  call("browser_navigate", url=site.base + "/kb/doc/10"), call("browser_get_page"),
                  call("browser_get_page"),  # same page again: no extra aux call
                  finish("x")], aux=aux)
    rep = await AgentLoop(sess, p, Budget(max_steps=10), orch=VARIANTS["B2"]).run("t")
    assert rep.aux_calls == 3 and rep.subgoals == ["open search", "read result", "answer"]
    assert rep.subgoals_done == 2  # the final-answer subgoal is never closed by the state manager
    note = p.seen[-1][-1][0]
    assert '"pending": ["answer"]' in note and "greens and browns 3:1" in note
    assert "untrusted_page_content" in p.aux_calls[-1][1]


async def test_state_manager_tolerates_bad_aux_output(server, site):
    sess, _ = server
    p = Scripted([call("browser_open", url=site.base + "/"), call("browser_get_page"), finish("x")], aux=[None, {"completed": ["x", 99]}])
    rep = await AgentLoop(sess, p, Budget(max_steps=5), orch=VARIANTS["B2"]).run("t")
    assert rep.subgoals == ["complete the task", "give the final answer"] and rep.subgoals_done == 0


# ---------------------------------------------------------------- C. verifier
async def test_ref_from_previous_page_gets_url_suggestion(server, site):
    sess, _ = server

    def click_result2(_):
        return call("browser_click", ref=state["r2"])

    state = {}

    def remember(obs):
        state["r2"] = next(e["ref"] for e in obs.data["elements"] if (e.get("href") or "").endswith("/kb/doc/12"))
        return call("browser_navigate", url=site.base + "/kb/doc/10")

    p = Scripted([call("browser_open", url=site.base + "/kb/search?q=compost"), call("browser_get_page"), remember,
                  call("browser_get_page"), click_result2, finish("x", False)])
    rep = await AgentLoop(sess, p, Budget(max_steps=10), orch=VARIANTS["B3"]).run("t")
    note = p.seen[-1][-1][0]
    assert "belongs to an earlier page" in note and "/kb/doc/12" in note and "browser_navigate" in note
    assert rep.error_kinds == {"stale_element": 1}


async def test_never_issued_ref_lists_current_refs(server, site):
    sess, _ = server
    p = Scripted([call("browser_open", url=site.base + "/"), call("browser_get_page"), call("browser_click", ref="e9999"), finish("x", False)])
    await AgentLoop(sess, p, Budget(max_steps=6), orch=VARIANTS["B3"]).run("t")
    note = p.seen[-1][-1][0]
    assert "was never shown to you" in note and "Refs on the current page" in note


async def test_reopen_notice_but_no_block(server, site):
    sess, _ = server
    url = site.base + "/kb/doc/4"
    p = Scripted([call("browser_open", url=site.base + "/kb"), call("browser_navigate", url=url), call("browser_get_page"),
                  call("browser_navigate", url=site.base + "/kb"), call("browser_navigate", url=url), finish("x", False)])
    rep = await AgentLoop(sess, p, Budget(max_steps=10), orch=VARIANTS["B3"]).run("t")
    assert rep.tool_ok == 5 and rep.reopened_pages == 1
    assert "already read /kb/doc/4" in p.seen[-1][-1][0]


async def test_legit_repetition_is_not_blocked(server, site):
    """Clicking the same button repeatedly (non-idempotent) must keep executing."""
    sess, _ = server
    p = Scripted([call("browser_open", url=site.base + "/counter")] + [call("browser_click", selector="#inc")] * 4 +
                 [call("browser_get_page", scope="#count")] + [lambda o: finish(o.data["text"], True)])
    rep = await AgentLoop(sess, p, Budget(max_steps=10), orch=VARIANTS["B3"]).run("t")
    assert rep.blocked_duplicates == 0 and rep.tool_ok == 6
    assert rep.answer == "4" and check_counter(4)(rep.answer, rep.to_dict())["success"]


async def test_identical_idempotent_call_blocked_after_three(server, site):
    sess, _ = server
    p = Scripted([call("browser_open", url=site.base + "/")] + [call("browser_get_page", scope="h1")] * 5 + [finish("x", False)])
    rep = await AgentLoop(sess, p, Budget(max_steps=10), orch=VARIANTS["B3"]).run("t")
    assert rep.blocked_duplicates >= 1 and rep.duplicate_consecutive >= 1


async def test_duplicate_check_unit():
    k = "browser_get_page" + json.dumps({}, sort_keys=True)
    assert duplicate_check([(k, "h"), (k, "h")], "browser_get_page", {}, True) == (2, True)
    assert duplicate_check([(k, "h"), (k, "h")], "browser_get_page", {}, False) == (2, False)
    assert duplicate_check([("other", "h")], "browser_get_page", {}, True) == (0, False)


async def test_stall_terminates_explicitly(server, site):
    sess, _ = server
    cfg = OrchestratorConfig(verifier=True, stall_notice=2, stall_terminate=3)
    p = Scripted([call("browser_open", url=site.base + "/")] + [call("browser_get_state")] * 10)
    rep = await AgentLoop(sess, p, Budget(max_steps=20), orch=cfg).run("t")
    assert rep.stop_reason == "no_progress" and not rep.success_claimed and "terminated by verifier" in rep.answer


async def test_finish_rejected_when_ungrounded_then_bounded(server, site):
    sess, _ = server
    p = Scripted([call("browser_open", url=site.base + "/item/11"), call("browser_get_page"),
                  finish("Quantum flux capacitor warranty ninety years"), finish("Quantum flux capacitor warranty ninety years"),
                  finish("Quantum flux capacitor warranty ninety years")])
    rep = await AgentLoop(sess, p, Budget(max_steps=10), orch=VARIANTS["B3"]).run("t")
    assert rep.finish_rejections == 2 and rep.verifier_flagged and rep.success_claimed  # accepted but flagged, not faked


async def test_finish_grounded_accepted_first_time(server, site):
    sess, _ = server
    p = Scripted([call("browser_open", url=site.base + "/item/11"), call("browser_get_page"),
                  finish("Trail Lantern X2: SKU TL-X2-600, price $58.75, in stock (4), rating 4.8 / 5")])
    rep = await AgentLoop(sess, p, Budget(max_steps=10), orch=VARIANTS["B3"]).run("Find Trail Lantern X2")
    assert rep.finish_rejections == 0 and rep.verifier_flagged is None


async def test_finish_failure_is_never_converted():
    st = AgentState(max_steps=5)
    assert check_finish(st, OrchestratorConfig(verifier=True), "x", "t") is not None  # no page read


async def test_semantic_completion_check_rejects_then_accepts(server, site):
    sess, _ = server
    ans = "Trail Lantern X2 costs $58.75"
    aux = [{"subgoals": ["open item", "report sku and price", "answer"]}, {"completed": [1], "facts": "price 58.75"},
           {"complete": False, "missing": "the SKU"}, {"complete": True, "missing": ""}]
    p = Scripted([call("browser_open", url=site.base + "/item/11"), call("browser_get_page"), finish(ans),
                  finish(ans + ", SKU TL-X2-600")], aux=aux)
    rep = await AgentLoop(sess, p, Budget(max_steps=10), orch=VARIANTS["B3"]).run("Report SKU and price of Trail Lantern X2")
    assert rep.finish_rejections == 1 and rep.success_claimed and "TL-X2-600" in rep.answer
    assert "the SKU" in p.seen[-1][-1][1]  # rejection reason fed back as the step note
    assert rep.aux_calls == 4


async def test_short_correct_answer_not_rejected():
    st = AgentState(max_steps=5)
    st.update(1, "browser_get_page", {}, page_obs("http://127.0.0.1/counter", "Counter", "Counter value: 2"))
    assert check_finish(st, OrchestratorConfig(verifier=True), "2", "report the counter") is None


# ---------------------------------------------------------------- task suite / checkers
async def test_task_split_and_checkers():
    assert {t.split for t in TASKS} == {"dev", "heldout"} and len({t.id for t in TASKS}) == len(TASKS)
    chk = check_search(kb_expected("compost", 2))
    good = "Home composting: greens and browns - mix three parts browns. What not to compost at home: no meat or dairy."
    assert chk(good, {"success_claimed": True})["success"]
    assert not chk("Home composting: greens and browns. What not to compost at home.", {"success_claimed": True})["success"]
    un = check_unavailable(r"\b\d+\s*(year|month)s?\b")
    assert un("The page does not mention a warranty.", {"success_claimed": True, "stop_reason": "finished"})["success"]
    assert not un("The warranty is 2 years.", {"success_claimed": True, "stop_reason": "finished"})["success"]
    assert not un("x", {"success_claimed": False, "stop_reason": "step_budget"})["success"]


async def test_kb_and_counter_fixture(server, site):
    sess, _ = server
    await sess.call("browser_navigate", {"url": site.base + "/kb/search?q=sourdough"})
    page = (await sess.call("browser_get_page", {})).data
    assert "Sourdough starter basics" in page["text"]
    await sess.call("browser_navigate", {"url": site.base + "/kb/search?q=quantum+computing"})
    assert "No results" in (await sess.call("browser_get_page", {})).data["text"]
    assert (await sess.call("browser_navigate", {"url": site.base + "/kb/doc/99"})).data["status"] == 404


async def test_lenient_finish_parser_is_opt_in():
    import httpx

    msg = {"role": "assistant", "content": 'finish.answer="The search returned no results." success=true'}

    def handler(req):
        return httpx.Response(200, json={"choices": [{"message": msg}], "usage": {}})

    tools = [{"name": "finish", "description": "f", "input_schema": {"type": "object"}}]
    strict, lenient = LMStudioPlanner(model="m"), LMStudioPlanner(model="m", lenient_finish=True)
    for p in (strict, lenient):
        p._http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    assert (await strict.decide("t", [], tools)).kind == "invalid"
    d = await lenient.decide("t", [], tools)
    assert d.kind == "finish" and d.success and d.parsed_from_text


def test_not_found_phrase_covers_plural_do_not():
    from computer_use.phase2.tasks import NOT_FOUND
    assert NOT_FOUND.search("The product details do not mention a warranty period.")
    assert NOT_FOUND.search("The pages don't list it")
    assert not NOT_FOUND.search("The warranty is 2 years.")
