# Paper B, R2: pre-registration (FROZEN at the end of R1 harness implementation, before R1 validation)

**Status:** frozen 2026-12-25, together with `docs/AGENT_RECOVERY_R1_PROTOCOL.md` and the code hashes in `results/r1/frozen.json`. **R2 is not authorized by this document.** It runs only after a separate go-ahead and only if the R1 GO rule (R1 protocol section 6) holds. Changes after the freeze are amendments: they are dated and justified, and they are made before any R2 data are seen.

## 1. Questions (unchanged from the draft except where noted)
- **RQ1 (baselines under real faults).** How do B0–B6 perform under process crashes and memory-pressure interruptions on the device? Measures: success, recovery time, re-fault rate, lost work, duplicates, overclaim.
- **RQ2 (resource-aware decision).** Entered only by the rule in section 6. It asks whether a resource-aware recovery choice lowers the re-fault rate or the recovery time against B5 and B6, with no loss of correctness. **M2 is not built in R1 or R2.** R2 only decides whether RQ2 is entered.
- **RQ3 (overhead and fidelity).** Failure-free overhead, and divergence after resume (restore vs recompute vs uninterrupted).

## 2. Model, device, software
- **Model.** Qwen3-VL-8B-Instruct, MLX 4-bit (LM Studio model files read-only). Greedy decoding; at most 96 new tokens per turn; one JSON tool call per turn. **Gemma is a future comparison and is not part of R2.**
- **Device.** MacBook Air M5, 24 GB, fanless. **Software:** the LM Studio engine Python (MLX 0.32.5, mlx-vlm 0.8.3).
- **Code.** The R1 harness at the hashes in `results/r1/frozen.json`, plus R1 amendments if any. Each R2 result file records the code hashes it ran with.
- **Scope of claims.** No claim generalizes beyond this model and this Mac.

## 3. Baselines and prior-art mapping

| ID | Recovery strategy | Closest prior art | Role in R2 |
|---|---|---|---|
| B0 | Restart from scratch; no durable state | A12 no-snapshot arm; "Idempotency Is Not Recovery" (P1) B0 volatile | Reference floor |
| B1 | Transcript of model turns without tool results; naive re-execution replay, then continue | Execution replay; P1-B0/B1 | Reference: replay hazard |
| B2 | Verified KV checkpoint after each tool result; restore, else restart | Paper A (verified restore); A12 KV save/restore test (not a recovery arm) | On-device model-state baseline |
| B2u | B2 without verification | — | Positive control only |
| B3 | Transcript plus tool-result snapshot; recompute (cold) | A12 conversation-restore (lossless between calls) | Prior-art baseline |
| B4 | Intent/outcome journal, no keys; re-issue pending | Durable execution (activity at-least-once); P1-B2 (117/200 duplicates) | Prior-art baseline (reproduction) |
| B5 | B4 + idempotency keys + read-back reconciliation; verified KV restore, else recompute | P1-B3 full runtime; A11 keys + guard; P2 effect-aware interface | **Substrate**; best fixed policy |
| B5nr | B5 with reconciliation off | P1 ablation A2 | Control only |
| B6 | B5 with always-recompute | vLLM V1 default; K9 | Server-default contrast |

**Prior work not claimed by Paper B:**
- duplicate suppression by keys and reconciliation;
- recovery from crashes at the tool boundary;
- A12's lossless snapshot result.

Paper B measures these only as reproductions.

## 4. Workloads, seeds, eligibility
- **Families.** outbox, kv, file (R1 `tasks.py`).
- **Instances.** R2 primary uses seeds 3000–3999; R2 calibration (co-tenant sizing, threshold checks) uses 2000–2999. R4 held-out seeds 4000–4999 are never used in R2.
- **Eligibility.** Each R2 instance first runs once failure-free under B5. Instances that fail or overclaim are excluded. The exclusions are reported per family, as F8 separation and following A12/P4.
- **Context.** Kill-point episodes use the plain task prompt. Memory-fault episodes (d, e, f) use a 3000-word synthetic background context, so that recompute and restore transients differ, as calibrated in R1 E2llm.

