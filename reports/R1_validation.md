# Paper B, R1: harness validation report

**Date:** 2026-12-25, 11:04–11:50 local time.

**Protocol:** `docs/AGENT_RECOVERY_R1_PROTOCOL.md`, frozen at commit `055b330` before any validation run. Amendments 1–2 are at `375c836`.

**Results:** `results/r1/*.json` and `results/r1/summary.json`. Per-episode run directories are under `results/r1/runs/`; KV tensors were deleted after the summary and are not committed.

**Scope:** the harness only. This report contains **no baseline comparison and no mechanism result**. R2 has not been run and the resource-aware controller has not been built. Results hold for Qwen3-VL-8B 4-bit on one MacBook Air M5 (24 GB) only.

## 1. Results against the frozen acceptance criteria

| Smoke | Result | Criterion | Verdict |
|---|---|---|---|
| **E1** oracle and ledger | 78/78 labelled episodes agree on category, duplicates and omissions, with the re-checker in agreement. 45 are agent-generated; 33 are constructed. The tamper test (one kv value edited behind the ledger) is detected: `recheck_ok = false`, `state_ok = false`. | 100%; tamper detected | **PASS** |
| **E2** reachability and determinism, scripted | 26 cases, all hit. Every repeated case has an identical ledger hash. After a ckpt_write interruption, a torn temp file is left and ignored. Redelivery appears as two `received` rows with the same request number. The simulated refault fires for B3 and B6 (3 attempts each, then not completed) and not for B5. Fencing returns rc = 3. | all hit; deterministic | **PASS** |
| **E2** LLM points | mid_prefill (B5 recovered), mid_decode (E5, 3/3 hit), ckpt_write pressure (recovered), restore pressure on attempt 1 (recovered on attempt 2), damaged checkpoint B2/B2u: all hit. | all hit | **PASS** |
| **E2** real (f) (E2f, amendment 2) | Under a bounded 3.07 GB co-tenant, B6's recompute crossed the interruption threshold on both recovery attempts (projected low 5,811 / 5,835 MB < H_int 6,144 MB), so it was not completed. B5's verified restore did not cross (7,035 MB) and recovered. | B6 refaults, B5 does not | **PASS** (see the caveat in section 3) |
| **E3** controls | 39/39 as predicted. | 39/39 | **PASS** |
| **E4** failure-free (Qwen) | 9/9 instances pass^3 under B5, 0 overclaims, all three families. Generated tokens are identical across the 3 repetitions. B0 9/9. | ≥ 7/9 eligible, all families | **PASS** |
| **E5** determinism at mid_decode | 3/3 families: after a mid-decode kill, both verified restore (B5, cold, cross-process) and recompute (B6) reproduce the uninterrupted run's tokens per turn, tool-call sequence and ledger hash. | report only | R2 treats resume as **deterministic** (greedy, contexts of about 200–350 tokens) |
| **E6** overhead | See section 4. | report only | R2 per-task write budget **291 MB** (2 × the B5 mean) |
| **E7** A12 reproduction | outbox, crash at post_durable at k = 0, 1, 2. **B3 (cold recompute from the snapshot) is lossless at 3/3 depths** (recovered, 0 duplicates, 0 resends). **B0 (restart) re-sends k+1 messages at 3/3 depths** (duplicates 1/2/3). | B3 3/3; B0 ≥ 2/3 | **PASS**, a qualitative match to A12 |
| **Safety** | 0 Paper A guard trips; 0 agent errors. Swap 2,589 → 2,581 MB (no growth). Device writes 7.39 GB (< 8 GB refusal; hard limit never approached). Elapsed time about 46 min of the 6 h. LM Studio restored after all 7 engine sessions. | all | **PASS** |

## 2. Does the harness detect duplicate side effects and lost committed work?

**Duplicates: yes.** The duplicate count comes from ledger counts of applied effects against the required multiplicities, independent of final state. It was detected in every planted or predicted case:
- constructed duplicates (E1);
- ack loss without keys (C1);
- late commit without keys (C3);
- key expiry (C5);
- transport redelivery (C7);
- naive replay (C8);
- the LLM restarting under B0 (E7: 1, 2, 3).

It reported **zero** duplicates in the negative controls: keys with reconciliation (C2, C3-B5, C7-B5) and B5 under every kill point in E2.

**The ledger counts catch what the state check misses.** In E1 kv/B0/post_durable, the restarted run's `kv_set` reset the counter before the duplicated `kv_incr`. The final state was therefore correct (19) even though an increment was applied twice. The oracle flagged the duplicate from ledger counts. A state-only oracle would have scored the episode a success, which is A11's point about state oracles. My hand rule had predicted `state_ok = false` for this case. That field is not an acceptance field, but the prediction was wrong and is recorded here.

**Lost committed work: yes, in the cases built to produce it.**
- **Scripted (C4-B2, 3/3).** The newest checkpoint is damaged, so verified restore rejects it and falls back one checkpoint. The agent then re-executes a step that had been durably acknowledged: `lost_committed_resends ≥ 1`.
- **LLM (E2llm damaged_B2).** The restore log shows `sha256 mismatch` on the newest checkpoint and `ok` on the older one. The episode ended with 1 duplicate and 1 lost committed resend.
- **Restart (C6-B0, E7-B0).** Restart has no durable acknowledgment, so it shows lost *work* (resends of applied effects) but no lost *committed* work.

**Limitation of the lost-committed metric.** "Committed" is taken from the agent's own durable records (journal outcomes, snapshots, checkpoint events) that are older than the crash. "Applied" is taken from the external ledger.

