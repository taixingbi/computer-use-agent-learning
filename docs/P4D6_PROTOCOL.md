# P4-D6 protocol: replication of P4-D4 / P4-D5 on a full-attention model (Qwen3-VL-8B)

**Status:**
- Pre-registered 2026-12-25 (~03:00 EST), under D22, **before any P4-D6 measurement**.
- No Qwen3-VL-8B memory, KV or latency data from this harness exists yet.
- The only model facts used here come from the model's `config.json`. They are computed, not measured (§1.1).
- The gates in §7 are frozen from this commit.
- A freeze record (§10) is committed after Phase A/B and before the first primary run.
- Amendments go in §12 with their timing.

**Purpose.** Paper A (`reports/PAPER_READINESS.md`) rests on P4-D3 → P4-D5, which used one model, gemma-4-E4B. Its KV is unusually small: 24 of 42 layers own KV, 20 of them with a 512-token window, giving 16 KiB per token. P4-D6 asks which of the paper's claims transfer to a model whose KV grows about 9× faster per token:
- C1/C2: the allocator bound;
- C4: KV is not material;
- C5: offload beats recompute;
- C6: verification is necessary;
- C3: static is enough.

A reversal is a legitimate, publishable outcome. Nothing in this protocol may be tuned to avoid one.

**Basis.** Everything not changed below is as in `docs/P4D4_PROTOCOL.md` (for §5) and `docs/P4D5_PROTOCOL.md` (everything else), including its Amendments 1–3. The changes are listed in §2, each with its reason.

## 1. Fixed setting

| Item | Value |
|---|---|
| Machine | MacBook Air M5 (fanless), 24 GB unified memory, AC power required |
| Runtime | LM Studio engine Python, MLX 0.32.5, mlx_vlm `qwen3_vl` (installed copy; not modified) |
| Model | `lmstudio-community/Qwen3-VL-8B-Instruct-MLX-4bit` (5.4 GB on disk), text path only, loaded once per engine session; model files read only |
| Allocator | `mx.set_cache_limit(512 MiB)` before load (P4-D6 C and E); default and C512 in §5 |
| Content | synthetic token text (P4-C1 `offload_cost.text`), as in P4-D5 |

### 1.1 Expectations from the config (computed, not measured; stated so that the outcome can be compared with them)
- **Per-token KV.** The text config has 36 layers, 8 KV heads, head dim 128, no sliding window. In bf16 that is **144 KiB per token per state** (P4-D5 measured 16 KiB on gemma).
- **Per-state size.** One 8K-token state ≈ 1.1 GiB.
- **WA at its limit.** Up to 8 open sessions × up to 10,240 tokens ≈ 11 GiB of live KV.
- **Prediction (pre-registered).** In WA, UNB reaches ≥ 1 GiB of live KV and trips or misses the margin, so KV scaling becomes GO or CONDITIONAL GO. Recomputes are about 2× slower than on gemma, so LRU512 saturates again. OFF512 writes more than 3 GB per run. The prediction is recorded so it can be wrong. It does not enter any gate.

## 2. Differences from P4-D4 / P4-D5

