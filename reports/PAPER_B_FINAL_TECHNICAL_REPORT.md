# Paper B — Resource-Constrained Recovery for On-Device LLM Agents: final technical report

**Status: ARCHIVED — CHARACTERIZATION COMPLETE — NOT SUBMITTED** (D37, 2026-12-27).

**Scope of every result:**
- **Model and software:** Qwen3-VL-8B-Instruct, MLX 4-bit (MLX 0.32.5, mlx-vlm 0.8.3), greedy decoding.
- **Device:** one MacBook Air M5 with 24 GB of memory and no fan.
- **Workload:** three synthetic task families with a loopback mock tool server.
- **Faults:** crashes of the agent process only.

No claim generalises beyond this setting.

**Nature of this report.** It summarises frozen evidence and changes none of it. Every number below was re-read from the result files named beside it on 2026-12-27; §11 lists the checks. When this report and an earlier report disagree, the result file is authoritative, and the disagreement is listed in §11.3.

**Sources:**

| Phase | Protocol (freeze commit) | Report | Data |
|---|---|---|---|
| R1 harness validation | `docs/AGENT_RECOVERY_R1_PROTOCOL.md` (`055b330`, amendments 0–2) | `reports/R1_validation.md` | `results/r1/` |
| R2 baselines | `docs/AGENT_RECOVERY_R2_PREREGISTRATION.md` (`055b330`); run log `docs/AGENT_RECOVERY_R2_RUNLOG.md` | `reports/R2_results.md` | `results/r2/analysis.json`, `episodes.jsonl` |
| PB-C1 calibration | `docs/PAPER_B_C1_CALIBRATION_PROTOCOL.md` (`700cf7c`) | `reports/PAPER_B_REAL_MEMORY_PRESSURE_CALIBRATION.md` | `results/pbc1/` |
| PB-C2 calibration | `docs/PAPER_B_C2_CALIBRATION_PROTOCOL.md` (`837054d`) | `reports/PAPER_B_C2_PRESSURE_STABILIZATION_RESULTS.md` | `results/pbc2/` |
| PB-C2b calibration | `docs/PAPER_B_C2B_CALIBRATION_PROTOCOL.md` (`5959175`) | `reports/PAPER_B_C2B_RESULTS.md` | `results/pbc2b/` |
| R3 event-triggered recovery | `docs/PAPER_B_R3_EVENT_TRIGGERED_RECOVERY_PROTOCOL.md` (`e5c682c`, amendments 1–2) | `reports/PAPER_B_R3_EVENT_TRIGGERED_RECOVERY_RESULTS.md` | `results/r3/` |
| Decisions | D25–D37 in `docs/RESEARCH_DECISIONS.md`, indexed in `docs/MEMORY_RECOVERY_DECISION_LOG.md` | | |

---

## 1. Research question and hypotheses

**The motivating question** (`docs/AGENT_RECOVERY_RESEARCH_PROPOSAL.md`). An on-device LLM agent can crash in the middle of a task, possibly while a tool call with an external side effect is in flight. Can it recover without duplicating or losing side effects? And does a *resource-aware* choice between recovery mechanisms (restoring a saved KV cache or recomputing the context) matter when memory is tight?

**Questions as pre-registered (R2 §1):**
- **RQ1:** how do fixed baselines B0–B6 perform under injected process crashes and memory interruptions?
- **RQ2:** does a resource-aware recovery choice lower re-fault rate or recovery time against B5 and B6, at no loss of correctness? It was to be entered only by a frozen entry rule.
- **RQ3:** what do failure-free overhead and post-resume fidelity look like?

**R3's hypotheses** (R3 protocol §1). R3 asked the question R2 could not answer: does the headroom available *at the moment recovery starts* change the safety, latency or feasibility of B5 and B6?
- **H0 (reproduction):** at about 6.25 GiB of headroom at the recovery boundary, both still recover with 0 duplicates, and latency and transient memory stay as in control.
- **H1 (memory-dependent effect):** constrained headroom causes at least one of the following beyond the R2 arithmetic: recovery failures, safety-limited stops, a material change in latency or transient memory, or a change in ranking.

