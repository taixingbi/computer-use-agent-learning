# P4-B implementation smoke test

**Run:** 2026-12-21, 19:25–19:32, on AC power. Development data only, in `results/p4b/smoke/`. Gate definitions: `docs/P4B_AMENDMENT_1.md` §4.

**Result: NOT PASSED.** Two of eight gates fail under their pre-registered criteria (S1, S3). As required, work stopped:
- the sentinel on/off development check (Amendment 1 §3) was **not** run;
- the primary run was **not** started.

LM Studio was restored to qwen/qwen3-vl-8b (8192 context, parallel 4), as verified by S8.

## 1. Gate results

| Gate | Result | Evidence |
|---|---|---|
| **S1** Warm-up writes nothing to the cache | **FAIL** | (a) Two identical warm-ups: cached tokens **0, then 27** (prompt 28 tokens); criterion was 0 and 0. (b) Cached 2K probe X: 2,048 before three warm-ups, 2,048 after them, so **no disk-chunk record was displaced** (this part met its criterion). Two later warm-ups that followed a warm-up restored 7 tokens. |
| **S2** Model load establishes an empty cache | PASS | X after reload: cached 0. The first disk-usage line after reload: `lifetime_evicted_mib` 0.0, 14 MiB used, 2 records. Reload kept Gemma at 32,768 context, parallel 1. |
| **S3** Sentinel cold, expected footprint | **FAIL** | The dedicated sentinel: cached 0; its identical repeat: cached **2,048** (8 chunks, so a footprint of 8 × 14 MiB = 112 MiB, inferred). But each of the 3 **block sentinels restored 5 tokens** (criterion: all sentinels cold, 0). The 3 cool-baseline sentinels were 0. No clean pair of disk-usage lines fell between the sentinel and its repeat (usage lines appear about every 2 minutes), so the usage-line delta is unavailable. |
| **S4** Request/server-log matching | PASS | 76 client requests; 76 aligned; 0 prompt-token mismatches; 76 restore lines in the server log over the window (no extra or missing request). |
| **S5** Residency from observed tokens | PASS | (a) Synthetic check: R follows the observed tokens only. (b) R recomputed from raw server-log lines matched by order, for all 7 smoke cell-runs: maximum absolute difference 0.0. |
| **S6** Counterbalanced order | PASS | Primary plan: 42 unique cell-runs; rep 2 is the exact reverse of rep 1; 3 experiment sessions, estimated at 21.4 / 21.6 / 21.4 min of measurement. Smoke mini-plan: executed order identical to the planned order (7 cell-runs). |
| **S7** Safety checks | PASS *(after a gate-code fix, see §3)* | All 7 guard scenarios stop or continue correctly. The 11,002-token prompt was refused by the dispatch guard and never reached the server (76 log lines for 76 sent requests). A guard check ran before each of 77 dispatches. Sentinel flag computed for all 3 sentinel blocks. Pressure ≤ 1, swap growth 0, in-flight at dispatch always 0 (one request at a time). |
| **S8** Runtime restored | PASS | `lms ps --json` after restore: exactly qwen/qwen3-vl-8b, context 8192, parallel 4. |

**Also recorded:**
- **Runtime at start:** Gemma 4 E4B (32,768 context, parallel 1) and Nomic. The CLI reports `CLI commit: f2451dc` but no application version; recorded as is.
- **Frozen P2-G agreement on smoke session requests:** 56/56 (2K and 8K). Development data only; not evidence for H2.
- **Smoke cells:** observed residency 1.0 in every cell-run, matching prediction. Every smoke cell was below the predicted boundary.

## 2. What failed and why (diagnosis from the smoke data; no new runs)

### 2.1 A second, token-level reuse path after short prompts (S1, S3)

The server restores the **common token prefix of the immediately preceding request when that request was short** (under one 256-token chunk):

