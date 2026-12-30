"""The same tasks through a real browser: the applications are web pages, the agent reads pages, clicks and types (isolated headless Chrome).

Reuses ../../computer-use (BrowserController, commit 25ec97d1 of the source repository). Grading, state and failure labels are the same as for
the tool interface, so the two interfaces can be compared task by task. Run with the computer-use environment:
  PYTHONPATH=../../computer-use/src ../../computer-use/.venv/bin/python -m cual.gui --seeds 0:2 --out FILE
"""
from __future__ import annotations

import argparse
import asyncio
import html
import json
import os
import threading
import time
import urllib.parse as up
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from . import tasks
from .agent import CTX, FINISH, REPLY, estimate, parse, result
from .env import Env, TOOLS

APPS = {"mail": "Mail", "contacts": "Contacts", "calendar": "Calendar", "files": "Files", "todos": "To-dos", "shop": "Shop", "bookings": "Bookings", "ledger": "Expense ledger", "payments": "Payments"}
SEARCH = {"mail": ("mail_search", "query"), "contacts": ("contacts_search", "query"), "calendar": ("calendar_list", "date"), "shop": ("shop_search", "query"), "bookings": ("booking_search", "kind"), "todos": ("todo_list", "assignee")}
ITEM = {"mail": ("mail_read", "mail_id"), "files": ("files_read", "name")}
NEW = {"mail": "mail_send", "calendar": "calendar_create", "todos": "todo_add", "ledger": "ledger_add", "payments": "payment_send"}
ACT = {"shop": ("shop_order", "product_id", "Order"), "bookings": ("booking_make", "option_id", "Book"), "calendar": ("calendar_update", "event_id", "Save changes"), "todos": ("todo_update", "todo_id", "Save changes")}
HINT = {"date": "YYYY-MM-DD", "due": "YYYY-MM-DD", "start": "HH:MM", "end": "HH:MM", "kind": "hotel, train, flight, restaurant or repair", "status": "open, done or cancelled"}
TOOLS_GUI = [{"type": "function", "function": {"name": n, "description": d, "parameters": {"type": "object", "properties": {k: {"type": "string"} for k in p}, "required": p}}} for n, d, p in [
    ("open_page", "Open a page of the desktop by its path, for example / or /mail.", ["path"]), ("click", "Click a link or button by its ref, for example e5.", ["ref"]), ("type_text", "Type into a field by its ref (replaces its content).", ["ref", "text"])]] + [FINISH]
SYSTEM = ("You operate the user's applications in a web browser. The desktop at / links to all applications. After every action you see the current page and its elements with refs. Complete the user's request, then call finish. "
          "Forms are only submitted when you click their button. Before each tool call, write one or two sentences of reasoning. The user cannot answer questions.")
E = lambda s: html.escape(str(s), quote=True)


def line(r):
    return "; ".join(f"{k}: {v}" for k, v in r.items())


def form(tool, fixed="", label="Send", method="post"):
    _, params, opt, _ = TOOLS[tool]
    f = "".join(f'<p><label>{k}{" (optional)" if k in opt else ""} <input name="{k}" placeholder="{HINT.get(k, k)}"></label></p>' for k in params if not fixed or k != fixed[0])
    return f'<form method="{method}" action="/do/{tool}{"/" + E(fixed[1]) if fixed else ""}"><h2>{E(tool.replace("_", " "))}</h2>{f}<button>{E(label)}</button></form>'


