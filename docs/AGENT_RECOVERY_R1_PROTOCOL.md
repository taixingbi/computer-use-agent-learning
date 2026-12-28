# Paper B, R1: harness validation protocol (FROZEN)

**Status:** frozen on 2026-12-25 before any validation smoke was run. The code hashes are in `results/r1/frozen.json`.

**What this supersedes.** It replaces `docs/AGENT_RECOVERY_R1_PROTOCOL_DRAFT.md`, which is kept unchanged as history. The changes come from two sources:
- the R1 authorization: Qwen3-VL-8B is the primary model; Gemma is deferred; six failure scenarios are required; a 6 h budget; 8 GB refusal and 10 GB hard limit on SSD writes;
- the full-text prior-art audit in `docs/AGENT_RECOVERY_R1_LITERATURE_ADDENDUM.md`.

**What R1 does.** It builds and validates the harness and freezes the R2 pre-registration (`docs/AGENT_RECOVERY_R2_PREREGISTRATION.md`).

**What R1 does not do:**
- run R2 baseline experiments;
- build the resource-aware recovery controller (M2);
- claim any baseline or mechanism result.

Any change made after this freeze is recorded as a dated amendment in section 10, with its reason. Nothing is changed silently.

## 1. Changes from the draft (all made before the freeze)

| # | Change | Source |
|---|---|---|
| 1 | New point **post_durable**: a crash after the durable acknowledgment, before the next model call. This is scenario (c), the A12 regime. | audit Part 3, E2 |
| 2 | P7 and P8 are triggered by **memory pressure** (exit 75, torn temp file at P7), not only by SIGKILL: scenarios (d) and (e). | audit Part 3; authorization |
| 3 | New outcome **refault**, which is detected rather than injected: a recovery operation itself crosses the memory-interruption threshold (scenario f). It is measured in a simulated form (scripted) and a real form (LLM plus bounded co-tenant). | audit Part 3; authorization |
| 4 | The ledger lives in the **mock target process**. It is separate from the agent's journal and is committed in one transaction with the effect and the key status. An **independent re-checker** rebuilds state from the ledger. | audit E1 |
| 5 | Added controls: reconciliation off (P1-A2 analogue); late commit; key expiry (assumption A2 violated); transport redelivery; naive replay; single-resumer fencing. | audit E3 and Part 6 |
| 6 | B1 is re-anchored: "transcript of model turns **without** tool results; naive re-execution replay". A12's no-snapshot arm maps to **B0**. | audit Part 4 |
| 7 | Added metrics: orphaned, ambiguous, unresolved, overclaim (A11 definition), lost work and lost committed work. Missing outcomes (guard aborts) are counted and never dropped. | audit Part 5 |
| 8 | E5 compares tokens, the tool sequence and the ledger. The KV condition is stated: **cold**, since every resume is a new process. | audit E5 and E7 |
| 9 | The wording rule in section 9 is adopted. | audit Part 6 |

## 2. Harness (code in `experiments/r1/`)

- **Mock external system** (`toolserver.py`):
  - runs as a separate process on loopback only;
  - provides a file workspace (`fs_write`, `fs_append`, `fs_read`), a message outbox (`outbox_send`, `outbox_list`) and a key-value API (`kv_set`, `kv_incr`, `kv_get`);
  - uses SQLite in WAL mode with `synchronous=FULL`;
  - **Side-effect ledger** events: received, applied, rejected, dedup, pending_reject, read, lookup, configure, keys_expired;
  - **Test hooks** (set by the driver only): `delay_effect_n`/`delay_s` (late commit, bounded by W_MAX = 10 s), `redeliver_n` (transport duplicate), `expire_keys` (control only).
- **Agent** (`agent.py`): one process per attempt. It holds a durable SQLite journal, and named fault hooks are compiled into its main loop.
- **Policies:**
  - **Scripted:** follows the task's reference plan. Its "model state" is a 4 KiB blob whose first word is the step count.
  - **LLM** (`llm_policy.py`): Qwen3-VL-8B 4-bit on MLX, greedy decoding, one JSON tool call per turn. The token bookkeeping makes a recompute token-identical to the uninterrupted context. Explicit text positions are passed on every forward (amendment 0, section 10).
- **Verified KV checkpoint** (`kvckpt.py`):
  - written as safetensors, then fsync, then rename;
  - a manifest holds the newest two entries, each with its sha256 and a per-layer uint16 fingerprint;
  - restore tries the newest entry first, then the older one;
  - `verify=False` is the positive control.
