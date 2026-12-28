# P4-B protocol: multi-session prefix-cache contention (proposal, not approved, not run)

**Status:** proposed 2026-12-21. **Design only.** Nothing in this document has been executed.
- Companion documents: `docs/P4B_MEASUREMENT_PLAN.md` (what is recorded and how it is derived) and `reports/P4B_design_review.md` (feasibility, risks, decisions needing approval).
- The design-time simulation is `experiments/p4b/feasibility.py`, with output in `results/p4b/feasibility.json`. It makes no LLM requests.
- Inputs it relies on, unchanged:
  - frozen P2-G estimator (`results/p2g/frozen_model.json`);
  - P4-A observability (`docs/P4A_PROTOCOL.md`);
  - thermal controls (`reports/P4A_thermal_soak.md` §6, decision D5);
  - the 10,000-token dispatch cap (P3-C).

## 1. Question and hypotheses

**Question:** how many logical sessions of a given context length can share this runtime's prefix cache before revisits lose their cached prefix? And what does that cost in TTFT and fairness?

**Separation from memory pressure.** P4-A bgcheck found no latency effect of a 2 GiB background allocation, so pressure is not crossed in. Instead, pressure is required to stay at level 1 (gate G2).

| ID | Hypothesis (confirmatory) |
|---|---|
| **H1 (capacity)** | Contention, as defined in §5, occurs in the primary cells where the frozen P2-G record-LRU estimator predicts it, and not where it predicts full residency. |
| **H2 (estimator validity)** | Per request, the server-reported cached tokens equal the frozen P2-G prediction on ≥ 95% of aligned session requests: overall, and at each context length. |

**Descriptive (no decision):**
- TTFT cost of contention;
- per-session fairness;
- pattern differences beyond H1;
- disk-store eviction volume;
- resource signals.

## 2. Design

### 2.1 Logical sessions, not concurrent requests

| Term | Meaning in P4-B |
|---|---|
| **Logical session** | A sequence of turns sharing a session-specific prefix. Different sessions share no prefix from token 0 (unique session line first). |
| **Concurrency** | **One request in flight at a time** (LM Studio parallel 1, as in all P2–P4 runs). Sessions are interleaved, never simultaneous. The sampler's in-flight flag must never exceed 1 (checked). |
| **Genuinely concurrent requests** | Not part of the primary design. It needs a model reload at parallel > 1, an unvalidated cache path and unvalidated memory. Proposed as a separate sub-study, P4-B-C, only after approval (design review §6). |

### 2.2 Prompts

All prompts are synthetic, built from the public synthetic P3-K corpus text (`synth_kmem`).
- **Session prompt** of length L (rendered tokens): `[session <id>]` line, then corpus text, totalling L − 128 tokens: the **session prefix**, identical on every turn of that session. Then a 128-token per-turn suffix: a unique question line with a nonce, padded.
- **Reusable prefix per revisit:** E(L) = ⌊(L − 128)/256⌋ × 256 tokens (the server restores whole 256-token chunks). For example, E = 1,792, 3,840 and 7,936 tokens for L = 2K, 4K and 8K.
- **L ∈ {2,048; 4,096; 8,192}.** 8,192 + 128 output tokens stays under the 10,000-token cap; 16K is excluded.

### 2.3 Factors

