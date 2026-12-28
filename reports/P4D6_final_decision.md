# P4-D6 final decision: replicating P4-D4 / P4-D5 on a full-attention model (Qwen3-VL-8B)

**Dates:** 2026-12-25, about 07:40–10:15 EST: about 2 h 35 min of the 6 h allowed. Work stopped when every permitted phase was complete.

**Protocol:** `docs/P4D6_PROTOCOL.md`.
- Pre-registered at `bed77a8` (D22).
- Frozen at `f1db64a`, after Phase A/B and before any primary run.
- Amendment 1 at the freeze. Amendment 2 during Phase C (Phase E pair). Amendment 3 after Phase E, before Phase D (order).
- No gate, threshold or Δ1–Δ12 difference was changed after data.

**Result commits:**
- `8402817`: §5 W1, Phase C and faults.
- `4829f7a`: Phase E and Amendment 3.
- `dfa4504`: Phase D and the final frozen analysis.

**Analysis:** `experiments/p4d6/analyze6.py`, with the SHA-256 hashes checked against `results/p4d6/frozen.json` before each analysis.
- `results/p4d6/analysis_c.json`: Phase C only.
- `results/p4d6/analysis_preD.json`: C, faults and E.
- `results/p4d6/analysis_final.json`: everything, including D.

**Scope.** Every verdict below describes **Qwen3-VL-8B 4-bit, MLX 0.32.5, MacBook Air M5 24 GB**. None is a claim about full-attention models in general (protocol §7.1).

## 1. Frozen gates

| Gate | Decision | Basis |
|---|---|---|
| **A1:** allocator bound transfers (§5, W1) | **NO-GO** as coded | Default stopped in 3/3 seeds at 15–38 s with **no co-tenant** and 3.0–3.6 GB of idle allocator cache. C512 bounded the cache to about 513 MB (E1a, E1b pass) and ran 1.6–4× longer. It was still stopped in 3/3 seeds by the Δ5 projection under 1.5–2 GiB co-tenants, with 0.58–0.90 GB of live KV. No run reached the 4,096 MiB guard |
| **KV scaling** | **CONDITIONAL GO** | Primary (seeds 111–113): K-a and K-b hold, because UNB stopped 3/3 with 1.43–2.44 GB of live KV. K-c fails, because no bounded policy survived. Phase E WR (seed 121) meets the unchanged Phase E clause: UNB was stopped at 255 s with 1.74 GB of KV in 10 states, while OFF512 served 21/21 with no trip and the margin met |
| **Static KV management** | **NO-GO** | Every policy fails (i) 0 trips and (iii) all served in Phase C. (iv) 0 silent wrong holds for all. No best static policy |
| **Offload vs recompute (2b)** | **Fails on writes only** | OFF512 vs LRU512, 33 matched requests:<br>• P95 TTFT 0.47 [0.32, 0.76] ✓<br>• miss TTFT 0.35× ✓<br>• restores verified ✓<br>• writes 3.66 GB per run (> 3 GB) ✗ |
| **Phase D entry** (N1 ∧ N2) | **Entered**, after Phase E (Amendment 3) | N1 became true through KV scaling CONDITIONAL GO. N2 is true because no static policy passes |
| **Adaptive necessity** (D2R vs BEST = OFF512) | **NO-GO** | D2R projected-tripped in 3/3 seeds, at 25–70 s, serving 3–7 of 24–27 requests. Every stop came **before any co-tenant memory was held**. The frozen P4-D2 detector was never ON (0 s) before the stop, so D2R behaved as UNB. OFF512 completed seed 114 (26/26, 17 verified restores) and was stopped in seeds 115 and 116 at the co-tenant block. P95 ratio not estimable (matched n = 16) |
| **Recovery** | **GO** | R1–R5 all hold:<br>• 22 Phase C and 34 Phase D restores, fingerprint-equal, 0 silent wrong;<br>• 18/18 injected faults detected and recovered;<br>• the verification-off control gave 3/3 silent wrong KV (1 with changed tokens);<br>• weights intact;<br>• token agreement 1.0.<br>The Δ7 version bump removed P4-D5's R3 instrument defect |
| **Overall continuation** | **INCONCLUSIVE** as coded | Adaptive NO-GO with static NO-GO falls outside the §8.6 NO-GO branch, which needs static GO or CONDITIONAL GO |

