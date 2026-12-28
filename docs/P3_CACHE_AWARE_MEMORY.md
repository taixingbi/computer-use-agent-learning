# Candidate contribution: cache-aware memory organization (P3 preparation)

> **Archived (2026-12-25).** P3 is complete (see `reports/P3*.md`). The P2–P3 memory-layer paper candidate is NO-GO for now (D22). Kept unchanged as the historical P3 preparation document.

**Status:** preparation only. The baseline layouts and invariants are implemented and unit-tested
(`src/adaptive_memory/policies/cache_layout.py`, `tests/unit/test_cache_layout.py`). The adaptive policy and
the evaluation harness are **not** implemented. P3 starts only after the P2-D, P2-E and P2-F gates. There is no RL.

## Motivation: measured in P2-C on one device; generality is the subject of P2-F

On LM Studio / MLX (Gemma 4 E4B, MacBook Air M5), TTFT is close to linear in the number of prompt tokens after the first token that differs from the previous request:

- **Fit:** 1.20 s + 0.728 ms per uncached token, R² 0.97, on 16K prompts.
- **Early changes erase the benefit.** One edited memory item near the start of the prompt, or a reordered memory block, produced 14–15 s TTFT, the same as a cold prompt.
- **Stable layouts save time.** In an 8-turn session, a stable memory block cut session latency 2.5× compared with re-ranking it every turn (15.9 s vs 39.1 s).

Memory systems normally re-rank memories by relevance every turn, so they pay full prefill every turn.

**Hypothesis.** Organizing the memory block for prefix stability can reduce session latency substantially at equal answer quality and memory correctness. Choosing between layouts per turn could add a further gain.

**Caveats.**
- Reuse is inferred from timing; the runtime exposes no cache-hit telemetry.
- The effect may differ on other devices and runtimes (P2-F).
- At short contexts, prefill is cheap and the benefit shrinks; P2-C gives about 1 s at 4–6K tokens.

## Non-negotiable constraint

TTFT may not be optimized by keeping irrelevant, outdated, conflicting or explicitly deleted memories in the prompt.

- **What `check_invariants` rejects:** any non-active memory version (superseded or deleted), raw evidence from a deleted or forgotten source turn, and the text of a deleted memory.
- **Consequence for stable layouts:** a stable layout must rebuild its memory block when the store changes. The cost of that rebuild (a prefix break at the changed item) is part of the result, not something to avoid.
- **Relevance:** "irrelevant" memories are bounded by a token budget and reported. When a stable block carries memories the current question does not need, the extra context tokens and any accuracy effect are measured, not hidden.

## Policies (one prompt order for all)

Order: `[system + memory block] [conversation history] [evidence suffix] [question]`

| ID | Policy | Memory block | Suffix | Prefix behaviour |
|---|---|---|---|---|
| B0 | Dynamic relevance re-ranking | top-k active memories by score, re-ranked every turn | – | breaks whenever ranking changes |
| B1 | Fixed stable ordering | all active memories, ordered by lineage first-seen; UPDATE replaced in place, DELETE removed | – | breaks at the changed item |
| B2 | Append-only stable memory | active memories ordered by write time; UPDATE moves the item to the end, DELETE removes it | – | breaks at the removed item |
| B3 | Stable prefix + dynamic evidence suffix | B1 block | top-k raw evidence for the query, after the conversation | prefix stable up to the suffix |
| B4 | Fixed hybrid + raw-evidence fallback | B0 block | second request with raw evidence if the reader abstains | as B0, plus a possible second request |
| Proposed | Adaptive cache-aware selection | chosen per turn from the candidate layouts by the device cost model (`runtime/cost_model.py`) plus relevance | | not implemented |

**Budget rule.** Stable policies (B1–B3) drop the oldest lineages when over budget, which breaks the prefix at item 0. That is reported as a budget eviction. B0 drops the lowest-scored items.

## Measurements (per turn and per session)

