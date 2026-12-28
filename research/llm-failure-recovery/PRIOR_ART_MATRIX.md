# Prior-art matrix

Rows are the mechanisms or contributions this track might offer. Columns group the closest prior art. Item ids refer to `LITERATURE_REVIEW.md`.

**Novelty codes:**
- **none**: fully covered by prior art; use as a baseline only;
- **weak**: a known idea applied to a new setting;
- **moderate**: a gap confirmed by both reviews, but the contribution would be measurement, not mechanism;
- **unclear**: depends on full-text reading.

## 1. Mechanisms (all are baselines; none is claimed as new)
| Mechanism | Prior art | Covers our setting? | Novelty |
|---|---|---|---|
| Retry with exponential backoff + jitter, `Retry-After` | B23–B26, B32, B33, RFC 9110 / 6585 | Yes, for single requests | **none**. Baseline L1 |
| Retry budgets / throttling | B25–B27, B31 | Yes, for RPC; not evaluated for agents | **none** as a mechanism |
| Idempotency keys + status lookup for tool calls | R0 E1, B42, B43, A11, P1, P5, Paper B B5 | Yes, for tool effects (mock targets) | **none**. Baseline L2 |
| Journal + resume from the last durable step | Temporal / DBOS / Restate / Inngest (B16–B21), LangGraph (B1), A12, P1, Paper B | Yes; in-flight LLM step re-executed | **none**. Baseline L4 |
| Restart + full replay | Supervisors; A12 no-snapshot arm | Yes | **none**. Baseline L3 |
| Partial-output continuation (same model) | Anthropic error recovery (A-T5), OpenAI background `starting_after` (A-T1), Anthropic resumption (A-T6), LiteLLM prefill continuation (B34) | Vendor heuristics; tool blocks excluded | **none** as a mechanism. Baseline L5 |
| Compatible-model fallback | LiteLLM / OpenRouter (B34, B35), Anthropic refusal fallback (A-T7), routers (A-X8–X11), handoff contract (B41) | Per-query or cost-triggered; not failure-triggered mid-trajectory | **none** as a mechanism. Baseline L6 |
| KV checkpoint/restore | A-K1–K14, Paper A | Same model only | **none**; out of scope (Paper A) |
| Cross-model KV transfer | A-X1–X6 | Same family, approximate | **none**; **not assumed** |
| Commit point "no retry after first output" | gRPC (B26), OpenAI Agents SDK (B3), Anthropic SDK (B33), LiteLLM (B34), output-commit (R0 C5) | Practice exists, not formalised for agents | **weak** (see C3) |
| Durable record of an in-flight LLM attempt (request hash + provider id) for later retrieval | OpenAI background mode (A-T1); durable engines record completions only (B19) | Partially, through provider features | **weak**. A mechanism, so not authorized now |

## 2. Candidate contributions vs closest prior art
| # | Candidate contribution | Closest prior art | Why prior art does not already answer it | Novelty |
|---|---|---|---|---|
| C1 | **Model-request-layer faults (F1–F10) combined with an independent side-effect ledger oracle and a recovery-baseline comparison** for stateful tool-using agents | **AgentChaos** (ASE 2026: LLM-API response faults, robustness and pass@1 only), **AES** (eScience 2026: proxy faults, fault tolerance); tool-layer A11, P3, P5, B40, A-T12; crash P1, A12, B11 | AgentChaos and AES already inject model-request faults, so **fault injection itself is not new**. Neither measures duplicate effects, idempotency or post-recovery state, or compares retry / resume / fallback. Side-effect studies (A11, P1) inject only tool or process faults | **weak to moderate** (narrowed after the full-text check; see `LITERATURE_REVIEW.md` §8) |
| C2 | **Baseline characterisation** (L0–L6 × F1–F10): correctness, duplicates, latency, extra tokens, amplification | Durable-engine docs (B16–B22) state semantics without measurement; A12 reports +22–25% tokens for no-snapshot restart only | No comparable measurement of cost and correctness per failure class. **But several outcomes are predictable by construction** (R1_PROTOCOL §9) | **weak to moderate** |
| C3 | **Effectful model calls:** duplicates caused by retrying the *model* call (hosted tools, stateful conversation APIs, eagerly executed streamed tool calls) | B3 (vetoes, fail-closed), B16 (hosted tools inside the call), A-T6 ("a retry can run server tools again"), A11 Prop. 1 | The risk is documented by vendors but not measured. No study quantifies duplicate effects from model-call retries | **moderate**, but needs a provider profile with server-side tools. Tier M can simulate it; real providers are out of scope (no paid APIs) |
| C4 | **Continuation divergence:** how often same-model continuation (L5) or failure-triggered fallback (L6) changes the task outcome vs an uninterrupted run | Vendor guidance (A-T5), LiteLLM refusal for tool streams (B34), A-X4/X5 (prefill quality only), B41 (cost handoff), A-X12 (multi-turn fragility) | No study measures task-level divergence after a *failure-triggered* continuation or switch | **moderate** (tier L only, needs approval) |
| C5 | **Retry layering and amplification in agent stacks** (SDK × framework × router) | B24 (243×), B25, B28–B31 | Known in general; agent-specific stacking (B2 × B32 × B18) is not measured | **weak**: a known result in a new setting |
| C6 | **Recovery-efficiency accounting unit** (extra tokens and time per failure class) | A12 (tokens, restart only) | No common unit | **weak** (methodology) |

## 3. Overlap with this project's own prior work
- **Paper B** (Memory Recovery) measured *agent-process* and *memory* faults with B5 as the substrate. This track **does not re-measure those**. It reuses the tool server and ledger oracle code only, read-only.
- **Paper A** covers verified KV restore on device. This track does not claim it.
