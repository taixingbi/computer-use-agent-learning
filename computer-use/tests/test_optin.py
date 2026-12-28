"""Opt-in tests that use real external resources. Skipped unless enabled:

  CU_RUN_LLM=1      LM Studio with qwen/qwen3-vl-8b loaded (CU_LLM_MODEL to override)
  CU_RUN_LIVE=1     https://example.com over the internet
  CU_RUN_DESKTOP=1  brings Finder to the front (harmless, but visible)
"""

import os

import pytest

from computer_use.agent.mcp_client import McpSession
from computer_use.agent.planner import LMStudioPlanner
from computer_use.demo import make_case, run_case

pytestmark = pytest.mark.asyncio(loop_scope="module")
MODEL = os.environ.get("CU_LLM_MODEL", "qwen/qwen3-vl-8b")


@pytest.mark.llm
@pytest.mark.parametrize("name", ["w1", "w3"])
async def test_llm_drives_workflow(site, name):
    ok, why = await LMStudioPlanner(model=MODEL).available()
    if not ok:
        pytest.skip(why)
    async with McpSession.stdio({"CU_HEADLESS": "1"}) as sess:
        out = await run_case(make_case(name, site.base), sess, "llm", MODEL)
        await sess.call("browser_close", {})
    # A single LLM run can fail; the benchmark reports rates. Here: the integration works end-to-end.
    assert out["tool_calls"] >= 1 and out["tool_ok"] >= 1
    assert out["stop_reason"] in {"finished", "planner_gave_up", "step_budget", "invalid_decisions"}


@pytest.mark.live
async def test_live_example_com():
    async with McpSession.stdio({"CU_HEADLESS": "1"}) as sess:
        out = await run_case(make_case("w1", "", live=True), sess)
        await sess.call("browser_close", {})
    assert out["verified_success"], out
    assert "Example Domain" in out["answer"]


@pytest.mark.live
async def test_live_unlisted_host_needs_approval():
    async with McpSession.stdio({"CU_HEADLESS": "1"}) as sess:
        await sess.call("browser_open", {})
        obs = await sess.call("browser_navigate", {"url": "https://www.google.com/"})
        await sess.call("browser_close", {})
    assert obs.error_kind.value == "approval_required"


@pytest.mark.desktop
async def test_focus_finder(server):
    sess, _ = server
    obs = await sess.call("computer_focus_window", {"app": "Finder"})
    assert obs.ok, obs.error
    assert obs.data["activation_requested"]
