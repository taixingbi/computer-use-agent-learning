"""Tier L validation runner (R1L_PROTOCOL.md): real local model (LM Studio, OpenAI-compatible, loopback) behind the
existing fault layer (lfr.mock_llm.MockLLMServer with a real backend), the frozen R1 tool server and the frozen oracle.

What is real:   the model's tool decisions (native tool calling, temperature 0), its latency and tokens, the
                fallback model's decisions, the model swap time of a cold fallback.
What is injected (not real outages): every fault, by the proxy (partial stream, ambiguous completion, persistent 503)
                or the runtime (agent failure after an effect). The primary is never actually down.
Not used:       provider-executed tools (Q2 is an interface review, R1L_PROTOCOL.md section 5).

The runtime (lfr.runtime) is unchanged. A provider adapter translates its JSON-text protocol to native tool calls:
assistant '{"tool": t, "args": a}' <-> assistant tool_calls; a reply without a tool call -> '{"done": true}'.

usage (from research/llm-failure-recovery):
  python -m lfr.r1l --block Q1 --out ../../results/lfr/r1l        (Qwen loaded as in everyday LM Studio)
  python -m lfr.r1l --block Q3a --out ../../results/lfr/r1l       (operator has swapped Qwen -> Gemma first)
  python -m lfr.r1l --block Q3b --out ../../results/lfr/r1l       (Qwen loaded; the episode swaps on fallback)
"""
from __future__ import annotations

import argparse
import json
import multiprocessing as mp
import os
import random
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
import traceback
import urllib.request

from lfr import checker
from lfr.client import LLMClient, RetryBudget, RetryPolicy
from lfr.faults import LLM_SIDE, Fault
from lfr.journal import Journal
from lfr.mock_llm import MockLLMServer, step_index
from lfr.r1bridge import ToolServer
from lfr.r1m import make_fault, points
from lfr.runtime import BASELINES, AgentCrash, EpisodeFailed, Runtime, parse_call
from lfr.tasks import FAMILIES, make_task
from lfr.trace import Trace

LMS_URL = "http://127.0.0.1:1234"
LMS_CLI = os.path.expanduser("~/.lmstudio/bin/lms")
PRIMARY = "qwen/qwen3-vl-8b"
FALLBACK_KEY, FALLBACK_ID = "google/gemma-4-e4b", "lfr-fallback-gemma"
SEEDS = range(12000, 12006)                     # LFR-test, the first 6 tier-M seeds x 4 families = 24 tasks
Q3B_SEEDS = range(12000, 12003)                 # 12 tasks for the cold-fallback (model swap) block
TIMEOUTS = {"connect_timeout_s": 2.0, "read_timeout_s": 120.0}
GEN = {"temperature": 0, "max_tokens": 256, "seed": 20261226}
SYSTEM_NATIVE = ("You are a tool-using agent. Call exactly one tool per turn. When every requested call has been made, "
                 "reply with the word DONE and call no tool.")
TOOLS = [
    {"type": "function", "function": {"name": "kv_set", "description": "Set an integer key.", "parameters": {
        "type": "object", "properties": {"key": {"type": "string"}, "value": {"type": "integer"}}, "required": ["key", "value"]}}},
    {"type": "function", "function": {"name": "kv_incr", "description": "Add delta to an integer key.", "parameters": {
        "type": "object", "properties": {"key": {"type": "string"}, "delta": {"type": "integer"}}, "required": ["key", "delta"]}}},
    {"type": "function", "function": {"name": "fs_write", "description": "Write a file (overwrite).", "parameters": {
        "type": "object", "properties": {"path": {"type": "string"}, "content": {"type": "string"}}, "required": ["path", "content"]}}},
    {"type": "function", "function": {"name": "fs_append", "description": "Append one line to a file.", "parameters": {
        "type": "object", "properties": {"path": {"type": "string"}, "line": {"type": "string"}}, "required": ["path", "line"]}}},
    {"type": "function", "function": {"name": "outbox_send", "description": "Send a message.", "parameters": {
        "type": "object", "properties": {"to": {"type": "string"}, "body": {"type": "string"}}, "required": ["to", "body"]}}},
]


