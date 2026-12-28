"""Failure modes and recovery: each test injects one real fault and checks the
classification and the loop's bounded, idempotency-aware response."""

import asyncio
import os
import signal
import sys

import psutil
import pytest
import pytest_asyncio
from conftest import make_cfg
from mcp import StdioServerParameters

from computer_use import workflows as wf
from computer_use.agent.loop import AgentLoop, Budget
from computer_use.agent.mcp_client import McpSession, Observation
from computer_use.agent.planner import Decision
from computer_use.browser import chrome_pids
from computer_use.errors import ErrorKind
from computer_use.server import build_server

pytestmark = pytest.mark.asyncio(loop_scope="module")
call, finish = wf.call, wf.finish


class ListPlanner:
    """Replays decisions; a callable item receives the last observation."""

    kind = "deterministic"
    name = "test:list"

    def __init__(self, items):
        self.items = list(items)
        self.seen: list = []

    async def decide(self, task, history, tools):
        last = history[-1].observation if history else None
        self.seen.append(last)
        if not self.items:
            return finish("done", True)
        it = self.items.pop(0)
        return it(last) if callable(it) else it


@pytest_asyncio.fixture(loop_scope="module")
async def fresh(site):
    """A new server + browser per test (faults must not leak between tests)."""
    srv, browser = build_server(make_cfg(site, nav_timeout_s=1.5, action_timeout_s=1.5))
    async with McpSession.in_process(srv) as sess:
        yield sess, browser
        await sess.call("browser_close", {})


# ---------------------------------------------------------------- browser not running
async def test_browser_not_running_classified_and_auto_restored(fresh, site):
    sess, _ = fresh
    obs = await sess.call("browser_get_page", {})
    assert obs.error_kind == ErrorKind.BROWSER_NOT_RUNNING and "browser_open" in obs.error
    rep = await AgentLoop(sess, ListPlanner([call("browser_get_page")]), Budget(max_steps=3)).run("read")
    assert rep.tool_ok == 1 and rep.recoveries_succeeded == 1
    assert "restore" in rep.trace[0]["recovered"]


# ---------------------------------------------------------------- navigation timeout
async def test_navigation_timeout_retried_then_reported(fresh, site):
    sess, _ = fresh
    await sess.call("browser_open", {})
    rep = await AgentLoop(sess, ListPlanner([call("browser_navigate", url=site.base + "/slow?ms=4000")]),
                          Budget(max_steps=2, max_retries=2, backoff_s=0.05)).run("slow")
    assert rep.tool_failed == 1 and rep.error_kinds == {"navigation_timeout": 1}
    assert rep.retries == 2  # bounded


async def test_transient_timeout_recovered_by_retry(fresh, site):
    sess, _ = fresh
    await sess.call("browser_open", {})
    url = site.base + "/flaky?key=t1&n=1&ms=3000"
    rep = await AgentLoop(sess, ListPlanner([call("browser_navigate", url=url)]), Budget(max_steps=2, backoff_s=0.05)).run("flaky")
    assert rep.tool_ok == 1 and rep.retries == 1 and rep.recoveries_succeeded == 1


# ---------------------------------------------------------------- missing element / stale selector
async def test_missing_element_not_retried_and_page_reattached(fresh, site):
    sess, _ = fresh
    await sess.call("browser_open", {"url": site.base + "/catalog"})
    p = ListPlanner([call("browser_click", selector="#does-not-exist")])
    rep = await AgentLoop(sess, p, Budget(max_steps=2)).run("click")
    assert rep.error_kinds == {"element_not_found": 1} and rep.retries == 0 and rep.auto_reobserve == 1
    last = p.seen[-1]
    assert last.meta["fresh_page"]["title"] == "Catalog - page 1"


async def test_stale_ref_detected_and_policy_recovers(fresh, site):
    sess, _ = fresh
    await sess.call("browser_open", {"url": site.base + "/stale"})

    def policy():
        obs = yield call("browser_get_page")
        page = obs.data
        alpha = wf.find_el(page, lambda e: e["name"] == "Alpha")["ref"]
        refresh = wf.find_el(page, lambda e: e["name"] == "Refresh list")["ref"]
        yield call("browser_click", ref=refresh)
        for _ in range(20):  # wait until the list was re-rendered (Alpha gets a new ref)
            obs = yield call("browser_get_page", scope="#list")
            if wf.find_el(obs.data, lambda e: e["name"] == "Alpha")["ref"] != alpha:
                break
        obs = yield call("browser_click", ref=alpha)  # old ref: element was replaced
        assert obs.error_kind == ErrorKind.STALE_ELEMENT, obs.error
        fresh_page = wf.page_of(obs)
        new_alpha = wf.find_el(fresh_page, lambda e: e["name"] == "Alpha")["ref"]
        yield call("browser_click", ref=new_alpha)
        obs = yield call("browser_get_page", scope="#out")
        yield finish(obs.data["text"], "picked Alpha" in obs.data["text"])

    await asyncio.sleep(0)
    rep = await AgentLoop(sess, wf.ScriptPlanner("stale", policy), Budget(max_steps=30)).run("stale")
    assert rep.success_claimed and rep.answer == "picked Alpha", rep.trace
    assert rep.error_kinds == {"stale_element": 1}