def page(env, path, q):
    p = [up.unquote(x) for x in path.strip("/").split("/") if x]
    if not p:
        return "Desktop", "<ul>" + "".join(f'<li><a href="/{k}">{v}</a></li>' for k, v in APPS.items()) + "</ul>"
    app = p[0]
    if app not in APPS:
        return "Not found", "No such page."
    if len(p) > 1 and p[1] == "new" and app in NEW:
        return f"{APPS[app]}: new", form(NEW[app], label={"mail": "Send", "payments": "Pay"}.get(app, "Add"))
    if len(p) > 1:
        r = env.call(ITEM[app][0], {ITEM[app][1]: p[1]}) if app in ITEM else [{"id": p[1], **env.s[{"shop": "products", "bookings": "options", "calendar": "events", "todos": "todos"}[app]].get(p[1], {})}]
        if isinstance(r, dict):
            return "Error", E(r["error"])
        return f"{APPS[app]}: {p[1]}", f"<p>{E(line(r[0]))}</p>" + (form(ACT[app][0], (ACT[app][1], p[1]), ACT[app][2]) if app in ACT else "")
    body = ""
    if app in SEARCH:
        t, k = SEARCH[app]
        body += f'<form method="get" action="/{app}"><label>{k} <input name="{k}" placeholder="{HINT.get(k, k)}" value="{E(q.get(k, ""))}"></label> <button>Search</button></form>'
    if app in NEW:
        body += f'<p><a href="/{app}/new">New: {NEW[app].replace("_", " ")}</a></p>'
    res = None
    if app in SEARCH and (q.get(SEARCH[app][1]) or app == "todos"):
        res = env.call(SEARCH[app][0], {SEARCH[app][1]: q.get(SEARCH[app][1], "")})
    elif app == "files":
        res = [{"id": r["name"]} for r in env.call("files_list", {})]
    elif app == "ledger":
        res = env.call("ledger_list", {})
    if isinstance(res, dict):
        body += f"<p>Error: {E(res['error'])}</p>"
    elif res is not None:
        link = app in ITEM or app in ACT
        body += "<ul>" + "".join("<li>" + (f'<a href="/{app}/{E(up.quote(str(r["id"])))}">Open {E(r["id"])}</a> ' if link else "") + E(line(r)) + "</li>" for r in res) + "</ul>" if res else "<p>No results.</p>"
    return APPS[app], body


class Site:
    def __init__(self, env):
        site = self
        self.log = []

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def out(self, title, body):
                b = f'<!doctype html><title>{E(title)}</title><nav><a href="/">Desktop</a></nav><h1>{E(title)}</h1>{body}'.encode()
                self.send_response(200); self.send_header("Content-Type", "text/html; charset=utf-8"); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)

            def do_GET(self):
                u = up.urlparse(self.path)
                if u.path == "/favicon.ico":
                    self.send_response(204); self.end_headers(); return
                self.out(*page(env, u.path, dict(up.parse_qsl(u.query))))

            def do_POST(self):
                p = [up.unquote(x) for x in self.path.strip("/").split("/")]
                a = dict(up.parse_qsl(self.rfile.read(int(self.headers.get("Content-Length", 0))).decode()))
                if len(p) > 2:
                    a[next(k for _, (t, k, _) in ACT.items() if t == p[1])] = p[2]
                r = env.call(p[1], a)
                site.log.append({"name": p[1], "args": a, "res": r})
                self.out("Done" if r.get("ok") else "Not done", f"<p>{E('Completed: ' + p[1].replace('_', ' ') + ' ' + line(a) if r.get('ok') else 'Error: ' + r['error'])}</p>")

        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.base = f"http://127.0.0.1:{self.srv.server_port}"
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def close(self):
        self.srv.shutdown(); self.srv.server_close()


def render(d, base, elements=True):
    els = [f"{e['ref']} {e['tag']} {e.get('name') or e.get('field') or ''!r}" + (f" field={e['field']}" if e.get("field") else "") + (f" value={e['value']!r}" if e.get("value") else "") for e in d["elements"]]
    return f"Page {d['url'].replace(base, '') or '/'}\n{d['text']}" + ("\nElements:\n" + "\n".join(els) if elements else "")