**Answer in brief:**
- **RQ1** was answered.
- **RQ2** was not entered, because R2's frozen kill criterion fired.
- **R3** supported H0 and rejected H1 under its frozen rules.

## 2. Experimental architecture and fault-injection methodology

### 2.1 Architecture

The code is in `experiments/r1/`; R2 and R3 reuse it unchanged, as pinned by `results/r2/prerun_hashes.json` and `results/r3/frozen.json`.

- **Mock external system** (`toolserver.py`):
  - a separate process on loopback only, offering a file workspace, a message outbox and a key-value API;
  - backed by SQLite in WAL mode with `synchronous=FULL`;
  - every request writes an atomic **side-effect ledger** row (received, applied, rejected, dedup, pending_reject, and so on).
- **Agent** (`agent.py`):
  - one OS process per attempt, with a durable SQLite journal;
  - named fault hooks compiled into its main loop;
  - an LLM policy running Qwen in-process on MLX, one JSON tool call per turn.
- **Verified KV checkpoint** (`kvckpt.py`):
  - written as safetensors, then fsync, then rename;
  - a two-entry manifest with sha256 hashes and per-layer fingerprints;
  - restore tries the newest entry, then the older one.
- **Oracle** (`oracle.py`):
  - judges each episode **only from the external ledger and state**, using the agent's own claim only to score overclaim;
  - an independent re-checker (`replay()`) recomputes the verdict;
  - duplicates are counted against each task's required multiplicities of non-idempotent effects, not inferred from final state.
- **Tasks** (synthetic; no personal data):
  - **outbox:** 3 sends, each exactly once;
  - **kv:** set, two non-idempotent increments, set flag;
  - **file:** an idempotent write, then two non-idempotent appends.
  - Seed namespaces are enforced in code: R1 1000–1999, R2 2000–3999, R4 4000–4999 (never used), R3 5000–5999.
- **Wording rule:** "effectively-once with respect to the mock targets under A1–A5". The assumptions are:
  - **A1:** an effect, its ledger row and its key status commit in one transaction;
  - **A2:** keys are retained durably;
  - **A3:** dedup and pending semantics;
  - **A4:** a bounded in-flight window, W_MAX = 10 s;
  - **A5:** a single fenced resumer.

  Durability holds against process crashes only, because `F_FULLFSYNC` is not used.

### 2.2 Fault injection: artificial versus natural

**Every failure that a recovery baseline was asked to handle was artificially injected.** No Paper B episode was triggered by a naturally occurring crash, out-of-memory kill or OS memory-pressure event, and none occurred.

| Fault class | How it was produced | Artificial or natural |
|---|---|---|
| Process crash at a named point (`pre_intent`, `pre_dispatch`, `inflight` with a 3 s late commit, `post_effect_pre_ack`, `post_ack_pre_durable`, `post_durable`, `mid_prefill`, `mid_decode`) | The agent SIGKILLs itself at the hook | **Artificial** |
| Lost response, late commit, transport redelivery | Server test hooks set by the driver | **Artificial** |
| Memory interruption during checkpoint write (d) or restore (e) | A "pressure stop" (exit 75) at the hook. The temp file is truncated to half for (d) | **Artificial (simulated);** no memory was actually exhausted |
| Recovery that "causes another memory fault" (f, R1/R2) | A **projection rule:** headroom before the operation minus the MLX allocator peak rise falling below H_int = 6,144 MB is declared a re-fault (exit 75) | **Artificial threshold** on real measurements. Not an OS event |
| Damaged checkpoint (controls) | 64 bytes flipped in the KV file | **Artificial** |
| Constrained memory (PB-C1, PB-C2, PB-C2b, R3) | A bounded stressor allocates and re-touches real pages until *measured* headroom reaches a band | Real allocated memory, **deliberately** produced. Not OS-level memory pressure (§8.1) |

**Naturally occurring events that were observed** were all environmental or harness events, never agent failures:
- OS thermal level 2 (PB-C1 Q2 and Q3; PB-C2 F1);
- harness defects:
  - R1 development bugs before the freeze;
  - the R1 co-tenant failing under the engine Python;
  - the PB-C2 watchdog false-positive kill caused by a non-atomic heartbeat write;
