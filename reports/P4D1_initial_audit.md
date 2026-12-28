# P4-D1 initial audit (before the freeze)

This audit was written on 2026-12-23, before any Phase B dev or holdout run and before any Phase C, D or E primary run. Its job is to record what was checked, what changed relative to P4-D0, and what could bias the results. The preregistration is in [docs/P4D1_PROTOCOL.md](../docs/P4D1_PROTOCOL.md).

## 1. Starting point (P4-D0, D16)

| Component | P4-D0 decision | Weakness found in P4-D0 |
|---|---|---|
| Revisit prediction | GO (modest) | The y60 logit reached PR-AUC 0.142, against 0.106 for the age table. The y300 logit fit diverged (\|w\| ≈ 1.6e13). Predicting a label is not the same as being useful to the controller. |
| MLX cache control | GO | Every offload wrote a full snapshot: 56, 112 and 164 MB at 1K, 2K and 4K tokens. |
| Controller | CONDITIONAL GO | PRR/LRU P95 was 0.682. Prediction saved only 4% of writes, 75% of offloads were never restored, and Jain was 0.70 against 0.78. |
| Recovery | GO | — |
| Memory pressure | — | It was a synthetic budget number, not an OS signal. |

## 2. Data provenance

- **conversation** and **toolagent** traces (Mooncake FAST'25): the same files as P4-D0, with SHA-256 `b8cbb061…08b9df` and `48a2db1a…5fa71`. They are gitignored and never committed.
- **arxiv trace** (`FAST25-release/arxiv-trace/mooncake_trace.jsonl`, SHA-256 `b434f181…1fe711`): checked as a possible extra independent workload and **rejected**. It is a near-duplicate of the toolagent trace, with 23,608 requests and the same session structure. Using it would have counted the same workload twice. The downloaded copy was deleted, and the trace is not used.
- **Token content** is synthetic throughout: the P4-C1 word list. No personal data, recordings or AnythingLLM data are used.

## 3. Holdout reuse (disclosed)

- P4-D1 keeps the P4-D0 chronological splits: train [0, 1800) s, dev [1800, 2520) s, holdout [2520, 3600) s.
- The P4-D0 holdout window was already used twice: for P4-D0's prediction evaluation, and for its ablation (holdout devices 37, 22, 28, 38, 58, 18).
- P4-D1 therefore calls its holdout a **reused confirmation window**.
- Mitigations:
  1. Every P4-D1 choice is made on train or dev.
  2. Phase E excludes the six devices that P4-D0's ablation ran.
  3. The reports state that this is not independent new evidence.

## 4. Changes made before the freeze, and why

1. **Proactive eviction removed.**
   - Problem: in P4-D0, the controller evicted low-probability sessions even when it was under budget.
   - Evidence: a train-only smoke of the Phase B simulator on 20 train devices raised missed reuse. At λ = 8, predictive arms missed 213 reuses, against 164 for LRU.
   - Change: P4-D1 sheds only above the budget. No dev or holdout data were used.
2. **Decision label y600.**
   - Problem: P4-D0 predicted y60 and y300, while the retention window is 600 s.
   - Change: P4-D1 predicts the label that the offload decision depends on.
   - A damped Newton logistic (step halving) replaces the divergent fit. On train it converged with max |w| = 2.94.
3. **Cost-aware decision rule.**
   - Change: offload iff p · (t_recompute − t_restore) ≥ θ · λ · GB_to_write, with θ calibrated on dev for each λ.
   - Reason: this makes the predictor's use explicit, instead of relying on a fixed probability threshold.
4. **REACT_R comparator.** Reactive-only with LRU victims and the same verified recovery as the predictive arms. Prediction is compared against this policy, not against a predictive policy with p = 1.
5. **Cache-structure validation** (`experiments/p4d1/cache_probe.py`, dev seeds only). See §5.
6. **COMPACT is the primary incremental format.** A persistence smoke on dev seed 6001, at 1K only, found that uncompacted APPEND restores read about 2× the bytes. The restore after 8 turns took 2.38× FULL's, against 1.49× for COMPACT. The gate thresholds were not changed (protocol §6.4).
7. **Memory signal replaced** before the freeze. See protocol §7.1 and §6 below.
8. **Smoke bug fixed.** A placeholder `psutil` module, used in engine Python, broke `inspect` during the torch import. The placeholder now exists only while the profiler is imported.

## 5. MLX KV-cache structure (validated, not assumed)

**Cache layout.** For gemma-4-E4B, `language_model.make_cache()` returns **24 cache layers**: 20 `RotatingKVCache` (sliding window, max_size 512, keep 0) and 4 `KVCache` (full attention). The remaining 18 of the model's 42 layers share KV and have no cache of their own.

**Semantics** (read in mlx_vlm 0.8.3 `models/cache.py`, then tested):

| Cache type | Update path | Behaviour |
|---|---|---|
| `KVCache` | any | Writes only the new positions, so the state is append-only. |
| `RotatingKVCache` | multi-token | Trims to the newest 511 entries, appends the new ones, leaves the buffer in temporal order (`_idx` = length). |
| `RotatingKVCache` | 1-token (decode) | Overwrites slot `_idx`. Measured: after 3 decode steps from offset 600, L = 512 and `_idx` = 3, so the buffer is **not** in temporal order. |

**Consequence.** Appending K/V tensors naively would be **wrong** for rotating layers after decode. The probe tested this; it did not assume it:

- **Defect found.** A first implementation reordered rotated buffers to temporal order on save. It was semantically equivalent, and 16-token continuations matched. But it gave bit-different downstream K/V in 20–24 layers once decoding resumed, because the attention reduction order differs.
- **Fix.** Save raw physical buffers. Reconstruct each rotating layer from its temporal entry history, using buf = T if `_idx` == L, else T[L−_idx:] ++ T[:L−_idx]. An entry's K/V is written once and never changes.
- **Result after the fix.**
  - All four formats (FULL, CHUNKED, APPEND, COMPACT) are bit-equal on every layer after 7 saves.
  - The saves include decode steps on 4 turns.
  - 16-token continuations are identical.
- **Delta size (probe).** An APPEND delta for a 96-token turn, with or without decode, is 5.5–5.8 MB. A FULL save at about 700–1,300 tokens is 34–46 MB.

**Limits that remain:**

- `keep` > 0 is unsupported (asserted); gemma-4 uses keep = 0.
- Cache types other than these two are saved whole.
- Partial recovery prefills the missing tokens in one multi-token pass. That gives a correct state, but not a bit-identical one when the missing tokens were originally decoded one at a time.

## 6. Measurement capabilities and gaps

| Quantity | Status |
|---|---|
| File bytes written by our stores (fsynced, plus manifest) | Measured |
| Process `diskio_byteswritten` | Measured (where available) |
| Device-level SSD writes (NAND) | Not available without root; write amplification inside the SSD is unknown |
| Process phys_footprint (includes Metal/MLX memory) | Measured |
| KV bytes separate from the footprint | Not available; controller-side state bytes are reported as "resident state" |
| External non-reclaimable use (wired + anonymous − purgeable + compressor − own footprint), pressure level, swap | Measured, via user-level APIs (P3-R1 lean profiler). Calibrated before the freeze: free + inactive did **not** track a 2 GB co-tenant (it rose, because file cache was evicted and the inactive list refilled), while anonymous memory tracked it within 1 MB. See protocol §7.1. |
| GPU utilization, temperature, power | **Not available**, never filled in |
| OS file-cache hits on restore | Not measured; restores may be warm |

## 7. Safety and budgets

- AC power is checked before every engine run.
- All LM Studio models are unloaded during engine runs, and LM Studio is restored afterwards (`qwen/qwen3-vl-8b`, 8192, parallel 4).
- Runs use caffeinate, with cooling gaps between them.
- The co-tenant is ≤ 2,048 MiB, with its own guards plus the harness guard (swap growth > 256 MB, or pressure ≥ 2 for 10 s).
- Write budgets: Phase C 10 GB, Phase D 5 GB, Phase E 40 GB, 60 GB cumulative, and 15 GB per engine run.
- No root. No clearing of system caches.

## 8. Known threats to validity

1. Datacenter traces, synthetic placement of sessions on devices, and synthetic token content.
2. One Mac and one model.
3. A library harness on a virtual clock, not a production server.
4. Small revisit counts and only 6 Phase E devices, so the CIs are wide.
5. Holdout reuse (§3).
6. The co-tenant is incompressible anonymous memory. It is a real OS-level pressure source, but it does not represent every kind of contention.
7. Phase B is a simulation: it uses cost models fitted to P4-D0 measurements, not measured runs.
