# R1 tier M results — baseline characterisation on the mock endpoint (CPU-only)

**Run:** 2026-12-25. Protocol `R1_PROTOCOL.md` §1–§10, plus §13 (Amendment 1, declared before any data).
- Calibration `results/lfr/r1_calibration.json`, committed before LFR-test opened.
- Raw records `results/lfr/r1m/test/episodes.w*.jsonl` and traces `traces.w*.jsonl.gz`.
- Analysis `results/lfr/r1m/test/analysis.json`, produced by `lfr/analyze_r1m.py`.

**Scope of every statement below:** a scripted mock model, the frozen Paper B tool server (assumptions A1–A5), loopback HTTP, synthetic tasks, and simulated provider profiles. **Tier M measures harness and mechanism behaviour, not any real model or provider.** No model was run.

## 1. Execution and integrity
| Item | Result |
|---|---|
| Calibration | T_connect = T_read = 0.1 s (both on the floor; p99 time to first content was 1.6 ms). 0/480 false timeouts on LFR-cal |
| Episodes | 18,240 as planned: P 11,040 (10,560 faulted + 480 references), S1 2,880, S2 4,320 (2,880 + 1,440 references). Three workers, all exited 0. Wall time about 17 min |
| Harness errors | 0 |
| References | 480/480 recovered, 0 error symptoms |
| Reproducibility (2% subsample, n = 214) | Outcome category matched 214/214. Canonical trace digest matched 211/214; the three mismatches are below |
| Frozen Paper B code | Hash pins verified by the harness before every import; unchanged |

**Trace-digest mismatches (3/214).** None changed an outcome.
- **F6 (2):** the number of `loading` retries after a service restart depends on wall-clock time relative to the 0.2 s reload window.
- **F5 (1):** event kinds were identical. The likely cause is that a TCP reset can discard bytes the client has not read yet, so the partial text received can vary.

So traces are deterministic except where they depend on wall-clock timing or on how TCP resets behave. That is a limitation of the "deterministic traces" claim.

## 2. Block P (primary, one-shot faults, default profile): recovered / 120 per cell
● = applicable cell per §2.1 (used in comparisons). Each class has 60 tasks × 2 injection points.

| Class | L0 | L1 | L2 | L3 | L3k | L4 | L5 | L6 |
|---|---|---|---|---|---|---|---|---|
| F1 reset | 0● | 120● | 120● | 24 | 24 | 120● | 120 | 120 |
| F2 timeout | 0● | 120● | 120● | 23 | 23 | 120● | 120 | 120 |
| F3 429 | 0● | 120● | 120● | 22 | 22 | 120 | 120 | 120● |
| F4 503 | 0● | 120● | 120● | 21 | 21 | 120 | 120 | 120● |
| F5 partial stream | 0● | 120● | 120● | 44 | 44 | 120● | 120● | 120 |
| F6 service crash | 0● | 0● | 0● | 0● | 0 | 120● | 120 | 120● |
| F7 loading | 0● | 120● | 120● | 0 | 0 | 120 | 120 | 120 |
| F8 truncated JSON | 0● | 120● | 120● | 25 | 25 | 120● | 120 | 120 |
| F9 ambiguous completion | 0● | 120● | 120● | 21● | 21 | 120● | 120 | 120 |
| F10 agent failure after effect | 0● | 0● | 0● | 22● | 33 | 120● | 120 | 120 |
| F9t tool connection lost | 0● | **33●** | 120● | 23● | 33 | 120● | 120 | 120 |

**Wilson 95% intervals:** 120/120 gives [96.9, 100]; 0/120 gives [0, 3.1] (Clopper–Pearson upper bound 3.0%); 33/120 gives [20.3, 35.9].

**Duplicates and redone committed work:**