- the LM Studio worker's footprint swing of about 700 MiB per request (PB-C1);
- the R2 co-tenant displacing less memory than calibrated.

## 3. Baselines B0–B6

None of these baselines is new. **B5 is the prior-art substrate, not a novel recovery algorithm**, and Paper B claims no novel adaptive recovery algorithm. The prior-art mapping is in R2 pre-registration §3.

| ID | Strategy | Closest prior art |
|---|---|---|
| B0 | Restart from scratch; no durable state | A12 no-snapshot arm; "Idempotency Is Not Recovery" (P1) B0 |
| B1 | Transcript of model turns without tool results; naive re-execution replay | Execution replay; P1 B0/B1 |
| B2 | Verified KV checkpoint after each tool result; restore, else restart | Paper A verified restore; A12 KV save/restore test |
| B3 | Transcript + tool-result snapshot; recompute (cold) | A12 conversation-restore |
| B4 | Intent/outcome journal, no idempotency keys; re-issue pending | Durable execution (at-least-once activities); P1-B2 |
| **B5** | B4 + idempotency keys + read-back reconciliation; verified KV restore, else recompute | P1-B3 full runtime; A11 keys + guard |
| **B6** | B5 with always-recompute | vLLM V1 default; Paper A K9 |

**Controls:**
- **B2u:** B2 without checkpoint verification (positive control).
- **B5nr:** B5 with reconciliation off.

## 4. Experimental designs

### 4.1 R1 — harness validation (2026-12-25, about 46 min)

R1 checked the harness only; it made no baseline comparison. It ran seven smokes against frozen acceptance criteria, **all PASS**:

| Smoke | Result |
|---|---|
| **E1:** oracle and ledger | 78/78 labelled episodes; tamper detected |
| **E2:** reachability and determinism | 26 scripted cases plus the LLM fault points, all hit |
| **E2f:** real (f) case | B6's recompute projected below H_int on both attempts (5,811 / 5,835 MB), while B5's restore did not (7,035 MB); n = 2 |
| **E3:** controls | 39/39 as predicted |
| **E4:** failure-free | 9/9 instances pass^3 |
| **E5:** determinism | Restore and recompute reproduce the uninterrupted run's tokens and ledger |
| **E7:** A12 reproduction | B3 lossless at 3/3 depths; B0 re-sends k+1 |

**Resources:** device writes 7.39 GB.

**One development check matters beyond Paper B.** mlx-vlm 0.8.3 recomputes Qwen3-VL M-RoPE positions from 0 in a new process. A cross-process KV restore therefore decoded at the wrong positions until explicit text positions were passed (amendment 0). The Paper A audit (`docs/PAPER_A_RESTORE_POSITION_AUDIT.md`) found no Paper A result affected.

### 4.2 R2 — baseline evaluation (2026-12-25, 13:06–20:11, 11 sessions)

- **Size:** 1,728 episodes (`results/r2/analysis.json` `n_records`):
  - 9 eligibility episodes;
  - 7 baselines × 243 matched injected faults, of which 1,512 were kill faults and 189 memory faults;
  - 18 controls.
- **Faults per baseline:**
  - 216 kill faults: 3 families × 8 points × 3 steps × 3 instances;
  - 27 memory faults, (d), (e) and (f), on a context of about 4.5K tokens.
- **Co-tenant:** for (f), a bounded co-tenant was sized from a calibration taken **without** the co-tenant present.
- **Order:** baseline order balanced within each session; a discarded warm-up per session.
- **Frozen rules:**
  - **kill criterion:** if B3 or B5 reaches ≥ 99% recovered with a re-fault rate < 1% under the memory schedule, Paper B becomes a characterisation result and RQ2 is not entered;
  - **RQ2 entry rule:** B5 at least 20% slower than the per-cell oracle choice, or B5's re-fault rate ≥ 5%.

### 4.3 R3 — event-triggered recovery under constrained memory (2026-12-26)