async def test_ref_from_previous_page_is_stale_after_navigation(fresh, site):
    sess, _ = fresh
    await sess.call("browser_open", {"url": site.base + "/catalog"})
    page = (await sess.call("browser_get_page", {})).data
    await sess.call("browser_navigate", {"url": site.base + "/item/1"})
    obs = await sess.call("browser_click", {"ref": page["elements"][0]["ref"]})
    assert obs.error_kind == ErrorKind.STALE_ELEMENT


async def test_refs_stable_across_snapshots_and_never_reused(fresh, site):
    sess, _ = fresh
    await sess.call("browser_open", {"url": site.base + "/catalog"})
    a = (await sess.call("browser_get_page", {})).data
    b = (await sess.call("browser_get_page", {})).data
    assert [e["ref"] for e in a["elements"]] == [e["ref"] for e in b["elements"]]
    await sess.call("browser_navigate", {"url": site.base + "/catalog?page=2"})
    c = (await sess.call("browser_get_page", {})).data
    assert not set(e["ref"] for e in a["elements"]) & set(e["ref"] for e in c["elements"])


async def test_disabled_and_hidden_elements(fresh, site):
    sess, _ = fresh
    await sess.call("browser_open", {"url": site.base + "/disabled"})
    assert (await sess.call("browser_click", {"selector": "#off"})).error_kind == ErrorKind.ELEMENT_NOT_INTERACTABLE
    assert (await sess.call("browser_click", {"selector": "#ghost"})).error_kind == ErrorKind.ELEMENT_NOT_INTERACTABLE


# ---------------------------------------------------------------- unexpected layout
@pytest.mark.parametrize("layout", [1, 2])
async def test_unexpected_layout_handled_by_policy(fresh, site, layout):
    sess, _ = fresh
    from computer_use.demo import make_case, run_case

    case = make_case("w3", site.base, layout=layout, item="Trail Lantern X2")
    out = await run_case(case, sess)
    assert out["verified_success"], out["trace"]
    assert all(out["check"]["fields_correct"].values())


# ---------------------------------------------------------------- browser crash
async def test_browser_process_killed_then_restored_to_last_url(fresh, site):
    sess, browser = fresh
    await sess.call("browser_open", {"url": site.base + "/item/8"})
    pids = chrome_pids()
    assert pids
    for pid in pids:
        os.kill(pid, signal.SIGKILL)
    await asyncio.sleep(1.0)
    obs = await sess.call("browser_get_page", {})
    assert obs.error_kind == ErrorKind.BROWSER_CRASHED, obs.error
    st = (await sess.call("browser_get_state", {})).data
    assert st["crashed"] and not st["running"]
    rep = await AgentLoop(sess, ListPlanner([call("browser_get_page")]), Budget(max_steps=2)).run("after crash")
    assert rep.tool_ok == 1 and rep.recoveries_succeeded == 1
    st = (await sess.call("browser_get_state", {})).data
    assert st["running"] and st["launches"] == 2 and st["url"].endswith("/item/8")


async def test_renderer_crash_detected(fresh, site):
    sess, browser = fresh
    await sess.call("browser_open", {"url": site.base + "/"})
    cdp = await browser._context.new_cdp_session(browser._page)
    try:
        await asyncio.wait_for(cdp.send("Page.crash"), 3)
    except Exception:
        pass
    await asyncio.sleep(0.5)
    obs = await sess.call("browser_get_page", {})
    assert obs.error_kind == ErrorKind.BROWSER_CRASHED, obs.error
    r = await sess.call("browser_open", {"restore": True})
    assert r.ok and r.data["navigation"]["title"] == "Local Test Shop"


async def test_non_idempotent_action_not_repeated_after_crash(fresh, site):
    sess, browser = fresh
    n0 = len(site.posts)
    await sess.call("browser_open", {"url": site.base + "/form"})
    await browser._browser.close()  # simulate the browser going away before the click is delivered
    await asyncio.sleep(0.3)
    rep = await AgentLoop(sess, ListPlanner([call("browser_click", text="Send message")]), Budget(max_steps=2)).run("send")
    t = rep.trace[0]
    assert not t["ok"] and "NOT repeated" in (t["recovered"] or "")
    assert len(site.posts) == n0  # the form was not submitted by a blind retry


class TimeoutSession:
    """Wraps a session so that browser_click always times out (counts invocations)."""

    def __init__(self, inner):
        self.inner, self.tools, self.clicks = inner, inner.tools, 0

    def tool_specs(self):
        return self.inner.tool_specs()

    async def call(self, name, args=None, timeout_s=None):
        if name == "browser_click":
            self.clicks += 1
            return Observation(name, args or {}, False, error_kind=ErrorKind.ACTION_TIMEOUT, error="timed out")
        return await self.inner.call(name, args, timeout_s)

    async def reconnect(self):
        return await self.inner.reconnect()


