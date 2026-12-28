"""Agent runtime with the R1 baselines L0-L6 (R1_PROTOCOL.md section 2). Existing mechanisms only; no new algorithm.

  L0  no recovery            any failure ends the episode
  L1  fixed retry            backoff + full jitter + Retry-After; LLM and tool requests re-sent WITHOUT keys
  L2  retry + idempotency    L1 + stable request id per logical LLM request + idempotency key per tool step
                             + key-status lookup before any tool re-dispatch
  L3  restart + replay       no in-process retry: any failure restarts agent (and the model service if it is
                             down) and replays the task from step 0, re-dispatching tools without keys
  L3k                        L3 with idempotency keys (control)
  L4  durable checkpoint     L2 + journal resume after an agent failure (reconcile open intents by key) +
                             model-service restart when the service is down
  L5  same-model resume      L4 + continue an interrupted stream from the journalled partial text (assistant
                             prefix). The partial is never dispatched; only a complete, parsed call is
  L6  compatible fallback    L4 + switch to a declared fallback model (text transcript only, no KV) when the
                             primary's retry budget is exhausted

The agent learns its next action only from the LLM output (it never reads task['plan']).
"""
from __future__ import annotations

import json
import socket
import time
from dataclasses import dataclass, replace

from lfr.client import LLMError, RetryBudget, RetryPolicy

SYSTEM = ("You are a tool-using agent. Each turn, reply with exactly one JSON object: "
          '{"tool": <name>, "args": {...}} to call a tool, or {"done": true} when the task is complete.')


@dataclass(frozen=True)
class Cfg:
    name: str
    retry: bool = False
    keys: bool = False
    restart: str | None = None          # None | "replay" | "resume"
    service_restart: bool = False
    continue_partial: bool = False
    fallback: bool = False


_L4 = Cfg("L4", retry=True, keys=True, restart="resume", service_restart=True)
BASELINES = {
    "L0": Cfg("L0"),
    "L1": Cfg("L1", retry=True),
    "L2": Cfg("L2", retry=True, keys=True),
    "L3": Cfg("L3", restart="replay", service_restart=True),
    "L3k": Cfg("L3k", keys=True, restart="replay", service_restart=True),
    "L4": _L4,
    "L5": replace(_L4, name="L5", continue_partial=True),
    "L6": replace(_L4, name="L6", fallback=True),
}


class EpisodeFailed(Exception):
    pass


class AgentCrash(Exception):
    """Injected agent failure (F10) or a crash-only restart request (L3)."""


class _ToolConnLost(ConnectionError):
    pass


def parse_call(text: str):
    try:
        d = json.loads(text)
    except ValueError:
        return None
    if isinstance(d, dict) and (d.get("done") is True or (isinstance(d.get("tool"), str) and isinstance(d.get("args"), dict))):
        return d
    return None