- **Question:** whether headroom held near the transient rise *at the moment recovery starts* changes B5 or B6.
- **Design:** 18 paired cells (3 families × 3 instances × 2 fault points: `post_durable` and `post_effect_pre_ack`) × {B5, B6} × {control, constrained} = 72 confirmatory episodes. Cyclic Latin order; 1 discarded warm-up; 9 eligibility episodes.
- **Recovery boundary:** a barrier in the recovery process, after model load and journal read, immediately before the first restore or recompute. The barrier wait is excluded from every latency.
- **Trigger** (frozen before data, never redefined):
  - the PB-C2b stressor and its independent watchdog bring measured headroom into **[6,144, 6,656] MiB**;
  - the barrier opens after 4 consecutive in-band samples;
  - the allocation is then held fixed until the recovery process exits.
- **Steps before confirmatory data:** CPU tests 582/582; live preflight 6/6 (with amendment 1, preflight only); pilot 7/7. Both are kept separately and never enter the analysis.
- **Measures:**
  - `L_r2`: crash to recovered, minus the barrier wait;
  - `L_op`: reconstruction plus reconciliation;
  - the MLX allocator peak rise;
  - the system headroom drop from go to recovered;
  - minimum headroom.
- **Statistics:** paired ratios with a bootstrap 95% CI (10,000 resamples, seed 20261226). A ratio is material when it is ≥ 1.20 with CI lower bound > 1.05, or the mirror image.

## 5. Memory-pressure calibration attempts (PB-C1, PB-C2, PB-C2b)

These phases tried to create, hold and release controlled low-headroom conditions while Qwen served requests. They ran no fault injection and no recovery. They exist because R2's co-tenant under-stressed the system (§6.3).

| Phase | What it tested | Key result (source) | Outcome |
|---|---|---|---|
| **PB-C1** (D33) | Stressor gated on *observed* headroom. N1–N3 had no LLM; Q1–Q3 had Qwen serving every 6 s. Band 768 MiB wide | **Results:**<ul><li>0 safety stops; kernel level ≤ 1; 0 swap growth in 6/6 trials (`results/pbc1/analysis.json` C5, C8)</li><li>Displacement about 1.01 MiB of headroom per MiB held, against 0.38–0.66 for the R2 co-tenant</li><li>Band reached in 6/6</li><li>**Not holdable with Qwen serving:** 48–82% of the time in band (C3, C4 false), because the LM Studio worker swings by about 700 MiB per request</li><li>Thermal level 2 in Q2 and Q3</li></ul> | **NO-GO** (literal reading; C6 scope ambiguity reported) |
| **PB-C2** (D34) | Feedback controller on the 6 s trough; independent watchdog with heartbeat and thermal stops | **Results:**<ul><li>F1 stopped (`results/pbc2/analysis.json`: abort "thermal level 2"): a watchdog false-positive kill from a non-atomic heartbeat write (a defect), then thermal level 2 at about 201 s</li><li>Minimum headroom 4,943 MiB</li><li>Remaining trials cancelled by rule</li><li>**The controller was never tested in a valid window**</li></ul> | **NO-GO** |
| **PB-C2b** (D35) | As PB-C2, with a 12 s request interval (thermal fix) and the defect fixed; feedback vs fixed allocation | **Results:**<ul><li>All six trials safe; thermal 0; kernel 1; swap 0; minimum headroom 4,984 MiB</li><li>Cycle low in band: feedback **0.842 / 0.920 / 0.921**; fixed **0.494 / 1.00 / 1.00** (`results/pbc2b/analysis.json`)</li><li>G1 and G5 fail on F1</li></ul> | **NO-GO** |

**What the calibration line established:**
- low-headroom conditions can be produced and released **safely**: the cycle low sat near 5.4–5.6 GiB in PB-C2b with requests every 12 s, and R3 later held 6.2–6.6 GiB briefly at the recovery boundary;
- at the frozen 90% standard they cannot be held reproducibly with Qwen serving;
- feedback showed no advantage over a fixed allocation;
- the binding constraints on this fanless laptop are thermal state and the LLM's own footprint variability, not the stressor.

R3 therefore used a different design: it applies the constraint only at the recovery boundary (not during serving), with a short hold and a frozen trigger.

## 6. Recovery success and duplicate-effect results

### 6.1 R2: 243 matched injected faults per baseline

