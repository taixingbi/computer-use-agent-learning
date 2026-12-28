# R1 tier L results — limited real-model validation (2026-12-26)

**Protocol:** `R1L_PROTOCOL.md`, frozen by `R1L_FREEZE.json` in commit `d532647` before any LFR-test model episode.

**Data:**
- Raw records: `results/lfr/r1l/{Q1,Q3a,Q3b}/episodes.w*.jsonl`. Each record holds the ledger, the journal decisions and the upstream call log.
- Analysis: `results/lfr/r1l/analysis.json`, produced by `lfr/analyze_r1l.py`.

**Scope.**
- One local model (`qwen/qwen3-vl-8b`, MLX 4-bit, through LM Studio 0.4.31, loopback) and one fallback (`google/gemma-4-e4b`, MLX 4-bit).
- Native tool calling at temperature 0.
- Synthetic LFR-test tasks (24 tasks; 12 in Q3b), the frozen R1 tool server and the frozen R1 oracle.
- **Every fault was injected** by the proxy or the runtime. The primary model was never really down.

## 1. Execution and integrity
| Block | Episodes | Wall time | Model calls | Tokens | Harness errors | Safety stops |
|---|---|---|---|---|---|---|
| Q1 decision consistency (Qwen, 2 workers) | 360 | 08:07–08:44 (37 min) | 2,117 | 1,455,581 | 0 | 0 |
| Q3b mid-task outage, cold fallback (1 worker) | 24 | 08:44–08:49 (5 min) | 87 (54 Qwen, 33 Gemma) | 53,179 | 0 | 0 |
| Q3a whole-task outage, warm fallback (1 worker) | 72 | 08:49–09:01 (12 min) | 240 (Gemma) | 133,128 | 0 | 0 |

**Resources.**
- Minimum memory headroom 6.08 GiB; the guard limit was 4.
- Swap 2.19–2.31 GiB throughout, equal to the pre-existing level from before the run (2.3–2.4 GiB), so no growth.
- 0 thermal or performance warnings; on AC power throughout; disk free ≥ 677 GiB.
- Results take 2.1 MB.

**Model calls.**
- Qwen: median 2.15 s, p95 2.93 s, with 2 concurrent workers.
- Gemma in Q3a: mean about 3.0 s.

**LM Studio.** After every Q3b fallback episode and after Q3a, `lms ps` showed `qwen/qwen3-vl-8b`, context 8192, parallel 4. Settings, `mcp.json` and model files were not touched.

## 2. Q1: do retry, resume and restart change the model's tool decisions? (task-correct / 24)
**References.**
- The fault-free references were task-correct in 24/24.
- Their decisions were identical to the task plan in 24/24.
- **Noise floor:** reference rep b was identical to rep a in 24/24, for both decisions and executed effects. Greedy decoding was fully repeatable here, even with 2 concurrent workers.

| Class | L1 retry | L2 retry + keys | L3 restart, no keys | L3k restart + keys | L4 resume |
|---|---|---|---|---|---|
| F5 partial stream | 24 | 24 | — | 24 (12 redone work) | 24 |
| F9 ambiguous completion (real generation, then reset) | 24 | 24 | — | 24 (19 redone work) | 24 |
| F10 agent failure after effect | 0 | 0 | **2 (22 duplicate)** | 24 (22 redone work) | 24 |

- **Tool decisions.** In every task-correct episode, the model's final decisions were **identical** to the fault-free reference: tool selection, arguments and order. That is 0 divergent decisions in 242 task-correct episodes (Wilson upper bound 1.6%).
  - In F10 × L1/L2, the decision sequence is truncated in 16/24 episodes, because the agent stops after the failure and has no supervisor. That is not a changed decision, and those cells have no task-correct episodes, so they are outside the C4 rule.
- **Duplicates.** Duplicate external effects appear only in L3 × F10 (22/24: replay without keys). In L3 the regenerated decisions were also identical to the reference (24/24), so the duplicates come entirely from re-executing them.
- **Agreement with the mock.** The real-model outcome category matches the tier-M record of the same triple and baseline in **312/312** matched episodes (100%), including the exact split between `recovered` and redone-work outcomes.
- **Extra tokens vs the fault-free run.** These are the real model's costs (paired median; the mock values in brackets):

  | Class | L1 / L2 / L4 | L3k |
  |---|---|---|
  | F5 | 620.5 (mock 160) | 918 |
  | F9 | 680.5 (mock 188.5) | 1,915 |
  | F10 | — | 1,898 |

  The ratio is about 3.6×, mostly because each real request carries the tool schemas and chat template (about 300 prompt tokens). L4 resume costs 0 extra tokens on F10.
- **Multiple tool calls in one reply:** 0 of 2,117 calls.

**C4 decision divergence: does not survive** (frozen rule: no cell has at least 5% divergence above the noise floor).

## 3. Q2: can a real local provider execute tools inside the model request?
**NOT TESTABLE** under this authorization (`R1L_PROTOCOL.md` §2, interface review before the freeze).

