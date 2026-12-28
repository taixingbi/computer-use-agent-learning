# Architecture — Stateful LLM Agent Recovery Under Model and Service Failures

**Status:** design draft (R0). No model-based experiment has been run or authorized. This track is separate from Paper A and Paper B (Memory Recovery). It does not reuse their claims, and nothing here re-opens memory experiments.

## 1. Scope
**The problem.** Agents fail when the *LLM request path* fails: the network, the serving process, rate limits, interrupted streams, malformed tool calls. These failures interact with *agent state* (the plan, the conversation, partially decoded output) and with *external side effects* (tool calls that may or may not have committed).

**The question** is how to recover the task to a correct state, with
- no duplicate effects,
- no lost committed work,
- bounded extra latency, tokens and cost,
- without requiring root-cause diagnosis first.

**Out of scope:**
- memory-pressure faults and KV-restore-vs-recompute selection (closed in Paper B, D28);
- training-time methods (SFT/GRPO);
- adaptive controllers (not authorized);
- cross-model KV transfer (not generally supported; see §5).

## 2. Pipeline
```
             ┌────────────────────── durable task state (journal: steps, intents, checkpoints) ──────────────┐
             │                                                                                                │
 Agent Runtime ──► LLM Request ──► Failure Detection ──► Recovery Manager ──► State & Side-Effect ──► Resume
   (plan/step)    (client, stream)   (classify layer)     (choose action)       Verification             (continue
             │                                                                  (ledger reconcile)       or replan)
             └────────────────────── tool execution record (intent → dispatch → effect → ack → durable) ──┘
```

### 2.1 Components and contracts
| Component | Responsibility | Contract (what it must guarantee) |
|---|---|---|
| **Agent Runtime** | Drives the plan. At each step it emits an LLM request or a tool call. | Each step has a stable `step_id`. It writes the step's *intent* to the journal before acting. |
| **LLM Request client** | Sends the request and streams tokens. | Sends a request-level `request_id` (an idempotency key where the provider honours one). Records the bytes received so far and the stream offset. |
| **Failure Detection** | Maps each observable symptom to a **layer** (transport, model service, model output, agent task) and a **class** (`FAILURE_TAXONOMY.md`). | Classification uses *observable* signals only: status code, exception type, stream state, parse result, process liveness. It never needs a root cause. Unknown symptoms map to `unknown → treat as ambiguous`. |
| **Recovery Manager** | Chooses an action from the class, the retry budget and the task state. | **Safety first:** the cheapest action that is safe for that class. Escalation is bounded (§3). Each attempt is journalled. |
| **State & Side-Effect Verification** | Before resuming, reconciles the journal against the **tool execution record** (the target's ledger, or an idempotency-key status query). Validates any checkpoint (hash and fingerprint). | Never resumes past a tool step whose effect status is unknown. Never re-dispatches a tool call without its original idempotency key. |
| **Resume** | Continues from the last verified state. Replans only when no continuation is valid. | Replan is the last resort and is recorded as such (it changes the task trajectory). |
| **Durable task state** | Append-only journal with fsync: step intents, LLM outputs that were accepted, checkpoints. | Survives agent-process crashes. Power loss is out of scope unless stated. |
| **Tool execution record** | Per-call lifecycle `intent → dispatched → effect → ack → durable`, keyed by idempotency key. | Where the target supports it, effect plus key are atomic (as in R1 `toolserver.py`, assumptions A1–A5). |

### 2.2 Layer separation
These are the three layers the brief asks to separate.
- **Transport** (connection reset, connect or read timeout): the request may or may not have reached the server.
- **Model service** (429, 5xx, loading 503, process crash): the server is reachable or restartable, but did not serve this request.
- **Agent task** (truncated tool-call JSON, partial stream, ambiguous completion, failure after a tool executed but before its durable ack): the *task state* is in question even if the service is healthy.

**One symptom can cross layers.** For example, a stream cut by a transport reset leaves a partial tool-call JSON. The detector reports the *innermost* affected layer that is relevant to correctness: if a tool call was being emitted, that is agent task. Recovery then works from that layer outward.

## 3. Recovery actions (escalation ladder)
| # | Action | When it is safe | Cost |
|---|---|---|---|
| A1 | **Retry** with bounded exponential backoff + full jitter (base b, cap c, max k attempts; honour `Retry-After`) | The request has no side effect beyond cost: plain LLM calls on stateless APIs. Tool calls only with the original idempotency key. | Latency; retry amplification under overload |
| A2 | **Reconnect** (new connection or session, same request) | Transport failures | Connection setup |
| A3 | **Restart the model service** (local runtime only) | Service crash or wedge, detected by liveness | Model load time (seconds to tens of seconds) |
| A4 | **Resume from checkpoint** (journal + optional verified prompt/KV checkpoint for the *same* model and runtime) | The agent process crashed; partial work is durable | Restore I/O |
| A5 | **Recompute** (re-prefill from the journalled transcript) | The checkpoint is missing or invalid; the same model | Prefill tokens and time |
| A6 | **Compatible-model fallback** (a different model continues from the *text* transcript, never from KV) | The primary is unavailable beyond its budget, and the task allows a quality change | Quality degradation, which must be measured |
| A7 | **Replan** | Continuation is impossible, for example a tool's state changed or the transcript is invalid | Lost progress; recorded as replan |

**Rules:**
- **R-a: verify before resuming.** Before any action that resumes *after* a tool step, run reconciliation (State & Side-Effect Verification).
- **R-b: no SSD restore by default.** Most failures here (429, 5xx, resets) do not lose agent memory at all. The cheapest correct action is a retry of the LLM request, not a checkpoint restore.
- **R-c: escalate after budgets.** Move up the ladder after a per-class budget is exhausted (attempts and wall time), not on a diagnosis.
- **R-d: amplification guard.** A global retry budget (for example a token bucket shared across agents) bounds retry amplification under overload.

## 4. Reuse of the existing harness (clean interface, read-only)
The new code lives in `research/llm-failure-recovery/lfr/`. It may **import** `experiments/r1/toolserver.py` (mock target + atomic ledger) and `experiments/r1/oracle.py` (ledger judge), and it must not modify them. The frozen Paper B code and results stay unchanged. Their hashes are pinned in `results/r1/frozen.json` and `results/r2/prerun_hashes.json`, and the `lfr` tests verify those pins.

## 5. Explicit non-assumptions
- Cross-model KV transfer is **not** assumed possible. A fallback continues from text only.
- A provider idempotency key is **not** assumed honoured. Each provider profile states whether it is; the mock endpoint can simulate either.
- An LLM call is **not** assumed side-effect free on stateful APIs (server-side conversation state, background tool execution). Each profile flags this.
- "Exactly-once" is never claimed. "Effectively-once" is claimed only under stated assumptions, such as atomic effect + key at the target, or a key status query.
