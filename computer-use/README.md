# Computer-Use MCP Server (Personal LLM component)

A local **MCP server over stdio** that lets an on-device agent drive an **isolated Chrome session**, plus list and focus macOS apps. It also contains a small **agent loop** that connects any OpenAI-compatible tool-calling model (LM Studio by default) or a deterministic planner to the server.

It lives on its own and does not touch the Memory-Management experiments, the Agent-Security research or the Tool-Calling SFT/GRPO work. It has its own `pyproject.toml`, virtual environment and tests.

* Safety model: [SAFETY.md](SAFETY.md)
* Implementation report with measurements: [COMPUTER_USE_MCP_IMPLEMENTATION_REPORT.md](COMPUTER_USE_MCP_IMPLEMENTATION_REPORT.md)

## Layout

```
src/computer_use/
  server.py        MCP server (MCPServer, stdio): 11 tools, typed input + output schemas
  browser.py       Playwright controller: isolated context, element refs, crash detection, URL policy at network layer
  desktop.py       macOS app/window listing and app focus (no TCC prompts, no bypass)
  safety.py        URL policy, action policy (approval-required operations), injection cues
  errors.py        ErrorKind taxonomy shared by server, client and loop
  schemas.py       pydantic output models (published as MCP outputSchema)
  config.py        environment-variable configuration
  action_log.py    optional JSONL action log (typed text redacted)
  agent/
    mcp_client.py  stdio / in-process MCP client -> Observation; reconnect
    planner.py     Planner protocol, LMStudioPlanner (OpenAI tool calls), observation rendering
    loop.py        decide -> validate -> execute (bounded recovery) -> observe; budgets
  workflows.py     W1-W4 task text, deterministic policies, ground-truth checkers
  demo.py          CLI: run workflows end-to-end over stdio
  bench.py         measurement harness (success, tool calls, latency, recovery, memory, CPU)
  fixtures/site_server.py   deterministic local test site (127.0.0.1) incl. fault endpoints
tests/             schema, safety, browser tools, permissions, reliability, agent integration, opt-in LLM tests
results/           committed benchmark JSON (no screenshots, no profiles)
```

## Tools

| Tool | Purpose | Idempotent |
|---|---|---|
| `browser_open(url?, restore?)` | start or reuse the isolated session; `restore` returns to the last URL after a crash | yes |
| `browser_navigate(url, wait_until)` | go to a URL (policy-checked) | yes |
| `browser_get_page(scope?, include_text?, max_chars?)` | URL, title, visible text (untrusted, truncated), headings, interactive elements with refs `e<n>` | yes |
| `browser_click(ref \| selector \| text)` | click one element | **no** |
| `browser_type(text, ref \| selector \| field_text, clear?, submit?)` | fill a field, optionally press Enter | **no** |
| `browser_scroll(direction, amount, ref?)` | scroll by pixels, to top or bottom, or to an element | yes |
| `browser_screenshot(full_page?, format?, quality?, inline?)` | JPEG/PNG of the isolated tab only | yes |
| `browser_get_state()` | health: running/crashed, URL, tabs, blocked navigations, last error, macOS permission status | yes |
| `browser_close()` | close the session and delete its temporary profile | no |
| `computer_list_windows(include_offscreen?)` | running apps and window bounds (titles need Screen Recording; never requested) | yes |
| `computer_focus_window(app \| pid)` | bring an allowlisted app (or this server's own Chrome) to the front | yes |

* **Errors.** Errors are MCP tool errors whose text starts with `[<kind>]`, for example `[stale_element] … Hint: call browser_get_page again`. The kinds are listed in `errors.py`.
* **Element refs.** A ref stays the same while its element exists. Numbers are never reused within a session, so an old ref can never point at a different element.

## Setup

Uses the installed Google Chrome, so no Playwright browser download is needed. Python ≥ 3.11.

```bash
cd computer-use
python3.12 -m venv .venv
.venv/bin/pip install -r requirements.lock      # exact versions used for the reported results
.venv/bin/pip install -e . --no-deps
```

## Use it from an MCP host

Any MCP host that spawns stdio servers can run it:

```json
{
  "mcpServers": {
    "computer-use": {
      "command": "/path/to/computer-use/.venv/bin/python",
      "args": ["-m", "computer_use.server"],
      "env": {"CU_HEADLESS": "0"}
    }
  }
}
```

### Configuration (environment)

| Variable | Default | Meaning |
|---|---|---|
| `CU_HEADLESS` | `1` | `0` shows the (still isolated) Chrome window |
| `CU_ALLOWED_DOMAINS` | `example.com,example.org,example.net,wikipedia.org,iana.org,duckduckgo.com` | public hosts allowed without approval (subdomains included) |
| `CU_ALLOW_ANY_PUBLIC` | `0` | allow any public host (private networks stay blocked) |
| `CU_NAV_TIMEOUT_S` / `CU_ACTION_TIMEOUT_S` | `15` / `5` | per-navigation / per-action timeouts |
| `CU_MAX_PAGE_CHARS` / `CU_MAX_ELEMENTS` | `8000` / `60` | size limits of `browser_get_page` |
| `CU_FOCUS_ALLOWLIST` | Chrome, Chromium, Finder, TextEdit | apps `computer_focus_window` may activate |
| `CU_SCREENSHOT_DIR` | unset | also write screenshots here (git-ignored) |
| `CU_ACTION_LOG` | unset | JSONL action log path |
| `CU_CHROME_CHANNEL` | `chrome` | `''` for Playwright's bundled Chromium |
| `CU_CHROME_ARGS` | `[]` | JSON list of extra Chrome flags; profile and remote-debugging flags are refused |

## Run the demos

```bash
cd computer-use
.venv/bin/python -m computer_use.demo all            # W1-W3 on the local test site, deterministic planner
.venv/bin/python -m computer_use.demo w1 --live      # W1 on https://example.com (public, read-only)
.venv/bin/python -m computer_use.demo w3 --layout 2  # W3 against an unexpected (table) layout
.venv/bin/python -m computer_use.demo w3 --planner llm -v   # LM Studio (qwen/qwen3-vl-8b must be loaded)
.venv/bin/python -m computer_use.demo all --headful  # watch it
```

The LLM planner only calls LM Studio's `/v1/models` and `/v1/chat/completions`. It never loads, unloads or reconfigures models. Pass `--model` to use another loaded model.

## Tests

```bash
cd computer-use
.venv/bin/python -m pytest -q                     # deterministic suite (headless Chrome, local site; ~40 s)
CU_RUN_LLM=1 .venv/bin/python -m pytest -q -m llm # opt-in: real LM Studio model
CU_RUN_LIVE=1 .venv/bin/python -m pytest -q -m live    # opt-in: example.com over the internet
CU_RUN_DESKTOP=1 .venv/bin/python -m pytest -q -m desktop  # opt-in: actually focuses Finder
```

## Benchmarks

```bash
.venv/bin/python -m computer_use.bench --suite latency -o results/bench_latency.json
.venv/bin/python -m computer_use.bench --suite det --trials 5 -o results/bench_det.json
.venv/bin/python -m computer_use.bench --suite llm --trials 3 -o results/bench_llm.json   # needs LM Studio
```

The results and their interpretation are in the implementation report.