| Preceding request | Next request | Cached tokens on the next |
|---|---|---|
| Warm-up W (28 tokens) | The identical W | 27 |
| Warm-up | Another warm-up (shares `[warmup ` and the template) | 7 |
| Warm-up | Sentinel, or a cold 2K probe | 5 (the chat-template opening that every prompt shares) |
| Long prompt (2,050 tokens) | Anything not sharing a chunk | 0 (all 3 baseline sentinels, every first session visit, the warm-ups after X) |

**What is and is not affected:**
- **Not the disk store.** S1(b) shows that warm-ups displaced no chunk record. Every session request's cached-token count was a whole number of chunks. The frozen P2-G estimator matched all 56 session requests.
- **What is affected:** the "cold" requests that directly follow a warm-up, i.e. block sentinels in every block, and in a sentinel-OFF condition also first session visits, start with about 5 restored tokens instead of 0.
- **Latency effect: negligible.** Block sentinels with 5 restored tokens took 1.080–1.088 s, against 1.074 s for the fully cold dedicated sentinel.
- **It is still a failure of the pre-registered criteria** ("cached = 0"). The criteria are not changed here.

This path is **not modelled by P2-G** (chunk records only), and was not anticipated in the protocol.

### 2.2 The cool baseline is biased high (found in passing; not a gate)

The 3 cool-baseline sentinels took 1.144, 1.158 and 1.165 s. Each was the first request after the model load or a 20 s idle. The later block sentinels took 1.080–1.088 s, so block ratios were 0.93–0.94 of the "baseline".

The baseline carries a first-after-idle or first-after-load penalty of about 7%. Against it, the > 5% flag would only fire at about 12% above a true cool level. As designed, the thermal flag is therefore insensitive.

## 3. Gate-code correction (disclosed)

The first evaluation of S7 returned FAIL because the gate read the refused over-cap row from the annotated file, which by design contains only requests that reached the server. The raw file shows the row as refused (`dispatch_guard`, 11,002 local tokens), and S4 confirms the server never received it.
- **Fix:** the gate now reads refused rows from the raw file (`experiments/p4b/analyze.py`).
- **Re-evaluation:** S7 was re-evaluated on the same data; no data changed.
- **Scope of the fix:** no other gate's code or criterion was altered.

## 4. Proposed changes (for review, **not applied**)

| # | Change | Rationale | Affects |
|---|---|---|---|
| P1 | Redefine "cold" for warm-ups, sentinels and first visits as **"no chunk restored": server cached tokens < 256**. Report the token-level reuse (observed ≤ 27 tokens) as its own field. | The disk store is the cache under study; the template-level reuse is about 5 tokens with no measurable latency effect | S1(a), S3; validation checks 3 and 5 of the measurement plan |
| P2 | **H2 compares chunk-level restores:** ⌊observed cached / 256⌋ vs ⌊predicted / 256⌋. Report exact-token agreement next to it. | P2-G models chunks only. In a sentinel-OFF block, a first visit after a warm-up would restore 5 tokens and count as a disagreement unrelated to capacity. Observed R is unaffected (first visits are not revisits; revisits restore whole chunks). | H2 |
| P3 | Alternatively, **make the sentinel absorb the idle penalty instead of a warm-up:** drop the warm-up, put the sentinel first, and use the first *session* request after it as the steady-state reference. | Removes the short-prompt reuse path from the design, at the cost of a sentinel that includes the first-after-idle penalty (about 2–3% cool in the soak) | S1 becomes moot; changes the thermal flag's reference |
| P4 | **Cool baseline:** precede each of the 3 baseline sentinels by the same warm-up used in blocks (or by the block structure itself), so the baseline and block sentinels share request context. Or define the baseline as the median of the first 3 block sentinels of the session. | Removes the ~7% first-after-idle or after-load bias | The thermal flag (protocol §7) |
| P5 | Re-run the smoke test after the chosen changes, with the same gates (S1 and S3 under the revised definitions), before the sentinel development check. | Required by Amendment 1 §4 | — |

**My recommendation:** P1 + P2 + P4, keeping the warm-up.
- The warm-up demonstrably protects session records (S1b), and its 5-token side effect has no measurable latency cost.
- P3 would reintroduce the first-after-idle penalty into the sentinel.