| Effect | Where |
|---|---|
| Duplicate external effects | Only **L1 × F9t** (87/120 episodes: every case where the lost tool step was non-idempotent) and **L3** (59–98/120 per class, from replaying from step 0 without keys). **0 duplicates** in every L2, L3k and L4–L6 cell (upper bound 3.0% per cell) |
| `completed_with_lost_work` (frozen oracle label) | Only L3 and L3k. For L3k the final state is **correct**. The label means effects that were committed before the failure were *re-sent* after the restart and then deduplicated by key. It is redone committed work (wasted progress), not lost data |

**Mechanism checks (exact McNemar on matched triples, Holm-corrected):**
- **L1 vs L2:** they differ only on F9t (0 vs 87 discordant pairs, p_Holm ≈ 1.4e-25).
- **L2 vs L4:** they differ only on F6 and F10 (0 vs 120 each). L2 has neither a service restart nor a supervisor.
- **L4 vs L5:** F5, 0 discordant pairs.
- **L4 vs L6:** F3, F4 and F6, 0 discordant pairs.

**Costs (recovered episodes; medians):**

| Measure | Result |
|---|---|
| Recovery latency | 11–17 ms for the transients F1, F2, F4, F5, F8 and F9 (backoff jitter dominates). 56–58 ms for F3 and F9t (Retry-After of 50 ms; the tool re-check sleeps 50 ms). About 0.43 s for F7 (the 0.3 s loading window plus waits). About 0.33 s for F6 (restart plus the 0.2 s reload). Differences between correct applicable baselines within a class are below 10% |
| Extra tokens vs the fault-free run of the same task and baseline | 0 for F1–F4, F6, F7, F10 (L4–L6) and F9t (L1/L2/L4–L6): nothing had been generated, or nothing was regenerated. **F5 160, F8 177, F9 188.5:** the lost or invalid generation is paid again. Under F9 the mock had already generated the response (ground truth), so the model is billed twice |
| Retry amplification (server requests ÷ logical requests, mean) | 1.21 for one-shot transients; 2.14 for F7; 1.80 for F6 (L4–L6); 1.47–1.65 for L3 |

## 3. Pre-declared expectations (§9) vs results
| Expectation | Result |
|---|---|
| L0 fails every class | **Held:** 0/120 everywhere |
| L1 recovers F1–F4 and F7, but duplicates under F9t and F10 | **Held for F9t** (87/120 duplicated). **F10:** L1 does not duplicate; it fails (0/120), because without a supervisor it never resumes |
| L2 removes those duplicates | **Held:** 0/120 for F9t |
| L5 reduces extra tokens on F5 relative to L4 | **Not held.** L5 − L4 = **+4 tokens** (paired median, 95% CI [4, 4]). Continuing sends the partial text back as a prompt message, which costs more than the few completion tokens it saves. This holds for the mock's token model and short outputs (a 2-chunk cut of a short JSON call). It would differ for long generations |
| L6 recovers persistent F3/F4/F6 at a quality cost | **Held for persistent F3/F4 (S1).** The quality cost is 0 by construction, because the mock fallback is identical to the primary. Real degradation needs tier L |

## 4. Block S1 (persistent faults, repeat = 6, above the 4-attempt budget)
| Class | L0 | L1 | L2 | L3 | L3k | L4 | L5 | L6 |
|---|---|---|---|---|---|---|---|---|
| F3 429 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | **120** (fallback 120) |
| F4 503 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | **120** (fallback 120) |
| F7 loading | 0 | 120 | 120 | 0 | 0 | 120 | 120 | 120 (no fallback) |

- **L4 vs L6:** 0 vs 120 discordant pairs for F3 and F4 (p_Holm < 1e-35).
- **Persistent loading** is survived by every baseline that waits, because readiness waits have their own budget and are not counted as failures. Crash-only L3 restarts without waiting and fails.