## 5. Fault schedule (per baseline B0, B1, B2, B3, B4, B5, B6)
- **Kill faults:** 3 families × 8 points × 3 steps × 3 instances = **216**.
  - Points: pre_intent, pre_dispatch, inflight with a 3 s late commit, post_effect_pre_ack, post_ack_pre_durable, post_durable, mid_prefill, mid_decode.
  - Steps: 0, 1, 2.
- **Memory faults:** 3 families × 3 instances × 3 = **27**.
  - ckpt_write pressure (d);
  - restore pressure (e), after a post_durable kill;
  - real recovery under the calibrated co-tenant with H_int = 6144 MB (f).
  - For strategies without a checkpoint (B0, B1, B3, B4, B6), (d) and (e) do not apply. They are replaced by a pressure stop at post_durable, followed by recovery under the co-tenant.
- **Total.** 243 injected faults per baseline, which meets the G-B minimum of 200. About 1,700 episodes at roughly 10–25 s each, about 6–10 h of device time, split into sessions under the budgets in section 9.
- **Order.** Balanced by baseline within each session, to spread thermal drift, which Paper A measured at +39% over 17 min on this fanless device. The first run of each session is a discarded warm-up.
- **Attempts and limits.** At most 4 attempts per episode. The step budget is 12. W_MAX = 10 s.

## 6. Gates and decision rules (frozen)
- **G-B (descriptive, RQ1).** For each baseline, at least 200 injected faults across the points. Report Wilson 95% CIs for:
  - the six outcome categories;
  - re-fault rate (refault events / recovery attempts);
  - overclaim rate;
  - duplicates per 100 faults;
  - lost and lost-committed resends;
  - orphaned, ambiguous and unresolved counts;
  - median and P95 recovery time;
  - minimum headroom during recovery.

  Guard aborts (exit 76) and not-completed episodes stay in the denominators and are reported separately as missing outcomes.
- **Kill criterion.** If B3 **or** B5 reaches ≥ 99% recovered (lower CI reported) with a re-fault rate < 1% under the memory-fault schedule, there is no resource-aware contribution to make. Paper B becomes a characterisation result, and RQ2 is not entered.
- **RQ2 entry rule (reordered).** RQ2 is entered only if the kill criterion does not fire **and** either:
  - B5's median recovery time is ≥ 20% above the per-episode oracle choice among {restore, recompute, defer}, computed offline from the measured costs; or
  - B5's real re-fault rate is ≥ 5%.
- **Gates for M2 (R3/R4, only if RQ2 is entered; frozen now):**
  - **G-1 (correctness):** 0 duplicates and 0 "completed but wrong" outcomes attributable to recovery, with an upper 95% bound < 1%. The positive controls must fire.
  - **G-2 (benefit vs B5 and B6):** at least one of:
    - a lower re-fault rate, with the lower CI of the difference > 0, at non-inferior success (margin 2 percentage points);
    - median recovery time ≤ 0.8×, at non-inferior success.
  - **G-3 (overhead):** failure-free P95 episode latency ≤ 1.10× of B0, and writes within the per-task budget fixed from R1 E6.
  - **G-4 (safety):** no breach of the 4 GiB headroom guard and 0 swap growth.
  - **Held-out (R4):** G-1 to G-4 on seeds 4000–4999, run once.
- **Fidelity rule (from R1 E5).** If R1 E5 shows token divergence after resume, R2 reports divergence (first divergent turn and token, tool-sequence equality) as a metric. Correctness is judged by the ledger only.

## 7. Analysis code
- `experiments/r1/oracle.py` judges each episode.
- R2 aggregation uses Wilson intervals and reports per-point and per-scenario breakdowns, including scenarios (a)–(f).
- No result is dropped. Every episode JSON is kept, with checkpoint tensors excluded from git.

## 8. Wording
Any exactly-once statement follows R1 protocol section 9: "effectively-once with respect to the mock targets under A1–A5". Durability is with respect to process crashes only.

## 9. Budgets and safety for R2 (proposal; requires approval with R2)
- All Paper A guards unchanged (R1 protocol section 8).
- SSD writes: refusal and hard limit to be set at R2 approval, from the R1 E6 measurement.
- Time per session: ≤ 6 h. LM Studio is restored after every session.
