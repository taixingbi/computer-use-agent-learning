"""Navigation, reading, click/type, extraction, scroll, screenshots against the local site."""

import base64

import pytest

from computer_use.errors import ErrorKind

pytestmark = pytest.mark.asyncio(loop_scope="module")


def ref_named(page, name):
    return next(e["ref"] for e in page["elements"] if e["name"] == name)


async def test_open_reuses_session(server, site):
    sess, _ = server
    a = await sess.call("browser_open", {"url": site.base + "/"})
    b = await sess.call("browser_open", {})
    assert a.ok and b.ok
    assert b.data["reused_session"] is True and b.data["launches"] == a.data["launches"]


async def test_navigate_returns_final_url_status_title(server, site):
    sess, _ = server
    obs = await sess.call("browser_navigate", {"url": site.base + "/item/4"})
    assert obs.ok
    assert obs.data["url"].endswith("/item/4") and obs.data["status"] == 200
    assert obs.data["title"] == "Pocket Stove - details"


async def test_navigate_404_is_not_an_error(server, site):
    sess, _ = server
    obs = await sess.call("browser_navigate", {"url": site.base + "/item/999"})
    assert obs.ok and obs.data["status"] == 404


async def test_get_page_lists_elements_and_text(server, site):
    sess, _ = server
    await sess.call("browser_navigate", {"url": site.base + "/catalog"})
    obs = await sess.call("browser_get_page", {})
    p = obs.data
    assert p["title"] == "Catalog - page 1"
    names = [e["name"] for e in p["elements"]]
    assert "Next page" in names and "Ridge Tent 2P" in names
    assert all(e["ref"].startswith("e") for e in p["elements"])
    assert "Ridge Tent 2P" in p["text"] and "$189.00" in p["text"]
    assert p["untrusted_note"]
    assert {"level": 1, "text": "Catalog"} in p["headings"]


async def test_get_page_scope_and_truncation(server, site):
    sess, _ = server
    await sess.call("browser_navigate", {"url": site.base + "/item/11"})
    obs = await sess.call("browser_get_page", {"scope": "#product"})
    assert obs.ok and "TL-X2-600" in obs.data["text"] and "Catalog" not in obs.data["text"]
    obs = await sess.call("browser_get_page", {"scope": "#nope"})
    assert obs.error_kind == ErrorKind.ELEMENT_NOT_FOUND
    await sess.call("browser_navigate", {"url": site.base + "/long"})
    obs = await sess.call("browser_get_page", {"max_chars": 500})
    assert obs.data["text_truncated"] and len(obs.data["text"]) <= 500


async def test_click_by_ref_text_and_selector(server, site):
    sess, _ = server
    await sess.call("browser_navigate", {"url": site.base + "/catalog"})
    page = (await sess.call("browser_get_page", {})).data
    obs = await sess.call("browser_click", {"ref": ref_named(page, "Next page")})
    assert obs.ok and obs.data["navigated"] and "page=2" in obs.data["url"]
    obs = await sess.call("browser_click", {"text": "Trail Lantern X2"})
    assert obs.ok and obs.data["url"].endswith("/item/11")
    obs = await sess.call("browser_click", {"selector": "nav a[href='/catalog']"})
    assert obs.ok and obs.data["title"] == "Catalog - page 1"


async def test_click_non_navigating_button(server, site):
    sess, _ = server
    await sess.call("browser_navigate", {"url": site.base + "/item/2"})
    obs = await sess.call("browser_click", {"selector": "#add"})
    assert obs.ok and obs.data["navigated"] is False


async def test_type_and_submit_local_search(server, site):
    sess, _ = server
    await sess.call("browser_navigate", {"url": site.base + "/search"})
    page = (await sess.call("browser_get_page", {})).data
    box = next(e for e in page["elements"] if e.get("field") == "q")
    obs = await sess.call("browser_type", {"text": "lantern", "ref": box["ref"], "submit": True})
    assert obs.ok and obs.data["navigated"] and "q=lantern" in obs.data["url"]
    res = (await sess.call("browser_get_page", {"scope": "#results"})).data
    assert "Lantern brightness explained" in res["text"]