| Metric | Definition |
|---|---|
| Answer accuracy | P2-A/P2-E scorer: strict and normalized; answerable and abstention separately |
| Session-level latency | sum of request E2E over the session, including B4 fallback requests |
| TTFT, client-observed streaming | first content chunk; includes output-dependent server holdback (P2-C §5) |
| TTFT, estimated server-side first token | from a `max_tokens=1` probe of the same prompt state, or the calibrated cost model; always labelled "estimated" |
| TPOT / decode | median non-zero inter-chunk gap (client (last − first)/(n − 1) is biased by end-of-stream bursts) |
| Common-prefix token ratio | token-level LCP of the rendered prompt with the previous request ÷ prompt tokens. This is the reuse *opportunity*; reuse itself is timing-inferred |
| Context token consumption | prompt tokens per request and per session; memory-block tokens separately |
| Memory update frequency | share of turns whose memory block differs from the previous turn's, plus store writes per turn |
| Stale memory errors | answers that state a superseded or deleted value (scored against the version history), plus prompt-level invariant violations (target 0; any violation invalidates that run) |
| Resource violations | requests during memory-pressure level > 1, safety aborts, swap growth beyond the guard |

`session_metrics()` already computes context tokens, LCP or ratio, uncached tokens and memory-block change frequency from rendered prompts. Accuracy, latency and resource metrics come from the run harness, which is still to be built.

## Evaluation design (planned)

- **Dataset.** A new synthetic multi-session dataset with questions interleaved between turns, using the P2-E generator style: updates, partial updates, deletions and forgets. It will have its own dev and frozen-test splits. The P2-A and P2-E frozen tests are not reused for tuning.
- **Comparisons.** Paired per question, with session-clustered bootstrap CIs. Latency is reported per device (P2-F); accuracy is reported separately from latency.
- **Pre-declared negative outcomes to report if they occur:**
  - a stable block lowers accuracy by including unneeded memories;
  - update frequency is high enough that stable layouts gain nothing;
  - the latency benefit is negligible at realistic memory sizes, under about 2K tokens;
  - the benefit does not transfer to the second device.

## Sequencing

1. P2-D (reader capability), P2-E (update integrity) and P2-F (cross-device) are complete.
2. Build the P3 harness for B0–B4 on the new dataset, on both devices.
3. Only then design the adaptive policy. No RL until its own gate.

## Extension (2026-12-17): resource awareness

The contribution is widened to **cache- and resource-aware** adaptive memory management.
- Dynamic unified-memory pressure, swap and availability become controller inputs alongside the P2-G cache-state estimate.
- Four controller variants are compared: static, cache-aware, resource-aware, and joint.
- Whether a shorter context actually lowers runtime memory use is to be measured, not assumed.
- Plan: `docs/EXPERIMENT_PLAN.md`, sections "Roadmap after P3-A" and "P3-R".

## Architecture after P3-R (2026-12-17; pending the user's decision at the P3-R gate)

Evidence: `reports/P3R_dynamic_resource_pressure.md`. Inside the safe range on the MacBook Air M5 (up to 2 GiB competing load), live memory state changed neither latency, cache residency nor the value of cache-aware ordering, and no OS metric tracked it reliably in real time. The recommended architecture therefore treats resources as constraints, not as a control signal:

| Component | Input | Role |
|---|---|---|
| Cache-state estimator (P2-G record-LRU) | prompt chunk keys; **cache capacity as a function of loaded context** (engine disk budget ≈ 0.11 GiB per 2K of loaded context) | Predict cached tokens; recalibrate the 1,600 MiB budget for 32K loads on dev data |
| Cost model (P2-G) | uncached/cached tokens | Predict TTFT; correct the cached-prefix bias (+0.15–0.31 s) on dev data |
| Memory-ordering policy (P3-C) | estimator + cost model | Choose order and context; chron-style prefix stability stays the default |
| Static resource guard | prompt length; available memory read before dispatch; pressure level | Cap the cold-prefill transient (≈ 0.79 GB + 0.11 GB per 1K tokens) against the available-memory floor; hard stops at pressure ≥ 2, WARN duration, swap growth |

Not pursued unless new evidence appears (e.g. on a smaller-memory device or under real pressure): a resource-reactive latency model or a controller variant that adapts continuously to live memory metrics.