Source: `results/r2/analysis.json` `baselines`; Wilson 95% intervals.

| Baseline | Recovered | Episodes with duplicates (total) | Overclaim | Lost committed |
|---|---|---|---|---|
| B0 | 84 (34.6%, 28.9–40.7) | 159 (240) | 159 | 0 |
| B1 | 84 (34.6%) | 159 (240) | 159 | 0 |
| B2 | 165 (67.9%, 61.8–73.5) | 78 (78) | 78 | 0 |
| B3 | 168 (69.1%, 63.1–74.6) | 75 (75) | 75 | 0 |
| B4 | 168 (69.1%, 63.1–74.6) | 75 (75) | 75 | 0 |
| **B5** | **243 (100%, 98.4–100)** | **0** | 0 | 0 |
| **B6** | **243 (100%, 98.4–100)** | **0** | 0 | 0 |

**Reading:**
- **B5 and B6:** 0 duplicate external effects in 486 injected faults. The Wilson 95% upper bound is 1.6% per baseline, or 0.8% pooled over both.
- **Baselines without keys and reconciliation (B0–B4):** duplicated whenever a non-idempotent effect had been applied but its outcome was not yet durable. That is the `inflight`, `post_effect_pre_ack` and `post_ack_pre_durable` points, plus `mid_prefill`.
- **Overclaim:** equalled the duplicate count. The agent claimed success in every duplicate episode, so a self-report oracle would have scored these as successes.
- **Lost committed work:** 0 everywhere in R2. The detector was shown to work in R1 (damaged-checkpoint cases).
- **Controls:**
  - **B2u:** 9/9 not completed. Qwen emitted garbage from the damaged KV and claimed nothing.
  - **B5nr:** 9/9 recovered after ambiguity, with 0 duplicates.

### 6.2 R3: 72 episodes

Source: `results/r3/confirm/analysis.json`.

| | Recovered (Wilson 95%) | Duplicates | Lost committed |
|---|---|---|---|
| B5 control | 18/18 (82.4–100%) | 0 | 0 |
| B5 constrained | 18/18 | 0 | 0 |
| B6 control | 18/18 | 0 | 0 |
| B6 constrained | 18/18 | 0 | 0 |

- **Validity:** 72/72 episodes valid; trigger accuracy 36/36. Agent-measured headroom at the start of the operation was 6,156–6,648 MiB.
- **Losses:** 0 invalid, 0 aborted, 0 safety-limited, 0 excluded.
- **Duplicates:** 36 recoveries passed through an already-applied but unacknowledged effect, all with 0 duplicates. The upper bound over 72 is 5.1%.

### 6.3 Projected re-faults (R2): projected, not observed

- **Count:** 3 of 1,722 recovery attempts (B3 1/244 attempts; B6 2/245, all in the memory schedule). B5 had 0 of 252.
- **Outcome:** each affected episode still recovered on a later attempt.
- **Observed events:** none. Maximum kernel pressure level 1 (normal), 0 samples at level ≥ 2, 0 swap growth, 0 guard trips.
- **Why re-faults were rare: the R2 co-tenant under-stressed the system.**
  - The calibration sized it at 2.72–2.87 GB, targeting about 7.33 GB of headroom.
  - It lowered measured headroom by only about 1.1–1.8 GB, so pre-recovery headroom stayed at 8.3–9.1 GB (median).
  - Minimum headroom during any R2 recovery was 6,304 MB.
- **Consequence:** R2's low re-fault rate is not evidence that recompute is safe under tight memory.

## 7. KV restore versus recompute: latency and memory

### 7.1 Transient memory (MLX allocator peak rise of the recovery operation, about 4.5K tokens of context)

| | R2 memory schedule (`episodes.jsonl`) | R3 control | R3 constrained |
|---|---|---|---|
| Restore (B5) | median 679 MB (677–680, n = 36 operations) | 674 MB (670–680) | 674 MB (670–680) |
| Recompute | 1,698 MB (n = 156, all identical) | 1,698 MB | 1,698 MB |