## 5. Block S2 (simulated provider profiles; recovered / duplicate-effect episodes out of 60)
| Profile | Class | L1 | L2 | L3 | L3k | L4 | L5 | L6 |
|---|---|---|---|---|---|---|---|---|
| hosted tools | F9 | 27 / 33 | 27 / 33 | 10 / 50 | 10 / 50 | 27 / 33 | 27 / 33 | 27 / 33 |
| hosted tools | F4g (502 after upstream) | 33 / 27 | 33 / 27 | 11 / 49 | 11 / 49 | 33 / 27 | 33 / 27 | 33 / 27 |
| hosted + provider dedup | F9 | 27 / 33 | **60 / 0** | 10 / 50 | **60 / 0** | **60 / 0** | **60 / 0** | **60 / 0** |
| hosted + provider dedup | F4g | 33 / 27 | **60 / 0** | 11 / 49 | **60 / 0** | **60 / 0** | **60 / 0** | **60 / 0** |
| stateful API | F9 | 60 / 0 | 60 / 0 | 14 / 37 | 14 / 0 | 60 / 0 | 60 / 0 | 60 / 0 |
| stateful API | F4g | 60 / 0 | 60 / 0 | 17 / 34 | 17 / 0 | 60 / 0 | 60 / 0 | 60 / 0 |

- **L0** recovers 0 everywhere.
- **References:** 60/60 recovered with 0 duplicates under every profile.
- **Stateful API:** every retrying baseline duplicates a **server-side turn** in 60/60 episodes, and regenerates (pays twice) in 60/60, while the external effects stay correct.
- **Interpretation (simulated):**
  - When the provider runs the tool inside the model call, **no client-side mechanism prevents the duplicate.** That includes idempotency keys, the journal and resume, because the client never dispatched the effect. Only a provider that deduplicates by request id, combined with a client that sends a stable id per logical request (L2, L3k, L4–L6), removes it.
  - Per-attempt ids (L1, L3) defeat provider dedup.
  - This quantifies, in simulation, what vendor docs warn about (lit A-T6 "a retry can run server tools again"; B3 fail-closed). It was predicted by construction (smoke tests). It is not a measurement of any real provider.

## 6. Exit criteria (ROADMAP R1, frozen at approval)
"Correct baseline" was made concrete at analysis time as a cell success rate of at least 95%, and also checked at 100%. This was done after the aggregate run counts were seen, but before the cell tables.

| Criterion | P | S1 / S2 |
|---|---|---|
| (a) Median cost gap ≥ 20% between two correct applicable baselines in some class | **Not met.** The largest gap was F5 extra tokens, 160 vs 164 (2.5%) | — |
| (b) A class or interaction where every applicable baseline fails | **Not met.** The best applicable baseline reaches 100% in every class | **Formally met in S2, hosted tools, F9:** best 27/60 = 45%, the same for every baseline. **But it is predicted by construction**, simulated, and removed entirely by provider-side dedup |
| (c) L5/L6 divergence ≥ 5% of recovered | **Not met.** 0/1,320 category differences vs L4 for both | — |

**Reading.** The primary block shows no residual: every one-shot model-request fault class is fully handled by existing mechanisms. Retry with idempotency keys (L2) handles everything except service crash and agent failure; journal resume plus service restart (L4) handles all of them, at millisecond-scale overhead on the mock. Under the protocol's exit rule, **R1 does not support entering R2 on block P.**

The only residual is the simulated effectful-model-call case (C3). It is formally an "every baseline fails" interaction, but it was predicted by construction and needs real provider semantics to be scientifically meaningful. That requires either paid APIs (excluded by project rules) or a local server with server-side tools (tier-L-like, not approved).

## 7. Limitations
- **Mock only.** Latencies are millisecond-scale artefacts of loopback, jitter and the declared windows. Tokens use a chars/4 + 4-per-message model. Real models change latency, token and divergence results.
- **Agent restarts are in-process** (a new runtime object over the on-disk journal), not process kills.
- **Fallback quality is 0 by construction**, because the mock fallback is identical to the primary.
- **Provider profiles are simulated semantics.**
- **The "lost committed work" label** in the frozen oracle counts redone committed effects, including deduplicated ones (see §2).
- **Three parallel workers.** Latency is reported unadjusted.
- **Traces are not fully deterministic** where wall-clock timing or TCP-reset behaviour is involved (§1).