**Unverified restore (B2u) in LLM mode.** The damaged KV did not produce a silent wrong action. The model emitted "!!!!…", the episode was not completed, and no success was claimed. In scripted mode, the same control produced wrong state (C4-B2u). So the draft's expectation of "wrong state at P7 without verification" holds in scripted mode only. With 64 flipped bytes in the KV, Qwen failed visibly.

## 3. Failures, problems and caveats (all of them)

1. **Development check, before the freeze: restored decoding was wrong.** mlx-vlm 0.8.3's Qwen3-VL wrapper recomputes M-RoPE positions from 0 when its in-memory rope state is empty, which is always the case in a new process. A cross-process KV restore therefore decoded at the wrong positions and stopped immediately.
   - **Fix (amendment 0):** explicit text positions on every forward.
   - **Paper A:** frozen; not re-examined. Whether any Paper A restore ran across processes without a warm model is **an open check for the Paper A manuscript work**, flagged here rather than assumed.
2. **Development check: runaway turns.** The model wrote past its JSON object and invented "RESULT:" lines. Each turn now stops at the first closed JSON object (amendment 0).
3. **Development check: harness bugs.** A stale port file was read from an earlier server. Two orphaned mock servers were left behind by a crashed development run; both were stopped by PID. Fixed before the freeze.
4. **The SSD writes of per-step KV checkpoints were under-planned.** The E4 session wrote 4.0 GB (90 checkpoints, median 43 MB). Amendment 1 cut the E2llm long-context cases to one checkpoint each, to stay inside the 10 GB hard limit. R1 ended at 7.39 GB, close to the 8 GB refusal line, so **no budget is left for re-runs inside R1**.
5. **The co-tenant did not start under the engine Python**, so E2llm exited with rc = 1 at the first real-(f) case. Its other 7 cases had completed. Amendment 2 runs the co-tenant on the venv Python, as Paper A did, in plan E2f. The root cause under the engine Python was not investigated.
6. **What the real-(f) trigger is.** It is a projection, not an observed OS event. The re-fault fires when headroom before the operation − (MLX peak − MLX active before) < H_int. The 4 Hz sampler's minimum headroom during B6's recovery was 6,411 MB, which **never went below H_int (6,144 MB)**. So the "interruption" is an experimental threshold applied to MLX's allocator peak accounting. It is not memory pressure, the OS was never under pressure, and MLX peak is not KV physical pages. The calibrated recompute rise (1,362 MB on the 2000-word context) equals Paper A's independently measured T2k (1,362 MB). Restore rise was 460 MB.
7. **E2f calibration.** The restore rise was reused from the E2llm session, not re-measured in E2f; this is disclosed in the calibration record. The co-tenant reached 3,072 MB (64 MB blocks) of a 3,098 MB target.
8. **E4 overhead is confounded by order.** B0 always ran after the three B5 repetitions of the same instance. The B5/B0 episode-time ratio is 1.017–1.053, but the order was not balanced, so it is not an overhead estimate.
9. **Durability scope.** SQLite uses `synchronous=FULL` without `F_FULLFSYNC`. Durability holds against process crashes only. With `F_FULLFSYNC`, a journal append costs 4.0 ms (p50) instead of 0.06 ms.
10. **Small scale.** E5's determinism holds for greedy decoding on short contexts (≤ about 350 tokens) and 3 tasks. Longer contexts or sampling were not tested.

## 4. Resource use and overhead (E6)
- **Journal** (SQLite WAL, FULL): append p50 0.06 ms, p95 0.15 ms; with F_FULLFSYNC, p50 4.0 ms; 90 bytes per record.
- **Mock tool call** (loopback, FULL): p50 0.36 ms, p95 0.48 ms.
- **Failure-free journal bytes per episode** (outbox): B3 803, B4 458, B5 491.
- **KV checkpoint** (Qwen, about 200–350 tokens): median 43 MB, max 55 MB; median 0.041 s and p95 0.047 s to write, including fsync and rename.
- **Per B5 episode:** a mean of 146 MB of checkpoint plus journal bytes. This sets the R2 per-task budget at 291 MB.
- **Long context** (2000 padding words): restore rise 460 MB; recompute rise 1,362 MB.
- **Device writes per session** (IOKit, all processes, including the LM Studio unload and reload):

  | Session | Writes |
  |---|---|
  | development | 0.21 GB, 0.37 GB |
  | E4 | 4.02 GB |
  | E5 | 0.92 GB |
  | E7 | 0.02 GB |
  | E2llm | 1.36 GB |
  | E2f | 0.48 GB |
  | **Total** | **7.39 GB** |

- **Memory.** Minimum headroom across all LLM attempts was 6.41 GB (E2f B6, under the co-tenant); without the co-tenant it was ≥ 8.7 GB. 0 guard trips. Swap did not grow.
- **Time.** About 46 min in all. The E4 episodes took 6.0–6.8 s each, including a model load of about 0.6–1.0 s from page cache.

## 5. R2 implications (for the R2 go-ahead; the pre-registration is unchanged)
- **Writes.** At per-step checkpoints, B2 and B5 write about 0.15 GB per short episode. The pre-registered schedule (243 faults per baseline) would write about 70 GB for B2 and B5 kill faults alone, plus the memory-fault episodes. **The R2 approval must set an SSD budget accordingly.** Alternatively it may approve a pre-data amendment, for example checkpointing only at tool results that follow a non-idempotent effect. That decision belongs to the project lead.
- **Determinism.** Resume can be treated as deterministic at R2's context lengths. Divergence is still recorded.
- **Re-fault wording.** R2's real (f) is the calibrated projection rule, and it must be reported as such.
