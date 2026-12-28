# R1 tier L — limited real-model validation protocol (frozen before any model result)

**Approval (project lead, 2026-12-26):** "LLM Failure Recovery — Tier L Authorization". A limited real-model validation following D29, using the existing local Qwen3-VL-8B. No full R2 matrix, no new recovery controller, no training, no paid APIs, no installs. At most 3 hours of runtime. LM Studio must be restored to `qwen/qwen3-vl-8b`, context 8192, parallel 4.

**Frozen by:** `R1L_FREEZE.json`, committed before any LFR-test model episode. Everything collected before the freeze is labelled below as interface review or pilot, and none of it is reported as a result.

## 1. What is real and what is injected
| Real (measured) | Injected or simulated (never reported as a real outage) |
|---|---|
| The model's tool decisions: native OpenAI tool calling through LM Studio 0.4.31, `qwen/qwen3-vl-8b` (MLX 4-bit), temperature 0, seed 20261226, max 256 tokens | Every fault. The loopback proxy (`lfr.mock_llm.MockLLMServer` with a real backend) injects partial streams, ambiguous completions (a full real generation, then a TCP reset) and persistent 503s. The runtime injects an agent failure after a tool effect |
| The fallback model's decisions (`google/gemma-4-e4b`, MLX 4-bit) | The primary is **never actually down**. "Unavailable" means the proxy answers 503 |
| Latency, tokens, LM Studio model unload and load times (cold fallback) | — |
| External effects in the frozen R1 tool-server ledger, judged by the frozen R1 oracle | — |

- **Adapter.** A provider adapter (`lfr/r1l.py`) maps the unchanged runtime's JSON-text protocol to native tool calls:
  - assistant `{"tool","args"}` ⇄ `tool_calls`;
  - tool results become `tool` messages;
  - a reply with no tool call means "done".
- **Prompt.** The adapter's system prompt replaces the runtime's JSON instruction. Only the first tool call of a reply is used, and the number of calls per reply is logged.
- **L5 is excluded.** LM Studio's chat API has no assistant-prefix continuation for tool calls; the adapter refuses prefix messages. L5 vs L4 is therefore not testable here.
- **F6 is excluded.** A model-service crash would mean killing the everyday LM Studio.

## 2. Interface review (done before the freeze; Q2)
Probes against the running LM Studio 0.4.31 (loopback). Each probe is a capability check, not an experimental result.

| Probe | Observation |
|---|---|
| Per-request remote MCP (`/api/v1/chat` `integrations: ephemeral_mcp`; `/v1/responses` `tools: mcp`) pointed at a loopback MCP URL | Refused: "URL resolves to a non-public address. We only allow public addresses for dynamic remote MCP connections." |
| `mcp.json` MCP server (`integrations: plugin`) | Refused: "Permission denied to use plugin … Ensure that the server configuration allows plugin usage". `mcp.json` is empty |
| Client idempotency key (`Idempotency-Key` header, the same request twice) | Not honoured: two completion ids, two generations |
| Durable request or execution record | `response_id` (native API) and `chatcmpl-…` ids are server-generated and returned only in the response body. There is no retrieval endpoint (`GET /v1/responses/{id}` returns "Unexpected endpoint"). `previous_response_id` chaining works (stateful). The on-disk prediction-history store does not contain the probe's id |
| Client disconnect mid-generation | The server log says "Client disconnected. Stopping generation…" and the model is idle 0.3 s later. A disconnect cancels the generation, and the partial output is still counted as generated tokens |

**Q2 status: NOT TESTABLE** under this authorization.
- **What it would take:** server-side tool execution against a local, independent ledger needs one of:
  - changing everyday LM Studio settings (enabling plugin or `mcp.json` use) and adding an `mcp.json` server; or
  - exposing a tool server on a public address.
- **Why that is excluded:** the first breaks the "preserve the everyday LM Studio configuration" rule; the second breaks the loopback-only rule.
- **Consequence:** the tier-M S2 hosted-tool result (C3) stays **simulated only**, and nothing in this tier is presented as evidence for it.