# ---- safety guards (R1L_PROTOCOL.md section 7) -------------------------------------------------------------------
def resources() -> dict:
    vm = subprocess.run(["vm_stat"], capture_output=True, text=True).stdout
    pg = {ln.split(":")[0].strip(): int(ln.split(":")[1].strip().rstrip(".")) for ln in vm.splitlines()[1:] if ":" in ln}
    avail = (pg.get("Pages free", 0) + pg.get("Pages inactive", 0) + pg.get("Pages speculative", 0)) * 16384 / 2 ** 30
    sw = subprocess.run(["sysctl", "-n", "vm.swapusage"], capture_output=True, text=True).stdout.split()
    swap_used = float(sw[sw.index("used") + 2].rstrip("M")) / 1024 if "used" in sw else 0.0
    therm = subprocess.run(["pmset", "-g", "therm"], capture_output=True, text=True).stdout
    batt = subprocess.run(["pmset", "-g", "batt"], capture_output=True, text=True).stdout
    st = os.statvfs("/")
    return {"avail_gib": round(avail, 2), "swap_used_gib": round(swap_used, 2),
            "thermal_warning": "No thermal warning level has been recorded" not in therm
                               or "No performance warning level has been recorded" not in therm,
            "ac_power": "AC Power" in batt, "disk_free_gib": round(st.f_bavail * st.f_frsize / 2 ** 30, 1)}


def guard(start: dict, deadline: float) -> str | None:
    r = resources()
    if r["avail_gib"] < 4.0:
        return f"memory headroom {r['avail_gib']} GiB < 4"
    if r["swap_used_gib"] - start["swap_used_gib"] > 1.0:
        return f"swap grew {r['swap_used_gib'] - start['swap_used_gib']:.2f} GiB > 1"
    if r["thermal_warning"]:
        return "thermal or performance warning recorded"
    if not r["ac_power"]:
        return "not on AC power"
    if r["disk_free_gib"] < 20:
        return "disk free < 20 GiB"
    if time.time() > deadline:
        return "wall-clock budget reached"
    return None


# ---- LM Studio control (Q3 only) ---------------------------------------------------------------------------------
def lms(*args, timeout=300) -> float:
    t0 = time.monotonic()
    subprocess.run([LMS_CLI, *args], check=True, capture_output=True, timeout=timeout)
    return round(time.monotonic() - t0, 3)


def loaded() -> list:
    with urllib.request.urlopen(LMS_URL + "/api/v0/models", timeout=10) as r:
        return [m["id"] for m in json.loads(r.read())["data"] if m.get("state") == "loaded"]


def to_gemma() -> dict:
    t = {"unload_s": lms("unload", PRIMARY)}
    t["load_s"] = lms("load", FALLBACK_KEY, "-c", "8192", "--parallel", "1", "--identifier", FALLBACK_ID, "-y")
    return t


def to_qwen() -> dict:
    t = {}
    if FALLBACK_ID in loaded():
        t["unload_s"] = lms("unload", FALLBACK_ID)
    if PRIMARY not in loaded():
        t["load_s"] = lms("load", PRIMARY, "-c", "8192", "--parallel", "4", "-y")
    return t


# ---- provider adapter ---------------------------------------------------------------------------------------------
def to_native(messages) -> list:
    out, k = [{"role": "system", "content": SYSTEM_NATIVE}], 0
    for m in messages:
        if m["role"] == "system":
            continue
        if m["role"] == "assistant":
            if m.get("prefix"):
                raise ValueError("assistant-prefix continuation is not supported by the native adapter (L5 excluded)")
            c = parse_call(m["content"])
            if c and not c.get("done"):
                k += 1
                out.append({"role": "assistant", "content": "", "tool_calls": [{"id": f"call_{k}", "type": "function",
                            "function": {"name": c["tool"], "arguments": json.dumps(c["args"], sort_keys=True)}}]})
            else:
                out.append({"role": "assistant", "content": m["content"]})
        elif m["role"] == "tool":
            out.append({"role": "tool", "tool_call_id": f"call_{k}", "content": m["content"]})
        else:
            out.append(m)
    return out


