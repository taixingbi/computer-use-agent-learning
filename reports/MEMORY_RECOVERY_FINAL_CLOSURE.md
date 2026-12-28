# Memory Recovery (Paper B) — final closure

**Date:** 2026-12-25.

**Status:** **CLOSED.** R1 validated; R2 complete; the registered kill criterion fired; **NO-GO for R3** (the resource-aware controller) and for R4.

**Scope of results:** Qwen3-VL-8B-Instruct, MLX 4-bit, one MacBook Air M5 (24 GB, fanless), MLX 0.32.5 / mlx-vlm 0.8.3, three synthetic task families, greedy decoding.

**Sources** (frozen; this document summarises them and changes nothing):
- R1: `docs/AGENT_RECOVERY_R1_PROTOCOL.md` (freeze `055b330`, amendments 0–2), `reports/R1_validation.md`, `results/r1/`;
- R2: `docs/AGENT_RECOVERY_R2_PREREGISTRATION.md` (`055b330`), `docs/AGENT_RECOVERY_R2_RUNLOG.md` (pre-data declarations `fbdf693`/`62d2bac`), `reports/R2_results.md`, `results/r2/analysis.json`, `results/r2/episodes.jsonl`;
- decisions D25–D27 in `docs/RESEARCH_DECISIONS.md`, indexed in `docs/MEMORY_RECOVERY_DECISION_LOG.md`.

**Claim status by label:**
- **Established:** measured under a frozen protocol with the stated scope.
- **Limitation:** a known weakness of the evidence.
- **Hypothesis:** not tested.

See `reports/MEMORY_RECOVERY_CLAIM_MATRIX.md` for each claim's status.

## 1. The seven baselines and their prior art
None of these baselines is new. **B5 is the prior-art substrate, not a novel recovery algorithm.**

| ID | Strategy | Closest prior art |
|---|---|---|
| B0 | Restart from scratch | A12 no-snapshot arm; "Idempotency Is Not Recovery" (P1) B0 |
| B1 | Transcript of model turns without tool results; naive re-execution replay | execution replay; P1 B0/B1 |
| B2 | Verified KV checkpoint after each tool result; restore, else restart | Paper A verified restore; A12 KV save/restore test |
| B3 | Transcript + tool-result snapshot; recompute | A12 conversation-restore |
| B4 | Intent/outcome journal without idempotency keys; re-issue pending | durable execution (at-least-once activities); P1-B2 |
| B5 | B4 + idempotency keys + read-back reconciliation; verified KV restore, else recompute | P1-B3 full runtime; A11 keys + guard |
| B6 | B5 with always-recompute | vLLM V1 default; K9 |

Controls: B2u (unverified restore) and B5nr (reconciliation off).

## 2. Established findings

### 2.1 Recovery success
R2 ran 243 matched injected faults per baseline: 216 process-kill faults at 8 points × 3 steps × 9 instances, plus 27 memory faults. Intervals are Wilson 95%.

| Baseline | Recovered, all faults | Recovered, kill faults | Recovered, memory faults |
|---|---|---|---|
| B0 | 84/243 = 34.6% (28.9–40.7) | 84/216 (32.6–45.5) | 0/27 (0–12.5) |
| B1 | 84/243 = 34.6% (28.9–40.7) | 84/216 | 0/27 |
| B2 | 165/243 = 67.9% (61.8–73.5) | 141/216 (58.7–71.3) | 24/27 (71.9–96.1) |
| B3 | 168/243 = 69.1% (63.1–74.6) | 141/216 | 27/27 (87.5–100) |
| B4 | 168/243 = 69.1% (63.1–74.6) | 141/216 | 27/27 |
| **B5** | **243/243 = 100% (98.4–100)** | 216/216 (98.3–100) | 27/27 |
| **B6** | **243/243 = 100% (98.4–100)** | 216/216 | 27/27 |

**Outcome categories.** Every unrecovered episode was "completed with duplicate". No episode was missing, timed out, guard-stopped, wrong in another way, or not completed. Episodes not replaced: 0.