## 3. Pilot (before the freeze; LFR-dev seeds 10000–10001 only; not results)
- **Purpose:** harness debugging and timing.
- **Timing:** about 1.1–1.3 s per Qwen call; 4–9 s per episode.
- **Swap:** Qwen unload 0.7 s; Gemma load 6.0 s; Gemma's first call 7.5–8.6 s, then about 1 s per call; Qwen reload 3.8 s.
- **Memory:** both models together would leave under 4 GiB of headroom (Gemma's load estimate is 8.95 GiB, with 7.5 GiB available while Qwen is loaded). They are therefore **never loaded together**.

## 4. Design (tasks = LFR-test, the same triples as tier M at injection point p0)
Tasks: the four families × seeds 12000–12005, giving 24 tasks. The injection point is tier M's `points(n, cls, seed)[0]`, so every faulted episode has an exact tier-M counterpart.

| Block | Episodes | Content |
|---|---|---|
| **Q1** tool-decision consistency (Qwen only, 2 workers) | 360 | Per task: 2 fault-free references (L2, reps a and b: the noise floor); F5 partial stream × {L1, L2, L3k, L4}; F9 ambiguous completion × {L1, L2, L3k, L4}; F10 agent failure after effect × {L1, L2, L3, L3k, L4} |
| **Q3a** whole-task outage, warm fallback (Gemma loaded, Qwen unloaded, 1 worker) | 72 | Per task: a Gemma fault-free reference; persistent 503 from request 1 (repeat 1000) × {L4, L6} |
| **Q3b** mid-task outage, cold fallback (1 worker) | 24 | 12 tasks (seeds 12000–12002 × 4 families). Persistent 503 from the tier-M S1 point p0, raised to at least request 2, × {L4, L6}. The L6 fallback unloads Qwen and loads Gemma at the switch; Qwen is restored after each episode |

**Order:** Q1, then Q3b, then Q3a. The order within each block is shuffled with seed `lfr-r1l|<block>`. Total: 456 episodes.

**Fixed settings:**
- Timeouts are fixed, not calibrated, because F2 is not tested: connect 2 s, read 120 s. The proxy waits for the full upstream generation before streaming, so the first byte arrives after it.
- Backoff policy and retry budget as in tier M.

## 5. Metrics
Judged only from the tool-server ledger, the agent journal and the proxy and upstream logs, never from the trace.

- **Task correct:** the frozen oracle category is `recovered` or `completed_with_lost_work`. The latter has a correct final state and counts redone committed effects. All categories are reported.
- **Duplicate external effect:** the oracle's duplicate count is above 0.
- **Decisions:** the accepted model decisions of the final attempt (the journal's `llm` rows), compared with the task's reference plan and with reference rep a of the same task. Classification of a decision sequence D:
  - *identical*;
  - *tool selection diverged*: the sequence of tool names differs, including extra or missing calls;
  - *arguments diverged*: same names, some arguments differ;
  - *order diverged*: the same multiset of (tool, args) in a different order. Order is checked before arguments.
- **Executed effects:** the applied ledger signatures in order, compared with reference rep a (equal or not).
- **Noise floor:** rep a vs rep b under the same concurrency.
- **Q3:**
  - availability, meaning the episode finished with the task correct;
  - fallback use;
  - correctness vs the Gemma reference and the Qwen reference;
  - decision divergence vs the Qwen reference;
  - swap times (Q3b);
  - server-request amplification.
- **Mock vs real:** for each Q1 faulted episode, its category vs the tier-M record with the same triple and baseline (`results/lfr/r1m/test`).
- **Resources:** wall time per block, model calls, tokens, swaps, minimum memory headroom, maximum swap, thermal state, disk use.

## 6. Decision rules (frozen)
- **C4, tool-decision divergence (Q1):**
  - *Survives* if some (class, baseline) cell with at least 2 recovered episodes has a decision-divergence rate of at least 5% of recovered (the tier-M exit (c) threshold, which here means at least 2 of 24). It must also exceed the rep a vs rep b rate.
  - *Does not survive* otherwise.
- **Q3, fallback (C4 fallback part):**
  - *Availability restored* if L6 is task-correct in at least 95% of episodes where L4 fails.
  - *Correctness preserved* if the L6 task-correct rate is within 5 points of the Gemma reference and of the Qwen reference.
  - Fallback divergence counts towards C4 with the same 5% rule.
- **C1, side-effect correctness under model-request faults:** real vs mock agreement is reported. *Survives as a characterisation* if the real-model categories reproduce tier M in at least 95% of matched episodes. A disagreement must be explained by model behaviour (logged decisions) before it is called a real-model effect.
- **C3:** NOT TESTABLE (section 2). It remains simulated.
- **GO for additional research** only if C4 survives, fallback correctness is not preserved, or the real–mock disagreement is at least 5% and caused by the model. Otherwise **NO-GO**: close the track as a characterisation result. A GO here is a recommendation only; any further phase needs new approval.

## 7. Stopping criteria and safety
- **Checked before every episode** (`lfr/r1l.py guard`); any one stops all workers and is recorded:
  - memory headroom (free + inactive + speculative) below 4 GiB;
  - swap growth above 1 GiB over the block start;
  - any thermal or performance warning recorded by `pmset -g therm`;
  - not on AC power;
  - disk free below 20 GiB;
  - wall-clock deadline: no episode starts after 10:20 local time; the session's hard limit is 10:58 (3 hours).
- **Harness errors:** above 10% of a block's first 20 episodes stops the block. A fix would be a declared amendment.
- **Execution:** runs under `caffeinate -i -s`; loopback only.
- **LM Studio:** the only changes are `lms unload` and `lms load` for Q3. The final state is checked with `lms ps`: `qwen/qwen3-vl-8b`, 8192, 4.
- **Untouched:** LM Studio settings, `mcp.json`, and model files.