### 1.1 Replication verdicts (§7.1, derived mechanically by the frozen code)

| Paper claim | Coded verdict | Reading (mine; not a gate) |
|---|---|---|
| C1/C2 allocator bound | **reverses** (A1 NO-GO) | **Not tested in the P4-D4 sense.** The A1 NO-GO comes from Δ5, which stops a run once free memory falls below about 5.97 GB plus the predicted growth. Applied post hoc to P4-D4's gemma W1 records, the same rule stops gemma's C512 in 3/3 seeds. The part that *was* tested replicates: the default cache grows to multiple GB with no co-tenant, and the limit bounds it |
| C4 KV not material under the bound | **reverses** (KV scaling CONDITIONAL GO) | **A genuine reversal.** On Qwen, live KV reached 1.4–2.6 GB with 3–5 states. In 5 of the 9 unbounded runs in Phases C and D (UNB and CAP6 in seed 111; D2R in seeds 114–116) it stopped the run on its own, with no co-tenant memory held |
| C5 offload beats recompute | **partial** (fails only on writes) | The latency and correctness parts replicate (P95 0.47; restore 21–29× faster than recompute). The write cost grows with per-token KV: 3.7 GB per ≤ 3 min run in Phase C, and up to 6.0 GB in Phase D |
| C6 verification necessary and sufficient | **replicates** | Same result as gemma, on a model with 9× larger states |
| C3 static is enough | **replicates** (Phase D run, D2R NO-GO) | **Only in the narrow sense that the reactive controller tested did not beat static.** Static was *not* enough on Qwen either: no static policy passed (i)–(iv). D2R failed for a structural reason: a system-pressure detector cannot see self-inflicted KV growth, just as P4-D3 found for allocator growth. That is not evidence that *no* adaptive controller could help |

## 2. What P4-D6 shows

1. **The allocator finding transfers qualitatively.** Qwen's default MLX cache grew to 3.0–3.6 GB within 15–38 s with no co-tenant, and `set_cache_limit(512 MiB)` held it at about 513 MB.
2. **KV is material on Qwen.**
   - Per-token KV was measured at **36 MiB + 144 KiB/token**, exactly the config prediction and 9× gemma's.
   - Phase B stopped at 8 × 2K or 1 × 8K resident states, against gemma's 20 × 2K.
   - Unbounded policies were stopped by KV growth alone.
   - Bounding KV (LRU512, OFF512, OFF-H) roughly doubled survival time.
3. **On this model and device, the remaining limit is the fixed footprint, not KV management.** 5.5 GB of weights plus a 1.36 GB prefill reserve leave no room for a 1.5–2 GiB co-tenant within the pre-registered 4,608 MiB margin, whatever the KV policy. Bounded policies were stopped 30–600 MB short of the margin even for requests that added no KV.
4. **Verified offload is still the right static mechanism, at a higher write cost.** It is faster than recompute, it was never silently wrong, and it was the only policy that ever completed a WA or WR run (Phase D seed 114, Phase E WR). Its writes scale with the state size: 1.8–6.0 GB per run.
5. **The reactive controller failed for a predictable reason.** D2R uses an OS-pressure detector and stays unbounded until that detector fires. Under the projection rule, Qwen's KV growth ends the run before the OS reports pressure. This is the D19 mechanism (signals do not see self-inflicted growth), now shown for KV.

## 3. Model-specific results versus cross-model evidence

| Holds on both gemma-4-E4B and Qwen3-VL-8B (cross-model, same Mac and runtime) | Qwen-specific | gemma-specific (does not transfer) |
|---|---|---|
| The default allocator cache grows to multiple GB without a co-tenant, and a static limit bounds it to about the limit plus one buffer | KV material (≥ 1 GiB) at realistic session counts; KV growth alone ends unbounded runs | KV never material (≤ 0.99 GB at every minimum) |
| Verified restore is faster than recompute (gemma 65–230×, Qwen 21–29×) and bit-identical | OFF512 writes > 3 GB per run | Static OFF512 passes (i)–(v) |
| Verification is necessary (unverified control: silent wrong on both) and sufficient (0 silent wrong under verification) | No static policy passes; the fixed footprint plus prefill reserve leaves no room for 2 GiB co-tenants under Δ5 | "Static is enough" in the absolute sense |
| The reactive OS-signal controllers tested do not help (gemma: D17–D19; Qwen: D2R NO-GO) | | |
| Recompute-based bounding is slower than offload (P95 0.20 gemma, 0.47 Qwen) | | |