- **Server-side tool execution exists in LM Studio 0.4.31** (MCP integrations on `/api/v1/chat` and `/v1/responses`), but it cannot reach the loopback ledger:
  - per-request MCP is limited to public addresses;
  - `mcp.json` servers are refused by the server's plugin permission, and enabling that would change the everyday LM Studio settings.
- **No durable request id.** LM Studio ignores a client `Idempotency-Key`: the same key gave two generations. Its response ids exist only in the response body and cannot be retrieved later.
- **A client disconnect stops generation.** So a loss mid-generation cancels the work; only a loss after generation (for example in a proxy or gateway) leaves a completed but undelivered response.
- **Consequence:** the tier-M S2 hosted-tool result (C3) stays **simulated only**. Nothing here is evidence for or against it.

## 4. Q3: does fallback restore availability while keeping tasks correct?
| Block | L4 (no fallback) | L6 (fallback to Gemma) | Gemma alone | Decisions of L6 vs the Qwen reference |
|---|---|---|---|---|
| Q3a: 503 from the first request (24 tasks) | 0/24 | **24/24** | 24/24 | identical 24/24 |
| Q3b: 503 from mid-task, cold fallback with a model swap (12 tasks) | 0/12 | **12/12** | — | identical 12/12 |

- **Availability:** restored in both blocks (L6 at 100%; Wilson lower bounds 86.2% and 75.7%).
- **Correctness:** preserved, with 0 duplicate effects.
- **Divergence after a model switch: none.** Gemma, taking over Qwen's transcript mid-task, made exactly the reference decisions.
- **Cost of a cold fallback on a 24 GB laptop:**
  - the two models cannot be resident together under the 4 GiB headroom guard;
  - each switch costs a median of 0.59 s to unload Qwen plus 5.45 s to load Gemma, then a slow first Gemma call (about 7–8 s in the pilot);
  - restoring Qwen takes a median of 3.93 s;
  - median episode time was 18.3 s, against about 6–9 s fault-free.
- **Server-request amplification:** median 13 requests in Q3a and 11 in Q3b (5–7 logical requests), because each step first exhausts the primary's retries or budget.

## 5. Real model vs mock: what differs
| Aspect | Mock (tier M) | Real (tier L) |
|---|---|---|
| Outcome categories on matched triples | — | identical in 312/312 |
| Tool decisions after recovery | Scripted, so identical by construction | Identical in every task-correct episode (0/242); repeatable at temperature 0 (24/24 rep b vs a) |
| Fallback quality | 0 by construction (same mock) | 0 measured: Gemma matched in 36/36 |
| Latency per call | Milliseconds | About 2.1 s (Qwen, 2 workers), about 3 s (Gemma) |
| Fallback switch | Instant | About 6 s model swap, plus a slow first call; both models cannot be resident together |
| Extra tokens for regeneration (F5, F9) | 160–189 | 620–681 (tool schemas and template on every request) |
| Disconnect semantics | F9 = generated, then reset | A real client disconnect *cancels* generation; F9 needs a loss after generation |
| Provider dedup and request ids | Simulated profiles | Not available: no idempotency key, no retrievable record |
| Assistant-prefix continuation (L5) | Supported by the mock | Not available for tool calls (L5 not testable) |
| Service crash and restart (F6) | Mock process | Not tested (it would mean killing the everyday LM Studio) |

## 6. Gaps after real-model testing
| Gap | Status |
|---|---|
| C1: side-effect correctness under model-request faults, compared across baselines | **Reproduced** on a real model (100% agreement with the mock). This is a characterisation and replication result, not a new residual |
| C3: effectful (provider-executed) model calls | **Not testable** locally under the current rules; remains simulated |
| C4: continuation and fallback divergence | **Does not survive** for retry, resume, restart or fallback (0 divergence). L5 continuation is not testable on LM Studio |
| Cost gap | Real costs are larger (tokens about 3.6×; cold-fallback swap about 6 s) but follow the same ranking as the mock. No new residual |

## 7. Decision (frozen rules, §6)
**NO-GO** for additional research on this track. All four conditions for a GO are false:

| GO condition | Result |
|---|---|
| C4 survives | No |
| Fallback correctness not preserved | No: preserved |
| Fallback divergence at least 5% | No |
| Real–mock disagreement at least 5% | No: 0% |

The track closes as a characterisation result. The only open question (C3) needs either real provider semantics (paid APIs, which are excluded) or an LM Studio configuration change. Either would need new approval.

## 8. Limitations
- **Narrow tasks.** The instructions spell out each tool call, so the model's job is close to transcription. Zero divergence here says nothing about open-ended tasks, where retries at temperature above 0 or a weaker fallback could plausibly diverge.
- **Greedy decoding and one runtime.** With temperature 0, one runtime (MLX through LM Studio), one primary and one fallback model, and two concurrent workers, the results do not cover sampling, other runtimes or batch sizes.
- **Faults are injected, not real outages.** The partial stream is a proxy re-stream of a completed generation, so upstream token timing is not preserved.
- **Agent restarts are in-process**, as in tier M.
- **Not tested:** F6, L5 and Q2 (provider-executed tools).
- **Q3b is small** (12 tasks), and only one fallback pair was tested.
