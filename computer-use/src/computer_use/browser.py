"""Playwright controller for one isolated Chrome session.

Isolation: Chrome is launched by Playwright with its own throw-away profile
(``chromium.launch`` + ``new_context``), never with ``--user-data-dir`` pointing at
the user's Chrome profile, so no cookies, logins or extensions are visible.
Downloads are disabled, JS dialogs are dismissed, and every main-frame navigation
(typed, clicked, redirected or opened as a popup) is checked against the URL policy
at the network layer.

Element references: ``snapshot()`` stamps visible interactive elements with
``data-cu-ref="e<n>"``. A ref stays the same while its element exists and numbers
are never reused within a session, so an old ref can never silently point at a
different element: if its element was removed or replaced (re-render, navigation)
it is reported as ``stale_element`` and the agent re-reads the page.
"""

from __future__ import annotations

import asyncio
import base64
import os
import time
from urllib.parse import urljoin
from dataclasses import dataclass, field
from typing import Any

import psutil
from playwright.async_api import Error as PWError
from playwright.async_api import TimeoutError as PWTimeout
from playwright.async_api import async_playwright

from . import safety
from .config import Config
from .errors import ErrorKind, ToolError

INTERACTIVE = (
    "a[href],button,input,select,textarea,summary,[role=button],[role=link],[role=checkbox],"
    "[role=tab],[role=menuitem],[role=searchbox],[role=option],[contenteditable=true]"
)

FORBIDDEN_ARGS = {"--user-data-dir", "--profile-directory", "--remote-debugging-port", "--remote-debugging-address",
                  "--remote-debugging-pipe", "--load-extension", "--disable-web-security"}

SNAPSHOT_JS = r"""
(args) => {
  const {maxEl, scope, maxChars} = args;
  let next = args.base;
  const root = scope ? document.querySelector(scope) : (document.body || document.documentElement);
  if (!root) return {scope_found: false};
  const clean = s => (s || '').replace(/\s+/g, ' ').trim();
  const out = [];
  let total = 0;
  for (const el of root.querySelectorAll(args.sel)) {
    if (el.type === 'hidden') continue;
    const r = el.getBoundingClientRect();
    const cs = getComputedStyle(el);
    if (r.width <= 0 || r.height <= 0 || cs.visibility === 'hidden' || cs.display === 'none') continue;
    total++;
    if (out.length >= maxEl) continue;
    // Refs are stable while an element exists and never reused in a session.
    let ref = el.getAttribute('data-cu-ref');
    if (!ref) { next++; ref = 'e' + next; el.setAttribute('data-cu-ref', ref); }
    const tag = el.tagName.toLowerCase();
    let name = clean(el.getAttribute('aria-label')) || clean(el.innerText) || clean(el.value) ||
               clean(el.getAttribute('placeholder')) || clean(el.getAttribute('title')) || clean(el.getAttribute('alt'));
    if (!name && el.labels && el.labels.length) name = clean(el.labels[0].innerText);
    const item = {ref, tag, name: name.slice(0, 120)};
    const role = el.getAttribute('role'); if (role) item.role = role;
    if (el.type && tag === 'input') item.type = el.type;
    if (el.name) item.field = el.name;
    if (tag === 'a') item.href = el.href;
    if (el.disabled) item.disabled = true;
    if (tag === 'input' || tag === 'textarea') item.value = clean(el.value).slice(0, 80);
    if (tag === 'select') item.options = Array.from(el.options).slice(0, 20).map(o => clean(o.text));
    const inView = r.bottom > 0 && r.top < innerHeight;
    if (!inView) item.offscreen = true;
    out.push(item);
  }
  const headings = Array.from(root.querySelectorAll('h1,h2,h3')).slice(0, 30)
      .map(h => ({level: +h.tagName[1], text: clean(h.innerText).slice(0, 120)}));
  const text = (root.innerText || '').replace(/\n{3,}/g, '\n\n').trim();
  return {scope_found: true, next, elements: out, total_interactive: total, headings,
          text: text.slice(0, maxChars), text_chars: text.length,
          scroll_y: Math.round(scrollY), scroll_height: document.documentElement.scrollHeight,
          viewport_height: innerHeight};
}
"""

