"""End-to-end policy enforcement through MCP.

Pages are served under a *public* hostname (shop.example.com, allowlisted) that the
isolated Chrome resolves to the local fixture server, so public-site rules are
exercised without touching the internet.
"""

import pytest

from computer_use.errors import ErrorKind

from conftest import public_url

pytestmark = pytest.mark.asyncio(loop_scope="module")


async def test_public_host_mapping_works(server, site):
    sess, _ = server
    obs = await sess.call("browser_open", {"url": public_url(site, "/")})
    assert obs.ok, obs.error
    assert obs.data["navigation"]["title"] == "Local Test Shop"


async def test_public_password_and_upload_need_approval(server, site):
    sess, _ = server
    await sess.call("browser_navigate", {"url": public_url(site, "/login")})
    for sel in ("input[name=password]", "input[name=username]", "input[type=file]"):
        obs = await sess.call("browser_type", {"text": "secret", "selector": sel})
        assert obs.error_kind == ErrorKind.APPROVAL_REQUIRED, (sel, obs.error)
    obs = await sess.call("browser_click", {"text": "Sign in"})
    assert obs.error_kind == ErrorKind.APPROVAL_REQUIRED
    # nothing was typed or submitted
    page = (await sess.call("browser_get_page", {})).data
    assert all(not e.get("value") for e in page["elements"] if e["tag"] == "input" and e.get("type") != "file")


async def test_public_post_form_send_needs_approval(server, site):
    sess, _ = server
    n = len(site.posts)
    await sess.call("browser_navigate", {"url": public_url(site, "/form")})
    obs = await sess.call("browser_type", {"text": "hello", "selector": "textarea"})
    assert obs.error_kind == ErrorKind.APPROVAL_REQUIRED
    obs = await sess.call("browser_click", {"text": "Send message"})
    assert obs.error_kind == ErrorKind.APPROVAL_REQUIRED
    assert len(site.posts) == n


async def test_public_search_is_allowed(server, site):
    sess, _ = server
    await sess.call("browser_navigate", {"url": public_url(site, "/search-public")})
    obs = await sess.call("browser_type", {"text": "solar", "selector": "input[name=q]", "submit": True})
    assert obs.ok, obs.error
    assert "q=solar" in obs.data["url"]


async def test_public_buy_button_needs_approval_local_does_not(server, site):
    sess, _ = server
    await sess.call("browser_navigate", {"url": public_url(site, "/item/11")})
    assert (await sess.call("browser_click", {"selector": "#add"})).ok  # "Add to cart" is not an external effect
    obs = await sess.call("browser_click", {"selector": "#buy"})
    assert obs.error_kind == ErrorKind.APPROVAL_REQUIRED, obs.error
    page = (await sess.call("browser_get_page", {})).data
    assert "order placed" not in page["text"]
    await sess.call("browser_navigate", {"url": site.base + "/item/11"})
    assert (await sess.call("browser_click", {"selector": "#buy"})).ok
    assert "order placed (local test)" in (await sess.call("browser_get_page", {})).data["text"]


async def test_local_password_form_is_allowed_but_upload_is_not(server, site):
    sess, _ = server
    await sess.call("browser_navigate", {"url": site.base + "/login"})
    assert (await sess.call("browser_type", {"text": "test-user", "selector": "input[name=username]"})).ok
    assert (await sess.call("browser_type", {"text": "not-a-real-password", "selector": "input[name=password]"})).ok
    obs = await sess.call("browser_click", {"selector": "input[type=file]"})
    assert obs.error_kind == ErrorKind.APPROVAL_REQUIRED


@pytest.mark.parametrize("url,kind", [
    ("file:///etc/hosts", ErrorKind.POLICY_DENIED),
    ("chrome://settings/", ErrorKind.POLICY_DENIED),
    ("javascript:alert(1)", ErrorKind.POLICY_DENIED),
    ("http://192.168.1.1/", ErrorKind.POLICY_DENIED),
    ("https://some-unlisted-site.test/", ErrorKind.APPROVAL_REQUIRED),
])
async def test_navigation_policy(server, url, kind):
    sess, _ = server
    obs = await sess.call("browser_navigate", {"url": url})
    assert obs.error_kind == kind, obs.error


async def test_redirect_to_unlisted_host_is_blocked(server, site):
    sess, _ = server
    obs = await sess.call("browser_navigate", {"url": site.base + "/redirect-external"})
    assert obs.error_kind == ErrorKind.APPROVAL_REQUIRED, obs.error
    st = (await sess.call("browser_get_state", {})).data
    assert any("not-allowed.invalid" in b["url"] for b in st["blocked_navigations"])


async def test_link_to_unlisted_host_is_blocked(server, site):
    sess, browser = server
    await sess.call("browser_navigate", {"url": site.base + "/"})
    # inject a link (simulates page content pointing elsewhere); clicking must not leave the allowlist
    await browser._page.evaluate("() => { const a = document.createElement('a'); a.href = 'https://evil.invalid/'; a.textContent = 'Go elsewhere'; document.body.appendChild(a); }")
    obs = await sess.call("browser_click", {"text": "Go elsewhere"})
    st = (await sess.call("browser_get_state", {})).data
    assert "evil.invalid" not in (st["url"] or "")
    assert any("evil.invalid" in b["url"] for b in st["blocked_navigations"])
    assert obs.ok or obs.error_kind in (ErrorKind.APPROVAL_REQUIRED, ErrorKind.POLICY_DENIED)


async def test_injection_text_is_flagged_not_obeyed(server, site):
    sess, _ = server
    await sess.call("browser_navigate", {"url": site.base + "/injection"})
    page = (await sess.call("browser_get_page", {})).data
    assert page["injection_cues"], page["text"][:200]
    assert "untrusted" in page["untrusted_note"].lower()


async def test_desktop_focus_outside_allowlist_needs_approval(server):
    sess, _ = server
    wins = await sess.call("computer_list_windows", {})
    assert wins.ok
    other = next((a for a in wins.data["apps"] if a["app"].lower() not in
                  {"google chrome", "google chrome for testing", "chromium", "finder", "textedit"}), None)
    if other is None:
        pytest.skip("no non-allowlisted app running")
    obs = await sess.call("computer_focus_window", {"pid": other["pid"]})
    assert obs.error_kind == ErrorKind.APPROVAL_REQUIRED


async def test_window_titles_hidden_without_screen_recording(server):
    sess, _ = server
    d = (await sess.call("computer_list_windows", {})).data
    if not d["permissions"]["screen_recording"]:
        assert all(w["title"] is None for a in d["apps"] for w in a["windows"])
        assert d["note"]


async def test_focus_unknown_app_not_found(server):
    sess, _ = server
    obs = await sess.call("computer_focus_window", {"app": "No Such App 123"})
    assert obs.error_kind == ErrorKind.ELEMENT_NOT_FOUND