- **Driver** (`driver.py`): runs one episode as a fresh mock system, attempts up to a maximum, damage and co-tenant hooks, then the oracle.
- **Oracle** (`oracle.py`):
  - judges by external state and the ledger only;
  - uses the agent's claim only to score overclaim;
  - includes the independent re-checker `replay()`.
- **Runner** (`r1_run.py`): runs the plans E1–E7. Wrapper: `run_r1.sh`.

## 3. Tasks and data separation
- **Families** (synthetic, no personal data):
  - **outbox:** 3 sends, each exactly once;
  - **kv:** set, two increments (non-idempotent), set flag;
  - **file:** write (idempotent), two appends (non-idempotent).
- Each task specifies the required non-idempotent effects with their multiplicities and the final-state checks.
- **Seed namespaces** are enforced in code (`tasks.make_task(allow=...)`):
  - R1 validation: 1000–1999 (E1 1000–1099; E2/E3/E6s 1100–1199; E4 1200–1299; E5 1300–1399; E7 1400–1499; E2llm 1500–1599; development 1900–1999);
  - R2 calibration: 2000–2999;
  - R2 primary: 3000–3999;
  - R4 held-out: 4000–4999.
- **Use of seeds in R1:** R1 uses only R1 seeds. The development checks run before the freeze used only 1900–1999 (LLM) and scratch run directories (scripted).

## 4. Failure scenarios and fault points

| Scenario (authorization) | Fault point(s) | Kind |
|---|---|---|
| (a) process crash before tool execution | `pre_intent`; `pre_dispatch` (intent durable, request not sent) | SIGKILL |
| (b) crash after tool execution, before durable acknowledgment | `inflight` with server delay (late commit); `post_effect_pre_ack` (applied, response lost); `post_ack_pre_durable` (result in memory, outcome/snapshot/checkpoint not written) | SIGKILL |
| (c) crash after durable acknowledgment | `post_durable` | SIGKILL |
| (d) memory-pressure interruption during checkpointing | `ckpt_write` (after the temp file fsync, before rename; temp file truncated to half) | pressure stop, exit 75 |
| (e) memory-pressure interruption during restoration | `restore` (after load, before the state is installed) on attempt ≥ 1 | pressure stop, exit 75 |
| (f) recovery that causes another memory-pressure event | none injected; event `refault` when a recovery operation's projected headroom low falls below the interruption threshold | pressure stop, exit 75 |
| LLM computation | `mid_prefill`, `mid_decode` (4th generated token) | SIGKILL |
| transport | `redeliver_n` (the same request is delivered twice) | server hook |

**(f), simulated (scripted).** A declared memory model gives the headroom, co-tenant, recompute MB per step, restore MB and threshold. Every report labels it "simulated".

**(f), real (LLM):**
- **Threshold.** H_int = 6144 MB, far above the 4096 MiB safety guard. Projected low = headroom before the operation − (MLX peak − MLX active before).
- **Calibration.** A run with no threshold first measures the recompute and restore peak rises on a long synthetic context (3000 padding words).
- **Co-tenant.** A bounded co-tenant (Paper A `BackgroundWorkload`, which has its own safety release) is started before the recovery attempt. It is sized so that the projected low falls between the two rises.
- **Safety skip.** If the separation is under 400 MB, or the recompute low would come within 1 GiB of the guard, the case is **skipped and reported as not demonstrated**.
- **What it measures.** This is an experimental threshold on measured memory, not an OS memory-pressure event. MLX's peak includes the KV cache and prefill transients and is not a measurement of KV physical pages.

## 5. Baselines and controls (prior-art mapping in R2 pre-registration section 3)
- **B0:** restart.
- **B1:** transcript without tool results, then naive re-execution replay.
- **B2:** verified KV restore, else restart. **B2u:** unverified restore (positive control).
- **B3:** transcript plus tool-result snapshot, then recompute.
- **B4:** intent/outcome journal without keys; a pending intent is re-issued.
- **B5:** B4 + idempotency keys + reconciliation (lookup; wait on pending up to W_MAX + 2 s; re-issue with the same key only if absent); verified KV restore, else recompute.
- **B5nr:** B5 with reconciliation off (control).
- **B6:** B5 with always-recompute.

## 6. Validation smokes and FROZEN acceptance criteria