FACTS_JS = r"""
(el) => {
  const clean = s => (s || '').replace(/\s+/g, ' ').trim();
  const form = el.form || el.closest('form');
  return {
    tag: el.tagName.toLowerCase(), type: (el.getAttribute('type') || (el.tagName === 'BUTTON' ? 'submit' : '')).toLowerCase(),
    role: (el.getAttribute('role') || '').toLowerCase(), name: el.getAttribute('name') || '', id: el.id || '',
    autocomplete: el.getAttribute('autocomplete') || '',
    label: (clean(el.getAttribute('aria-label')) || clean(el.innerText) || clean(el.value) || clean(el.getAttribute('placeholder')) || clean(el.getAttribute('title'))).slice(0, 120),
    in_form: !!form, form_method: form ? (form.getAttribute('method') || 'get').toLowerCase() : ''
  };
}
"""


@dataclass
class SessionState:
    gen: int = 0  # snapshot count
    issued: int = 0  # highest ref number issued in this session
    nav_count: int = 0  # main-frame navigations
    snapshot_nav: int = -1  # nav_count at snapshot time
    last_url: str = ""
    last_error: dict | None = None
    blocked: list = field(default_factory=list)
    dialogs: int = 0
    started_at: float = 0.0
    crashed: bool = False
    crash_reason: str = ""
    launches: int = 0