| Factor | Levels |
|---|---|
| Logical sessions N | 1 (isolated baseline), 2, 4, 8 |
| Context length L | 2K, 4K, 8K |
| Access pattern (N ≥ 2) | **SEQ** (each session's 4 visits back to back), **RR** (round-robin, 4 rounds), **BURST** (runs of 2 visits per session, 2 cycles), **ZIPF** (N × 4 visits drawn with weights 1/rank, fixed seed per N) |
| Visits per session | 4 (ZIPF: N × 4 in total, unequal by design) |
| Isolated baseline (ISO) | N = 1, 8 consecutive visits, at each L |

### 2.4 Primary and exploratory sets

The full required factorial does not fit the per-session time budget in one or two experiment sessions (design review §2), so it is split.

| Set | Cells | Requests (incl. warm-ups and sentinels), 2 reps | Experiment sessions (≤ 45 min) | Status |
|---|---|---|---|---|
| **Primary** | ISO + {RR, ZIPF} × N {2, 4, 8} × L {2K, 4K, 8K} = 21 | about 816 | 3 | Confirmatory (H1, H2) |
| **Exploratory E1** | {SEQ, BURST} × N {2, 4, 8} × L {4K, 8K}, plus RR at N {6, 16} × L {4K, 8K} = 16 | about 936 | 4 | Descriptive; run only after the primary review |
| SEQ, BURST at 2K | — | — | — | Dropped: the estimator predicts full residency for every 2K cell, and SEQ is equivalent to ISO by construction |

**Why RR and ZIPF are primary.** RR is the worst case for an LRU cache (each session's reuse distance is N − 1 sessions). ZIPF is the realistic uneven-popularity case. SEQ is a control equal to ISO by construction; BURST's residency is set by its burst length (predicted 2/3 wherever contention exists). N = 6 and 16 locate the cliff the estimator predicts between N = 4 and 8 at 8K.

### 2.5 Order and counterbalancing

- **Repetitions:** 2 per cell. Rep 1 uses a seeded random cell order; rep 2 the **reverse** order, so linear time-on-load trends cancel across reps.
- **Splitting:** cells are split into experiment sessions in that order, and never straddle an experiment-session boundary.
- **Fresh identities:** every cell repetition uses fresh session identities, so no prefix survives into another cell as reusable.
- **Clean start:** each experiment session starts with a **model load**, and the disk store is temporary per model load ("cleanup = model_unload_or_process_exit" in the server log). So each experiment session starts from an empty cache.
- **Carry-over inside a session:** records left from earlier cells are older than any current-cell record. Under LRU they are evicted first, so they act as free space. Cache state at cell start (used MiB) is still recorded as a covariate.

### 2.6 Schedule: thermal and idle controls (from D5)

- **Blocks:** about 50 s of request activity, then **60 s idle**.
- **Block structure:**
  1. a **warm-up request** of ≤ 200 tokens (fewer than 256 tokens: no complete chunk, so no cache write), which absorbs the first-after-idle penalty and is recorded as its own outcome;
  2. the **sentinel**: a fixed-length 2,048-token cold prompt with a unique first line, `max_tokens = 1`;
  3. cell requests until the 50 s budget is used. A cell may continue into the next block.
- **Cool start per experiment session:**
  - model load;
  - idle until the OS thermal state is nominal (at least 120 s, at most 10 min);
  - three sentinels 20 s apart form the **cool baseline** (their median);
  - a 2-minute idle baseline.
- **Display and power:** `caffeinate -d -i -s`, display state logged, AC power required.
- **Limits:** no background allocator; one generation model; the embedder loaded only because the Runner preflight requires it.

### 2.7 Request types

- Session requests are **non-streamed, `max_tokens = 1`**: TTFT without stream holdback, and no generated-token cache snapshots.
- Every 4th session request in schedule order is **streamed, `max_tokens = 64`**. These provide E2E and TPOT and are analysed separately; their TTFT is secondary only.

The P2-G estimator was exact on streamed 128-token requests in P4-A (492/492), so both types enter its replay.

## 3. Outcomes

| Outcome | Definition | Unit of analysis |
|---|---|---|
| **R: revisit residency** (primary) | For every revisit (a session request that is not the session's first): rt_cached / E(L). Cell value: Σ rt_cached / Σ E over revisits (ratio estimator). | Revisit, clustered by logical session × rep |
| **T: revisit TTFT ratio** (primary) | Geometric-mean TTFT of non-streamed revisits in the cell ÷ the same in ISO at the same L | Same |
| **A: estimator agreement** (H2) | Share of aligned session requests with rt_cached = P2-G replay prediction | Request |
| Fairness | Jain index over sessions of mean revisit TTFT, per cell × rep | Cell × rep |
| Failure rate | Errors + retries + skips ÷ requests | Experiment session |
| E2E, TPOT | Streamed subset | Request, descriptive |
| First-visit cold TTFT | Session first visits (cold by construction) | Request, descriptive |

## 4. Statistical methods

- **CIs:** 95% percentile cluster bootstrap with 5,000 resamples and seed 1. Clusters are logical session × rep, resampled within each cell; ISO clusters are the ISO rep runs. Ratios against ISO resample both arms independently.
- **Repeated measures:** repeated requests within a session and within a block are handled by the session clustering. Block membership and position are recorded for sensitivity models.
- **Sensitivity model** for TTFT (log scale):
  - predictors: cached and uncached tokens, the block's sentinel ratio, elapsed time, cumulative active time, time since the previous request, first-session-request-in-block flag, cache used MiB at cell start;
  - standard errors by session cluster;
  - reported next to the primary estimates.

## 5. Contention threshold (fixed before evaluation)

| Class | Rule |
|---|---|
| **Contended** | R ≤ 0.90 with CI upper < 0.95, **and** T ≥ 1.25 with CI lower > 1.10 |
| **Not contended** | R CI lower ≥ 0.95 **and** T CI upper ≤ 1.10 |
| **Partial / inconclusive** | Anything else |

- **Contention point** N\*(L, pattern): the smallest N whose cell is contended. It is reported with whether every larger N is also contended or partial (monotonicity check).
- **Why these thresholds.** 10% lost residency is the smallest loss that shows up reliably in TTFT: a 4K revisit that misses costs about 2 s against about 0.6 s for a hit, so a 10% miss rate moves the geometric mean by roughly 15%. A 25% TTFT increase is a user-visible effect, larger than the thermal noise seen (±1% under the duty-cycle schedule).

## 6. Gates (all fixed before the run)

| Gate | Criterion | If it fails |
|---|---|---|
| **G1 integrity** | ≥ 99% of requests succeed and align with the server log; no stopping rule fired; in-flight never > 1 | Affected experiment session reported as incomplete; nothing re-run without review |
| **G2 no pressure confound** | In every contended cell: pressure ≤ 1, swap growth ≤ 256 MB, no dispatch-guard waits | Cell classed "contention mixed with memory pressure"; excluded from H1 |
| **H2 estimator validity** | Agreement A ≥ 0.95 overall and at each L | Shortfalls cannot be attributed to capacity eviction; H1 is evaluated on observed classes only and reported as "unexplained misses" |
| **H1 capacity** | **Predicted class:** P2-G replayed on the actual request sequence, with the §5 rules applied to predicted R, and T predicted from the P4-A cost model. **Supported if:** observed class = predicted class in ≥ 90% of primary cells whose predicted R is outside [0.85, 0.95] (borderline cells are reported, not scored). | H1 not supported; contention described without the capacity model |

No GO for a downstream phase follows automatically from P4-B. Its result is an input to P4-C/D design review.

## 7. Thermal handling (fixed before the run; no automatic exclusion)

- **Flag rule:** a block is **thermally flagged** if its sentinel's seconds per 1K uncached tokens exceed **1.05 ×** the experiment session's cool baseline.
- **Primary analysis** includes all blocks. **Sensitivity S1** excludes flagged blocks; **S2** adds the block's sentinel ratio as a covariate.
- **R and A** are cache outcomes, so the flag affects only how T is read. If S1 changes a cell's class, both classes are reported and the cell is marked "thermally sensitive".
- **High flag rate:** if more than 25% of an experiment session's blocks are flagged, that session's latency outcomes are reported as thermally compromised. Its cache outcomes stay in.
- **First-after-idle:** the warm-up request is the first after every idle gap and is analysed only as its own outcome. The first session request in each block (after the sentinel) is flagged; sensitivity S3 drops it from T.

## 8. Exclusions

Applied in this order, every count reported:
1. errors and dispatch-guard skips;
2. requests not aligned with the server log, or with a server/local prompt-token mismatch;
3. requests with the display asleep, or not on AC: flagged; excluded from the primary analysis only if they are under 5% of requests, otherwise that experiment session is invalid.

**Cached and uncached requests are never pooled:**
- cold-prefill measures use only requests with rt_cached = 0;
- revisit outcomes use the revisit set whatever their cached tokens (that is the outcome).

No outlier trimming.

## 9. Stopping rules (per experiment session; enforced by the runner)

- Runner SafetyGuard (critical pressure, swap growth, power change, battery policy); system sleep detected.
- OS thermal state critical (3), or serious (2) on two consecutive checks.
- Swap more than 512 MB above the start.
- 3 request errors, or a failure rate over 2% after 50 requests.
- Elapsed time: no new cell starts if its estimated duration would pass **45 minutes**; hard stop at 50 minutes.

An aborted experiment session is reported as aborted, and its remaining cells are rescheduled only after review.

## 10. Safety

- One request in flight.
- The largest prompt is 8,192 tokens (P4-A W1: transient memory ≤ about 1.6 GB at 8K, with minimum available memory about 4.7–5.2 GB in recent runs).
- No allocator; no root; no temperature or clock access; synthetic data only.
- LM Studio is restored to qwen/qwen3-vl-8b (8192 context, parallel 4) after every experiment session.

## 11. Not in scope

- Concurrent requests (P4-B-C, separate approval).
- 16K contexts.
- Background-memory crossing.
- Any controller, tier policy or RL.