class LMStudioBackend:
    """One real generation per call (non-streaming upstream). Logs every upstream call to <logdir>/upstream.jsonl."""

    def __init__(self, model: str, logdir: str, swap: bool = False):
        self.model, self.logdir, self.swap, self.swapped = model, logdir, swap, None
        os.makedirs(logdir, exist_ok=True)
        self.fd = os.open(os.path.join(logdir, "upstream.jsonl"), os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o644)

    def generate(self, body):
        if self.swap and self.swapped is None:          # cold fallback: the local primary must make room first
            self.swapped = to_gemma()
            os.write(self.fd, (json.dumps({"swap": self.swapped}) + "\n").encode())
        req = {"model": self.model, "messages": to_native(body["messages"]), "tools": TOOLS, "stream": False, **GEN}
        t0 = time.monotonic()
        r = urllib.request.Request(LMS_URL + "/v1/chat/completions", data=json.dumps(req).encode(),
                                   headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(r, timeout=300) as resp:
            d = json.loads(resp.read())
        dt = round(time.monotonic() - t0, 4)
        msg = d["choices"][0]["message"]
        calls = msg.get("tool_calls") or []
        if calls:
            f = calls[0]["function"]
            try:
                text = json.dumps({"tool": f["name"], "args": json.loads(f["arguments"] or "{}")}, sort_keys=True)
            except ValueError:
                text = f["arguments"]                    # unparseable arguments -> runtime sees bad_output
        else:
            text = json.dumps({"done": True})
        u = d.get("usage") or {}
        step = step_index(body["messages"])
        os.write(self.fd, (json.dumps({"step": step, "model": self.model, "latency_s": dt, "n_tool_calls": len(calls),
                                       "content": (msg.get("content") or "")[:200], "text": text, "id": d.get("id"),
                                       "finish": d["choices"][0].get("finish_reason"), "usage": u}, sort_keys=True) + "\n").encode())
        return {"text": text, "step": step, "prefix_ok": True, "prompt_tokens": u.get("prompt_tokens", 0),
                "completion_tokens": u.get("completion_tokens", 0)}


class Refuse:
    """Primary backend when the primary model is not loaded (Q3a): must never be reached (every request is faulted)."""

    def generate(self, body):
        raise RuntimeError("primary upstream reached during a whole-task outage")


# ---- one episode --------------------------------------------------------------------------------------------------
def ledger(workdir: str) -> list:
    db = sqlite3.connect(os.path.join(workdir, "server.db"))
    rows = [{"tool": t, "sig": s} for t, s in db.execute("SELECT tool, sig FROM ledger WHERE event='applied' ORDER BY seq")]
    db.close()
    return rows


def decisions(workdir: str) -> list:
    """Accepted model decisions per (attempt, step) from the agent journal, in order."""
    db = sqlite3.connect(os.path.join(workdir, "journal.db"))
    rows = [(a, s, json.loads(d)) for a, s, d in db.execute("SELECT attempt, step, data FROM j WHERE kind='llm' ORDER BY seq")]
    db.close()
    return [{"attempt": a, "step": s, "text": d["text"], "model": d["model"]} for a, s, d in rows]


def run_episode_l(task, baseline, fault, workdir, seed, primary_backend, fallback_backend=None, max_restarts=3):
    os.makedirs(workdir, exist_ok=True)
    cfg = BASELINES[baseline]
    ts = ToolServer(workdir).start()
    servers = []
    try:
        base = {"plan": task["plan"], "profile": {}, "chunk_chars": 8}
        p = MockLLMServer({**base, "faults": [fault.to_dict()] if fault is not None and fault.cls in LLM_SIDE else [],
                           "logdir": os.path.join(workdir, "llm_primary")}, backend=primary_backend).start()
        servers.append(p)
        llm = LLMClient(p.url, "primary", stream=True, **TIMEOUTS)
        fb = None
        if cfg.fallback and fallback_backend is not None:
            f = MockLLMServer({**base, "faults": [], "logdir": os.path.join(workdir, "llm_fallback")},
                              backend=fallback_backend).start()
            servers.append(f)
            fb = LLMClient(f.url, "fallback", stream=True, **TIMEOUTS)
        journal = Journal(os.path.join(workdir, "journal.db"))
        trace, rp, budget = Trace(), RetryPolicy(seed=seed), RetryBudget()
        claim = os.path.join(workdir, "claim.json")
        crash_times, status, attempt = [], "running", 0
        trace.add("start", task=task["id"], baseline=baseline, fault=fault.to_dict() if fault else None)
        while True:
            attempt += 1
            af = fault if (fault is not None and fault.cls in ("F10", "F9t") and attempt == 1) else None
            rt = Runtime(task, cfg, llm, ts.client(), journal, trace, rp, budget, attempt_no=attempt, service=None,
                         fallback_llm=fb, agent_fault=af, claim_path=claim)
            try:
                rt.run(); status = "finished"; break
            except AgentCrash as e:
                crash_times.append(time.time()); trace.add("agent_down", why=str(e)[:60])
                if cfg.restart is None:
                    status = "agent_down"; break
                if attempt > max_restarts:
                    status = "restart_budget_exhausted"; break
                trace.add("agent_restart", attempt=attempt + 1, mode=cfg.restart)
            except EpisodeFailed as e:
                status = f"failed:{e}"; trace.add("failed", why=str(e)); break
        journal.close()
        verdict = checker.check(task, workdir, crash_times)
        ups = [json.loads(x) for d in ("llm_primary", "llm_fallback")
               for x in (open(os.path.join(workdir, d, "upstream.jsonl")) if os.path.exists(os.path.join(workdir, d, "upstream.jsonl")) else [])]
        return {"status": status, "verdict": verdict, "trace": trace.events, "timing": trace.timing,
                "ledger": ledger(workdir), "decisions": decisions(workdir), "upstream": ups}
    finally:
        for s in servers:
            s.stop()
        ts.stop()


# ---- design (frozen in R1L_FREEZE.json) ---------------------------------------------------------------------------
def design(block: str) -> list:
    out = []
    if block == "Q1":
        for fam in FAMILIES:
            for seed in SEEDS:
                n = len(make_task(fam, seed, allow="LFR-test")["plan"])
                b = {"block": "Q1", "family": fam, "seed": seed, "repeat": 1}
                out += [{**b, "cls": None, "at": None, "baseline": "L2", "rep": r} for r in ("a", "b")]
                for cls in ("F5", "F9", "F10"):
                    at = points(n, cls, seed)[0]               # tier-M point p0: same triple as the mock run
                    bls = ["L1", "L2", "L3k", "L4"] + (["L3"] if cls == "F10" else [])
                    out += [{**b, "cls": cls, "at": at, "baseline": bl, "rep": "a"} for bl in bls]
    elif block == "Q3a":
        for fam in FAMILIES:
            for seed in SEEDS:
                b = {"block": "Q3a", "family": fam, "seed": seed}
                out.append({**b, "cls": None, "at": None, "repeat": 1, "baseline": "L2", "rep": "gemma_ref"})
                out += [{**b, "cls": "F4", "at": 1, "repeat": 1000, "baseline": bl, "rep": "a"} for bl in ("L4", "L6")]
    elif block == "Q3b":
        for fam in FAMILIES:
            for seed in Q3B_SEEDS:
                n = len(make_task(fam, seed, allow="LFR-test")["plan"])
                at = points(n, "F4", seed)[0]                  # tier-M S1 point p0
                at = at if at > 1 else 2                       # mid-task: at least one primary step first
                b = {"block": "Q3b", "family": fam, "seed": seed, "cls": "F4", "at": at, "repeat": 1000, "rep": "a"}
                out += [{**b, "baseline": bl} for bl in ("L4", "L6")]
    for t in out:
        t["id"] = f"{t['block']}|{t['family']}-{t['seed']}|{t['cls']}|at{t['at']}|{t['baseline']}|{t['rep']}"
    random.Random(f"lfr-r1l|{block}").shuffle(out)
    return out


def run_one(t, scratch):
    task = make_task(t["family"], t["seed"], allow="LFR-test")
    fault = make_fault(t["cls"], t["at"], t["repeat"]) if t["cls"] else None
    if fault is not None and t["cls"] == "F4":
        fault = Fault("F4", t["at"], t["repeat"], {"status": 503})
    wd = tempfile.mkdtemp(prefix="ep_", dir=scratch)
    rec = {k: t[k] for k in ("id", "block", "family", "seed", "cls", "at", "repeat", "baseline", "rep")}
    t0 = time.monotonic()
    fb = None
    try:
        if t["block"] == "Q1":
            pb = LMStudioBackend(PRIMARY, os.path.join(wd, "llm_primary"))
        elif t["block"] == "Q3a":
            if t["rep"] == "gemma_ref":
                pb, fault = LMStudioBackend(FALLBACK_ID, os.path.join(wd, "llm_primary")), None
            else:
                pb = Refuse()
                fb = LMStudioBackend(FALLBACK_ID, os.path.join(wd, "llm_fallback"))
        else:                                              # Q3b: Qwen until the outage; the fallback swaps models
            pb = LMStudioBackend(PRIMARY, os.path.join(wd, "llm_primary"))
            fb = LMStudioBackend(FALLBACK_ID, os.path.join(wd, "llm_fallback"), swap=True)
        jseed = t["seed"] * 1000 + (int(t["cls"][1:]) if t["cls"] else 0) * 10
        r = run_episode_l(task, t["baseline"], fault, wd, jseed, pb, fb)
        v = r["verdict"]
        rec.update(status=r["status"], category=v["category"], verdict=v, ledger=r["ledger"], decisions=r["decisions"],
                   upstream=r["upstream"], symptoms=sorted({e["symptom"] for e in r["trace"] if e["kind"] == "llm_err"}),
                   fallback="fallback" in {e["kind"] for e in r["trace"]},
                   events=[e["kind"] for e in r["trace"]])
    except Exception as e:  # noqa: BLE001
        rec.update(status="harness_error", category="harness_error", error=f"{type(e).__name__}: {e}",
                   tb=traceback.format_exc()[-1200:].replace(os.path.expanduser("~"), "~"))
    finally:
        if t["block"] == "Q3b" and t["baseline"] == "L6":
            rec["restore"] = to_qwen()                     # back to the everyday model before the next episode
    rec["elapsed_s"] = round(time.monotonic() - t0, 3)
    rec["resources"] = resources()
    shutil.rmtree(wd, ignore_errors=True)
    return rec


def _worker(k, shard, path, deadline, start_res, stop_flag):
    scratch = tempfile.mkdtemp(prefix=f"lfr_r1l_w{k}_")
    with open(path, "a") as f:
        for t in shard:
            if stop_flag.value:
                break
            why = guard(start_res, deadline)
            if why:
                stop_flag.value = 1
                f.write(json.dumps({"id": "STOP", "worker": k, "why": why, "resources": resources()}) + "\n"); f.flush()
                break
            rec = run_one(t, scratch)
            f.write(json.dumps(rec, sort_keys=True) + "\n"); f.flush()
    shutil.rmtree(scratch, ignore_errors=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--block", choices=["Q1", "Q3a", "Q3b", "pilot"], required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--workers", type=int, default=None)
    ap.add_argument("--deadline", type=float, required=True, help="epoch seconds; no episode starts after it")
    a = ap.parse_args()
    out = os.path.join(a.out, a.block)
    os.makedirs(out, exist_ok=True)
    workers = a.workers or {"Q1": 2, "Q3a": 1, "Q3b": 1}.get(a.block, 1)
    if a.block == "Q1" or a.block == "Q3b":
        assert PRIMARY in loaded(), "Q1/Q3b need the everyday primary loaded"
    if a.block == "Q3a":
        assert FALLBACK_ID in loaded() and PRIMARY not in loaded(), "Q3a needs Gemma loaded and Qwen unloaded"
    tr = design(a.block)
    path = lambda k: os.path.join(out, f"episodes.w{k}.jsonl")  # noqa: E731
    done = {json.loads(x)["id"] for k in range(workers) if os.path.exists(path(k)) for x in open(path(k))}
    tr = [t for t in tr if t["id"] not in done]
    start = resources()
    json.dump({"block": a.block, "n": len(tr), "workers": workers, "start_resources": start, "gen": GEN, "timeouts": TIMEOUTS,
               "started": time.strftime("%Y-%m-%dT%H:%M:%S%z")}, open(os.path.join(out, "run_meta.json"), "w"), indent=1)
    flag = mp.Value("i", 0)
    procs = [mp.Process(target=_worker, args=(k, tr[k::workers], path(k), a.deadline, start, flag)) for k in range(workers)]
    for p in procs:
        p.start()
    for p in procs:
        p.join()
    print(json.dumps({"done": True, "exitcodes": [p.exitcode for p in procs], "stopped": bool(flag.value)}))


if __name__ == "__main__":
    main()
