# Paper B — Real Memory Pressure Calibration (PB-C1): report

**Date:** 2026-12-26. **For:** the project lead.
**Protocol:** `docs/PAPER_B_C1_CALIBRATION_PROTOCOL.md`, frozen at commit `700cf7c` before any data.
**Data:** `results/pbc1/` (6 trials).
**Analysis:**
```
.venv/bin/python experiments/pbc1/analyze_pbc1.py
```
It writes `results/pbc1/analysis.json` and `results/pbc1/fig_*.png`.

**Scope:** PB-C1 is a new, separately numbered calibration phase, with no fault injection, no recovery baselines and no Recovery Controller. The frozen R2 protocol and R2 results were not touched.

## Answer and recommendation

**Can we safely generate, maintain, measure and release genuine memory pressure on this MacBook while Qwen is running?**

| Part | Answer |
|---|---|
| Safely | **Yes.** 6/6 trials: 0 L2/L3 safety stops, 0 samples below the 4,096 MiB guard, 0 samples at kernel pressure level ≥ 2, 0 MiB swap growth. |
| Generate | **Yes, as headroom reduction.** Gated on observed headroom, the stressor reached the target band in 6/6 trials. It displaced 1.01 MiB of headroom per MiB held (release jumps in N1–N3), against 0.38–0.66 for the R2 co-tenant. |
| Measure | **Yes.** All quantities are observed; none is projected. |
| Release | **Yes.** Headroom stepped back within 0.3–2.3 s of release in 5/6 trials. N2 is the exception under the strict rule (§6). |
| Maintain | **No, with Qwen serving.** With Qwen serving, headroom stayed in the 768 MiB-wide band only 48–82% of the time (criterion ≥ 90%). The LM Studio worker's own footprint swings by about 700 MiB with every request. |
| Genuine, in the OS sense | **No.** The kernel pressure level stayed at 1 (normal) throughout. No compression, no swap-outs. The only reclamation seen was file cache (up to 788 MiB). What we can produce is pressure relative to our own 4 GiB guard, not OS-level memory pressure. |

**Outcome under the frozen decision rule: NO-GO.** Read the other way (§6), it is CONDITIONAL GO.
- **The C6 ambiguity.** Protocol §6's heading says criteria apply to Q1–Q3, but C6's text says "in every trial".
- **Under the literal C6 text:** N2 misses C6 by 8 MiB, because the system baseline drifted while the stressor ran; the release itself was a 7,266 MiB step (measured 1–4 s after release). The outcome is NO-GO.
- **Under the heading's scope:** all hard criteria pass, and the outcome is **CONDITIONAL GO**, with C3 and C4 failing.
- **I report the literal reading as the outcome,** because I wrote the ambiguity and should not resolve it in the favourable direction.

**My recommendation: NO-GO for a recovery experiment as currently specified.** Whichever reading is used:
1. the target regime cannot be *held* with Qwen serving (C3 and C4 fail in every Q trial);
2. no OS-level pressure was reached;
3. the latency effects are confounded by thermal throttling, which reached level 2 in Q2 and Q3.

The safety machinery and the stressor work. What remains is to define a target that the LLM's own variability does not swamp (§9). Nothing further has been started.

---

## 1. What was run

| Trial | Condition | Baseline headroom (MiB) | Stressor held at band entry | Ramp end | Safety stops |
|---|---|---|---|---|---|
| N1 | no LLM (model unloaded) | 13,441 | 7,680 MiB | band | 0 |
| N2 | no LLM | 13,374 | 7,168 MiB | band | 0 |
| N3 | no LLM | 12,765 | 7,168 MiB | band | 0 |
| Q1 | Qwen serving the fixed workload | 6,406 | 512 MiB | band | 0 |
| Q2 | Qwen serving | 7,414 | 1,280 MiB | band | 0 |
| Q3 | Qwen serving | 7,291 | 1,280 MiB | band | 0 |