| # | Item | P4-D5 | P4-D6 | Reason |
|---|---|---|---|---|
| Δ1 | Model | gemma-4-E4B | Qwen3-VL-8B (§1) | the purpose |
| Δ2 | KV estimator `kv_mb_est(L)` used by policies, projection and simulation | 20 MiB + 16 KiB/token (gemma Phase A) | fitted in Phase A by the frozen rule in §3: least squares a + b·L over L ∈ {512, 1K, 2K, 4K} after the first decoded token, rounded *up* to whole KiB and MiB | model-specific; fixed before any Phase B/C data |
| Δ3 | Budget arm | OFF512 only | OFF512 (unchanged, the D21 configuration) **plus OFF-H**, a budget from the P4-D5 §7 headroom arithmetic made explicit:<br>B_H = max(512, 256·⌊(H₀ − T₂ₖ − 512 − 2048 − 4096) / 256⌋) MiB<br>H₀ = headroom after load; T₂ₖ = 2K-chunk prefill transient, both from Phase A. OFF-H runs only if B_H > 512 | OFF512 tests whether D21's numbers transfer. OFF-H tests whether D21's *rule* transfers. On gemma the rule gives 512 |
| Δ4 | Gap grid (§6.3) | {2, 2.5, 3, 3.5, 4, 5, 6} s, fallback 6 | {2, 2.5, 3, 3.5, 4, 5, 6, 8, 10, 12} s, fallback 12; same ≤ 0.75 rule | an 8B model is slower; a collapsing queue is not a valid baseline |
| Δ5 | Request-level safety projection (Phase C, E, §5) | guard only | before each request: if headroom − (predicted KV growth + T₂ₖ) < 4,096 + 512 MiB, the request is not run and the run ends as a **projected trip**. It counts as a trip in every gate, and is reported as a separate sub-type | a single Qwen admission can add > 0.5 GB of KV plus the transient between guard samples. P4-D3 saw swap onset near 3.1 GB of headroom |
| Δ6 | Fault session (§9) | 3K tokens + 2 deltas | 1,024 tokens + 2 deltas of 256 | the SSD-write budget (the state is about 9× larger per token) |
| Δ7 | `DeltaStore.recompute` | version not bumped (P4-D5 Amendment 2 defect) | bumps the state version; unit test added before the freeze | fixes the known R3 instrument defect. R3 is then read as coded, with no post-hoc correction |
| Δ8 | Session warm-up | 120 s | 120 s **plus** a discarded 120 s UNB replay of dev seed 100 at the start of each engine session | the first run in each session was slow in P4-D5 even after warm-up. The discarded replay is never analysed |
| Δ9 | Seeds | 80; 81–83; 84–86; 91–92 | dev 100; §5 runs 101–103; Phase C 111–113; Phase D 114–116; Phase E 121 (WR), 122 (WA repeat) | fresh seeds |
| Δ10 | Phase E | WL, WB, WA92, WU, WR | **WR and WA122 only** (UNB + best static) | budget. WR is the realistic case and WA122 is a fresh-seed repeat. WL at 144 KiB/token would exceed the projection at once |
| Δ11 | Batched concurrency (Phase B6) | measured | measured if `qwen3_vl` accepts batched rows with the existing helpers; otherwise "not run" | descriptive only |
| Δ12 | Write budget (§8) | 25 GB | 90 GB (below) | states about 9× larger |

Unchanged:
- the memory quantities (P4-D5 §3);
- workloads WA and WR;
- the co-tenant schedule;
- the static policies UNB, CAP6, LRU512, OFF512;
- the matched-request statistics;
- the guard thresholds;
- the correctness checks.

## 3. Phase A: audit (before any other phase)
`experiments/p4d6/audit6.py`, one engine session. The procedure is that of P4-D5 Phase A, on Qwen:
1. limit set before load and read back;
2. cache-object types per layer and KV dtype/heads;
3. KV bytes per state at L ∈ {512, 1K, 2K, 4K} after the first decoded token → the Δ2 fit;
4. fork and copy-on-write;
5. batched rows (B = 2);
6. `DeltaStore` round trip at 2K: fingerprint equal, continuation equal to recompute;
7. prefill transient T₂ₖ at a 2,048 chunk;
8. weights active memory and H₀ → B_H.

**Stop rules:**
- If `DeltaStore` cannot round-trip Qwen's caches bit-exactly, a fix is allowed only before the freeze, with a unit test, and recorded. If it cannot be fixed, the OFF arms are not run, static management is INCONCLUSIVE, and the report says so.
- If the model does not load on the text path, P4-D6 stops and is reported as not run.

## 4. Phase B: scaling (descriptive)
P4-D5 §5 segments B1–B7 with the Δ2 estimator, under the same growth projection (headroom − predicted growth − 1,800 MB ≥ 5,120 MB). Steps the projection refuses are recorded as "not safe → not run". The expected outcome is that B2/B3 stop at far fewer states than on gemma.

## 5. Allocator-bound transfer check (P4-D4 W1)
- **What runs:** the P4-D4 harness (`experiments/p4d4/limit.py`) with the model swapped and nothing else changed. W1 is the P4-D3 frozen workload: lengths 512–1,152 in steps of 64, gap 1.9 s, retire 2,048, ≤ 6 resident sessions. It runs with the P4-D4 co-tenant schedule.
- **Configurations:** default allocator and C512, seeds 101–103, order alternated by seed (101: default first; 102: C512 first; 103: default first). The Δ5 projection applies.
- **Gate A1** (claims C1/C2 transfer):