async def test_type_append_vs_replace(server, site):
    sess, _ = server
    await sess.call("browser_navigate", {"url": site.base + "/search"})
    await sess.call("browser_type", {"text": "abc", "selector": "input[name=q]"})
    await sess.call("browser_type", {"text": "def", "selector": "input[name=q]", "clear": False})
    page = (await sess.call("browser_get_page", {})).data
    assert next(e for e in page["elements"] if e.get("field") == "q")["value"] == "abcdef"


async def test_type_into_non_field_is_classified(server, site):
    sess, _ = server
    await sess.call("browser_navigate", {"url": site.base + "/"})
    obs = await sess.call("browser_type", {"text": "x", "selector": "h1"})
    assert obs.error_kind == ErrorKind.ELEMENT_NOT_INTERACTABLE, obs.error


async def test_local_form_submit_allowed(server, site):
    sess, _ = server
    await sess.call("browser_navigate", {"url": site.base + "/form"})
    await sess.call("browser_type", {"text": "Test", "selector": "input[name=name]"})
    await sess.call("browser_type", {"text": "Hello", "selector": "textarea"})
    n = len(site.posts)
    obs = await sess.call("browser_click", {"text": "Send message"})
    assert obs.ok and obs.data["title"] == "Thanks"
    assert len(site.posts) == n + 1 and site.posts[-1] == ["message", "name"]


async def test_scroll(server, site):
    sess, _ = server
    await sess.call("browser_navigate", {"url": site.base + "/long"})
    a = await sess.call("browser_scroll", {"direction": "down", "amount": 800})
    assert a.ok and a.data["scroll_y"] >= 700 and not a.data["at_bottom"]
    b = await sess.call("browser_scroll", {"direction": "bottom"})
    assert b.data["at_bottom"]
    c = await sess.call("browser_scroll", {"direction": "top"})
    assert c.data["at_top"]
    page = (await sess.call("browser_get_page", {})).data
    bottom = next(e for e in page["elements"] if e["name"] == "Bottom link")
    assert bottom.get("offscreen")
    d = await sess.call("browser_scroll", {"ref": bottom["ref"]})
    assert d.ok and d.data["scroll_y"] > 1000


async def test_screenshot_inline_jpeg_and_png(server, site):
    sess, _ = server
    await sess.call("browser_navigate", {"url": site.base + "/item/11"})
    r = await sess.client.call_tool("browser_screenshot", {})
    assert not r.is_error
    img = next(c for c in r.content if c.type == "image")
    raw = base64.b64decode(img.data)
    assert raw[:3] == b"\xff\xd8\xff" and img.mime_type == "image/jpeg"
    assert r.structured_content["bytes"] == len(raw) and r.structured_content["saved_path"] is None
    r = await sess.client.call_tool("browser_screenshot", {"format": "png", "inline": False})
    assert all(c.type != "image" for c in r.content)
    assert r.structured_content["format"] == "png"


async def test_popup_becomes_active_tab(server, site):
    sess, _ = server
    await sess.call("browser_navigate", {"url": site.base + "/popup"})
    await sess.call("browser_click", {"text": "Open item in new tab"})
    st = await sess.call("browser_get_state", {})
    assert st.data["tabs"] >= 2 and st.data["url"].endswith("/item/11")


async def test_dialog_is_dismissed(server, site):
    sess, _ = server
    await sess.call("browser_navigate", {"url": site.base + "/dialog"})
    before = (await sess.call("browser_get_state", {})).data["dialogs_dismissed"]
    obs = await sess.call("browser_click", {"text": "Ask"})
    assert obs.ok
    page = (await sess.call("browser_get_page", {})).data
    assert "cancelled" in page["text"]
    assert (await sess.call("browser_get_state", {})).data["dialogs_dismissed"] == before + 1


async def test_state_reports_session(server):
    sess, _ = server
    st = (await sess.call("browser_get_state", {})).data
    assert st["running"] and not st["crashed"] and st["isolated_profile"]
    assert st["browser_version"] and st["chrome_pids"]
    assert set(st["permissions"]) >= {"screen_recording", "accessibility"}
