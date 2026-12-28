"""Tool-calling agent loop: decide -> validate -> execute (with bounded recovery) -> observe.

Recovery policy (decided from the error kind, never from page text):

* idempotent tools (server annotation ``idempotentHint``): retried up to
  ``budget.max_retries`` times on transient errors, with backoff;
* browser crashed / not running: ``browser_open`` at the last known URL once, then an
  idempotent call is repeated; a non-idempotent call (click, type) is **not**
  repeated, the planner is told the session was restored instead;
* MCP transport failure: the server is respawned (``max_reconnects``), the browser
  restored, and the same idempotent / non-idempotent rule applies;
* stale / missing / non-interactable element: no retry; a fresh ``browser_get_page``
  is attached to the observation so the planner can pick a new ref;
* click/type timeout: no retry (the action may have happened); state is re-read;
* approval_required / policy_denied / permission_required: never retried, recorded
  as a skipped operation;
* a (tool, args) pair that already failed twice is not executed again (breaker), and
  the run stops after ``max_failures`` failed calls or ``max_invalid`` consecutive
  invalid model replies.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import time
from collections import Counter
from dataclasses import asdict, dataclass, field

import jsonschema

from ..action_log import redact
from ..errors import NEEDS_REOBSERVE, TERMINAL, TRANSIENT, ErrorKind
from .mcp_client import McpSession, Observation
from .orchestrator import (
    CHECK_SYSTEM_P3,
    AgentState,
    OrchestratorConfig,
    check_finish,
    duplicate_check,
    plan_subgoals,
    ref_suggestion,
    render_progress,
    render_state,
    reopen_notice,
    semantic_finish_check,
    update_after_read,
    evidence_check,
    extract_facts,
    is_list_page,
    plan_subgoals_compact,
    render_facts,
    render_inventory,
    render_state_compact,
    update_compact,
)
from .planner import Decision, Planner, Step, as_tool_specs


@dataclass
class Budget:
    max_steps: int = 15
    max_seconds: float = 240.0
    max_failures: int = 6
    max_invalid: int = 3
    max_retries: int = 2
    max_reconnects: int = 1
    tool_timeout_s: float = 45.0
    backoff_s: float = 0.5


@dataclass
class RunReport:
    task: str
    planner: str
    planner_kind: str
    success_claimed: bool = False
    answer: str | None = None
    stop_reason: str = ""
    steps: int = 0
    tool_calls: int = 0  # executed calls requested by the planner
    tool_ok: int = 0
    tool_failed: int = 0
    error_kinds: dict = field(default_factory=dict)
    invalid_decisions: int = 0
    text_parsed_calls: int = 0
    blocked_repeats: int = 0
    retries: int = 0
    recoveries_attempted: int = 0
    recoveries_succeeded: int = 0
    reconnects: int = 0
    auto_reobserve: int = 0
    skipped_needs_approval: list = field(default_factory=list)
    llm_ms: float = 0.0
    tool_ms: float = 0.0
    wall_ms: float = 0.0
    trace: list = field(default_factory=list)
    # Phase 2 orchestrator metrics
    variant: str = "B0"
    repeated_actions: int = 0  # executed non-read calls whose exact (tool, args) occurred earlier
    duplicate_consecutive: int = 0  # identical call with identical result right after itself
    blocked_duplicates: int = 0
    reopened_pages: int = 0
    pages_read: int = 0
    max_stall: int = 0
    finish_rejections: int = 0
    verifier_flagged: str | None = None
    verifier_notes: int = 0
    aux_calls: int = 0
    aux_ms: float = 0.0
    orch_note_chars: int = 0
    subgoals: list = field(default_factory=list)
    subgoals_done: int = 0
    facts: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return asdict(self)


class AgentLoop:
    def __init__(self, session: McpSession, planner: Planner, budget: Budget | None = None,
                 include_tools: set[str] | None = None, verbose: bool = False, orch: OrchestratorConfig | None = None):
        self.s = session
        self.planner = planner
        self.b = budget or Budget()
        self.include = include_tools
        self.verbose = verbose
        self._idem: dict[str, bool] = {}
        self._last_url: str | None = None  # client-side memory, survives a server respawn
        self.orch = orch or OrchestratorConfig()
        self.state: AgentState | None = None

    def _refresh_specs(self) -> list[dict]:
        self._idem = {t.name: bool(t.annotations and t.annotations.idempotent_hint) for t in self.s.tools}
        return as_tool_specs(self.s.tool_specs(), self.include)

    def validate(self, d: Decision, specs: list[dict]) -> str | None:
        spec = next((s for s in specs if s["name"] == d.tool), None)
        if spec is None:
            return f"unknown tool '{d.tool}'"
        try:
            jsonschema.validate(d.args, spec["input_schema"])
        except jsonschema.ValidationError as e:
            path = ".".join(str(p) for p in e.absolute_path) or "(arguments)"
            return f"invalid arguments at {path}: {e.message[:200]}"
        return None

    async def run(self, task: str) -> RunReport:
        rep = RunReport(task=task, planner=self.planner.name, planner_kind=self.planner.kind, variant=self.orch.name)
        specs = self._refresh_specs()
        history: list[Step] = []
        failures: Counter = Counter()
        consecutive_invalid = 0
        cfg = self.orch
        st = AgentState(max_steps=self.b.max_steps)
        self.state = st
        dup_log: list = []  # (call key, result hash) of executed calls
        finish_rejections = 0
        t_start = time.perf_counter()
        aux = hasattr(self.planner, "complete_json")
        if cfg.state_manager and aux and cfg.state_mode in ("llm", "compact"):
            plan = plan_subgoals if cfg.state_mode == "llm" else plan_subgoals_compact
            st.subgoals, meta = await plan(self.planner, task)
            self._aux(rep, meta)
            rep.subgoals = list(st.subgoals)

        def attach_notes(step: Step, notes: list[str]) -> None:
            parts = [n for n in notes if n]
            if cfg.progress_tracker:
                parts.append(render_progress(st, cfg))
            if cfg.link_inventory:
                inv = render_inventory(st)
                if inv:
                    parts.append(inv)
            if cfg.state_manager:
                if cfg.state_mode == "llm":
                    parts.append(render_state(st))
                elif cfg.state_mode == "compact":
                    parts.append(render_state_compact(st))
                else:
                    f = render_facts(st)
                    if f:
                        parts.append(f)
            if parts:
                step.orch_note = "\n".join(parts)
                rep.orch_note_chars += len(step.orch_note)

        while True:
            if rep.steps >= self.b.max_steps:
                rep.stop_reason = "step_budget"
                break
            if time.perf_counter() - t_start > self.b.max_seconds:
                rep.stop_reason = "time_budget"
                break
            rep.steps += 1
            d = await self.planner.decide(task, history, specs)
            rep.llm_ms += d.llm_ms
            if d.parsed_from_text:
                rep.text_parsed_calls += 1
            if d.kind == "finish":
                if cfg.verifier and d.success:
                    msg = check_finish(st, cfg, d.answer or "", task)
                    if msg is None and cfg.evidence_check:
                        msg = evidence_check(st, d.answer or "", task)
                    advisory = False
                    if (msg is None and cfg.state_manager and cfg.semantic_check and aux
                            and ((cfg.strict_finish and cfg.semantic_binding) or finish_rejections < cfg.max_finish_rejections)):
                        msg, meta = await semantic_finish_check(self.planner, st, task, d.answer or "",
                                                         CHECK_SYSTEM_P3 if cfg.strict_finish else None)
                        self._aux(rep, meta)
                        advisory = bool(msg) and not cfg.semantic_binding
                    if msg and finish_rejections < cfg.max_finish_rejections:
                        finish_rejections += 1
                        rep.finish_rejections += 1
                        rep.trace.append({"step": rep.steps, "finish_rejected": msg[:300], "answer": (d.answer or "")[:300]})
                        stp = Step(d, None, note=msg)
                        history.append(stp)
                        attach_notes(stp, [])
                        continue
                    if msg:
                        rep.verifier_flagged = msg[:300]
                        if cfg.strict_finish and not advisory:  # Phase 3: deterministic checks are binding
                            rep.success_claimed = False
                            rep.answer = d.answer
                            rep.stop_reason = "unverified_finish"
                            rep.trace.append({"step": rep.steps, "finish": True, "success": False, "unverified": True,
                                              "answer": (d.answer or "")[:300]})
                            break
                rep.success_claimed = bool(d.success)
                rep.answer = d.answer
                rep.stop_reason = "finished" if d.success else "planner_gave_up"
                rep.trace.append({"step": rep.steps, "finish": True, "success": d.success, "answer": (d.answer or "")[:300]})
                break
            err = d.error if d.kind == "invalid" else self.validate(d, specs)
            if err:
                rep.invalid_decisions += 1
                consecutive_invalid += 1
                rep.trace.append({"step": rep.steps, "invalid": err, "tool": d.tool, "raw": (d.raw or "")[:200]})
                stp = Step(d, None, note=f"Your previous reply was rejected: {err}. Call exactly one valid tool.")
                history.append(stp)
                attach_notes(stp, [])
                if consecutive_invalid >= self.b.max_invalid:
                    rep.stop_reason = "invalid_decisions"
                    break
                if cfg.verifier and cfg.stall_counts_invalid:
                    st.stall += 1
                    rep.max_stall = max(rep.max_stall, st.stall)
                    if st.stall >= cfg.stall_terminate:
                        rep.stop_reason = "no_progress"
                        rep.answer = f"terminated by verifier: no new information for {st.stall} steps"
                        break
                continue
            consecutive_invalid = 0
            key = d.tool + json.dumps(d.args, sort_keys=True)
            if failures[key] >= 2:
                rep.blocked_repeats += 1
                obs = Observation(d.tool, d.args, False, error_kind=ErrorKind.INVALID_ARGUMENTS,
                                  error="This exact call already failed twice; it was not executed again. Choose a different action.")
                stp = Step(d, obs)
                history.append(stp)
                attach_notes(stp, [])
                rep.trace.append({"step": rep.steps, "tool": d.tool, "blocked_repeat": True})
                if rep.blocked_repeats >= 3:
                    rep.stop_reason = "repeated_failures"
                    break
                continue
            if any(k == key for k, _ in dup_log) and d.tool != "browser_get_page":
                rep.repeated_actions += 1
            if cfg.verifier:
                n_same, block = duplicate_check(dup_log, d.tool, d.args, self._idem.get(d.tool, False))
                if block:
                    rep.blocked_duplicates += 1
                    hint = ("If you already have the information, call finish now."
                            if (not cfg.state_manager or len(st.pending()) <= 1) else f"Next pending subgoal: {st.phase()}.")
                    obs = Observation(d.tool, d.args, False, error_kind=ErrorKind.INVALID_ARGUMENTS,
                                      error="VERIFIER: this exact call returned the same result 3 times in a row; it was not "
                                            f"executed again. {hint}")
                    st.stall += 1  # a blocked call is a step without new information
                    rep.max_stall = max(rep.max_stall, st.stall)
                    stp = Step(d, obs)
                    history.append(stp)
                    attach_notes(stp, [])
                    rep.trace.append({"step": rep.steps, "tool": d.tool, "blocked_duplicate": True})
                    if st.stall >= cfg.stall_terminate:
                        rep.stop_reason = "no_progress"
                        rep.answer = f"terminated by verifier: no new information for {st.stall} steps"
                        break
                    continue
            obs = await self.execute(d.tool, d.args, rep)
            rep.tool_calls += 1
            rep.tool_ms += obs.elapsed_ms
            if obs.ok:
                rep.tool_ok += 1
            else:
                rep.tool_failed += 1
                failures[key] += 1
                k = obs.error_kind.value if obs.error_kind else "unknown"
                rep.error_kinds[k] = rep.error_kinds.get(k, 0) + 1
                if obs.error_kind in (ErrorKind.APPROVAL_REQUIRED, ErrorKind.POLICY_DENIED):
                    rep.skipped_needs_approval.append({"tool": d.tool, "args": redact(d.args), "kind": k, "reason": (obs.error or "")[:200]})
            rh = hashlib.sha1(json.dumps([obs.ok, obs.error_kind.value if obs.error_kind else None,
                                          (obs.data or {}).get("url"), (obs.data or {}).get("text")], default=str).encode()).hexdigest()
            prev_same = bool(dup_log) and dup_log[-1][0] == key and dup_log[-1][1] == rh
            dup_log.append((key, rh))
            if prev_same:
                rep.duplicate_consecutive += 1
            ev = st.update(rep.steps, d.tool, d.args, obs)
            rep.max_stall = max(rep.max_stall, st.stall)
            notes: list[str] = []
            if cfg.verifier:
                sug = ref_suggestion(st, obs)
                if sug:
                    notes.append(sug)
                if ev["reopened"]:
                    notes.append(reopen_notice(st, ev["reopened"]))
                if prev_same:
                    notes.append("VERIFIER: this call returned exactly the same result as the previous identical call.")
                if st.stall >= cfg.stall_notice:
                    notes.append(f"VERIFIER: no new information in the last {st.stall} steps. Change approach, or finish "
                                 f"(success=false if the task cannot be completed).")
                rep.verifier_notes += len(notes)
            if cfg.state_manager and aux and ev["new_page"] and st.current_url in st.pages:
                page = st.pages[st.current_url]
                meta = None
                if cfg.state_mode == "llm":
                    meta = await update_after_read(self.planner, st, task, page)
                elif cfg.state_mode == "compact":
                    meta = await update_compact(self.planner, st, task, page)
                elif not is_list_page(st, page.url):  # selective: facts only from new content pages
                    meta = await extract_facts(self.planner, st, task, page)
                if meta is not None:
                    self._aux(rep, meta)
            rep.trace.append({"step": rep.steps, "tool": d.tool, "args": redact(d.args), "ok": obs.ok,
                              "kind": obs.error_kind.value if obs.error_kind else None, "ms": round(obs.elapsed_ms, 1),
                              "llm_ms": round(d.llm_ms, 1), "recovered": obs.meta.get("recovered"),
                              "url": (obs.data or {}).get("url"), "notes": [n[:120] for n in notes] or None})
            if self.verbose:
                print(f"[{rep.steps}] {d.tool} {json.dumps(redact(d.args))[:120]} -> {'ok' if obs.ok else obs.error_kind}", flush=True)
            stp = Step(d, obs)
            history.append(stp)
            attach_notes(stp, notes)
            if rep.tool_failed >= self.b.max_failures:
                rep.stop_reason = "failure_budget"
                break
            if obs.error_kind == ErrorKind.MCP_CONNECTION and not obs.ok:
                rep.stop_reason = "mcp_unavailable"
                break
            if cfg.verifier and st.stall >= cfg.stall_terminate:
                rep.stop_reason = "no_progress"
                rep.answer = f"terminated by verifier: no new information for {st.stall} steps"
                break
        rep.wall_ms = round((time.perf_counter() - t_start) * 1000, 1)
        rep.llm_ms = round(rep.llm_ms, 1)
        rep.tool_ms = round(rep.tool_ms, 1)
        rep.pages_read = len(st.pages)
        rep.reopened_pages = st.repeated_url_opens
        rep.facts = {k: v for k, v in st.facts.items()}
        rep.subgoals_done = len(st.done)
        return rep

    def _aux(self, rep: "RunReport", meta: dict) -> None:
        rep.aux_calls += 1
        rep.aux_ms += meta.get("ms", 0.0)
        rep.llm_ms += meta.get("ms", 0.0)

    async def execute(self, tool: str, args: dict, rep: RunReport) -> Observation:
        idem = self._idem.get(tool, False)
        attempt = 0
        restored = False
        incident = False  # one recovery incident per planner-requested call

        def start_incident():
            nonlocal incident
            if not incident:
                incident = True
                rep.recoveries_attempted += 1

        total_ms = 0.0
        while True:
            obs = await self.s.call(tool, args, self.b.tool_timeout_s)
            total_ms += obs.elapsed_ms
            if obs.ok:
                u = (obs.data or {}).get("url")
                if isinstance(u, str) and u.startswith("http"):
                    self._last_url = u
                if attempt or restored:
                    rep.recoveries_succeeded += 1
                    obs.meta["recovered"] = f"after {attempt} retr{'y' if attempt == 1 else 'ies'}" + (" and session restore" if restored else "")
                obs.elapsed_ms = total_ms
                return obs
            k = obs.error_kind
            if k in TERMINAL or k == ErrorKind.INVALID_ARGUMENTS:
                obs.elapsed_ms = total_ms
                return obs
            if k == ErrorKind.MCP_CONNECTION:
                if rep.reconnects >= self.b.max_reconnects:
                    obs.elapsed_ms = total_ms
                    return obs
                rep.reconnects += 1
                start_incident()
                ok = await self.s.reconnect()
                if not ok:
                    obs.error = (obs.error or "") + " Reconnect failed."
                    obs.elapsed_ms = total_ms
                    return obs
                self._refresh_specs()
                k = ErrorKind.BROWSER_NOT_RUNNING  # fresh server: fall through to browser restore
            if k in (ErrorKind.BROWSER_CRASHED, ErrorKind.BROWSER_NOT_RUNNING) and not restored and tool not in ("browser_open", "browser_close"):
                start_incident()
                ropen = {"url": self._last_url} if self._last_url else {"restore": True}
                r = await self.s.call("browser_open", ropen, self.b.tool_timeout_s)
                total_ms += r.elapsed_ms
                restored = True
                if not r.ok:
                    obs.error = (obs.error or "") + f" Restore failed: {r.error}"
                    obs.elapsed_ms = total_ms
                    return obs
                if idem:
                    continue
                rep.recoveries_succeeded += 1
                obs.meta["recovered"] = "session restored; the action was NOT repeated (not idempotent)"
                obs.meta["fresh_page"] = await self._fresh_page(rep)
                obs.elapsed_ms = total_ms
                return obs
            if k in TRANSIENT and idem and attempt < self.b.max_retries:
                attempt += 1
                rep.retries += 1
                start_incident()
                await asyncio.sleep(self.b.backoff_s * attempt)
                continue
            if k in NEEDS_REOBSERVE or (k == ErrorKind.ACTION_TIMEOUT and not idem):
                rep.auto_reobserve += 1
                obs.meta["fresh_page"] = await self._fresh_page(rep)
            obs.elapsed_ms = total_ms
            return obs

    async def _fresh_page(self, rep: RunReport) -> dict | None:
        r = await self.s.call("browser_get_page", {}, self.b.tool_timeout_s)
        return r.data if r.ok else None
