# P4-D4 Phase E: matched primary evaluation (frozen gates)

**Runs:**
- seeds 71, 72 and 73 (fresh, unseen before the freeze `b5c1dc5`), one engine session each, 14:27–16:55 EST;
- W1 (the P4-D3 workload) and W2r2 (the lower-intensity matched workload selected by the frozen rule in Phase C), for each of default, C256, C512, C1024 and C2048.

**Order balancing:**

| Workload | Seed 71 | Seed 72 | Seed 73 |
|---|---|---|---|
| W1 (rotated by seed mod 5) | C256, C512, C1024, C2048, default | C512, C1024, C2048, default, C256 | C1024, C2048, default, C256, C512 |
| W2r2 (Amendment 1; default at positions 0 / 2 / 4) | default, C256, C512, C1024, C2048 | C1024, C2048, default, C256, C512 | C256, C512, C1024, C2048, default |

**Analysis:** `experiments/p4d4/analyze_limit.py` exactly as frozen (SHA-256 verified) → `results/p4d4/primary/analysis.json`.
- Statistics are a paired block bootstrap over matched requests (30 s blocks, 2,000 resamples, seed 4242, 95% intervals), pooled over seeds.
- Every comparison is a fixed limit against the default.

## 1. Gate results

| Gate | C256 | C512 | C1024 | C2048 |
|---|---|---|---|---|
| **M1** survival (W1 trips Cx vs default) | 0 vs 3 → pass | 0 vs 3 → pass | 0 vs 3 → pass | 3 vs 3 → **fail** |
| **M2** swap ≤ 32 MiB, warn ≤ 5 s (all 6 runs) | pass (≤ 0 MB, 0 s) | pass | pass | pass |
| **M3** margin: W1 min headroom ≥ 4,608 MiB | 5,632 / **4,540** / 4,809 → **fail** | 5,355 / 5,210 / 4,714 → pass | **4,422 / 4,427** / 4,639 → **fail** | 3,814 / 4,012 / 3,949 → **fail** |
| M3: W2 min headroom ≥ default − 256 | 6,132 / 5,321 / 5,346 vs 5,521 / 4,742 / 4,637 → pass | 5,955 / 5,313 / 5,692 → pass | 5,202 / 4,970 / 4,876 → pass | 5,040 / 4,737 / 4,630 → pass |
| **L1** W2 P95 TTFT ratio ≤ 1.10, CI upper ≤ 1.20 | 1.022 [0.934, 1.062] pass | 1.014 [0.897, 1.069] pass | 1.009 [0.923, 1.048] pass | 1.001 [0.922, 1.066] pass |
| **L2** W2 co-tenant-block P95 ≤ 1.10, CI upper ≤ 1.25 | 0.998 [0.919, 1.029] pass | 0.978 [0.853, 1.076] pass | 1.026 [0.912, 1.080] pass | 0.991 [0.902, 1.073] pass |
| **T1** W2 throughput ≥ 0.95, CI lower ≥ 0.90 | 1.003 [0.997, 1.008] pass | 1.011 [1.004, 1.017] pass | 0.995 [0.988, 1.001] pass | 0.996 [0.989, 1.002] pass |
| L3 (secondary) W2 P50 TTFT | 0.939 [0.894, 0.991] pass | 0.958 [0.936, 1.001] pass | 1.001 [0.944, 1.045] pass | 1.002 [0.960, 1.062] pass |
| E1a / E1b (Phases B, C, E) | pass / pass (max read 1,214; share ≥ 0.999) | pass / pass (1,495; ≥ 0.999) | pass / pass (2,008; 1.00) | pass / pass (3,026; 1.00) |
| K correctness | pass | pass | pass | pass |

- **Sample sizes:** n = 281 matched W2r2 requests per comparison (85 + 96 + 100), of which 196 were in co-tenant blocks.
- **L2 seeds:** all 3 qualify; the default completed every W2r2 run.

**Selection (frozen §8.5):**
- the candidates pass E1a, M1, M2, M3, L1, T1 and K: **{C512}**;
- C512 also passes L2;
- **recommended limit: C512 (512 MiB).**

## 2. Decisions (frozen §8.6, as computed by the frozen code)

| Component | Decision | Basis |
|---|---|---|
| 1. Fixed-limit enforcement | **GO** | E1a and E1b for all four limits in Phases B, C and E |
| 2. Memory stability | **GO** | C512 passes M1–M3 (3 valid seeds) |
| 3. Latency and throughput | **GO** | C512 passes L1, L2 and T1 |
| 4. Correctness | **GO** | K1–K5 hold; restores exercised (96 in Phase B) |
| 5. Overall P4-D4 | **GO** | Recommended limit C512; components 1–4 GO |

## 3. How robust is the selection? (interpretation, not a gate change)