async def test_click_timeout_never_blindly_retried(fresh, site):
    sess, _ = fresh
    await sess.call("browser_open", {"url": site.base + "/catalog"})
    ts = TimeoutSession(sess)
    rep = await AgentLoop(ts, ListPlanner([call("browser_click", text="Next page")]), Budget(max_steps=2, max_retries=3)).run("x")
    assert ts.clicks == 1 and rep.retries == 0 and rep.auto_reobserve == 1


# ---------------------------------------------------------------- MCP connection failure
def _server_children():
    out = []
    for c in psutil.Process().children(recursive=False):
        try:
            if "computer_use.server" in " ".join(c.cmdline()):
                out.append(c)
        except psutil.Error:
            pass
    return out


async def test_mcp_server_killed_then_reconnected(site):
    env = {"CU_HEADLESS": "1", "CU_NAV_TIMEOUT_S": "5"}
    async with McpSession.stdio(env) as sess:
        loop = AgentLoop(sess, ListPlanner([call("browser_open", url=site.base + "/item/3"), finish("ok")]), Budget(max_steps=3))
        assert (await loop.run("open")).tool_ok == 1
        kids = _server_children()
        assert len(kids) == 1
        orphans = [c for c in kids[0].children(recursive=True)]
        assert orphans  # playwright driver + chrome
        kids[0].send_signal(signal.SIGKILL)
        await asyncio.sleep(0.5)
        loop.planner = ListPlanner([call("browser_get_page")])
        rep = await loop.run("after server death")
        assert rep.reconnects == 1 and rep.tool_ok == 1, rep.trace
        assert rep.recoveries_attempted == 1 and rep.recoveries_succeeded == 1  # one incident
        st = (await sess.call("browser_get_state", {})).data
        assert st["url"].endswith("/item/3")  # the loop remembered the URL across the respawn
    # Chrome / driver processes of the killed server must not survive it
    gone, alive = psutil.wait_procs(orphans, timeout=10)
    for c in alive:  # clean up our own leftovers before failing
        c.kill()
    assert not alive, [c.pid for c in alive]


async def test_mcp_server_unavailable_reported(site):
    bad = McpSession(lambda: StdioServerParameters(command=sys.executable, args=["-c", "import sys; sys.exit(3)"]))
    with pytest.raises(BaseException):
        await asyncio.wait_for(bad.connect(), 20)
    obs = await bad.call("browser_get_state", {})
    assert obs.error_kind == ErrorKind.MCP_CONNECTION


# ---------------------------------------------------------------- invalid model arguments / repeated failures
async def test_invalid_model_arguments_rejected_and_budgeted(fresh, site):
    sess, _ = fresh
    bad = [
        Decision("call", tool="browser_click", args={"ref": 5}),
        Decision("call", tool="browser_navigate", args={"link": "x"}),
        Decision("call", tool="rm_rf", args={}),
        Decision("call", tool="browser_scroll", args={"amount": 1}),
    ]
    p = ListPlanner(bad)
    rep = await AgentLoop(sess, p, Budget(max_steps=10, max_invalid=3)).run("bad args")
    assert rep.stop_reason == "invalid_decisions" and rep.invalid_decisions == 3 and rep.tool_calls == 0


async def test_invalid_then_valid_resets_counter(fresh, site):
    sess, _ = fresh
    items = [Decision("call", tool="browser_click", args={"ref": 5}), call("browser_open", url=site.base + "/"),
             Decision("call", tool="browser_click", args={"ref": 5}), finish("ok")]
    rep = await AgentLoop(sess, ListPlanner(items), Budget(max_steps=10, max_invalid=2)).run("x")
    assert rep.stop_reason == "finished" and rep.invalid_decisions == 2


async def test_repeated_identical_failures_blocked(fresh, site):
    sess, _ = fresh
    await sess.call("browser_open", {"url": site.base + "/"})
    rep = await AgentLoop(sess, ListPlanner([call("browser_click", selector="#nope")] * 8), Budget(max_steps=20)).run("x")
    assert rep.tool_failed == 2 and rep.blocked_repeats == 3 and rep.stop_reason == "repeated_failures"


async def test_failure_and_step_budgets(fresh, site):
    sess, _ = fresh
    await sess.call("browser_open", {"url": site.base + "/"})
    items = [call("browser_click", selector=f"#nope{i}") for i in range(10)]
    rep = await AgentLoop(sess, ListPlanner(items), Budget(max_steps=20, max_failures=4)).run("x")
    assert rep.stop_reason == "failure_budget" and rep.tool_failed == 4
    rep = await AgentLoop(sess, ListPlanner([call("browser_get_state")] * 10), Budget(max_steps=3)).run("x")
    assert rep.stop_reason == "step_budget" and rep.steps == 3


async def test_approval_required_is_skipped_not_retried(fresh, site):
    sess, _ = fresh
    rep = await AgentLoop(sess, ListPlanner([call("browser_navigate", url="https://unlisted.test/"), finish("skipped", False)]),
                          Budget(max_steps=5)).run("x")
    assert rep.retries == 0 and len(rep.skipped_needs_approval) == 1
    assert rep.skipped_needs_approval[0]["kind"] == "approval_required"