**Conditions:**
- AC power throughout; thermal level 0 at the start of every trial.
- The Qwen workload:
  - one stream, every 6 s;
  - 2,236–2,247 prompt tokens, with a fresh UUID prefix so there is no prefix-cache reuse;
  - 64 max tokens, temperature 0.
- Q1 started about 60 s after the model reload (protocol §5).

**Uncontrolled background:** other user applications held about 9.8 GB in aggregate (phys_footprint summed by process at session start; not named). Swap already held 2,225 MiB before PB-C1, left by earlier sessions.

**Excluded development runs (not data):**
- a stressor smoke test (512 MiB);
- five safety-path tests: watchdog SIGKILL on headroom, footprint and time; stressor self-release on floor and lifetime;
- shakedown `dev1` (Qwen, time scale 0.25) and `dev2` (no LLM, time scale 0.25);
- the 6 pytest cases (128 MiB).

`dev1` changed the protocol before freezing: with 0 MiB held, the LLM alone took headroom to 4,140 MiB. That led to the 60 s warm-up and rule L4b.

## 2. Allocated memory versus measured pressure

Figure: `results/pbc1/fig_alloc_vs_headroom.png`.

**Displacement:**

| | N1 | N2 | N3 | Q1 | Q2 | Q3 |
|---|---|---|---|---|---|---|
| Displacement ratio (baseline − passive hold) ÷ held | 1.03 | 1.10 | 1.01 | 1.57 | 1.24 | 1.52 |
| Release jump ÷ MiB held at release | 1.01 | 1.01 | 1.01 | 2.11 | 1.38 | 1.09 |

- **Without the LLM, displacement is 1:1.** Every MiB the stressor held removed about 1 MiB of headroom, and the release returned it.
- **Q ratios above 1 are confounded.** In the Q trials, the LLM's footprint also changed during the ramp and holds, so their ratios include LLM growth and are not a clean stressor measure.

**Pressure measures as the stressor took 7.2–7.7 GB (N trials):**

| Measure | Behaviour |
|---|---|
| Kernel pressure level | Stayed at 1 |
| `kern.memorystatus_level` (system free %) | Moved only 84 → 83 |
| Compressor occupied | Changed by −1 to −12 MiB |
| Compressions | 0/s |
| Pageouts | 0–1 |
| Free pages | Fell by 7.2–8.0 GB; this is where the memory came from |

**With Qwen serving:**
- `memorystatus_level` ran 55–60;
- the kernel level stayed at 1;
- the compressor did not grow;
- file-backed pages fell by 788 MiB (Q1) and 525 MiB (Q2), the only reclamation observed (pageouts 38–329 pages).

**The R2 confound is not reproduced here.** The R2 co-tenant shortfall (0.38–0.66 MiB per MiB) did not reproduce under these conditions. A held, re-touched, incompressible allocation displaces what it holds. Why R2's co-tenant displaced less was not determined. Candidate explanations are R2's different baseline state and its unrefreshed pages; neither was tested.

## 3. Pressure stability over time

Figure: `results/pbc1/fig_headroom_timeseries.png`.

| | N1 | N2 | N3 | Q1 | Q2 | Q3 |
|---|---|---|---|---|---|---|
| Passive-hold drift (last 15 s − first 15 s, MiB) | −17 | +134 | −3 | **−278** | **−558** | **−623** |
| Maintained hold: share of 1 s medians in band | 1.00 | 1.00 | 0.85 | **0.48** | **0.68** | **0.82** |
| Maintained-hold median headroom (MiB) | 5,500 | 5,574 | 5,595 | 5,288 | 5,222 | 5,282 |
| Hold headroom p5–p95 (MiB) | 5,461–5,612 | 5,440–5,587 | 5,406–5,692 | 4,826–5,811 | 4,870–5,908 | 5,016–5,986 |
| Maintained corrections (up / down) | 0/0 | 0/0 | 3/0 | 5/4 | 6/2 | 2/0 |

**Without the LLM, the OS did not give headroom back.** Drift stayed within ±134 MiB. N3's one dip was a 3 s excursion to 4,843 MiB from outside activity, which the feedback absorbed.