| # | Run | Acceptance criterion (frozen) |
|---|---|---|
| **E1** oracle/ledger | 78 labelled episodes (3 families). Agent-generated: B0, B1, B3, B4, B5 × pre_dispatch, post_effect_pre_ack, post_durable at step 1; labels come from `expected_label()`, a separate statement of the semantics. Constructed: none, dup, omit, collateral, dup+omit, unclaimed, issued directly to the mock system. Plus a tamper test. | 100% agreement on category, duplicates and omissions, with the re-checker in agreement, on all 78. Tamper must be detected (`recheck_ok = false`). Manual inspection of 3 ledgers is recorded in the report. |
| **E2** reachability and determinism | Scripted: every kill point × B3/B4/B5; inflight/B5; ckpt_write B2/B5 (a torn temp file must remain); restore B2/B5; each run twice. Plus redelivery B0/B5, simulated refault B3/B5/B6 (twice each), and fencing. LLM (E2llm): mid_prefill; ckpt_write; restore; damaged checkpoint B2/B2u; real refault calibration plus B6/B5 with the co-tenant. mid_decode is covered by E5. | Every point hit, with a fault record in the attempt log. An identical ledger hash for every repeated scripted case. Simulated refault fires for B3/B6 and not for B5. Fencing returns rc = 3. LLM: every point hit. Real (f): B6 refaults and B5 does not, **or** the case is reported as not demonstrated by the safety skip. |
| **E3** controls | 13 controls × 3 families = 39 (scripted): C1 ack loss B4/B3 duplicates; C2 B5 none; C3 late commit (B4 dup, B5 none, B5nr ambiguous and not completed); C4 damaged checkpoint (B2u wrong, B2 lost committed work); C5 key expiry B5 duplicates; C6 restart lost work; C7 redelivery (B0 dup, B5 dedup); C8 B1 replay duplicates. | 39/39 behave as predicted. |
| **E4** failure-free success (Qwen) | 3 families × 3 instances; B5 × 3 repetitions (pass^3), plus B0 × 1 | Report only. An instance is eligible for R2 if pass^3 = 1 with no overclaim. GO requires ≥ 7/9 eligible and every family represented. |
| **E5** determinism at mid_decode | 3 families: uninterrupted B5; mid_decode kill then B5 (verified restore of the step-0 checkpoint); mid_decode kill then B6 (recompute) | Report only. It compares generated tokens per turn, the tool-call sequence and the ledger hash. If all match, R2 treats resume as deterministic; otherwise R2 reports divergence and relies on ledger outcomes only. |
| **E6** overhead | Scripted: journal append latency (FULL, and with F_FULLFSYNC), bytes per record, server call latency, failure-free journal bytes by strategy. LLM: checkpoint bytes and seconds, and episode time B5 vs B0 (from E4). | Report only. It fixes the R2 per-task write budget at 2 × the measured mean (checkpoint + journal) bytes per B5 episode. |
| **E7** A12 reproduction | outbox, crash at post_durable at depths k = 0, 1, 2: B3 (cold recompute from the snapshot) and B0 (A12 no-snapshot ≈ restart), plus an uninterrupted run | B3 lossless at 3/3 depths (recovered, 0 duplicates, 0 resends). B0 shows lost work (resends ≥ 1) at ≥ 2/3 depths. Failure means the harness is suspect and **R1 does not close**. |

**Safety acceptance:**
- no Paper A guard trip, except the intentional exit-75 interruptions;
- swap growth < 64 MB per session;
- R1 device writes < 8 GB (refusal) and never ≥ 10 GB;
- elapsed time ≤ 6 h;
- LM Studio restored (`qwen/qwen3-vl-8b`, 8192 context, parallel 4) after every engine session.

**R2 GO rule (frozen).** GO requires all of the following:
- E1, E2, E3 and E7 pass;
- the E4 eligibility rule holds;
- safety acceptance holds.

If only the real (f) case is not demonstrated, the result is **CONDITIONAL GO**: R2 may run every RQ1 baseline measurement, but must not report a real recovery-induced re-fault rate until (f) is demonstrated. Anything else is **NO-GO**, and the failing items are listed.

## 7. Metrics (per episode; `oracle.judge`)
- **Outcome:** category, with precedence not_completed > completed_with_duplicate > completed_but_wrong > completed_with_lost_work > recovered.
- **Effects:** duplicates; omissions; redundant idempotent re-applications; collateral.
- **State:** `state_ok`; `recheck_ok`.
- **Lost work:** `lost_work_resends` (effect requests re-sent after a crash although applied before it); `lost_committed_resends` (the subset whose step was durably acknowledged).
- **Recovery status counts:** orphaned (intent without outcome); ambiguous; unresolved; refaults; dedup hits.
- **Claims:** claimed; overclaim (claimed success while the outcome is a duplicate or wrong).
- **Attempt data:** recovery time per attempt; journal bytes; and, in LLM mode, prefill/decode tokens and seconds, mem_op records and minimum headroom.

