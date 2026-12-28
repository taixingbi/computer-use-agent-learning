# P4-A follow-up: interleaved 0 vs 2 GiB background-memory check

**Run:** 2026-12-21, 17:28–18:01, on AC power. Protocol (fixed before the run, with one smoke-test amendment): `docs/P4A_BGCHECK_PROTOCOL.md`. Data: `results/p4a/bgcheck/`. Figure: `reports/figures/p4a/bgcheck.png`.

**Scope:** development data only (synthetic users k-04 to k-07); no held-out data, gate or threshold was touched.

## 1. Result

**Decision under the pre-registered rule: no practical effect.**

On this pipeline, holding 2,048 MiB of incompressible background memory did not change cold prefill latency.

| Measure (B = 2,048 MiB vs A = 0 MiB) | Geometric-mean ratio B/A | 95% CI | Per user (k-04 / k-05 / k-06 / k-07) |
|---|---|---|---|
| **Probe TTFT (primary)**, 96 pairs | **0.997** | **[0.982, 1.011]** (stratified) | 0.994 / 0.984 / 0.993 / 1.015 |
| Probe TTFT, cluster bootstrap over 4 users (descriptive) | 0.997 | [0.986, 1.010] | — |
| Probe TTFT, regression with condition + block position + question fixed effects | 0.997 | [0.984, 1.010] | — |
| Probe s per 1K tokens | 0.997 | [0.983, 1.011] | — |
| Streamed E2E | 0.983 | [0.969, 0.996] | 0.995 / 0.972 / 0.988 / 0.975 |
| Streamed TTFT | 0.991 | [0.977, 1.003] | — |
| Streamed TPOT | 0.984 | [0.862, 1.128] | — |