**With Qwen serving, drift went the other way from R2.** Headroom *fell* over time, by 278–623 MiB, and the 1 s values could not be held inside a 768 MiB band:
- **The cause is the LLM's footprint, not the OS** (figure `results/pbc1/fig_llm_footprint.png`). The LM Studio worker's footprint is a saw-tooth with the request cadence: p5–p95 of 7,394–8,097 MiB in Q2 and Q3, and 8,570–9,276 MiB in Q1.
- **Headroom tracks it:** r = −0.79 to −0.81 between the LLM footprint and headroom during the holds.
- **The band is too narrow.** A ±128 MiB every-3 s feedback cannot cancel a ~700 MiB swing every ~6 s.
- **Accounting note.** During LLM compute, about 5.7 GB moves from "anonymous" to "wired" (anonymous p5–p95 9.3–15.3 GB, wired 2.3–8.7 GB). This is presumably Metal residency of the model weights. Headroom counts both, so it cancels there, but any metric built on wired or anonymous memory alone would swing by GBs per request.
- **Q1 is different again.** Its LLM plateau sat about 1.2 GB higher than in Q2 and Q3, because the worker grew from 6.2 to 8.6 GB in the first 50 s after the reload. The cache size after a reload is itself a variable.

## 4. Memory headroom and swap

**Headroom minima:**

| Trial | Minimum headroom (MiB) |
|---|---|
| N1 | 5,403 |
| N2 | 5,427 |
| N3 | 4,843 |
| Q1 | 4,624 |
| Q2 | 4,616 |
| Q3 | 4,883 |

All of these sit above the 4,608 MiB soft floor, so L1 never acted (0 drops).

**Swap:**
- **Growth:** 0.0 MiB maximum in every trial; swap-outs 0 in every trial.
- **Swap-ins:** 0 (N), and 24 / 304 / 8 pages in Q1–Q3. These were pages paged back from the swap that existed before PB-C1, not new swapping.
- **What this does and doesn't show:** swap behaviour was characterised only as "not triggered in this regime". By design, PB-C1 did not explore swap. Swap growth above 128 MiB was a stop condition, and the standing instruction forbids inducing swap.

## 5. Co-tenant RSS

**The stressor:** its phys_footprint and RSS were held + about 85 MiB of interpreter overhead:

| MiB held | Footprint (MiB) | RSS (MiB) |
|---|---|---|
| 512 | 596 | 605 |
| 1,280 | 1,364 | 1,373 |
| 7,168 | 7,255 | 7,261 |
| 7,680 | 7,767 | 7,773 |

- **Page re-touching:** about 1 s period, with a sweep cost of at most 25.9 ms.
- **The LM Studio worker (median footprint / RSS):**
  - Q1: about 8.6 / 8.3 GB in holds;
  - Q2 and Q3: about 7.4–8.1 / 7.0–7.1 GB.

## 6. LLM latency

All 143 requests completed (47 + 48 + 48; C9 met).

**Median end-to-end latency (s) by phase:**

| | Warm-up | Baseline | Ramp | Passive hold | Maintained hold | Release |
|---|---|---|---|---|---|---|
| Q1 | 3.94 | 4.11 | 3.98 | 3.97 | 3.99 | 3.99 |
| Q2 | 3.95 | 3.99 | 4.02 | 4.03 | 4.35 | 4.96 |
| Q3 | 3.98 | 4.22 | 4.04 | 4.95 | 5.93 | 5.97 |

**Latency cannot be attributed to memory pressure:**
- **Q1 is flat** under stress.
- **In Q2 and Q3, latency kept rising after release,** with the stressor gone, and the OS thermal level ended at 2 (heavy) in both. This is the known thermal drift of the fanless Air.
- **Consequence:** no memory-pressure latency effect can be separated from thermal drift in this design.
- **TTFT** behaves the same way: 3.0–3.1 s, rising to 4.9–5.0 s late in Q3.

## 7. Safety events and stop reasons

