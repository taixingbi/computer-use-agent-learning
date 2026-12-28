# P4-A follow-up — Interleaved 0 vs 2 GiB background-memory check

**Status:** written 2026-12-21, before the run. The decision rules in §4 are fixed before any data exists.

**Scope:** development data only; one run. It ends with a report addendum and a local commit, and does not start P4-B.

## 1. Question

In the P4-A development run, prefill latency rose by up to 27% in some W5/W6 sessions (background allocation of 1–2 GiB). The rise was not a dose-response on the allocation, and it was confounded with two things:
- **run order:** W5/W6 ran last, in blocks;
- **an inferred display sleep at 09:31.**

**Question:** with run order counterbalanced and the display kept awake, does a 2 GiB incompressible background allocation change prefill latency of the full pipeline (the P4-A W4 / P3-K baseline)?

## 2. Design

| Item | Value |
|---|---|
| Pipeline | P4-A W4: STM (last 2 turns of the block) + LTM + document RAG, retrieve / 4,096 / 25-75, expanded document query. Gemma 4 E4B, 32K, parallel 1. |
| Users | P3-K development users k-04 to k-07 (not used in P4-A) |
| Conditions | A = 0 MiB, B = 2,048 MiB held by the P3-R allocator (incompressible, safety exits unchanged; target clipped to keep available memory ≥ 3,400 + 256 MB above the stop-growing threshold) |
| Blocks | Each user's 24-question session is split into halves H1 (questions 1–12) and H2 (13–24). Each block is one session over one half; memory events are applied in order; the STM starts empty in each block. |
| Order (counterbalanced) | k-04, k-06: A·H1, B·H1, B·H2, A·H2. k-05, k-07: B·H1, A·H1, A·H2, B·H2. Each question is asked once per condition, and each condition sits once early and once late in every user's sequence (ABBA / BAAB). |
| Per question | (1) a **cold non-streamed `max_tokens = 1` probe**: the block's prompt with a unique probe line first, so nothing is cached, giving TTFT without stream holdback (P2-F rule); then (2) the streamed answer request (128 tokens), as in P4-A |
| Transitions | Allocation set (waiting until reached), then a 10 s settle before each block |
| Display | `caffeinate -d -i -s` (display kept awake); `display_asleep` (CoreGraphics) sampled at 4 Hz; idle GPU baseline logged |
| Monitoring | P4-A observability sampler, 4 Hz; runner guards as in P4-A |
| Size | 4 users × 4 blocks × 12 questions = 192 questions, i.e. 384 requests (about 30 minutes) |

## 3. Measures

- **Primary:** probe TTFT (cold prefill, no holdback).
- **Secondary:**
  - streamed TTFT, E2E, TPOT, accuracy;
  - page-ins, LLM disk reads, compressed memory, available memory, pressure, swap;
  - thermal state, display state, idle GPU baseline;
  - allocator footprint.

## 4. Analysis and decision rules (fixed before the run)

- **Pairing unit:** (user, question), giving 48 pairs. The ratio is B / A of probe TTFT, summarised as a geometric mean.
- **CI:** 95% bootstrap, 5,000 resamples, resampling questions within each user (stratified). A cluster bootstrap over the 4 users is also reported; with 4 clusters it is descriptive only.
- **Per-user ratios** are reported.
- **Drift:** an OLS of log probe TTFT on condition, block position (1–4) and question fixed effects. It reports the condition and position coefficients, so the background effect is estimated net of linear time drift.

**Decision (for the probe-TTFT ratio):**

| Outcome | Rule |
|---|---|
| **Effect present (dev)** | CI lower bound > 1.05 **and** the ratio > 1 for all 4 users |
| **No practical effect** | CI entirely within [0.95, 1.05] |
| **Inconclusive** | Otherwise |

**Validity flags,** reported with the decision and never used to drop data:
- any sample with `display_asleep = true`;
- pressure > 1;
- swap growth;
- an allocator safety event;
- a target clipped below 1,800 MiB;
- a power-source change.

**Interpretation for P4-A:**
- If the effect is absent, the P4-A W5/W6 slowdown is attributed to run order or display state, not background memory.
- If the effect is present, background allocation is a real latency factor inside the P3-R "safe" range on this pipeline. That contradicts P3-R's null result for this workload, and P4-C must model it.

## 5. Safety and conditions

- Allocation stays within the P3-R safe range (≤ 2 GiB) and the allocator's own exits.
- One generation model.
- AC power with the battery policy as before.
- LM Studio is restored to qwen/qwen3-vl-8b (8192 context, parallel 4) afterwards.
- No tuning; the run happens once.

## 6. Amendment (smoke test, before the full run)

- **Pairing key.** Question IDs repeat inside a user's session: a question asked again after a memory update keeps its ID (for example `MD1` at positions 0 and 5 for k-04). Pairs are therefore keyed by (user, question position in the session), which is what "(user, question)" in §4 means. The fixed-effect regression uses the same key.
- **What the smoke test was.** 1 user, 3 questions per half, 512 MiB, results in `results/p4a/bgcheck_smoke/`. It checked the plumbing only and gives no evidence.
- **Unchanged:** the decision rules, the measures and the design.
