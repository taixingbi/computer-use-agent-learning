# Failure taxonomy — LLM request path

**Status:** design draft (R0). Each class gives four things:
- the **symptoms** the detector can observe;
- **retry safety**;
- the **checkpoint needs**;
- the **expected recovery semantics**.

Layers: **T** transport, **S** model service, **O** model output (malformed or partial output), **K** agent task / side effects.

"Retry-safe" means re-sending the *same request* cannot duplicate an external side effect. It does **not** mean free: there is still cost, the output may differ, and retries amplify load.

| # | Class | Layer | Observable symptoms | Retry safety | Checkpoint needs | Expected recovery semantics |
|---|---|---|---|---|---|---|
| F1 | Connection reset | T | `ECONNRESET` / `RemoteDisconnected` before any response byte | Safe for a stateless LLM call (the request may have run server-side, wasting cost). Unsafe for a tool call without a key. | None beyond the journal | A2 reconnect + A1 retry; the output may differ from a lost one. Outcome: same step re-executed once |
| F2 | Connection or read timeout | T | Connect timeout, or no first byte within T_ttfb, or an idle stream beyond T_idle | **Ambiguous:** the server may still be generating. Safe for stateless LLM calls (cost may double); a tool call needs key reconciliation | None | Cancel if possible, then retry with backoff. Count possible double billing |
| F3 | HTTP 429 | S | 429, optionally with `Retry-After` | Safe; the request was not served | None | A1 honouring `Retry-After`, under the global budget. After the budget: A6 fallback, or fail the step |
| F4 | HTTP 500 / 502 / 503 / 504 | S | 5xx status. 502/504 come from gateways (the upstream may have run). 500 is an internal error | 500/503: usually not served. **502/504: ambiguous**, treat like F2 | None | A1 retry. Persistent 5xx: A3 restart (local) or A6 fallback |
| F5 | Streaming interruption after partial output | T/O | The stream ends without a terminal event (`[DONE]` / `finish_reason`); bytes were received | Safe to re-request (no side effect yet, *unless* the partial output contained a completed tool call that was already dispatched; check the K record) | **Journal the partial text and offset** | Either (a) discard the partial and retry the step, or (b) continue: re-request with the partial as an assistant prefix where the API supports it. (b) is cheaper but may diverge. A partial tool-call JSON must never be dispatched |
| F6 | Model process crash (local) | S | Connection refused, process exit, liveness probe fails mid-request | Safe for LLM calls after restart | Journal. An optional prompt/KV checkpoint (same model and runtime) avoids re-prefill | A3 restart → A4 resume from a verified checkpoint, or A5 recompute. Measure the load time |
| F7 | Model unavailable while loading | S | 503 or a "model loading" error, readiness probe false | Safe | None | Wait with backoff until ready (bounded), then A1. Do not count this against the failure budget like a 5xx |
| F8 | Truncated or invalid tool-call JSON | O | Parse failure, a missing required field, `finish_reason=length` | Safe to re-request; **unsafe to dispatch** | Journal the raw output | A1 re-request (optionally with a larger `max_tokens` or a repair prompt). Never dispatch a partial call. Bounded repair attempts, then replan |
| F9 | Ambiguous request completion | T/S/K | The client lost the response after the server likely finished (a timeout after a long wait, a reset after the last byte). On stateful APIs the server may have appended to the conversation | LLM call: safe on stateless APIs (it diverges); on stateful APIs it may duplicate a turn. Tool call: **unsafe** without a key | Journal + request id | Stateless: retry and accept the new output. Stateful: query by request id if possible, else start a fresh session from the journal. Tool: reconcile by key (query status) before any re-dispatch |
| F10 | Failure after tool execution, before durable ack | K | The agent dies or its connection drops after dispatch. The target may have committed, but the journal has no `durable` record | **Unsafe** to re-dispatch blindly | **Tool execution record + idempotency key** | Reconcile against the target ledger or key status: if applied, adopt the result; if absent, re-dispatch with the *same* key. This is the effectively-once case (R1 harness, A1–A5). Never replan here without reconciling first |
| F9t | Tool connection lost after send (tool-side ambiguous completion) | K | The tool request was sent, then the connection dropped before the reply. The effect may or may not have applied | **Unsafe** to re-dispatch without a key | Tool execution record + idempotency key | Look up the key: applied, adopt the result; pending, wait; absent, re-dispatch with the same key. Added during R0 implementation so that tool-side ambiguity is kept apart from the agent-failure case F10 |

## Notes
- **No class needs an SSD/KV restore to be correct.** Restore is an *optimisation* for F6 (and an agent-process crash) that avoids re-prefill. The correctness-critical mechanisms are the journal, idempotency keys and reconciliation.
- **The classification is symptom-based.** An unknown or mixed symptom defaults to the *most conservative* applicable class: F9 for tool steps, F2 for LLM steps.
- **Provider profiles** (mock first) declare:
  - whether request idempotency keys are honoured;
  - whether the API is stateful;
  - whether assistant-prefix continuation is supported;
  - `Retry-After` behaviour;
  - whether a 502/504 can follow a completed upstream.

  Recovery semantics are conditional on the profile.