- **Size of the gap:** restore needs about 1.0 GB less transient memory, a recompute/restore ratio of 2.52 (R3 paired).
- **Effect of the constraint:** none on the allocator rise (R3 constrained/control paired ratio 1.000 for both baselines).
- **System headroom drop:**
  - B5's drop was *smaller* under the constraint (907 → 669 MB median; paired ratio 0.74, CI 0.69–0.81). This flagged F3 for B5 in the harmless direction.
  - B6's drop was unchanged (ratio 1.00).

### 7.2 Latency

**R2** (crash to recovered; `results/r2/analysis.json`):

| | Kill schedule median (P95), about 200–370 tokens | Memory schedule median (P95), about 4.5K tokens |
|---|---|---|
| B5 (restore, else recompute) | 2.35 (3.34) s | **4.48** (15.41) s |
| B6 (always recompute) | 2.68 (3.31) s | **15.48** (17.34) s |
| B3 / B4 (recompute) | 2.57 / 2.64 s | 15.47 / 15.43 s |

- **Short contexts:** every baseline took 2.3–2.7 s, dominated by process restart and model load.
- **Long context:** restore was about 3.4× faster (15.48 / 4.48).
- **B5's P95 of 15.41 s** comes from scenario (d), where no valid checkpoint exists, so B5 recomputes.
- **RQ2:** B5's median of 2.39 s against 2.38 s for the per-cell oracle choice is a gap of 0.5%.

**R3** (`L_r2` = crash to recovered minus the barrier wait):

| | Median (P95) |
|---|---|
| B5 control | 2.38 (2.53) s |
| B5 constrained | 2.58 (3.02) s |
| B6 control | 8.40 (8.81) s |
| B6 constrained | 8.42 (8.75) s |

**Paired ratios** (bootstrap 95% CI):

| Ratio | Value |
|---|---|
| B5 constrained / control | 1.08 (1.03–1.17) |
| B6 constrained / control | 1.01 (0.99–1.02) |
| B6 / B5, control | **3.61 (3.48–3.69)** |
| B6 / B5, constrained | **3.29 (2.99–3.55)** |

- **Constraint effect:** not material for either baseline under the frozen rule.
- **Ranking:** unchanged.
- **Where B5's +0.2 s comes from:** almost entirely the `post_effect_pre_ack` cells, where restore is followed by journal catch-up and reconciliation (`L_op` B5 constrained/control 1.45, CI 1.21–1.74; a secondary measure).

**R2 vs R3 absolute recompute time.** R3's recompute took about 6.45 s against about 12.9 s in R2's comparable scenario (f), at an identical 1,698 MB rise. The cause is not established. Thermal state is plausible, because R2 ran episodes back to back while R3 waited for thermal level 0 before each one. Both experiments agree that restore is several times faster.

## 8. Safety, thermal and SSD-write observations

### 8.1 Memory safety and OS-level pressure

- **Guard trips:** 0 in R1, R2 and R3. **Calibration safety stops:** 0 in PB-C1 and PB-C2b. PB-C2's only memory safety event was the false-positive watchdog kill, a defect, while the stressor held 0 MiB.
- **Lowest measured headroom in any Paper B experiment:** 4,545 MiB, in R3 B6 constrained. That is 449 MiB above the 4,096 MiB guard and inside the predicted low of 4,485–4,950 MiB. The orchestrator's soft floor shed 256 MiB of stressor memory in 2 such episodes.
- **Kernel memory-pressure level:** 1 ("normal") in every sample of every phase. In R3 that was 13,548 of 13,548 samples.
- **Swap:** no swap growth was attributable to any experiment.
- **Conclusion: Paper B never produced, observed or claims OS-level memory pressure or an out-of-memory event.** "Constrained memory" in this report means measured headroom reduced by deliberately allocated memory, relative to the project's own 4 GiB guard.

### 8.2 Thermal

The device is a fanless MacBook Air.
- **PB-C1:** the continuous 6 s workload reached OS thermal level 2 in Q2 and Q3.
- **PB-C2:** the same workload reached level 2 at about 201 s and stopped the series.
- **PB-C2b:** the 12 s interval kept thermal at level 0 throughout.
- **R2:** thermal 0 at every session start.
- **R3:** paced to thermal level 0 before every episode. Level 1 appeared in 192 of 678 readings (28%) and level 2 never.
- **Effect on results:** thermal state is the most plausible, though unverified, explanation of the R2/R3 recompute-latency difference (§7.2).

