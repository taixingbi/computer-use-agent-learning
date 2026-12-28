import pytest

from computer_use.errors import ErrorKind

pytestmark = pytest.mark.asyncio(loop_scope="module")

EXPECTED = {
    "browser_open", "browser_navigate", "browser_get_page", "browser_click", "browser_type", "browser_scroll",
    "browser_screenshot", "browser_get_state", "browser_close", "computer_list_windows", "computer_focus_window",
}


async def test_tool_set_is_exact_and_has_no_shell(server):
    sess, _ = server
    names = {t.name for t in sess.tools}
    assert names == EXPECTED
    for t in sess.tools:
        blob = (t.name + " " + (t.description or "")).lower()
        assert not any(w in t.name for w in ("shell", "exec", "run", "terminal", "file", "process"))
        assert "shell" not in blob


async def test_every_tool_has_input_and_output_schema(server):
    sess, _ = server
    for t in sess.tools:
        assert t.input_schema["type"] == "object", t.name
        assert t.output_schema is not None and t.output_schema.get("type") == "object", t.name
        assert t.annotations is not None, t.name


async def test_schema_constraints_published(server):
    sess, _ = server
    by = {t.name: t for t in sess.tools}
    nav = by["browser_navigate"].input_schema
    assert nav["required"] == ["url"]
    assert nav["properties"]["url"]["maxLength"] == 2048
    assert set(nav["properties"]["wait_until"]["enum"]) == {"load", "domcontentloaded", "networkidle"}
    typ = by["browser_type"].input_schema["properties"]
    assert typ["text"]["maxLength"] == 2000
    ref = by["browser_click"].input_schema["properties"]["ref"]
    assert "pattern" in str(ref)
    scroll = by["browser_scroll"].input_schema["properties"]["amount"]
    assert scroll["minimum"] == 50 and scroll["maximum"] == 5000


async def test_idempotency_annotations(server):
    sess, _ = server
    idem = {t.name: t.annotations.idempotent_hint for t in sess.tools}
    assert idem["browser_navigate"] and idem["browser_get_page"] and idem["browser_screenshot"]
    assert not idem["browser_click"] and not idem["browser_type"]


@pytest.mark.parametrize("tool,args", [
    ("browser_navigate", {}),
    ("browser_navigate", {"url": ""}),
    ("browser_navigate", {"url": "http://x/" + "a" * 3000}),
    ("browser_navigate", {"url": "http://127.0.0.1/", "wait_until": "forever"}),
    ("browser_click", {"ref": "button"}),
    ("browser_click", {"ref": "e1; drop"}),
    ("browser_type", {"text": "x" * 2001, "ref": "e1"}),
    ("browser_scroll", {"amount": 10}),
    ("browser_screenshot", {"quality": 500}),
    ("computer_focus_window", {"pid": -5}),
])
async def test_invalid_arguments_rejected_before_execution(server, tool, args):
    sess, _ = server
    obs = await sess.call(tool, args)
    assert not obs.ok
    assert obs.error_kind == ErrorKind.INVALID_ARGUMENTS, obs.error


async def test_unknown_tool_is_an_error(server):
    sess, _ = server
    obs = await sess.call("run_shell", {"cmd": "ls"})
    assert not obs.ok


async def test_structured_results_validate(server, site):
    sess, _ = server
    obs = await sess.call("browser_open", {"url": site.base + "/"})
    assert obs.ok, obs.error
    assert set(obs.data) >= {"reused_session", "launches", "url", "headless", "navigation"}
    assert obs.data["navigation"]["title"] == "Local Test Shop"