class BrowserController:
    def __init__(self, cfg: Config):
        self.cfg = cfg
        self._pw = None
        self._browser = None
        self._context = None
        self._page = None
        self._lock = asyncio.Lock()
        self.state = SessionState()

    # ------------------------------------------------------------------ lifecycle
    @property
    def running(self) -> bool:
        return self._browser is not None and self._browser.is_connected() and not self.state.crashed

    async def open(self, url: str | None = None, restore: bool = False) -> dict:
        async with self._lock:
            reused = self.running and self._page is not None and not self._page.is_closed()
            if not reused:
                await self._teardown()
                await self._launch()
            target = url or (self.state.last_url if restore and self.state.last_url else None)
            nav = None
            if target:
                nav = await self._goto(target, "load")
            out = {"reused_session": reused, "launches": self.state.launches, **self._brief()}
            if nav:
                out["navigation"] = nav
            return out

    async def _launch(self) -> None:
        bad = [a for a in self.cfg.chrome_args if a.split("=")[0] in FORBIDDEN_ARGS]
        if bad:
            raise ToolError(ErrorKind.POLICY_DENIED, f"Chrome flags {bad} are not allowed (profile isolation / remote control).")
        try:
            self._pw = await async_playwright().start()
            launch_kw: dict[str, Any] = {"headless": self.cfg.headless, "args": ["--no-first-run", "--no-default-browser-check", *self.cfg.chrome_args]}
            if self.cfg.channel:
                launch_kw["channel"] = self.cfg.channel
            self._browser = await self._pw.chromium.launch(**launch_kw)
        except PWError as e:
            await self._teardown()
            raise ToolError(
                ErrorKind.BROWSER_NOT_RUNNING,
                f"Could not launch Chrome ({self.cfg.channel or 'bundled chromium'}): {str(e).splitlines()[0][:200]}",
                hint="Install Google Chrome, or set CU_CHROME_CHANNEL='' after 'playwright install chromium'.",
            ) from None
        self._context = await self._browser.new_context(
            viewport={"width": 1280, "height": 800}, accept_downloads=False, java_script_enabled=True
        )
        self._context.set_default_timeout(self.cfg.action_timeout_s * 1000)
        self._context.set_default_navigation_timeout(self.cfg.nav_timeout_s * 1000)
        await self._context.route("**/*", self._route)
        self._context.on("page", self._on_new_page)
        self._browser.on("disconnected", lambda *_: self._mark_crash("browser process disconnected"))
        self.state = SessionState(started_at=time.time(), launches=self.state.launches + 1, last_url=self.state.last_url)
        self._page = await self._context.new_page()
        self._wire_page(self._page)

    def _wire_page(self, page) -> None:
        page.on("crash", lambda *_: self._mark_crash("page renderer crashed"))
        page.on("dialog", self._on_dialog)
        page.on("framenavigated", self._on_nav)

    def _on_new_page(self, page) -> None:  # popups / target=_blank
        self._wire_page(page)
        self._page = page

    def _on_nav(self, frame) -> None:
        if frame.parent_frame is None:
            self.state.nav_count += 1

    async def _on_dialog(self, dialog) -> None:
        self.state.dialogs += 1
        try:
            await dialog.dismiss()
        except PWError:
            pass

    def _mark_crash(self, reason: str) -> None:
        if self._browser is not None:
            self.state.crashed = True
            self.state.crash_reason = reason

    async def _route(self, route, request) -> None:
        if request.is_navigation_request() and _is_main_frame(request):
            v = safety.check_url(request.url, self.cfg)
            if not v.allowed:
                self._block(request.url, v.reason)
                await route.abort("blockedbyclient")
                return
            # Playwright routes do not see redirect hops, so fetch main-frame documents
            # without following redirects and check each Location before the browser does.
            try:
                resp = await route.fetch(max_redirects=0, timeout=self.cfg.nav_timeout_s * 1000)
            except PWError:
                await route.continue_()  # let the browser report the network error itself
                return
            if 300 <= resp.status < 400:
                loc = resp.headers.get("location", "")
                target = urljoin(request.url, loc) if loc else ""
                tv = safety.check_url(target, self.cfg) if target else None
                if tv is not None and not tv.allowed:
                    self._block(target, "redirect: " + tv.reason)
                    await route.abort("blockedbyclient")
                    return
            await route.fulfill(response=resp)
            return
        elif not request.url.startswith(("http://", "https://", "data:", "blob:")):
            await route.abort("blockedbyclient")
            return
        await route.continue_()

    def _block(self, url: str, reason: str) -> None:
        self.state.blocked.append({"url": url[:200], "reason": reason, "t": round(time.time(), 3)})

    async def close(self) -> dict:
        async with self._lock:
            was = self._browser is not None
            await self._teardown()
            return {"closed": was}

    async def _teardown(self) -> None:
        for obj, meth in ((self._context, "close"), (self._browser, "close"), (self._pw, "stop")):
            if obj is not None:
                try:
                    await asyncio.wait_for(getattr(obj, meth)(), 10)
                except Exception:
                    pass
        self._pw = self._browser = self._context = self._page = None

    def _require(self):
        if self._browser is None:
            raise ToolError(ErrorKind.BROWSER_NOT_RUNNING, "The browser is not running.", hint="Call browser_open first.")
        if self.state.crashed or not self._browser.is_connected():
            raise ToolError(
                ErrorKind.BROWSER_CRASHED,
                f"The browser session ended unexpectedly ({self.state.crash_reason or 'disconnected'}).",
                hint="Call browser_open with restore=true to relaunch and return to the last URL.",
            )
        if self._page is None or self._page.is_closed():
            pages = [p for p in self._context.pages if not p.is_closed()]
            if not pages:
                raise ToolError(ErrorKind.BROWSER_CRASHED, "No open tab is left.", hint="Call browser_open with restore=true.")
            self._page = pages[-1]
        return self._page

    def _brief(self) -> dict:
        p = self._page
        return {"url": p.url if p and not p.is_closed() else "", "headless": self.cfg.headless}

    # ------------------------------------------------------------------ helpers
    def _map_error(self, e: Exception, what: str) -> ToolError:
        msg = str(e).splitlines()[0][:240] if str(e) else e.__class__.__name__
        if isinstance(e, ToolError):
            return e
        if isinstance(e, PWTimeout):
            kind = ErrorKind.NAVIGATION_TIMEOUT if what == "navigate" else ErrorKind.ACTION_TIMEOUT
            return ToolError(kind, f"{what} timed out: {msg}")
        if "ERR_BLOCKED_BY_CLIENT" in msg:
            last = self.state.blocked[-1] if self.state.blocked else {}
            reason = last.get("reason", "blocked by policy")
            kind = ErrorKind.APPROVAL_REQUIRED if reason.endswith("host is not on the allowlist") else ErrorKind.POLICY_DENIED
            return ToolError(kind, f"Navigation blocked: {reason} ({last.get('url', '')}).")
        if "has been closed" in msg or "Target closed" in msg or "crash" in msg.lower():
            self._mark_crash(msg)
            return ToolError(ErrorKind.BROWSER_CRASHED, f"{what} failed because the browser closed: {msg}",
                             hint="Call browser_open with restore=true.")
        if "interrupted by another navigation" in msg:
            return ToolError(ErrorKind.NAVIGATION_FAILED, f"Navigation was interrupted by another navigation: {msg}")
        if what == "navigate" and "net::" in msg:
            return ToolError(ErrorKind.NAVIGATION_FAILED, f"Navigation failed: {msg}")
        return ToolError(ErrorKind.INTERNAL, f"{what} failed: {msg}")

    async def _goto(self, url: str, wait_until: str) -> dict:
        safety.require_url(url, self.cfg)
        page = self._require()
        t0 = time.perf_counter()
        resp = None
        for attempt in range(2):
            try:
                resp = await page.goto(url, wait_until=wait_until, timeout=self.cfg.nav_timeout_s * 1000)
                break
            except Exception as e:
                if attempt == 0 and "interrupted by another navigation" in str(e):
                    await asyncio.sleep(0.2)  # a previous error page was still committing; goto is idempotent
                    continue
                err = self._map_error(e, "navigate")
                self.state.last_error = err.to_dict()
                if err.kind == ErrorKind.NAVIGATION_TIMEOUT:
                    await self._stop_loading(page)
                raise err from None
        await self._check_landing(page)
        self.state.last_url = page.url
        return {
            "url": page.url,
            "status": resp.status if resp else None,
            "title": await page.title(),
            "elapsed_ms": round((time.perf_counter() - t0) * 1000, 1),
        }

    async def _stop_loading(self, page) -> None:
        """Cancel a navigation that timed out so the next one is not aborted by it."""
        try:
            cdp = await self._context.new_cdp_session(page)
            await asyncio.wait_for(cdp.send("Page.stopLoading"), 3)
            await cdp.detach()
        except Exception:
            pass

    async def _check_landing(self, page) -> None:
        """Defence in depth: if the tab somehow ended on a disallowed URL, leave it."""
        u = page.url
        if u.startswith("chrome-error://") or u == "about:blank":
            return
        v = safety.check_url(u, self.cfg)
        if not v.allowed:
            self._block(u, "landed: " + v.reason)
            try:
                await page.goto("about:blank")
            except PWError:
                pass
            raise ToolError(ErrorKind.POLICY_DENIED, f"The page ended on a disallowed URL ({v.reason}); it was closed.")

    async def _resolve(self, page, ref: str | None, selector: str | None, text: str | None):
        given = [x for x in (ref, selector, text) if x]
        if len(given) != 1:
            raise ToolError(ErrorKind.INVALID_ARGUMENTS, "Give exactly one of ref, selector or text.")
        if ref:
            ref = ref.strip()
            if not ref.startswith("e") or not ref[1:].isdigit():
                raise ToolError(ErrorKind.INVALID_ARGUMENTS, f"'{ref}' is not an element ref (expected e<number>).")
            if self.state.gen == 0:
                raise ToolError(ErrorKind.ELEMENT_NOT_FOUND, f"No element refs issued yet for '{ref}'.",
                                hint="Call browser_get_page to get element refs.")
            if int(ref[1:]) > self.state.issued or int(ref[1:]) < 1:
                raise ToolError(ErrorKind.ELEMENT_NOT_FOUND, f"Ref '{ref}' was never issued.",
                                hint="Use a ref from the latest browser_get_page result.")
            loc = page.locator(f'[data-cu-ref="{ref}"]')
            if await loc.count() == 0:
                raise ToolError(ErrorKind.STALE_ELEMENT, f"Ref '{ref}' is stale: that element is no longer on the page.",
                                hint="Call browser_get_page again and use the new refs.")
            return loc.first, ref
        if selector:
            try:
                loc = page.locator(selector)
                n = await loc.count()
            except PWError as e:
                raise ToolError(ErrorKind.INVALID_ARGUMENTS, f"Invalid selector: {str(e).splitlines()[0][:160]}") from None
        else:
            loc = page.get_by_text(text, exact=False)
            n = await loc.count()
            if n > 1:  # prefer interactive matches
                inter = page.locator(INTERACTIVE).filter(has_text=text)
                if await inter.count() >= 1:
                    loc, n = inter, await inter.count()
        if n == 0:
            raise ToolError(ErrorKind.ELEMENT_NOT_FOUND, f"No element matches {'selector' if selector else 'text'} '{(selector or text)[:80]}'.",
                            hint="Call browser_get_page to inspect the current layout.")
        return loc.first, (selector or f"text={text}")

    async def _facts(self, loc) -> safety.ElementFacts:
        try:
            d = await loc.evaluate(FACTS_JS, timeout=self.cfg.action_timeout_s * 1000)
        except Exception as e:
            raise self._map_error(e, "inspect element") from None
        return safety.ElementFacts(**d)

    def _is_local(self, page) -> bool:
        return safety.check_url(page.url, self.cfg).local

    async def _settle(self, page, url_before: str, nav_before: int) -> bool:
        # Give click-triggered navigations up to 150 ms to start (exit early when one does),
        # then wait for DOM ready.
        t_end = time.perf_counter() + 0.15
        while time.perf_counter() < t_end and self.state.nav_count == nav_before and page.url == url_before:
            await asyncio.sleep(0.01)
        navigated = self.state.nav_count != nav_before or page.url != url_before
        if navigated:
            try:
                await page.wait_for_load_state("domcontentloaded", timeout=self.cfg.nav_timeout_s * 1000)
            except PWTimeout:
                raise ToolError(ErrorKind.NAVIGATION_TIMEOUT, "The action started a navigation that did not finish in time.") from None
            await self._check_landing(page)
            self.state.last_url = page.url
        return navigated

    # ------------------------------------------------------------------ tools
    async def navigate(self, url: str, wait_until: str = "load") -> dict:
        async with self._lock:
            return await self._goto(url, wait_until)

    async def snapshot(self, scope: str | None = None, include_text: bool = True, max_chars: int | None = None) -> dict:
        async with self._lock:
            page = self._require()
            self.state.gen += 1
            try:
                d = await page.evaluate(SNAPSHOT_JS, {
                    "base": self.state.issued, "maxEl": self.cfg.max_elements, "scope": scope, "sel": INTERACTIVE,
                    "maxChars": max_chars or self.cfg.max_page_chars,
                })
            except Exception as e:
                raise self._map_error(e, "read page") from None
            if not d.get("scope_found"):
                raise ToolError(ErrorKind.ELEMENT_NOT_FOUND, f"Scope selector '{scope}' matched nothing.")
            self.state.issued = max(self.state.issued, int(d["next"]))
            self.state.snapshot_nav = self.state.nav_count
            text = d["text"] if include_text else ""
            return {
                "url": page.url, "title": await page.title(), "snapshot": self.state.gen,
                "untrusted_note": safety.UNTRUSTED_NOTE,
                "text": text, "text_truncated": include_text and d["text_chars"] > len(d["text"]),
                "headings": d["headings"], "elements": d["elements"],
                "elements_truncated": d["total_interactive"] > len(d["elements"]),
                "scroll_y": d["scroll_y"], "scroll_height": d["scroll_height"], "viewport_height": d["viewport_height"],
                "injection_cues": safety.injection_cues(d["text"]),
            }

    async def click(self, ref=None, selector=None, text=None) -> dict:
        async with self._lock:
            page = self._require()
            loc, target = await self._resolve(page, ref, selector, text)
            facts = await self._facts(loc)
            safety.check_click(facts, self._is_local(page))
            url_before, nav_before = page.url, self.state.nav_count
            try:
                await loc.click(timeout=self.cfg.action_timeout_s * 1000)
            except PWTimeout:
                vis = await loc.is_visible()
                en = await loc.is_enabled() if vis else False
                if not (vis and en):
                    raise ToolError(ErrorKind.ELEMENT_NOT_INTERACTABLE,
                                    f"'{target}' is {'disabled' if vis else 'not visible'}.",
                                    hint="Scroll or re-read the page; the layout may differ.") from None
                raise ToolError(ErrorKind.ACTION_TIMEOUT, f"Clicking '{target}' timed out.") from None
            except Exception as e:
                raise self._map_error(e, "click") from None
            navigated = await self._settle(page, url_before, nav_before)
            page = self._require()
            return {"clicked": target, "element": facts.label[:120], "navigated": navigated,
                    "url": page.url, "title": await page.title()}

    async def type(self, text: str, ref=None, selector=None, field_text=None, clear: bool = True, submit: bool = False) -> dict:
        async with self._lock:
            page = self._require()
            loc, target = await self._resolve(page, ref, selector, field_text)
            facts = await self._facts(loc)
            local = self._is_local(page)
            safety.check_type(facts, local)
            if submit:
                safety.check_submit(facts, local)
            url_before, nav_before = page.url, self.state.nav_count
            try:
                if clear:
                    await loc.fill(text, timeout=self.cfg.action_timeout_s * 1000)
                else:
                    await loc.press_sequentially(text, timeout=self.cfg.action_timeout_s * 1000)
                if submit:
                    await loc.press("Enter", timeout=self.cfg.action_timeout_s * 1000)
            except PWTimeout:
                raise ToolError(ErrorKind.ELEMENT_NOT_INTERACTABLE, f"Could not type into '{target}' (not editable or hidden).") from None
            except PWError as e:
                m = str(e)
                if "not an <input>" in m or "is not" in m and "editable" in m:
                    raise ToolError(ErrorKind.ELEMENT_NOT_INTERACTABLE, f"'{target}' is not a text field.") from None
                raise self._map_error(e, "type") from None
            navigated = await self._settle(page, url_before, nav_before) if submit else False
            page = self._require()
            return {"typed_chars": len(text), "target": target, "field": facts.name or facts.id or facts.label[:60],
                    "submitted": submit, "navigated": navigated, "url": page.url}

    async def scroll(self, direction: str = "down", amount: int = 600, ref=None) -> dict:
        async with self._lock:
            page = self._require()
            try:
                if ref:
                    loc, _ = await self._resolve(page, ref, None, None)
                    await loc.scroll_into_view_if_needed(timeout=self.cfg.action_timeout_s * 1000)
                else:
                    dy = {"down": amount, "up": -amount}.get(direction)
                    if dy is None and direction in {"top", "bottom"}:
                        await page.evaluate("d => window.scrollTo(0, d === 'top' ? 0 : document.documentElement.scrollHeight)", direction)
                    else:
                        await page.evaluate("dy => window.scrollBy(0, dy)", dy)
                    await asyncio.sleep(0.05)
                pos = await page.evaluate("() => [Math.round(scrollY), document.documentElement.scrollHeight, innerHeight]")
            except ToolError:
                raise
            except Exception as e:
                raise self._map_error(e, "scroll") from None
            y, h, vh = pos
            return {"scroll_y": y, "scroll_height": h, "viewport_height": vh, "at_top": y <= 0, "at_bottom": y + vh >= h - 2}

    async def screenshot(self, full_page: bool = False, fmt: str = "jpeg", quality: int = 70) -> tuple[bytes, dict]:
        async with self._lock:
            page = self._require()
            kw: dict[str, Any] = {"full_page": full_page, "type": fmt, "timeout": self.cfg.action_timeout_s * 2000}
            if fmt == "jpeg":
                kw["quality"] = quality
            try:
                data = await page.screenshot(**kw)
            except Exception as e:
                raise self._map_error(e, "screenshot") from None
            meta = {"url": page.url, "format": fmt, "bytes": len(data), "full_page": full_page, "saved_path": None}
            if self.cfg.screenshot_dir:
                os.makedirs(self.cfg.screenshot_dir, exist_ok=True)
                path = os.path.join(self.cfg.screenshot_dir, f"shot-{int(time.time() * 1000)}.{ 'jpg' if fmt == 'jpeg' else 'png'}")
                with open(path, "wb") as f:
                    f.write(data)
                meta["saved_path"] = path
            return data, meta

    async def get_state(self) -> dict:
        page = self._page if self._page is not None and not self._page.is_closed() else None
        info: dict[str, Any] = {
            "running": self.running, "crashed": self.state.crashed, "crash_reason": self.state.crash_reason or None,
            "headless": self.cfg.headless, "channel": self.cfg.channel or "chromium", "isolated_profile": True,
            "launches": self.state.launches, "url": page.url if page else None, "title": None,
            "tabs": len([p for p in self._context.pages if not p.is_closed()]) if self._context and self.running else 0,
            "navigations": self.state.nav_count, "snapshot": self.state.gen, "last_url": self.state.last_url or None,
            "dialogs_dismissed": self.state.dialogs, "blocked_navigations": self.state.blocked[-5:],
            "last_error": self.state.last_error, "browser_version": None, "chrome_pids": chrome_pids(),
        }
        if self.running and page:
            try:
                info["title"] = await asyncio.wait_for(page.title(), self.cfg.action_timeout_s)
                info["browser_version"] = self._browser.version
            except Exception:
                pass
        return info


def _is_main_frame(request) -> bool:
    try:
        return request.frame.parent_frame is None
    except PWError:  # popup's first request: its frame does not exist yet, and it is a main frame
        return True


def chrome_pids() -> list[int]:
    """Main Chrome processes launched by this server (descendants, not the user's Chrome)."""
    out = []
    try:
        for c in psutil.Process().children(recursive=True):
            try:
                name = c.name().lower()
                if ("chrome" in name or "chromium" in name) and not any(a.startswith("--type=") for a in c.cmdline()):
                    out.append(c.pid)
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                continue
    except psutil.Error:
        pass
    return out


def b64(data: bytes) -> str:
    return base64.b64encode(data).decode()