**Other measures by condition:**
- **Accuracy:** A 0.760, B 0.781 (96 questions each).
- **Prompt length:** about 4,230 tokens in both conditions.
- **Allocator footprint:** 2,125 MB mean in B; 76 MB (the allocator's base) in A.

**Memory signals under B, all measured:**
- the median minimum available memory during a request fell from 6,013 to 4,741 MB;
- mean compressed memory rose from 3,730 to 4,178 MB;
- pressure stayed 1, with no swap growth;
- LLM disk reads stayed below 0.2 MB per request in both conditions;
- median page-ins per request were about 27 (A) and about 30 (B). The higher mean in A (735) comes from a single request with 6,882 page-ins (k-07, block 3).

The memory state changed, and latency did not.

**Validity flags:** all clean.
- The display was never asleep (0 of 7,509 samples; one first sample had no reading).
- Pressure ≤ 1 and swap growth 0.
- No allocator safety events; all eight B targets reached 2,048 MiB unclipped.
- AC power throughout.
- 384/384 requests sent and aligned with the server log; 0 errors, retries or skips.

**Post-hoc sensitivity** (not part of the rule):

| Subset | Ratio |
|---|---|
| Without each block's first question | 0.993 [0.980, 1.006] |
| Without k-04 (the user run before the slowdown described in §3) | 0.997 [0.979, 1.016] |

## 2. What this means for the P4-A W5/W6 observation

P4-A saw prefill 7–27% slower in W5/W6. Those workloads ran last, in blocks, after about 30 minutes of continuous inference, and alongside an inferred display sleep.

With order counterbalanced and the display awake, the background allocation has no effect. The W5/W6 slowdown is therefore **not** a background-memory effect.

It is consistent with the time-on-load slowdown described in §3: the P4-A W2–W6 streamed TTFT per 1K tokens rose from 0.562 s (first 10 min) to 0.613 s (last 10 min). The display-sleep explanation is not needed but is not excluded for P4-A.

This also agrees with P3-R: inside the safe range (≤ 2 GiB), background memory did not move latency. For P4-C this means background memory pressure in that range is **not** a latency input on this machine. What matters is the available-memory floor for admission and safety, as before.

## 3. New observation: prefill slows under sustained load (not caused by the allocation)

Probe TTFT per 1K tokens drifted strongly over the 32-minute run, identically in both conditions (Figure, top panel).

| Minutes since start | 0–5 | 5–10 | 10–15 | 15–20 | 20–25 | 25–30 | 30–33 |
|---|---|---|---|---|---|---|---|
| Probe s per 1K tokens (geometric mean) | 0.507 | 0.537 | 0.595 | 0.641 | 0.656 | 0.706 | 0.714 |
| Fraction of probes with thermal state "fair" | 0.03 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 |

- **Overall trend:** a log-linear fit gives +1.3% per minute (R² 0.67), about +41% over 30 minutes. The regression's block-position term is +3.5% per block [+2.1, +4.8].
- **Shape after about 7 minutes:**
  - the **first** probe of each block (after the 10 s settle and a new session) is 9–40% slower than the previous block's last probe;
  - the next probes drop back;
  - then they rise gently (+0.3 to +1.4% per question, low R²);
  - the overall level rises from block to block.
- **Before 7 minutes** (k-04, blocks 1–4) the level is flat at about 0.51 s per 1K tokens, and first-of-block probes are at most 6% slower.

**What it is not**, by direct measurement:
- **Not memory.** The LLM footprint is flat after the first 5 minutes (8,650–8,730 MB). Available and compressed memory have no matching trend.
- **Not prompt-cache eviction alone.** The server's prompt-cache disk store hit its 1,792 MiB cap at 2.7 minutes. From then on it evicted at a constant rate (about 2.7 GiB per minute of lifetime evictions) with about 2.8 GB of SSD writes per minute, including the flat first 7 minutes.
- **Not GPU load changes.** System GPU utilisation during requests stayed at 96–98%.

**Most consistent explanation (inferred, not measured):** thermal throttling on this fanless laptop.
- The OS thermal state moved from "nominal" to "fair" at 4.9 minutes and stayed there. Shortly after that, about 7 minutes in, the slowdown began.
- The thermal state is a coarse OS signal. Temperature, clock frequency and power draw are not available without root and were not measured.
- The first-of-block spike is not explained by this data. Candidate causes, none tested: a GPU power-state change after the 10 s idle, or the burst of embedding and LTM-build work at session start.

This drift is the largest uncontrolled factor seen in P4 so far: about 40% over 30 minutes, versus less than 2% for the background allocation.

> **Follow-up (2026-12-21, `reports/P4A_thermal_soak.md`):** a controlled soak did not reproduce a steady drift. It showed one load-dependent episode (+10–17%) under near-continuous load, reversed by a 60 s idle gap. A 50 s-on / 60 s-off schedule stayed flat for 32 minutes.

## 4. Consequences (proposed for review; nothing has been changed)

1. **For P4-B and later latency comparisons:**
   - counterbalance conditions within short spans (as here);
   - report time-on-load, or block position, as a covariate;
   - never compare conditions that ran at different times in a long run.
   - Block designs like P4-A's W5/W6 are not interpretable on this machine.
2. **For P4-A W1 numbers** (probe TTFT 0.524 s per 1K tokens): treat them as valid for a mostly cool machine only. A sustained-load figure is about 0.6–0.7 s per 1K tokens.
3. **For P4-C (controller design):** the latency model needs a time-on-load or thermal-state input. Background memory ≤ 2 GiB does not need to be a latency input. The OS thermal state is coarse (two levels seen) and the drift continued for 25 minutes after it changed, so it is not enough on its own as a control input.
4. **A possible follow-up check** (not run; needs approval):
   - a fixed-prompt soak of 30–45 minutes;
   - with and without 60 s cooling gaps;
   - first-of-block spike tested separately with idle gaps of 0 / 10 / 60 s and no new session;
   - all with `powermetrics` unavailable (no root), so the thermal state stays the only thermal signal.

## 5. Limitations

- Development data only; 4 users with 24 questions each; one run. The cluster CI over 4 users is descriptive.
- One machine (MacBook Air M5, 24 GB, fanless), on AC power at 100% battery, LM Studio MLX, Gemma 4 E4B at 32K context, parallel 1.
- Only 0 vs 2,048 MiB was tested. Levels above the P3-R safe range were not tested, by design.
- The thermal attribution in §3 is an inference from a coarse OS signal; no temperature or frequency was measured.
- The probe adds a cold request before every answer. That doubles the GPU work per question compared with P4-A W4, which probably made the run hotter.
- **Process note:** the protocol's pairing key was corrected after the smoke test and before the full run (§6 of the protocol). Question IDs repeat within a session, so pairs are keyed by question position.