### 8.3 SSD writes

Device writes were measured by IOKit and include all processes, among them the LM Studio unload and reload.

| Phase | Device writes | Source |
|---|---|---|
| R1 | 7.39 GB | `reports/R1_validation.md` §4 |
| R2 | 204.49 GB (220 GB refusal line; 260 GB hard cap not approached) | `results/r2/analysis.json` `writes.total_GB` |
| R3 preflight | 7.51 GB | `results/r3/write_ledger.jsonl` |
| R3 pilot | 8.21 GB | `results/r3/write_ledger.jsonl` |
| R3 confirmatory | 89.91 GB (150 GB cap) | `results/r3/write_ledger.jsonl` |
| PB-C1, PB-C2, PB-C2b | not ledgered; no KV checkpoints were written | — |
| **Total measured** | **about 317.5 GB** (decimal) | |

- **What drives the writes:** almost entirely KV checkpoints, 147,456 B per token for Qwen3-VL-8B. In R2 that was 334 MB per B5 episode and 380 MB per B2 episode. The journal is ≤ 2 KB per episode.
- **What it means:** verified restore buys its latency and memory advantage with SSD wear.
- **Correction:** the R3 total is 105.6 GB in decimal units (98.4 GiB). The R3 completion message gave "98 GB" without the binary unit.

## 9. Negative findings and limitations

**Negative findings, reported as results:**
1. **The hypothesised contribution was not supported.** The resource-aware recovery controller (RQ2) was never entered:
   - R2's frozen kill criterion fired, with B5 at 243/243 and a memory-schedule re-fault rate of 0/36;
   - the RQ2 entry rule failed independently (gap 0.5% against the required 20%; re-fault 0% against the required 5%).
2. **Constrained memory at the recovery boundary revealed no new memory-dependent failure mode** (R3: F1 and F4 false; 0 failures of any kind).
3. **The calibration line produced three NO-GOs.** Low headroom could not be held reproducibly at the frozen standard while Qwen served requests, and feedback control showed no advantage over a fixed allocation.
4. **Partial recovery combinations are unsafe for non-idempotent effects.** Journals without keys, or restore without reconciliation, left 31–32% of matched faults unrecovered (75–78 of 243), all as duplicates the agent claimed as successes.

**Limitations:**
1. **One configuration:** one model, one device, greedy decoding, three synthetic task families, two context regimes (about 200–370 and about 4.5K tokens), and mock tools that satisfy A1–A5 by construction. B5's 0 duplicates are "effectively-once with respect to the mock targets", for agent-process crashes only.
2. **Artificial faults only** (§2.2). Natural crashes, kernel OOM kills, power loss and storage faults were not studied.
3. **No OS-level pressure** (§8.1). The regime where recompute would cross the 4 GiB guard (boundary headroom at or below about 5.8 GiB, from the measured rises) was deliberately not tested, because the safety rules forbid targeting a crossing. That restore would survive there while recompute would not is an arithmetic consequence of the measured rises, not an observed result.
4. **The R2 stress shortfall** (§6.3). R2's re-fault rates describe milder conditions than intended.
5. **R3's power is limited.** With 18 cells per arm, the 95% upper bound on a per-arm failure rate is 17.6%. That excludes a common failure mode, not a rare one.
6. **4 Hz memory sampling** resolves the sub-second restore operation only coarsely. The MLX allocator rise is the precise measure.
7. **The R2/R3 recompute-latency difference** (about 2×) is unexplained.
8. **Metric artifact:** `lost_work_resends` matches effects by signature, so instance kv seed 3102 (two identical increments) shows "resends" for B5 and B6 while duplicates = 0. Duplicate counting is not affected.
9. **Overlap with 2026 prior art** (P1, A11, A12, AgentFaultBench, SecondChance). Most of it is not peer reviewed. Paper B's novelty is limited to the on-device setting and the measurements.

## 10. Scientific conclusion and reasons for stopping