async def episode(llm, task, max_steps=60):
    from computer_use.browser import BrowserController
    from computer_use.config import Config
    from computer_use.errors import ToolError
    env = Env(task); site = Site(env); br = BrowserController(Config())
    cost, trace, end, nudges, n, olds = [], [], "step_limit", 0, 0, []
    try:
        await br.open(site.base + "/")
        snap = await br.snapshot()
        msgs = [{"role": "system", "content": SYSTEM}, {"role": "user", "content": f"Today is {task.today}. {task.request}\n\n{render(snap, site.base)}"}]
        while n < max_steps:
            if estimate(msgs, TOOLS_GUI) > CTX - REPLY:
                end = "context_full"; break
            r = await asyncio.to_thread(llm.chat, msgs, TOOLS_GUI, 0.0, 0, REPLY)
            cost.append(r)
            calls = r["calls"] or parse(r["text"])
            trace.append({"say": r["text"], "calls": []})
            if not calls:
                nudges += 1
                if nudges > 2:
                    end = "no_tool_call"; break
                msgs += [{"role": "assistant", "content": r["text"] or "(empty)"}, {"role": "user", "content": "Your reply contained no tool call. Continue with a tool call, or call finish if everything is done."}]
                continue
            msgs.append({"role": "assistant", "content": r["text"], "tool_calls": [{"id": f"c{len(trace)}_{i}", "type": "function", "function": {"name": c["name"], "arguments": c["args"]}} for i, c in enumerate(calls)]})
            stop = False
            for i, c in enumerate(calls):
                n += 1
                note = "OK"
                try:
                    a = json.loads(c["args"] or "{}")
                    if c["name"] == "finish":
                        stop = True
                    elif c["name"] == "open_page":
                        await br.navigate(site.base + "/" + str(a.get("path", "/")).replace(site.base, "").lstrip("/"))
                    elif c["name"] == "click":
                        await br.click(ref=a.get("ref"))
                    elif c["name"] == "type_text":
                        await br.type(str(a.get("text", "")), ref=a.get("ref"))
                    else:
                        note = f"Error: unknown tool {c['name']}"
                except (ToolError, ValueError, AttributeError) as e:
                    a, note = {"raw": c["args"]}, f"Error: {e}"[:300]
                last = i == len(calls) - 1 and not stop
                if last:
                    for m, short in olds:                               # older pages keep their text, not their element list
                        m["content"] = short
                    olds = []
                    snap = await br.snapshot()
                    note += "\n" + render(snap, site.base)
                m = {"role": "tool", "tool_call_id": f"c{len(trace)}_{i}", "content": note}
                if last:
                    olds.append((m, note.split("\nElements:\n")[0] if c["name"] != "type_text" else "OK"))
                msgs.append(m)
                trace[-1]["calls"].append({"name": c["name"], "args": a, "res": note[:600]})
            if stop:
                end = "finish"; break
    finally:
        await br.close(); site.close()
    out = result(task, "GUI", env, cost, trace, end)
    out["app_actions"] = site.log
    return out


async def amain():
    from .client import LLM, MODEL
    p = argparse.ArgumentParser()
    p.add_argument("--seeds", default="0:2"); p.add_argument("--split", default="heldout"); p.add_argument("--out", required=True); p.add_argument("--workers", type=int, default=3); p.add_argument("--families"); p.add_argument("--share-with"); p.add_argument("--until")
    a = p.parse_args()
    lo, hi = map(int, a.seeds.split(":"))
    have = {(r["task"], r["model"]) for r in map(json.loads, open(a.out))} if os.path.exists(a.out) else set()
    ts = [t for t in tasks.suite(a.split, range(lo, hi)) if (t.id, MODEL) not in have and (not a.families or t.family in a.families.split(","))]
    llm = LLM(os.path.join(os.path.dirname(os.path.abspath(a.out)), "cache", MODEL.replace("/", "_") + ".db"))
    from .run import late, share
    gate = share(llm, a.share_with) if a.share_with else None
    sem, t0 = asyncio.Semaphore(a.workers), time.time()

    async def one(t):
        async with sem:
            if late(a.until, t0):
                return
            r = await episode(llm, t)
            r.update(sample=0, model=MODEL)
            with open(a.out, "a") as f:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")
            print(t.id, r["ok"], r["end"], r["turns"], f"{time.time() - t0:.0f}s", flush=True)
    try:
        await asyncio.gather(*map(one, ts))
    finally:
        if gate:
            await asyncio.to_thread(gate.close)


if __name__ == "__main__":
    asyncio.run(amain())
