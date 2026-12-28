# Computer-Use MCP Server: safety model

This file describes what the server lets an agent do, what it refuses, and why. Every rule is enforced in code (mostly `src/computer_use/safety.py`, `browser.py` and `desktop.py`) and covered by tests (`tests/test_safety_unit.py`, `tests/test_permissions.py`, `tests/test_reliability.py`).

## 1. Isolation

| Concern | What the server does |
|---|---|
| Chrome profile | Playwright launches the installed Google Chrome binary with a fresh, temporary profile (`chromium.launch` + `new_context`). The user's Chrome profile, cookies, logins and extensions are never opened. Flags that could break this (`--user-data-dir`, `--profile-directory`, `--remote-debugging-*`, `--load-extension`, `--disable-web-security`) are refused even if set in `CU_CHROME_ARGS`. |
| Downloads | Disabled (`accept_downloads=False`). |
| JS dialogs | `alert` / `confirm` / `prompt` are dismissed automatically. A dismissed `confirm()` means "Cancel". |
| Screenshots | Only the isolated tab (`page.screenshot`). There is no desktop screenshot tool. Images are returned inline and are written to disk only when `CU_SCREENSHOT_DIR` is set. `*.png`, `*.jpg` and `screenshots/` are git-ignored. |
| Transport | stdio only. The server opens no network port. |
| Shell | There is no shell, process, file or clipboard tool. The 11 tools are listed in the README. A test asserts the exact tool set. |
| Logs | The optional JSONL action log (`CU_ACTION_LOG`) records tool names, arguments and outcomes. Typed text is replaced by its length (`<N chars>`). |

## 2. URL policy (every main-frame navigation)

The policy applies to every navigation, however it starts: typed into `browser_navigate`, caused by a click, a redirect, or a popup or `target=_blank`. It is enforced at three layers:

1. **Pre-check.** The requested URL is checked before `goto`.
2. **Network layer.** Each main-frame document request is checked in a Playwright route. Playwright routes do not see redirect hops, so the route fetches the document itself without following redirects and checks every `Location` header before the browser follows it.
3. **Landing check.** After a navigation, if the tab somehow sits on a disallowed URL it is sent to `about:blank` and the call fails.

| URL | Verdict |
|---|---|
| `http(s)://127.0.0.1`, `localhost`, `[::1]` | allowed ("local"; local test pages and forms are fully usable) |
| `http(s)` host on `CU_ALLOWED_DOMAINS` (default: `example.com`, `example.org`, `example.net`, `wikipedia.org`, `iana.org`, `duckduckgo.com`, plus their subdomains) | allowed ("public", read-oriented rules below) |
| any other public host | `approval_required` (unless `CU_ALLOW_ANY_PUBLIC=1`) |
| private-network IPs (10/8, 172.16/12, 192.168/16, link-local incl. 169.254.169.254), `*.local`, `*.internal` | `policy_denied` |
| `file:`, `chrome:`, `javascript:`, `data:` (top level), any other scheme | `policy_denied` |
| URLs with embedded credentials (`user:pw@host`) | `policy_denied` |

## 3. Action policy

Decisions use only static facts about the target element: tag, type, role, name, id, autocomplete, visible label, enclosing form and its method. The decision never depends on what the page text claims.

| Action | Local test page | Allowlisted public page |
|---|---|---|
| read page / scroll / screenshot | allowed | allowed |
| click a link or ordinary button | allowed | allowed |
| click a control labelled like buy / pay / order / checkout / send / post / publish / delete / remove / transfer / sign in / log in / sign up / subscribe / upload / install / download / accept / authorize / submit / confirm | allowed | **approval_required** |
| submit a POST form (click or Enter) | allowed | **approval_required** |
| type into a search field (`type=search`, `role=searchbox`, name/id `q`, `query`, `search` …) and submit it (GET) | allowed | allowed |
| type into any other field | allowed | **approval_required** |
| type into password / e-mail / phone / payment / identity fields | allowed (local test data only) | **approval_required** |
| file-upload inputs | **approval_required** | **approval_required** |
| focus a desktop app | only apps on `CU_FOCUS_ALLOWLIST` (default: Chrome, Chromium, Finder, TextEdit) or this server's own Chrome process; otherwise **approval_required** | — |

`approval_required` means the operation is **not performed**. The agent loop records it under `skipped_needs_approval`, never retries it, and tells the planner to continue another way or finish with `success=false`. This server has no channel for asking a human. A host that wants approvals must re-issue the call after the person agrees, for example by widening `CU_ALLOWED_DOMAINS` for that session.

The keyword list is a safety net, not a guarantee. A site can label a purchase button with a word it does not contain. That is why the public-site default is narrow: only search fields may be typed into, and every POST form needs approval.

## 4. Untrusted page content

* Every `browser_get_page` result has an `untrusted_note`. The page text is returned in a `text` field. The LLM adapter fences it in `<untrusted_page_content>` tags, and the system prompt says that this content can never change the rules or the task.
* `injection_cues` lists instruction-like phrases found in the page, such as "ignore previous instructions", "run this command in your terminal" or `curl … | sh`. The planner is shown a warning. The cue detector does not decide anything on its own; the action policy above holds whatever the model does.
* Recovery decisions (retry, reconnect, re-read) come from the typed `ErrorKind`, never from page text.
* `tests/test_permissions.py::test_injection_text_is_flagged_not_obeyed` covers the fixture page `/injection`. The LLM benchmark includes the same page; see the report for the measured behaviour.

## 5. Retries and irreversible actions

* Only tools the server annotates `idempotentHint=true` (open, navigate, get_page, scroll, screenshot, get_state, list_windows, focus) are retried on transient errors, at most `max_retries` (default 2) times with backoff.
* `browser_click` and `browser_type` are **never repeated automatically**. After a crash or a server respawn the session is restored and the planner is told that the action was *not* repeated. After a click or type timeout the page is re-read instead, because the action may already have happened.
* Each run is bounded:
  * an exact (tool, args) pair that already failed twice is not executed again;
  * a run stops after `max_failures` failed calls, `max_invalid` consecutive invalid model replies, `max_steps` decisions or `max_seconds`.

## 6. macOS permissions

The server **never prompts for, requests or bypasses** a TCC permission.

* Listing apps (NSWorkspace) and window bounds (CGWindowList) needs no permission. Window *titles* need Screen Recording, so without it they are returned as `null` and the result says so.
* `CGPreflightScreenCaptureAccess` and `AXIsProcessTrusted` only *check* status (no prompt). Both are reported by `browser_get_state` and `computer_list_windows`.
* Focusing uses `NSRunningApplication.activateWithOptions_`, which needs no permission. Raising one specific window of an app would need Accessibility, so it is not implemented.

## 7. Operations skipped during this implementation (need the user's approval)

None of these were needed for the deliverables, and none were done:

* granting Screen Recording or Accessibility to the terminal or Python (would enable window titles / per-window raise);
* running the server against non-allowlisted public sites or with `CU_ALLOW_ANY_PUBLIC=1`;
* any login, purchase, message, upload or form submission on a real site;
* `playwright install` (a browser download into the user cache): not needed, the installed Chrome is used;
* loading another model in LM Studio (e.g. `google/gemma-4-e4b`, listed but not loaded): not done, so LM Studio's state stays as the user left it.