| Outcome | Condition |
|---|---|
| **GO** | default trips (or misses the 4,608 MiB margin) in ≥ 2/3 seeds **and** C512 has 0 trips in 3/3 with its cache ≤ 512 MiB plus one buffer (P4-D4 E1a/E1b) |
| **CONDITIONAL GO** | C512 has 0 trips in 3/3, but default trips in only 1/3 |
| **NO-GO** | C512 trips in any seed with its cache bounded: the remaining risk is then not the allocator. Also reported as such if the trip occurs with live KV ≥ 1 GiB |
| **INCONCLUSIVE** | fewer than 2 seeds complete |

A1 also reports the live KV and the cache at each run's minimum headroom, so that an allocator trip and a KV trip can be told apart.

## 6. Phase C: static baselines (primary), Phase D (conditional), Phase E (reduced)
- **Phase C:** seeds 111–113 × {UNB, CAP6, LRU512, OFF512, and OFF-H if run}, WA, with the Δ4 gap. Order is a cyclic Latin square over the policies present, starting at a different policy for each seed.
- **Phase D** is entered only by the unchanged P4-D5 §8.3 rule (N1 ∧ N2). Only **D2R** may run: the existing P4-D2 reactive policy, frozen detector, not retrained. MINPA and any other new controller are not built (D21, D22). Seeds 114–116; D2R against BEST.
- **Phase E:** WR (seed 121) and WA (seed 122), UNB and the best static policy, with the same gap.

## 7. Gates (frozen)

The P4-D5 §8.2–8.6 gates apply **unchanged**, including the Amendment 1 reading of the static gate:
- K-a / K-b / K-c (KV scaling): 4,608 MiB margin, 1,024 MiB of live KV, ≥ 2 of 3 seeds;
- static (i)–(vi) and the best-policy rule. OFF-H is a candidate like the others;
- offload vs recompute (2b): OFF512 against LRU512;
- N1 / N2 and the Phase D benefit gate (D2R only);
- R1–R5 recovery;
- the overall continuation rule.

Plus gate A1 (§5).

### 7.1 Replication verdicts for paper A (derived mechanically from the gates)

| Paper claim | Replicates | Reverses | Otherwise |
|---|---|---|---|
| C1/C2 allocator bound | A1 GO | A1 NO-GO | partial (A1 CONDITIONAL GO) or INCONCLUSIVE |
| C4 KV not material under the bound | KV scaling NO-GO | KV scaling GO or CONDITIONAL GO | INCONCLUSIVE |
| C5 offload beats recompute | 2b holds | 2b fails on P95 (upper CI ≥ 1.00) | partial: 2b fails only on the write criterion |
| C6 verification necessary and sufficient | R1 and R2 hold, and the positive control shows damage | any silent wrong under verification | INCONCLUSIVE if OFF arms are not run |
| C3 static is enough | Phase D skipped with static GO/CONDITIONAL GO, **or** Phase D run and D2R NO-GO | Phase D run and D2R GO or CONDITIONAL GO | INCONCLUSIVE (Phase D required but refused by budget, or no static policy passes i–iv) |

These verdicts describe **Qwen3-VL-8B on this Mac**. They are not a claim about full-attention models in general.

## 8. Safety
P4-D5 §9 applies unchanged, together with Δ5:
- AC power; lid open; `caffeinate -i -s`;
- LM Studio models unloaded during engine runs and restored after. qwen/qwen3-vl-8b is the user's normal model, so it is unloaded from LM Studio before each engine session and reloaded after;
- no root; no global cache flush; only our own files' pages dropped;
- the guard: headroom < 4,096 MiB, swap growth ≥ 64 MiB, pressure ≥ 2 for > 5 s, or critical;
- session stops: swap ≥ 256 MiB, thermal level ≥ 3;
- wrapper refusals: swap > 768 MB above a new reference recorded at P4-D6 start, or a thermal limit;
- SIGTERM escalation; experiment-owned processes and work directories verified gone.

**SSD writes** (IOKit device bytes, all processes, every run including audit, smoke, failed and discarded runs; ledger `results/p4d6/write_ledger.jsonl`):

| Scope | Refusal threshold (checked before each session) |
|---|---|
| A | 3 GB |
| B | 8 GB |
| §5 | 3 GB |
| C | 45 GB |
| Faults | 8 GB |
| D | 15 GB |
| E | 10 GB |
| **Cumulative** | budget 90 GB; new sessions refused at ≥ 80 GB |