**R1 validation** (harness, not baselines):
- E1: oracle 78/78;
- E3: 39/39 controls;
- E4: 9/9 failure-free pass^3;
- E5: restore and recompute token-identical to uninterrupted runs, 3/3;
- E7: A12's lossless snapshot result reproduced qualitatively.

### 2.2 Duplicate external side effects
| Measure | Result |
|---|---|
| B5 and B6 duplicates | 0 in 486 faults (per-fault Wilson upper bound 0.8%) |
| B2, B3, B4 duplicate episodes | 75–78/243 |
| B0, B1 duplicate episodes | 159/243 |

- **Where B2–B4 duplicate.** At the scenario-(b) points (inflight late commit, post_effect_pre_ack and post_ack_pre_durable; 21/27 each) and at mid_prefill (12/27). The prefill of a step's result runs before that step's durable acknowledgment.
- **Where they don't.** pre_intent, pre_dispatch, post_durable and mid_decode produced no duplicates.
- **Overclaim.** The agent claimed success in every duplicate episode, in agreement with A11.
- **Hidden duplicates.** The ledger-count oracle catches duplicates that final-state checks miss (R1 E1).
- **Scope of the B5 result.** B5's zero duplicates hold **"effectively-once with respect to the mock targets under assumptions A1–A5"**, for crashes of the agent process only. The assumptions: atomic effect + ledger + key, durable key retention, dedup/pending semantics, a bounded in-flight window, a single fenced resumer. R1 control C5 showed the property fails when keys expire.

### 2.3 Lost committed work
- **R2:** 0 lost committed resends for every baseline.
- **R1:** the detector fired in the cases built to produce it (C4-B2 3/3; LLM damaged_B2).
- **Limitations:**
  - R2's schedule contains no damaged-checkpoint faults outside the controls, so R2 did not exercise this failure mode much.
  - "Committed" comes from the agent's own durable records.
  - `lost_work_resends` matches effects by signature. Instance kv:2 legitimately makes two identical increments, which produced 10 (B5) and 13 (B6) phantom resends while duplicates were 0. The duplicate count uses required multiplicities and is correct.

### 2.4 Recovery latency
Time from the crash to the end of reconstruction, including process restart and model load:

| Condition | Baselines | Median | P95 |
|---|---|---|---|
| Kill faults, short contexts (about 200–370 tokens) | all baselines | 2.3–2.7 s | 2.7–3.3 s |
| Memory faults, about 4,470-token context, **restore** | B5, B2 | 4.5 s | 15.2–15.4 s* |
| Memory faults, about 4,470-token context, **recompute** | B3, B4, B6 | 15.4–15.5 s | 16.4–17.3 s |

\* Restore-path episodes whose checkpoint was torn (scenario d) fell back to recompute.

- **Result:** verified restore is **about 3.4× faster** than recompute at about 4.5K tokens.
- **RQ2 oracle check:** B5 was only 0.5% slower than the per-cell minimum of {B5, B6}.

### 2.5 Peak transient memory
The figure below is MLX allocator peak minus active memory, not KV physical pages.