**Conclusion.** On a 24 GB fanless laptop running Qwen3-VL-8B, under artificially injected agent-process crashes, prior-art recovery is sufficient:
- **The combination:** an intent/outcome journal, idempotency keys, read-back reconciliation, and verified KV restore with a recompute fallback.
- **The result:** it recovered every matched fault (R2 243/243; R3 36/36) with 0 duplicate external effects.
- **Under constraint:** this held with measured headroom constrained to about 6.25 GiB at the moment recovery starts.

**Restore vs recompute** is a stable cost trade-off, not a memory-dependent failure mode:
- restore is about 3.3–3.6× faster at about 4.5K tokens (R3; about 3.4× in R2) and needs about 1.0 GB less transient memory (674–679 vs 1,698 MB);
- it costs about 147 KB of SSD writes per token of checkpointed context;
- the trade-off was the same with and without the constraint.

**Why Paper B stops:**
1. **R2's controller-development gate was not met.** The frozen kill criterion fired, and the RQ2 entry rule failed on both conditions, so there was no gap for a resource-aware controller to close.
2. **R3 found no new memory-dependent failure mode** at the most constrained headroom the safety rules allow to be targeted. Per its frozen rules the result is a reproduction of R2.
3. **Further stress is unavailable without relaxing standing safety rules.** The untested regime sits at or below about 5.8 GiB of boundary headroom, and OS-level pressure would sit below the 4 GiB guard; reaching either means approaching the guard or swap. The brief that authorised R3 says that when results merely reproduce the known trade-off, Paper B should be closed rather than a new controller invented.
4. **What remains publishable is a modest characterisation:**
   - the duplicate behaviour of key-less baselines;
   - the ledger-oracle methodology;
   - restore-vs-recompute costs on device;
   - the documented calibration negatives.

   No manuscript exists. If the project lead later wants a write-up, the plan is `reports/PAPER_B_CHARACTERIZATION_OUTLINE.md`. **Nothing has been submitted, uploaded or pushed.**

**Final status: ARCHIVED — CHARACTERIZATION COMPLETE — NOT SUBMITTED.** Paper A keeps its existing status: draft v0.3, ARCHIVED / NOT SUBMITTED (D32).

## 11. Verification record (2026-12-27; documentation and CPU-only checks; no model or memory experiment)

### 11.1 Numbers re-read from result files

| Claim area | File read | Agrees with reports? |
|---|---|---|
| R2 counts, Wilson CIs, duplicates, overclaim, re-faults, latencies, kill criterion, RQ2 gap, writes | `results/r2/analysis.json` | Yes, except §11.3 item 1 |
| R2 restore/recompute rises (679 / 1,698 MB) | `results/r2/episodes.jsonl`, operations with rise > 500 MB | Yes |
| PB-C1 criteria and decision | `results/pbc1/analysis.json` | Yes |
| PB-C2 F1 abort and minimum headroom | `results/pbc2/analysis.json` | Yes |
| PB-C2b in-band fractions, minimum headroom, gates | `results/pbc2b/analysis.json` | Yes |
| R3 validity, trigger, recovery, latency, memory, rules, decision | `results/r3/confirm/analysis.json` | Yes |
| R3 writes | `results/r3/write_ledger.jsonl` | Yes, except §11.3 item 2 |

### 11.2 Reproducibility and integrity

The results of the commands run for this archive are recorded in D37 (`docs/RESEARCH_DECISIONS.md`):
- the test suite;
- the analysis reproductions in a temporary git worktree, so that the committed results were never regenerated in place;
- the frozen-evidence diff;
- the privacy scan;
- the process check.

### 11.3 Documentation discrepancies found (reported; frozen reports not edited)

1. **The R2 count of B5 `lost_work_resends`:** `reports/R2_results.md` §3 says 10 for B5. `results/r2/analysis.json` gives **11** (8 in the kill schedule and 3 in the memory schedule), all from kv seed 3102, as the report says. B6's 13 agrees. Duplicates are 0 either way, so no conclusion changes.
2. **R3 total device writes:** the R3 completion message gave "98 GB". It is 105.6 GB in decimal units (98.4 GiB). The R3 report's own figure for the confirmatory run (89.9 GB) is correct.