None of these changes touches the frozen estimator, the contention thresholds or the primary design.

## 5. Files

**Code:**
- `experiments/p4b/run.py` (runner; `plan_primary`, seed 11);
- `experiments/p4b/analyze.py` (smoke gates, cell table, sentinel analysis);
- `experiments/p4b/run_p4b_chain.sh`.

**Tests:**
- `tests/unit/test_p4b_runner_analysis.py` (9);
- `tests/integration/test_p4b_analysis_pipeline.py` (2: observed and predicted paths independent);
- `tests/unit/test_p4b_feasibility.py` (3).

**Data:** `results/p4b/smoke/`, including `smoke_gates.json`, `planned_order.json`, `guard_checks.json`, `runtime.json`, `restore_check.json`; samples are gzipped.

---

# Re-run under Amendment 2 (2026-12-21, 19:49–19:56)

**Context.** The user approved P1, P2 and P4 (`docs/P4B_AMENDMENT_2.md`, written before this re-run). P3 was not adopted.
- **Data:** `results/p4b/smoke2/`.
- **The first run** (`results/p4b/smoke/`) and its evaluation above stand unchanged. Re-scoring it under the revised criteria is not used as evidence.

**Result: PASSED. All eight gates pass.**

| Gate | Result | Evidence |
|---|---|---|
| S1 Warm-up writes nothing to the disk-chunk cache (P1) | PASS | Identical warm-ups: cached 0 and 29 (token-level reuse; no chunk). All 11 warm-ups < 256. Cached probe X: 2,048 before and 2,048 after three warm-ups. Token-reuse values seen on warm-ups: 7, 8, 29. |
| S2 Model load establishes an empty cache | PASS | X after reload: cached 0. First usage line after reload: `lifetime_evicted_mib` 0.0 (14 MiB, 2 records). |
| S3 Sentinel cold, expected footprint (P1) | PASS | All 6 sentinels (dedicated, 3 baseline, block) < 256; token reuse 5 on the sentinels that follow a warm-up. Dedicated sentinel's repeat: 2,048 (8 chunks, 112 MiB inferred). No clean pair of usage lines (unavailable, as before). |
| S4 Request/server-log matching | PASS | 79 sent, 79 aligned, 0 token mismatches, 79 server restore lines |
| S5 Residency from observed tokens | PASS | Synthetic check holds; raw-log recomputation identical for all 7 cell-runs (difference 0.0) |
| S6 Counterbalanced order | PASS | Primary plan checks hold (estimated 21.4 / 21.6 / 21.4 min); smoke executed order = planned order |
| S7 Safety checks | PASS | 7/7 guard scenarios; 11,002-token prompt refused and never sent; 80 guard checks for 80 dispatches; 3 sentinel flags for 3 sentinel blocks; pressure ≤ 1; swap growth 0; one request in flight |
| S8 Runtime restored | PASS | qwen/qwen3-vl-8b, 8192, parallel 4, alone |

**P4: cool baseline (descriptive).**
- Baseline sentinels (each after a warm-up): 0.519, 0.529, 0.529 s per 1K tokens; median 0.529.
- Block sentinel ratios: **0.998, 1.001, 0.994**, against 0.93 in the first run. The baseline now matches the block context, so the > 5% flag measures what it is meant to.

**P2: estimator agreement on smoke session requests** (dev only, not H2 evidence): chunk-level 56/56; exact-token 56/56; 0 differ only by token reuse.

**Token-level reuse recorded** on 10 rows (values 5, 7, 8, 29). All are warm-ups or requests directly after a warm-up; none are session revisits.

**Smoke cells:** observed residency 1.0 everywhere, matching prediction. T within 0.986–1.021 of ISO at 2K. The 8K cell has no ISO in the smoke run, so its T is not computed.

**Runtime at start:** Gemma 4 E4B (32,768, parallel 1) and Nomic; `CLI commit: f2451dc`.

**Status.** The smoke gate is passed.
- **Still outstanding before the primary run:** the sentinel on/off development check (Amendment 1 §3).
- **Not started:** neither the sentinel check nor the primary run has been started.