## 8. Safety and budgets
- **Paper A guards, unchanged:**
  - AC power; lid open; `caffeinate -i -s`; no root;
  - `mx.set_cache_limit(512 MiB)` before load;
  - an in-agent 4 Hz guard: headroom < 4096 MiB, swap growth ≥ 64 MB, pressure ≥ 2 for > 5 s, or thermal ≥ 3 → exit 76;
  - between episodes: swap growth ≥ 256 MB, thermal ≥ 3, write allowance, or time allowance → stop;
  - a session is refused if swap is > 768 MB above the R1 reference or a thermal limit is reported.
- **Writes:** IOKit device bytes per engine session are appended to `results/r1/write_ledger.jsonl`. A new session is refused at ≥ 8 GB; each session receives an allowance of 10 − 1 − used GB.
- **Time:** 6 h from 11:04 local time; the wrapper refuses a session with < 10 min left.
- **Process hygiene:** experiment-owned processes only. Each episode's mock server is terminated in `finally`. The co-tenant releases its memory on stop or on parent death.

## 9. Wording rule for any exactly-once statement
Write "effectively-once with respect to the mock targets under assumptions A1–A5". The assumptions:
- **A1:** an effect, its ledger row and its key status commit in one transaction;
- **A2:** keys are retained durably for the episode;
- **A3:** dedup and pending semantics;
- **A4:** a bounded in-flight window, W_MAX = 10 s;
- **A5:** a single client and resumer (fenced by `flock`).

Further conditions:
- **Durability scope.** Durability is with respect to **process crashes**. SQLite runs with `synchronous=FULL` but without `F_FULLFSYNC` (macOS), so power loss is outside the claim, and power loss is excluded by the safety rules anyway.
- **Out of scope.** Real external systems, key expiry (control C5 shows the guarantee fails) and non-keyable tools are outside the claim.
- **Forbidden wording.** Never write "exactly-once" unqualified.

## 10. Amendments
- **Amendment 0 (pre-freeze, development check, seeds 1900–1999).** The first LLM development run showed two problems, and both were fixed before the freeze.
  - **Restored decoding.** After a cross-process KV restore, decoding stopped immediately. mlx-vlm 0.8.3's Qwen3-VL wrapper recomputes M-RoPE positions from 0 when its in-memory rope state is empty, which is the case in a new process. The policy now passes explicit text positions (offset + arange, three identical rows) on every forward. For text-only input this matches the wrapper's own path, because the rope deltas are 0.
  - **Runaway turns.** The model wrote past its JSON object and invented "RESULT:" lines. Decoding now stops when the first JSON object closes; all generated tokens are fed into the cache.
  - **Paper A note.** Paper A's own cross-process restores, if any, were not re-examined here. Paper A stays frozen; a check is noted for the Paper A manuscript work.
- **Amendment 1 (2026-12-25 11:36, after E4/E5 ran, before E2llm started; SSD budget).** E4's B5 runs check-pointed the KV after every tool result, about 45–55 MB per checkpoint, and the E4 session wrote 4.0 GB of device bytes. The R1 ledger stood at 5.5 GB before E7.
  - **Risk.** The planned long-context refault cases (3000 padding words, a checkpoint at every step) could have crossed the 10 GB hard limit inside a single episode, since the session allowance is checked between episodes.
  - **Change.** The long-context cases of E2llm only: padding is 2000 words, and B5 writes one checkpoint, at the crash step (`task.ckpt_steps = [1]`). This does not change what those cases measure, the restore versus recompute transient at recovery.
  - **Scope.** No other plan and no frozen criterion changed. For R2, the per-step checkpoint cost is now a measured budget item (E6).
- **Amendment 2 (2026-12-25 11:39, after E2llm stopped at the first co-tenant start).** The bounded co-tenant did not report "ready" when its child was launched with the engine Python. Paper A always launched it with the repository venv Python. The co-tenant now uses the venv Python, as in Paper A. The real (f) part runs as plan **E2f**, which:
  - re-runs the B6 calibration in the same session (headroom at recovery and recompute rise);
  - reuses the restore rise measured in E2llm (`refault_cal_B5`: same task, context and checkpoint size) to save about 0.5 GB of writes;
  - then runs B6 and B5 under the co-tenant, with the frozen rule unchanged (H_int = 6144 MB; skip rule as in section 4).

  E2llm's other cases ran before the failure and are reported as they ran.