| Context | Recompute | Restore |
|---|---|---|
| 3,000 words (≈4,470 tokens), R2 calibration | 1,698 MB | 677–679 MB |
| 2,000 words (≈3,000 tokens), R1 | 1,362 MB (equal to Paper A's independently measured T2k) | 460 MB |

### 2.6 SSD checkpoint cost
- **Checkpoint size:** 147,456 bytes per token (Qwen3-VL-8B 4-bit KV: 36 layers × 8 KV heads × 128 dims × 2 × 2 bytes). That is 43 MB median on short contexts and about 0.66 GB at 4.5K tokens. Write time is 0.04 s (short).
- **Per-episode writes:** B2 380 MB and B5 334 MB per R2 episode on average. Journals are ≤ 2 KB per episode, with 0.06 ms appends (4.0 ms with F_FULLFSYNC).
- **Device writes:**

  | Phase | Total |
  |---|---|
  | R2 | 204.49 GB |
  | R1 | 7.39 GB |
  | Both | 211.88 GB |

  The R2 memory-fault sessions accounted for 137.6 GB. The pre-run estimate was 209.6 GB.

### 2.7 Projected memory re-faults vs actual OS events
- **Projected re-faults:** 3 of 1,722 R2 recovery attempts (B3 1/244; B6 2/245; B5 0/252). All 3 episodes recovered on a later attempt.
- **Actual OS events:** the OS memory-pressure level was 1 (normal) throughout, with 0 samples at level ≥ 2; swap 2,565 → 2,477 MB (no growth); 0 guard trips; 0 OOM.
- **Minimum headroom during recovery:** 6,304 MB.
- **What a "re-fault" is.** Every "re-fault" in this study is a **projection**: headroom before the operation − MLX peak rise < H_int = 6,144 MB. **None is an observed OOM or OS-pressure event.**
- **R1 E2f** showed the mechanism once under the intended displacement: B6 re-faulted 2/2 attempts, B5 0.

## 3. Limitations

### 3.1 The insufficient-memory-stress confound (central limitation)
- **Calibration.** The frozen rule measured headroom before recovery *without* the co-tenant (10.05–10.20 GB). From that it sized the co-tenant at 2.72–2.87 GB, targeting 7.33 GB of headroom.
- **What happened.** Under the co-tenant, headroom before recovery was a median of 8.3–9.1 GB. The co-tenant lowered measured headroom by only about 1.1–1.8 GB; the system apparently released other reclaimable memory.
- **Effect.** The projected recompute low was mostly 6.6–7.4 GB, above the threshold. The lowest was 6,022 MB.
- **Consequence.** The R2 memory stress was **milder than planned**, so R2's low re-fault rates describe that milder regime only.
- **What R2 does not show.** It does **not** show that recompute is safe under severe memory pressure. That regime was not tested.

### 3.2 Other limitations
1. One model, one device, greedy decoding, synthetic tasks; short contexts on the kill schedule.
2. The re-fault trigger is a projection, not an OS signal.
3. Effectively-once holds only for the mock targets under A1–A5. Durability covers process crashes, not power loss.
4. Lost committed work was barely exercised in R2, and the lost-work counting artifact described in §2.3.
5. The B5nr control under the LLM agent did not reproduce the scripted R1 escalation: model-load time outlasted the 3 s late commit.
6. Most R0/R1 prior-art items are 2026 preprints, read mostly in HTML full text through a fetch tool, and are not peer reviewed.

## 4. Hypotheses (not tested; nothing here is claimed)
- **H1.** Under a correctly calibrated, tighter co-tenant, with displacement measured with the co-tenant present, recompute-based recovery (B3, B4, B6) would re-fault far more often than restore (B5). R1 E2f is suggestive only, with n = 2.
- **H2.** A resource-aware choice could matter on smaller-memory devices, or with longer contexts where the gap between recompute and restore transients is larger.
- **H3.** The 3.4× restore speed-up grows with context length. It was measured at one long length only.

Testing any of these would need a new pre-registration and project-lead approval. None is planned.

## 5. Decisions
- **Registered kill criterion — fired, applied as written.**
  - **B5:** 100% recovered (lower CI 98.4%, reported); projected re-fault rate 0% (< 1%).
  - **B3:** did not fire (69.1% recovered; re-fault rate 3.6%).
  - **Both readings.** The two readings declared before the data agree.
- **RQ2 — not entered.** The gap to the oracle was 0.5% (needs ≥ 20%) and the re-fault rate 0% (needs ≥ 5%).
- **NO-GO for R3** (resource-aware controller M2) and for R4 (held-out). Seeds 4000–4999 remain unused.
- **Paper B is a characterisation result:** prior-art recovery (B5) was sufficient on this device under the tested, milder-than-planned conditions.
- **No new memory experiments** are proposed or started. Re-opening the line would need a new, approved pre-registration that fixes the calibration confound (§3.1).
