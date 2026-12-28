# P4-D5 protocol: active memory and KV-cache scaling under a bounded MLX allocator

**Status:**
- Pre-registered 2026-12-24 (~19:10 EST, `b4f3ea7`), before any Phase B result was inspected. Phase A probe data (§4) was seen and is quoted. Gates in §8 are frozen from this commit.
- Frozen for Phase C at §11a (~19:40 EST).
- Amendments go in §12 with their timing.

**Primary research question.** After bounding the MLX allocator cache to 512 MiB, does growth in live KV state or concurrent agent sessions create a meaningful memory-management problem that a dynamic KV controller can solve better than simple static policies?

This is a decision experiment: NO-GO for further dynamic memory control is a legitimate outcome.

## 1. Fixed setting

| Item | Value |
|---|---|
| Machine | MacBook Air M5 (fanless), 24 GB unified memory, AC power required |
| Runtime | LM Studio engine Python, MLX 0.32.5, mlx_vlm (installed copy; not modified) |
| Model | gemma-4-E4B-it-MLX-4bit (text path only), loaded once per engine session |
| Allocator cache | `mx.set_cache_limit(512 MiB)` **before** the model is loaded, never changed during a session; read back and recorded |
| Concurrency | one serving worker, FIFO (sequential); genuine batched concurrency measured in Phase B6 only |
| Content | synthetic token text only (P4-C1 `offload_cost.text`) |

**Prior results carried in** (not re-tested):
- P4-D4 (`f3953af`, D20): 512 MiB is the recommended limit for this model and device.
- P4-D2 (D18): reactive KV control did not pay. Its detector is GO and frozen.

Neither generalises to other models or devices.

## 2. What P4-D5 decides

Five decisions (§8.6):
1. KV scaling;
2. static KV management;
3. adaptive-control necessity;
4. recovery correctness;
5. overall research continuation.

The six questions of the brief (§11 there) are answered from them.

## 3. Memory quantities (never summed with each other)