- **Order:** A, B, §5, C, faults, then D (if entered), then E. A phase refused by the budget is reported as not run, with its dependent verdicts INCONCLUSIVE. No threshold is raised after data.
- **For scale:** earlier phases wrote 61 GB (P4-D1) and 93 GB of engine writes (P4-C1-V).

**End state:** LM Studio restored to qwen/qwen3-vl-8b, context 8192, parallel 4, idle, with a short successful inference.

## 9. Correctness and recovery
P4-D5 §10, with Δ6 (fault session size) and Δ7 (version bump). The five damage kinds × 3 repetitions plus the verification-off positive control are unchanged.

## 10. Implementation and freeze
- **Code:**
  - `experiments/p4d6/` reuses the P4-D5 modules, with the model path and `kv_mb_est` passed as parameters, not edited in place;
  - the P4-D5 files stay hash-identical, because their frozen hashes back D21;
  - the Δ7 fix goes into a subclass in `p4d6`, not into `p4d1/kvdelta.py`;
  - unit tests are added.
- **Freeze record** `results/p4d6/frozen.json`, committed after Phases A and B and before the first §5 or Phase C run. It holds:
  - the Δ2 fit;
  - T₂ₖ, H₀ and B_H, and whether OFF-H runs;
  - the calibrated gap and its utilisation table;
  - SHA-256 of every P4-D6 module and of the reused P4-D5 / P4-D4 / P4-D3 modules.

  The hashes are re-verified before every analysis.

## 11. Deliverables
- **Reports:** `reports/P4D6_initial_audit.md`, `P4D6_scaling.md`, `P4D6_allocator_transfer.md`, `P4D6_static_baselines.md`, `P4D6_final_decision.md` (with the §7.1 table).
- **Docs:** D23; updates to `reports/PAPER_READINESS.md` and `docs/DEVICE_ADAPTIVE_KV_TIERING.md`.
- **Process:** local commits, no push.

## 12. Amendments

### Amendment 1 (2026-12-25 ~08:20 EST, at the freeze: after Phase A, Phase B and dev-seed-100 smokes, before any section 5, Phase C, D, E or fault run; no gate, threshold or protocol change Δ1–Δ12 altered)

**1. Implementation fix (before any Qwen data).**
- The first audit attempt stopped at its first cache creation: Qwen3-VL's `LanguageModel` has no `make_cache()`. It wrote 25 MB, which is in the ledger.
- mlx_vlm's own `make_prompt_cache()` then builds one plain `KVCache` per layer. `env6.add_make_cache()` attaches exactly that default to the class. Nothing else changed.

**2. Phase A results** (`results/p4d6/audit/audit.json`) and the frozen parameters (`results/p4d6/model_params.json`, by the D2/D3 rules):

| Item | Value |
|---|---|
| Cache | 36 `KVCache` objects (every layer), bf16, 8 KV heads × 128 |
| KV per state | 72 / 144 / 288 / 576 MB at 512 / 1K / 2K / 4K tokens. Fit: **36 MiB + 144 KiB per token** (the config prediction, measured) |
| Weights (active) | 5,494 MB |
| H₀ | 9,239 MB |
| T₂ₖ | 1,362 MB |
| B_H | **1,024 MiB**, so **OFF-H runs** |
| Limit | read back 536,870,912 B before and after load |
| Correctness | full and delta round trips bit-exact; continuation equal to recompute; the D7 version bump works on the real store; branch copies on first write; weights unchanged |
| Batched rows | B = 2 runs (Δ11: B6 measured). One 2K row diverges at decoded token 1 (numerics, as on gemma) |

**3. Phase B** (`results/p4d6/scale/scale.json`). Every segment was stopped by the growth projection:
- B1 at 8K (states to 4K run);
- B2 at 8 resident 2K states, 2.6 GB of KV (gemma: 20);
- B3 at 1 resident 8K state;
- B4 to 10K tokens;
- B5 at 2 branches;
- B6 at B = 8;
- B7 at 8K.

Restore against recompute at 1K / 2K / 4K: warm 0.06 / 0.12 / 0.23 s and cold 0.07 / 0.14 / 0.28 s, against 1.5 / 3.0 / 6.6 s for recompute (about 21–29×). Fingerprints were equal.