class Runtime:
    def __init__(self, task, cfg: Cfg, llm, tools, journal, trace, policy: RetryPolicy, budget: RetryBudget,
                 attempt_no: int = 1, service=None, fallback_llm=None, agent_fault=None, claim_path=None,
                 max_tool_tries: int = 4, loading_budget: int = 200, max_steps: int = 32):
        self.task, self.cfg, self.llm, self.tools, self.j, self.trace = task, cfg, llm, tools, journal, trace
        self.policy, self.budget, self.attempt_no, self.service = policy, budget, attempt_no, service
        self.fallback_llm, self.fault, self.claim_path = fallback_llm, agent_fault, claim_path
        self.max_tool_tries, self.loading_budget, self.max_steps = max_tool_tries, loading_budget, max_steps
        self.retry_i = 0

    # ------------------------------------------------------------------------------------------------------------
    def run(self):
        msgs = [{"role": "system", "content": SYSTEM}, {"role": "user", "content": self.task["instruction"]}]
        llm_d, out_d, open_d = self.j.recovered_state() if self.cfg.restart == "resume" else ({}, {}, {})
        if llm_d or out_d:
            self.trace.add("resume", durable_steps=sorted(out_d), open_intents=sorted(open_d))
        step = 0
        while step < self.max_steps:
            if step in out_d:
                text, res = llm_d[step]["text"], out_d[step]["result"]
            elif step in open_d:
                text, res = llm_d[step]["text"], self._reconcile(step, open_d[step])
            else:
                if step in llm_d:                         # accepted LLM output is durable: do not regenerate
                    text = llm_d[step]["text"]; call = parse_call(text)
                    self.trace.add("llm_from_journal", step=step)
                else:
                    text, call = self._llm_step(step, msgs)
                if call.get("done"):
                    self.j.write(self.attempt_no, "claim", step, {"claimed_success": True})
                    if self.claim_path:
                        json.dump({"claimed_success": True}, open(self.claim_path, "w"))
                    self.trace.add("done", step=step)
                    return True
                res = self._tool_step(step, call)
            msgs += [{"role": "assistant", "content": text}, {"role": "tool", "content": json.dumps(res, sort_keys=True)}]
            step += 1
        raise EpisodeFailed("step limit")

    # ------------------------------------------------------------------------------------------------------------
    def _fail(self, why):
        if self.cfg.restart == "replay":
            self.trace.add("restart_requested", why=why)
            if self.service is not None and why == "refused":
                self.service.restart(); self.trace.add("service_restart")
            raise AgentCrash(why)
        raise EpisodeFailed(why)

    def _sleep(self, retry_after=None):
        d = self.policy.delay(self.retry_i, retry_after)
        self.retry_i += 1
        self.trace.add("backoff", delay=d)
        time.sleep(d)

    def _llm_step(self, step, msgs):
        client, model = self.llm, "primary"
        logical = f"{self.task['id']}/s{step}"
        tries, partial, loading_waits = 0, "", 0
        while True:
            tries += 1
            rid = logical if self.cfg.keys else f"{logical}/a{self.attempt_no}.{tries}"
            m = msgs + ([{"role": "assistant", "content": partial, "prefix": True}] if partial else [])
            try:
                comp = client.complete(m, rid, tries)
                text = partial + comp.text
                call = parse_call(text)
                if comp.finish_reason == "length" or call is None:
                    raise LLMError("bad_output", f"finish={comp.finish_reason}")
                self.budget.on_success()
                self.trace.add("llm_ok", step=step, tries=tries, model=model, continued=bool(partial))
                self.j.write(self.attempt_no, "llm", step, {"text": text, "model": model})
                return text, call
            except LLMError as e:
                self.trace.add("llm_err", step=step, tries=tries, symptom=e.symptom, status=e.status)
                if not self.cfg.retry or e.symptom == "http4xx":
                    self._fail(e.symptom)
                if e.symptom == "partial" and self.cfg.continue_partial:
                    partial = partial + e.partial_text
                    self.trace.add("keep_partial", chars=len(partial))
                else:
                    partial = ""
                if e.symptom == "refused" and self.cfg.service_restart and self.service is not None:
                    self.service.restart(); self.trace.add("service_restart")
                if e.symptom == "loading":                 # readiness wait: bounded separately, not a failure
                    loading_waits += 1; tries -= 1
                    if loading_waits > self.loading_budget:
                        self._fail("loading")
                    self._sleep(e.retry_after_s)
                    continue
                self.budget.on_failure()
                if tries >= self.policy.max_attempts or not self.budget.allow():
                    if self.cfg.fallback and self.fallback_llm is not None and client is not self.fallback_llm:
                        client, model, tries, partial = self.fallback_llm, "fallback", 0, ""
                        self.trace.add("fallback", step=step)
                        continue
                    self._fail("retries_exhausted")
                self._sleep(e.retry_after_s)

    # ------------------------------------------------------------------------------------------------------------
    def _tool_step(self, step, call):
        tool, args = call["tool"], call["args"]
        key = f"{self.task['id']}/t{step}" if self.cfg.keys else None
        if "hosted_result" in call:                        # the provider already executed it inside the model call
            self.j.write(self.attempt_no, "intent", step, {"tool": tool, "args": args, "key": None, "hosted": True})
            self.j.write(self.attempt_no, "outcome", step, {"result": call["hosted_result"], "hosted": True})
            self.trace.add("tool_hosted", step=step, tool=tool)
            return call["hosted_result"]
        self.j.write(self.attempt_no, "intent", step, {"tool": tool, "args": args, "key": key})
        lose = self.fault is not None and self.fault.cls == "F9t" and self.fault.at == step

        def on_sent():
            raise _ToolConnLost("connection lost after send (injected)")

        tries, res = 0, None
        while res is None:
            tries += 1
            try:
                if tries > 1 and key is not None:
                    st = self.tools.lookup(key)
                    self.trace.add("tool_lookup", step=step, status=st["status"])
                    if st["status"] == "applied":
                        res = st["result"]; break
                    if st["status"] == "pending":
                        if tries >= self.max_tool_tries * 4:
                            self._fail("tool_pending")
                        self._sleep(); continue
                r = self.tools.call(tool, args, key=key, on_sent=on_sent if (lose and tries == 1) else None)
                if r.get("status") == "pending":
                    self.trace.add("tool_pending", step=step)
                    self._sleep(); continue
                res = r
            except (ConnectionError, OSError, socket.timeout) as e:
                self.trace.add("tool_err", step=step, tries=tries, err=type(e).__name__)
                if not self.cfg.retry or tries >= self.max_tool_tries:
                    self._fail("tool_error")
                time.sleep(0.05)                           # let an in-flight delivery land before re-checking
        self.trace.add("tool_ok", step=step, tool=tool, tries=tries, dedup=bool(res.get("dedup")))
        if self.fault is not None and self.fault.cls == "F10" and self.fault.at == step:
            self.trace.add("agent_crash", step=step)
            raise AgentCrash("injected F10: effect applied, outcome not yet durable")
        self.j.write(self.attempt_no, "outcome", step, {"result": res})
        return res

    def _reconcile(self, step, intent):
        key = intent.get("key")
        if key is None:
            self.trace.add("reconcile_nokey", step=step)
            return self._tool_step(step, {"tool": intent["tool"], "args": intent["args"]})
        for _ in range(self.max_tool_tries * 4):
            st = self.tools.lookup(key)
            self.trace.add("reconcile", step=step, status=st["status"])
            if st["status"] == "applied":
                self.j.write(self.attempt_no, "outcome", step, {"result": st["result"], "reconciled": True})
                return st["result"]
            if st["status"] == "absent":
                return self._tool_step(step, {"tool": intent["tool"], "args": intent["args"]})
            self._sleep()
        self._fail("reconcile_pending")