| # | Quantity | Definition and source |
|---|---|---|
| 1 | **Live KV state** | Bytes of the K/V buffers held by live KV states. A KV state = one cache list of the model (24 layers with their own KV; layers 24–41 reuse earlier layers' KV and hold none), or one row of a batched cache list. *Allocated* = the cache objects' own buffers. *Logical* = `c.state` (used positions). A session is a token history; it has a live KV state only while its cache list is resident. A branch shares its parent's buffers until its first write (Phase A) and is counted as a state from then on. |
| 2 | **Active MLX memory** | `mx.get_active_memory()`: every live MLX buffer, that is weights (6,486 MB), live KV and live temporaries |
| 3 | **Cached allocator memory** | `mx.get_cache_memory()`: freed buffers kept for reuse, bounded by the 512 MiB limit (plus at most one buffer until the next allocation, P4-D4) |
| 4 | **Process footprint** | `phys_footprint` of the engine process (OS view; includes Metal buffers and compressed pages) |
| 5 | **OS headroom** | total − (wired + anonymous − purgeable + compressed), the P4-D2 sensor; the guard signal |

**Session count is not KV-state count.**
- Phase B and C record the number of live KV states (resident cache lists or rows), separately from open sessions.
- A session without a resident state holds no KV memory, only its token list (and, under offload, an SSD file).

## 4. Phase A audit (done; `reports/P4D5_initial_audit.md`, `results/p4d5/audit/audit.json`)

| Question | Answer (measured) |
|---|---|
| Limit before load | `set_cache_limit` returned the default 24,481,313,587 B and then read back 536,870,912 B, before and after load |
| KV layers | 24 cache objects (20 `RotatingKVCache`, window 512; 4 `KVCache`, global; heads 2, dims 256 / 512, bf16); the 18 KV-shared layers have none |
| KV bytes per state | 32 / 40 / 56 / 88 MB at 512 / 1K / 2K / 4K tokens after the first decoded token. Model: **20 MiB + 16 KiB per token**. Right after a 2,048-token prefill chunk the sliding layers hold up to 2,559 entries (164 MB at 4K) until the next one-token step trims them |
| Branch | Fork = 0 bytes. The first write copies, so the branch becomes an independent state (+52 MB at 2K). Parent fingerprint unchanged; branch tokens equal a recomputed reference |
| Batched rows | B = 2 rows: tokens identical to single rows. B = 4: 2 of 4 rows diverge at decoded token 0–1 (numerics of a different kernel shape, not a fault) |
| Offload round trip (2K) | 54.6 MB written; offload 0.04 s, verified restore 0.03 s (warm); fingerprint equal; continuation equal to recompute |
| Transient | Prefill peak − weights ≈ 1.73 GB at a 2,048-token chunk (full-vocabulary logits ≈ 1 GiB + attention), larger than any single realistic KV state |

## 5. Phase B: KV and active-memory scaling (descriptive)

`experiments/p4d5/scale5.py`, one session, with C512 throughout.

| Segment | What |
|---|---|
| B1 | One state at L = 1K, 2K, 4K, 8K, 16K, 32K (32K only if the projection allows), 32 decoded tokens |
| B2 | N resident 2K "chat" states, N up to 32, recorded at N = 1, 2, 4, 8, 16, 24, 32. Then reuse: 96-token turn TTFT as a hit, after recompute, after verified restore |
| B3 | N resident 8K "agent" states, N up to 12 |
| B4 | Repeated turns: one session, turns of 512 + 32 tokens, from 2K to ~14K |
| B5 | Branching: a 4K parent and k = 1, 2, 4, 8 branches (256 + 32 tokens each); memory per branch |
| B6 | Sequential vs genuinely concurrent: B = 1, 2, 4, 8 rows × L = 1K and 4K, batched (step 2048 / B per row) vs one by one |
| B7 | Restore vs recompute at L = 1K–16K: warm and cold page cache (own-file page drop), fingerprint, continuation |

Recorded:
- live KV states, KV bytes per state and in total, active, cache, footprint, headroom and swap;
- TTFT, decode tokens per second, cache reuse (hit / recompute / restore TTFT);
- thermal level.

**Phase B safety:**
- A growth step runs only if headroom − predicted growth − 1,800 MB ≥ 5,120 MB; otherwise the segment stops, recorded as "not safe → not run".
- The guard (§9.3) aborts a segment.

## 6. Workloads, seeds and calibration

### 6.1 Families (`experiments/p4d5/wl5.py`)

Trace content comes from one RNG and arrival times from another. Every policy serves identical computations.

**WA (primary, agent sessions):**
- ≤ 8 open sessions (≤ 10 with branches);
- new session: prefix 2,048 / 3,072 / 4,096 tokens plus a turn;
- turns: 256 / 512 / 768 new tokens, 32 decoded;
- branches: p = 0.08 (fork of an open session, then its own turn);
- revisit choice: recency-weighted, exponent 0.5;
- retire at 10,240 tokens;
- two 20 s idle periods at seeded times, each followed by 4 revisits of the least recently used sessions.

**Phase E variants:**

| Variant | Difference from WA |
|---|---|
| **WR** realistic chat | 12 open, prefixes 512–1,536, turns 96–256, retire 4,096 |
| **WL** long context | 6 open, prefixes 8K / 12K, turns 512 / 1,024, retire 20,480 |
| **WB** more branches | p_branch 0.25, cap 16 |
| **WU** bursty arrivals | groups of 4 requests 0.3 s apart |

### 6.2 Co-tenant schedule

The P4-D4 schedule (`wl4.make_schedule`), unchanged: 300 s. It consists of warm, 40 s without co-tenant, mod 1,536 MiB, burst 3 × 2,048 MiB, CPU 4 threads, sustained 2,048 MiB (seeded order), then 25 s without co-tenant. The memory co-tenant process is a fresh one per run. This is the moderate external competition under which C512 was qualified in P4-D4.

### 6.3 Gap calibration rule (frozen)

`experiments/p4d5/sim5.py` replays the dev-seed-80 WA trace through every Phase C policy's residency rules (Phase A KV model). It costs each request with a service-time model fitted on the Phase B measurements (B1, B4, B7). The mean gap is the smallest of {2.0, 2.5, 3.0, 3.5, 4.0, 5.0, 6.0} s for which every policy's predicted utilisation is ≤ 0.75; if none qualifies, 6.0 s.

- **Why:** every baseline must be able to complete the trace. A collapsing queue is not a valid baseline (brief §5).
- **The same gap** is used for every Phase C seed and for the Phase E variants. WL uses 2× the gap: its prefills are 3× longer.

### 6.4 Seeds

| Use | Seeds |
|---|---|
| Dev / smoke (never analysed as evidence) | 80 |
| Phase C primary | 81, 82, 83 |
| Phase D, if entered | 84, 85, 86 |
| Phase E, fresh | 91 (WR, WL, WB, WU), 92 (WA repeat with the Phase C winner and UNB) |

**Policy order within a session** (thermal balance):
- seed 81: UNB, CAP6, LRU512, OFF512;
- seed 82: OFF512, UNB, CAP6, LRU512;
- seed 83: LRU512, OFF512, UNB, CAP6.

## 7. Phase C policies (static) and Phase D policies (adaptive, only if entered)

**Static (`experiments/p4d5/pol5.py`).** All four run under C512, the same trace, the same co-tenant schedule and the same guard.

| Policy | Residency | Miss |
|---|---|---|
| **UNB** | every open session resident (existing runtime behaviour) | (never misses) |
| **CAP6** | ≤ 6 resident states; LRU others discarded after each request | recompute full history |
| **LRU512** | live-KV byte budget 512 MiB; admission control = evict-before-admit (projected state included), LRU discard | recompute |
| **OFF512** | as LRU512; victims offloaded (P4-D1 compact format, SHA-256, fsync; a clean copy costs 0 bytes) | verified restore; fallback partial restore + recompute, or full recompute |

**Budget rationale.** The 512 MiB budget is a policy under test, not an imposed bottleneck. Phase A gives the arithmetic:
- headroom after load is ≈ 8.9 GB;
- the prefill transient is ≈ 1.7 GB;
- the cache is ≤ 0.5 GB plus one buffer;
- the co-tenant is ≤ 2 GiB;
- the guard is 4 GiB.

That leaves under 1 GB for live KV in the worst block. 512 MiB holds ~4 states at 6K tokens, or ~9 at 2K. 6 resident states matches common runtime slot counts.

**Phase D (entered only by the rule of §8.3).** Seeds 84–86, same WA trace family and gap.

| Policy | Rule |
|---|---|
| **BEST** | the Phase C best static policy (§8.2) |
| **D2R** | the existing P4-D2 reactive policy. Frozen P4-D2 sustained detector, not retrained. Budget unbounded while OFF; 512 MiB with offload while ON; 5 s cooldown; the served session protected |
| **MINPA** | a minimal pressure-aware rule: unbounded while headroom ≥ 6,144 MiB, 512 MiB offload budget otherwise. Built only if D2R fails §8.3's benefit gate for a reason a simpler rule could avoid; else not built |

## 8. Metrics, statistics and frozen gates

### 8.1 Metrics

**Per run:**

| Category | Metrics |
|---|---|
| Safety | trip (guard), its time and live KV at trip; minimum headroom; swap growth; warn seconds |
| Completion | served / requests |
| Latency and throughput | P50 / P95 TTFT; goodput = useful tokens (new + decoded) per service second |
| KV traffic | hits, misses, restores, recomputes, miss seconds, store bytes written |
| Fairness and waiting | Jain index over per-session mean slowdown (TTFT / the request's own turn-prefill time); max wait |
| Memory | footprint max, live KV max, active max, cache P95 / max |
| Correctness | correctness counters (§8.5) |

**Matched comparisons:**
- Pairs are requests by index served by both policies.
- If a policy tripped, only its served requests exist; that is survival, reported separately from latency.
- Statistics: paired block bootstrap (30 s arrival blocks, 2,000 resamples, seed 4242; P4-D3 / P4-D4 code), giving ratio point estimates and 95% CIs.
- **Non-inferiority rests on CI bounds,** never on non-significance.

### 8.2 Gates by decision

**(1) KV scaling: does live KV growth create meaningful real memory pressure?**

| Rule | Condition |
|---|---|
| K-a | On WA, UNB trips the guard or has minimum headroom < 4,608 MiB in ≥ 2 of 3 primary seeds |
| K-b | Live KV at UNB's minimum-headroom instant (or at its trip) is ≥ 1,024 MiB in those seeds |
| K-c | Attribution: in those seeds, at least one bounded static policy has no trip and minimum headroom ≥ 4,608 MiB |

| Outcome | Condition |
|---|---|
| **GO** | K-a, K-b and K-c all hold |
| **CONDITIONAL GO** | K-b and K-c hold but K-a holds in only 1 of 3 seeds; or all three hold only in a Phase E variant (reported as synthetic or boundary, with the variant named) |
| **NO-GO** | otherwise |
| **INCONCLUSIVE** | fewer than 2 primary seeds complete |

**(2) Static KV management.** A static policy S ∈ {CAP6, LRU512, OFF512} *passes* if it meets all of:

| # | Condition |
|---|---|
| i | 0 trips in 3 / 3 seeds |
| ii | no swap growth ≥ 64 MiB |
| iii | served = all requests in every seed |
| iv | 0 silent-wrong outputs |
| v | Jain ≥ 0.80 and max wait ≤ 60 s |
| vi | P95 TTFT ratio S / UNB on matched requests, upper CI ≤ 1.25 |

| Outcome | Condition |
|---|---|
| **GO** | some S passes i–vi |
| **CONDITIONAL GO** | some S passes i–v only |
| **NO-GO** | none passes i–iv |

The **best static policy** is the passing policy (i–v) with the lowest P95 point ratio; ties go to fewer bytes written.

**(2b) Offload vs recomputation (brief question 2).** "Offload beats recomputation" if OFF512 / LRU512 on matched requests meets all of:
- P95 TTFT ratio upper CI < 1.00;
- mean TTFT of requests that missed in both ≤ 0.5×;
- 100% of restores verified with fingerprints equal;
- mean store writes ≤ 3 GB per run.

Phase B7 gives the per-length crossover, descriptively.

### 8.3 Adaptive necessity (Phase D entry and gate)

| Condition | Definition |
|---|---|
| **N1** | KV scaling is GO or CONDITIONAL GO |
| **N2** | the best static policy has a material cost: P95 TTFT ratio vs UNB lower CI > 1.10, or goodput ratio upper CI < 0.95, or mean writes > 3 GB per run; or no static policy passes i–v |

- **Entry:** Phase D runs iff N1 ∧ N2.
- **Skip:** otherwise Phase D is skipped and **adaptive necessity = NO-GO** for the tested regime. Static bounding solves, or no problem exists.

**If Phase D runs,** an adaptive policy A ∈ {D2R, MINPA} must meet all of the following against BEST:
- 0 trips in 3 / 3 seeds;
- served = all;
- 0 silent wrong;
- Jain ≥ BEST − 0.05;
- writes ≤ 3 GB per run;
- **and** either P95 TTFT ratio A / BEST upper CI ≤ 0.90, **or** writes ≤ 0.5 × BEST's with P95 upper CI ≤ 1.10.

| Outcome | Condition |
|---|---|
| **GO** | some A meets all of the above |
| **CONDITIONAL GO** | the benefit holds at the point estimate but not the CI, everything else passes |
| **NO-GO** | otherwise |

### 8.4 Brief question 4 (benefit large enough to justify controller complexity)

"Yes" only if adaptive necessity is GO **and** the benefit is ≥ 10% P95 or ≥ 50% writes, as gated above.

### 8.5 Recovery correctness

| # | Condition |
|---|---|
| R1 | every restore that passed verification has the offload-time fingerprint: 0 silent wrong |
| R2 | fault tests (§10): missing, truncated, corrupted delta, corrupted base and injected I/O failure, 3 repetitions each. All are detected and recovered, by partial restore + recompute or full recompute, with continuation tokens equal to the undamaged reference. The positive control (verification off) shows the damage is real (≥ 1 mismatch) |
| R3 | all idle-point live-KV fingerprint re-checks are equal |
| R4 | the weights fingerprint (32 MB slices) is unchanged after every run |
| R5 | token agreement across policies on matched requests ≥ 95% (states computed differently, by recompute versus increments, may differ numerically) |

| Outcome | Condition |
|---|---|
| **GO** | R1–R5 all hold |
| **CONDITIONAL GO** | only R5 fails (investigated, reported) |
| **NO-GO** | any silent wrong, any weights change, or an undetected fault |

### 8.6 Overall research continuation

| Outcome | Condition |
|---|---|
| **GO** (continue dynamic control) | adaptive necessity GO |
| **CONDITIONAL GO** | adaptive necessity CONDITIONAL GO |
| **NO-GO** | adaptive necessity NO-GO and static management GO or CONDITIONAL GO. Recommend closing dynamic memory-controller development and moving to a paper-readiness assessment |
| **INCONCLUSIVE** | otherwise |

## 9. Safety

### 9.1 Run conditions

- AC power, checked by the wrapper and at run end.
- Lid open; `caffeinate -i -s`.
- LM Studio models unloaded during engine runs and restored after.
- No root.
- No global cache flush.
- Only our own files' pages dropped (B7 cold reads).

### 9.2 Allocator limit

The 512 MiB limit is set before load, read back, and unchanged within a session. `mx.clear_cache()` is called only between runs, after a guard trip, and in the speed probe; never inside a policy.

### 9.3 Guard

Thresholds are those of P4-D4. It aborts a run or segment if:
- headroom < 4,096 MiB;
- swap growth ≥ 64 MiB;
- pressure ≥ 2 for > 5 s;
- pressure is critical.

On abort, the co-tenant goes to 0 and the CPU load stops.

**Session stops:**
- swap growth ≥ 256 MiB;
- thermal pressure level ≥ 3;
- any critical event.

**Wrapper refusals** (`run_p4d5.sh`):
- swap > 768 MB above the P4-D5 reference (3,261.6 MB);
- thermal limit reported.

### 9.4 Growth projection

Phase B growth steps run only under the §5 projection. Context and session counts are bounded by §5 and §6 (no unbounded growth).

### 9.5 SSD writes

- **What is counted:** IOKit device bytes, all processes, every run including audit, smoke, failed runs, and cleanup. One ledger record per run in `results/p4d5/write_ledger.jsonl`.
- **Cumulative:** budget 25 GB; new runs are refused at ≥ 20 GB.
- **Per-phase refusal thresholds:**

| Phase | Threshold |
|---|---|
| A | 1 GB |
| B | 3 GB |
| C | 10 GB |
| D | 4 GB |
| E | 5 GB |

Store bytes (our files) and process bytes are also recorded.

### 9.6 Integrity and process hygiene

- **Weights integrity:** sliced fingerprints only; no whole-array copies.
- **Processes:** engine runs ignore SIGINT, so stop them with SIGTERM, then verify that no experiment-owned process or work directory remains. Only our own PIDs are touched.

### 9.7 End state

Restore LM Studio to qwen/qwen3-vl-8b, context 8192, parallel 4. Verify it is idle and give it a short successful inference.

## 10. Correctness and recovery procedures

| Mechanism | What it checks |
|---|---|
| Live KV | fingerprint of each served state; re-checked at idle points ≥ 10 s apart while its version is unchanged |
| Restored KV | the offload-time fingerprint (in memory) against the fingerprint after restore |
| Continuations | tokens per request, compared across policies |
| Model weights | sliced fingerprint after every run |
| Faults (`experiments/p4d5/fault5.py`, one session) | a 3K-token session with 2 deltas is offloaded. Five damage kinds (delete newest chunk, truncate it, corrupt a delta, corrupt the base, raise I/O failure on read) × 3 repetitions: restore path, outcome and continuation versus the undamaged reference. A positive control with verification disabled covers the corrupted delta |

Request completion, latency and correctness are reported separately.

## 11. Analysis code and freeze

The following are committed before the first primary (seed 81) run:
- the analysis code `experiments/p4d5/analyze5.py`, implementing §8;
- `results/p4d5/frozen.json`, holding the calibrated gap and SHA-256 hashes of `wl5.py`, `pol5.py`, `sim5.py`, `analyze5.py` and `common5.py`.

The hashes are re-verified before analysis.

## 11a. Freeze (2026-12-24, ~19:40 EST, before any primary run)

**Gap.** The §6.3 rule on Phase B data (`results/p4d5/scale/scale.json`) gives **gap = 6.0 s**. No gap of the grid keeps every policy at or below 0.75. Predicted utilisation at 6.0 s:

| Policy | Predicted utilisation |
|---|---|
| UNB | 0.58 |
| OFF512 | 0.59 |
| CAP6 | 1.01 |
| LRU512 | 1.39 |

So the rule's fallback (the largest gap) applies. **LRU512 is predicted to saturate,** because recompute of 4–10K-token histories costs 6–15 s under the Phase B thermal state (level 2). That is a pre-registered expectation, not a reason to change the workload.

**Hashes.** `results/p4d5/frozen.json` holds the gap, the calibration table and SHA-256 hashes of:
- `wl5.py`, `pol5.py`, `sim5.py`, `analyze5.py`, `common5.py`, `fault5.py`;
- `p4d3/analyze_alloc.py` and `p4d4/wl4.py`.

## 12. Amendments

### Amendment 1 (~19:40 EST, after Phase B and two dev smoke runs on seed 80, before any primary run; no gate value changed)

**1. Static-gate gap (§8.2-2).** The text leaves a case undefined: a policy that passes i–iv but fails v (fairness or max wait).
- The analysis code, written before any Phase C data, classifies that case as **CONDITIONAL GO**.
- This amendment records that reading.

**2. Dev smoke observations (seed 80, not evidence).**

| Observation | Detail |
|---|---|
| OFF512 restores | 10 verified restores; 0 silent wrong |
| OFF512 writes | 1.04 GB in 39 requests: 16 offloads, all dirty, at ~65 MB each. The first offload of a session writes a base |
| Live KV vs the 512 MiB budget | reached 530 MB; the residual enforcement after a request admits an estimate error of up to one state's growth |
| Token agreement OFF512 / CAP6 | 21 / 23. Both mismatches follow a CAP6 recompute of the same session (recompute vs incremental numerics, first divergence at decoded token 1); restored states matched their offload fingerprints |

**3. R5 is unchanged.** As a descriptive companion only, the report will also give agreement on requests whose session state was never recomputed in either policy.

**4. B2 reuse sub-step did not run.** The projection stopped B2 at 20 states before it. Hit, recompute and restore costs come from B4 (hit turns) and B7 (restore vs recompute).

### Amendment 2 (~20:00 EST, during seed 81, after its UNB, CAP6 and LRU512 runs; no code or gate changed)

**Observation.** The idle-point live-KV re-check (R3) reported one mismatch in each of CAP6 and LRU512 of seed 81: `s0` at 75.6 s.

**Cause, from the records.**
- Request 8 was a **branch** of `s0`; its parent was not resident, so the policy **recomputed** `s0` at that moment.
- `DeltaStore.recompute` does not increment the state version. So the re-check compared the recomputed parent with the fingerprint taken after `s0`'s incremental request 0, at the same version number.
- A recomputed state is a different computation (Phase B7: recompute ≠ incremental at the bit level). So this is a false alarm of the instrument, not corruption of a live state.
- UNB (no recompute) had 171 / 171 equal re-checks.
- The restore oracle (R1) is unaffected: it fingerprints at offload time.

**Handling.**
- `pol5.py` and `analyze5.py` are hash-frozen and stay unchanged. R3 is evaluated **as coded**, and the frozen recovery decision is reported as computed.
- The report adds a **corrected reading:** re-checks whose state was recomputed after its stored fingerprint (in a branch request) are listed and excluded. That reading is labelled post hoc.

### Amendment 3 (~20:58 EST, after the Phase C analysis, before any Phase E run; no gate changed)

**1. Phase E session order.**
- OFF512 wrote 1.09–1.35 GB per Phase C run, and the fault session wrote 2.55 GB.
- So Phase E (5 GB phase threshold, refusal checked before each session) may not fit all five sessions.
- The sessions are therefore run in order of information value for the KV-scaling question: WL (long context, 2× gap), WB (branches), WA seed 92 (fresh-seed repeat), WU (bursty), WR (realistic chat).
- Sessions refused by the budget are reported as not run. Neither the threshold nor the cumulative budget (25 GB; refusal at 20 GB) is raised.

**2. Phase E pair.** The Phase E pair is UNB and OFF512 (the frozen `best_static`).