The **allocator-survival claim (C2: 0 trips under ≤ 2 GiB co-tenants)** is cross-model *untested*, not refuted. P4-D6 measured survival with the stricter Δ5 rule. Under Δ5, gemma's own C512 runs would also fail.

## 4. Coverage

| Phase | Runs | Report |
|---|---|---|
| A audit | 2 engine sessions (1 failed at cache creation, fixed per Amendment 1) | `P4D6_initial_audit.md` |
| B scaling | 1 session (B1–B7, all stopped by the projection) | `P4D6_scaling.md` |
| §5 W1 | seeds 101–103 × default, C512 | `P4D6_allocator_transfer.md` |
| C static | seeds 111–113 × UNB, CAP6, LRU512, OFF512, OFF-H (15 runs), plus dev smokes | `P4D6_static_baselines.md` |
| Faults | 1 session (5 damage kinds × 3, plus 3 controls) | this report, §1 |
| E reduced | WR seed 121, WA seed 122 × UNB, OFF512 | this report, §1 |
| D | seeds 114–116 × D2R, OFF512 | this report, §1 |

**Not run, and not authorized:**
- MINPA or any other controller;
- detector retraining;
- cross-device runs;
- Phase E workloads WL, WB and WU (Δ10).

## 5. Safety and SSD writes

**Run conditions:**
- AC power throughout; lid open; `caffeinate -i -s`; C512 set before every load (readback 536,870,912 B).
- No root, no global cache flush.

**Guard and stops:**
- **0 guard trips** in any run. Every run that ended early ended by the Δ5 projection, which refuses a request *before* it could breach the guard.
- Minimum headroom was 4,720 MB in Phase C and D, and ≥ 5,342 MB in W1.
- **Swap growth was 0 in every run.** System swap stayed at 2,677 MB from the first session to the last (reference 2,701 MB).
- Pressure level 1; thermal level ≤ 2. No session stops and no wrapper refusals.

**SSD writes** (IOKit device bytes, every session including the failed audit and smokes; `results/p4d6/write_ledger.jsonl`):

| Phase | Sessions | Device GB | Refusal threshold (GB) |
|---|---|---|---|
| A | 2 | 0.39 | 3 |
| B | 1 | 1.13 | 8 |
| §5 W1 | 4 | 0.28 | 3 |
| C (including 4.3 GB of dev smokes) | 4 | 22.95 | 45 |
| Faults | 1 | 5.08 | 8 |
| E | 2 | 5.97 | 10 |
| D | 3 | **16.24** | 15 |
| **Total** | **17** | **52.05** | budget 90, refusal at 80 |

- **Phase D threshold overrun.** Phase D ended **1.24 GB over its 15 GB threshold**. The threshold is a refusal check made before each session, as in P4-D5 Amendment 3. The last D session started at 11.68 GB and wrote 4.56 GB. This is disclosed, not reinterpreted.
- **Cumulative total:** 52.05 GB, far below the 80 GB refusal line and the 90 GB hard limit. The in-session hard write cap never triggered.
- **Store bytes:** 50.3 GB in total, all in experiment-owned files, all deleted.

**Cleanup and end state (10:13 EST):**
- No experiment process and no P4-D6 work directory remains.
- LM Studio serves qwen/qwen3-vl-8b at context 8192, parallel 4, idle. A health prompt returned "OK" (finish reason stop).
- The repository is committed locally; nothing is pushed.

## 6. Negative findings and limitations
1. **The Δ5 confound.** The request-level projection was added for safety on a larger-KV model. It is stricter than the P4-D4 guard by about 1.4 GB, and it decides A1, the static gate and K-c. It was recorded before primary data (Amendment 1) and not changed (user instruction 5). Consequence: P4-D6 cannot say whether C512 *survives* on Qwen under the P4-D4 criterion. It can only say that the cache is bounded.
2. **Three seeds and short runs.** Most runs stopped within 1–3 minutes, so matched comparisons against UNB were not estimable (n = 16–18).
3. **Overall INCONCLUSIVE.** The frozen continuation rule does not cover static NO-GO with adaptive NO-GO.
4. **Disclosures:** the Phase D write overrun (§5) and the failed first audit session (Amendment 1).
5. **Same Mac, same runtime.** P4-D6 adds a second model, not a second device or runtime.