**4. Gap** (§6.3 with Δ4, dev seed 100). No gap in the grid keeps every policy at or below 0.75, so the fallback **gap = 12.0 s** applies. Predicted utilisation at 12 s: UNB 0.38, CAP6 0.63, OFF512 0.43, OFF-H 0.42, **LRU512 0.84** (predicted to saturate, as in P4-D5). Phase C policy list: UNB, CAP6, LRU512, OFF512, OFFH.

**5. Analysis readings fixed now** (`experiments/p4d6/analyze6.py`, before any primary data):
- Gate A1 outcomes not covered by the §5 table are **INCONCLUSIVE**: no default trip in any seed, or a C512 trip with its cache not bounded.
- A run ended by the SSD-write hard cap is not a safety event. It is removed and reported as incomplete.
- A Phase D with fewer than 3 complete seeds is **INCONCLUSIVE** (§8: a budget-refused phase gives INCONCLUSIVE dependent verdicts).
- If Phase D is entered with no static policy passing i–v, BEST = OFF512 (the D21 configuration).
- D2R detector: calibrated on the first 8 samples of each run (warm segment, no co-tenant). The budget is applied at request boundaries; while ON, sheds also happen at idle ticks.

**6. Dev smokes (seed 100, smoke schedule; not evidence).**
- **Policies:** UNB, OFF512, OFF-H and D2R each served 5/5, with 0 silent wrong and every idle re-check equal. D2R's detector turned ON during the co-tenant block (budget 512 MiB at 41.6 s) and OFF after it.
- **Writes:** OFF512 wrote 1.57 GB in 5 requests (each Qwen state is 0.3–0.6 GB).
- **W1 smoke:** the default configuration ended at 29 s by a **projected trip with no co-tenant**, with 3.2 GB of allocator cache. C512 ended at 38 s by a **projected trip** under the 1.5 GB co-tenant: cache 508 MB, free memory (headroom) 5,729 MB.
- **Known property of Δ5, recorded before any primary data:** Δ5 reserves the full T₂ₖ (1,362 MB) before every request, including 96-token turns. Its effective stop line (headroom < 5,970 MB + growth) is therefore stricter than the 4,096 MiB guard that P4-D4 used on gemma. P4-D4's gemma C512 runs had minimum free memory of 4.7–5.4 GB in W1, which this rule would also have stopped.
- **Handling:** Δ5 is unchanged (user instruction: no request predicted to breach the guard is run). Every report separates projected trips from guard trips. A post-hoc, labelled check will apply the same projection rule to the P4-D4 gemma W1 records, so that A1 can be read across models.

### Amendment 2 (2026-12-25 ~09:05 EST, during Phase C seed 113, after seeds 111–112 were seen; before any Phase E or fault run; no gate changed)
- **Observed (seeds 111–112, descriptive):** every Phase C policy ended with a **projected trip** (Δ5) at the first 1.5–2 GiB co-tenant block, 40–101 s into the run. This includes LRU512 and OFF512 with predicted growth 0–256 MB. None was a guard trip; swap growth 0; pressure 1. With a co-tenant held, headroom was 4.9–6.2 GB, against the rule's stop line of 4,608 + 1,362 MB + growth. This is the property recorded in Amendment 1 item 6.
- **Phase E pair when no static policy passes i–v:** UNB and **OFF512** (the D21 configuration). This is the same default that Amendment 1 item 5 set for BEST in Phase D, stated here because the static gate may find no passing policy. If a policy does pass i–v, the frozen best-static rule applies unchanged.
- Δ5, the gates and the Phase E workloads are unchanged.

### Amendment 3 (2026-12-25 ~09:45 EST, after Phase E, before any Phase D run; no gate changed)
- **What happened:** the frozen analysis on Phases C + E gives KV scaling = **CONDITIONAL GO**. This is through the unchanged P4-D5 Phase E clause: in WR (seed 121), K-a held (UNB projected trip at 255 s), K-b held (live KV at that point ≥ 1 GiB), and K-c held (OFF512 served 21/21 with no trip and the margin met). N1 is therefore true. N2 was already true (no static policy passes i–v). So the frozen Phase D entry rule (N1 ∧ N2) holds.
- **Order:** §8 lists D before E, but D's entry condition only became true through E. Phase D therefore runs now, after E, under the unchanged rule: seeds 114–116, D2R against BEST = OFF512 (Amendment 1 item 5), WA, gap 12.0 s, write thresholds unchanged.
- **Expectation, stated before running:** D2R is unbounded until its detector fires on a co-tenant, so under Δ5 it may stop as early as UNB.