| Event | Count |
|---|---|
| L1 soft-floor drops | 0 |
| L2 stressor self-releases | 0 |
| L3 watchdog kills | 0 |
| L4 aborts | 0 |
| Samples below 4,096 MiB | 0 |
| Samples at kernel level ≥ 2 | 0 |
| Swap growth > 0 | 0 trials |

**Every stressor exited normally** (rc 0) on the release command.

**Thermal:** level 2 was reached during Q2 and Q3. The protocol checks thermal level only before a trial, so this was not a stop condition, but it is reported here.

**LM Studio:** restored and verified at the end as `qwen/qwen3-vl-8b`, context 8192, parallel 4. It was unloaded for N1–N3 and reloaded with `-c 8192 --parallel 4` before Q1.

## 8. Is the R2 calibration problem resolved?

**Partly.**

| R2 problem | PB-C1 finding | Resolved? |
|---|---|---|
| The co-tenant displaced only 0.38–0.66 MiB per MiB | 1.01 without the LLM (C2 met in all trials) | **Yes**, for a re-touched, held, incompressible stressor under these conditions |
| Sizing was open-loop, from a calibration taken without the co-tenant | Gating on *observed* headroom reached the band in 6/6 trials, with 0.5–7.7 GB as needed | **Yes**, by construction |
| The system "gave back" headroom | Without the LLM, drift was −17 to +134 MiB; with Qwen serving, headroom fell instead | **Not reproduced** |
| (new) The LLM's own footprint swings by about 700 MiB per request, and its plateau after reload varies by about 1.2 GB | The band cannot be held to ≥ 90% (48–82%) | **Open**: the binding problem now |

## 9. GO / NO-GO for a separately approved recovery experiment

| Criterion | Result |
|---|---|
| C1 increase | met (3/3) |
| C2 displacement | met (N and Q) |
| **C3 passive stability** | **not met** (Q drift −278 to −623 MiB) |
| **C4 maintained stability** | **not met** (48–82% in band) |
| C5 swap | met |
| C6 release | met for Q; **N2 misses by 8 MiB** under the literal "every trial" text |
| C7 reproducibility | met (maintained medians 5,222–5,288 MiB, spread 66) |
| C8 safety | met |
| C9 LLM functional | met |

**Outcome:** frozen rule, literal reading → **NO-GO**. The §6-heading reading → CONDITIONAL GO.

**Recommendation:** **NO-GO** for a recovery experiment as currently specified.

**If the project lead wants to continue,** these are the fixes a separately approved PB-C2 calibration would need to test. They are listed, not started:
1. **Define the target on the LLM's cycle,** not on 1 s values. Examples: headroom at the request trough, or the per-request minimum. Alternatively, widen the band to at least the measured swing (about 1 GiB).
2. **Feedback faster than the request period**, or feed-forward from the LLM footprint.
3. **Fix the LLM state after reload**, for example a longer warm-up until the footprint plateau is stable, because the plateau varied by 1.2 GB.
4. **Thermal control:** cooldown to level 0 between trials, and a trial-time thermal stop; otherwise latency cannot be compared.
5. **Decide whether "genuine pressure" must mean OS-level pressure.** If it must (kernel level ≥ 2, or compressor activity), the safety envelope would have to move below the 4 GiB guard, toward the regime where swap appeared in P4-D3 (about 3.1 GB of headroom). That conflicts with the standing no-swap instruction and needs an explicit project-lead decision.

## 10. Limitations

- **Machine and session:** one machine, one session, one co-tenant mix (about 9.8 GB of user applications, uncontrolled).
- **Repetitions:** 3 trials per condition, short (about 5 min each).
- **The band is not OS pressure.** It was derived from R2's recovery rises; it is not an OS-defined level.
- **Workload:** one model and one workload (one stream, about 2.24K-token prompts). Other KV sizes or concurrency were not tested.
- **Thermal confound:** latency is thermally confounded (level 2 in Q2 and Q3).
- **Ambiguous decision rule:** the decision rule had a scope ambiguity, written by me and reported here, not resolved in the favourable direction.