- **The stability evidence is strong for the family ≤ 1 GiB:**
  - 0 of 12 Phase C/E W1 runs tripped, against 4 of 4 for the default;
  - no swap growth anywhere;
  - identical co-tenant exposure.
- **The choice among C256, C512 and C1024 rests on the M3 margin, and that margin is partly background noise:**
  - C256 missed it once, by 68 MB, in seed 72. In the same seed C512 had 670 MB more headroom, although C256's cache is 256 MB smaller. That is other processes' memory moving between runs, not the limit.
  - C1024 missed it in every seed (4,422–4,639). Its extra cache (+512 MB) plus a one-buffer overshoot up to 1.95 GB consistently costs headroom, so this miss is systematic.
  - So the evidence supports "≤ 512 MiB keeps a ≥ 4.5 GB margin; 1 GiB keeps about 4.4–4.6 GB; 2 GiB does not keep the 4 GiB guard". It does not support a strong preference for 512 over 256.
- **The frozen rule picks the least restrictive passing limit,** and C512 costs nothing measurable relative to C256 (below).
- **C2048 on W2r2 is a non-binding limit.** The default's own cache stayed at about 1.3 GB there, so C2048 ran as the default did (P95 ratio 1.001). Its W1 failure shows 2 GiB is too high for this machine's margin.

## 4. Latency and throughput detail (W2r2, matched)

**Pooled per configuration (281 requests each; the same request set):**

| Configuration | TTFT P50 / P95 (s) | Throughput (tokens per service-second) | Max wait (s) | Wait > 5 s |
|---|---|---|---|---|
| default | 0.228 / 1.210 | 235 | 1.6 | 0 |
| C256 | 0.214 / 1.236 | 236 | 1.6 | 0 |
| C512 | 0.218 / 1.226 | 238 | 1.5 | 0 |
| C1024 | 0.228 / 1.221 | 234 | 1.6 | 0 |
| C2048 | 0.228 / 1.210 | 234 | 1.6 | 0 |

**Allocation overhead** (median paired per-request service-time ratio Cx / default, with CI):

| Limit | Ratio [95% CI] |
|---|---|
| C256 | 1.000 [0.996, 1.002] |
| C512 | 0.988 [0.979, 0.999] |
| C1024 | 1.003 [1.001, 1.009] |
| C2048 | 1.003 [1.001, 1.007] |

- **No limit adds measurable per-request cost** on this workload: within ±1.2%.
- The audit's 2–3% prefill cost was measured for C0 only (cache disabled), which is not a matrix configuration.
- **Per-seed P95 ratios** range 0.87–1.08. The pooled intervals above, not any single seed, carry the evidence.

**Thermal drift (Amendment 1; descriptive):**
- W2r2 ran at thermal level 0–0.7 (low utilisation), so drift is small there.
- The per-run speed probe varied 1.53–2.55 s, because it caught momentary thermal states. Probe-adjusted ratios (for example C256, seed 73: 0.71) are too noisy to be informative.
- The paired service-time ratio above is the better control and shows no effect.

**W1 matched comparisons** (survivor-only, descriptive; never evidence of superiority):
- Only the 34 requests the default served before its trips are matched. P95 ratios are 1.0–1.3 with wide intervals.
- On W1 the limits served 449 / 449 requests against the default's 34. The W1 TTFT P95 of 6–10 s for the limits reflects queueing near saturation in later blocks the default never reached.

## 5. Secondary metrics

| Metric | Result |
|---|---|
| KV hits / recomputes | Fixed by the trace and identical for every configuration that served a request. W2r2: 16 new, 69 turns, 0 recomputes per seed (seed 71). W1: 23 new, 89 turns, 23 recomputes for seed 71's full trace |
| Fairness / maximum wait | W2r2: max wait 1.5–1.6 s and 0 requests waiting > 5 s for every configuration |
| GPU utilisation (OS-reported) | W2r2 39–52%; W1 65–83% |
| SSD writes | Phase E device level 1.971 GB over 3 sessions (all processes); process ≤ 26 MB per session; no state files |
| Cache reuse | Not observable (no counter) |

## 6. Limitations

1. **One machine, one model** (gemma-4-E4B 4-bit), one runtime (MLX 0.32.5 via mlx_vlm, single worker).
2. **Background memory was uncontrolled** (about 9 GB of other processes), and the M3 margin is sensitive to it (§3).
3. **The guard defines stability.** No run approached swap, by design.
4. **W2r2 is a low-intensity workload** chosen so the default can survive. On it the default's cache stays at about 1.3 GB, so the latency non-inferiority covers the regime where limits bind mildly. On W1 (heavier), latency could not be matched against a surviving default.
5. **Thermal drift** on a fanless machine. It is mitigated by order balancing and is small on W2r2.
