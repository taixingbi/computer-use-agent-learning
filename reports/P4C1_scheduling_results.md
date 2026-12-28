# P4-C1 contention-gated scheduling: results

**Decision (protocol §9.2): GO.** Every frozen gate passes: V, E, OPP and G1–G5.

**Gated vs always-on.** Contention-gated cache-aware scheduling (CG) kept essentially all of always-on cache-aware's (CA) high-contention improvement:
- pooled P95 arrival-to-first-token (A2FT), CG/FIFO: **0.644** (95% CI 0.609–0.983);
- retention: **1.00** of CA's improvement.

It also avoided CA's low-contention behaviour:
- LS P95 CG/FIFO: **1.002** (CI 0.998–1.002);
- the gate never fired on a low-contention trace.

**Scope:** one device (MacBook Air M5, 24 GB), one model (Gemma 4 E4B 4-bit, LM Studio MLX 1.16.0), one request in flight, 10 evaluation traces. No cross-device claim is made.

**Data:** `results/p4c1/eval_s1` … `eval_s5` and `results/p4c1/primary.json`.
- **Protocol:** `docs/P4C1_PROTOCOL.md`, frozen at `e530d4a` (code hash `a9db04320227414b`) before any evaluation request.
- **Code:** `experiments/p4c1/analyze.py primary`.

## 1. Coverage and integrity

| Item | Result |
|---|---|
| Sessions | 5 of 5 pass integrity (2026-12-22 21:07 to 2026-12-23 00:19), each 37–39 min, 180 s apart |
| Traces | 10 of 10 complete under all 4 policies (HS ×3, LS ×3, LN, NZ, MN, HO); no trace skipped |
| Requests | 750 sent, 750 aligned to the server log; 640 scored, 0 errors |
| Runs | 40 of 40 verified and checkpointed. Runtime as expected after every reset; LM Studio restored after every session |
| Leakage and invariants | No dispatch before arrival. Per-session order, bypass bound and gate-reason invariants: 0 violations. CG never served a request whose arrival was in the future |
| E: model B agreement | **1.00 (640/640)**, all four policies, every request streamed (mean 51–59 output tokens) |
| OPP | 58% of HS FIFO decisions had ≥ 2 heads (≥ 30% required) |
| Resources | Power AC throughout. Memory pressure 1. Swap growth 0–10 MB per session (absolute about 1.58 GB, pre-existing). OS thermal state ≤ 1 ("fair" in sessions 3 and 5; not evidence of throttling). Sentinel ratio ≤ 1.020, 0 flags. GPU driver in-use memory ≤ 8.9 GB |

## 2. Primary gates

**Statistics.** "Upper" is the larger of two bootstrap upper bounds: trace-cluster resampling, and paired request-level resampling within traces (5,000 resamples).

| Gate | Requirement | Observed | |
|---|---|---|---|
| **G1(a)** | HS pooled P95 A2FT CG/FIFO ≤ 0.90, upper < 1.00 | **0.644** [0.609, 0.983] | PASS |
| **G1(b)** | Retention log(CG/FIFO)/log(CA/FIFO) ≥ 0.70 | **0.998** (CA/FIFO 0.643; CG/CA 1.001 [0.981, 1.003]) | PASS |
| **G2** | LS pooled CG/FIFO ≤ 1.05, upper ≤ 1.10; every LS/LN trace ≤ 1.10 | **1.002** [0.998, 1.002]; traces 1.002, 0.999, 0.999 (LS), 1.002 (LN) | PASS |
| **G3** | CG max wait ≤ max(1.10 × FIFO, 35 s) on HS/NZ/MN; HS worst-session ratio ≤ 1.10; 0 starvation events | All 5 traces within limit (CG max wait ≤ FIFO's in 4 of 5; NZ 47.15 vs 47.13 s); worst-session gm 0.74; starvation 0 (all policies, all traces) | PASS |
| **G4** | NZ, MN CG/FIFO P95 ≤ 1.10 | NZ 1.000, MN 0.979 | PASS |
| **G5** | ρ(gate share, FIFO loss share) ≥ 0.60; separation; FIFO precision ≥ 0.85 | ρ = 0.83; high 0.19–0.38 vs low 0; precision 1.00 | PASS |

**Caution on G1.** The upper bound (0.983) is close to 1, for two reasons:
- **Few traces:** there are 3 HS traces.
- **One trace drives the pooled number:** the pooled P95 ratio is strongly influenced by HS 9503, whose FIFO tail reached 78 s.

| HS trace | CG/FIFO P95 ratio |
|---|---|
| 9501 | 0.98 |
| 9502 | 0.77 |
| 9503 | 0.61 |
| Geometric mean | 0.774 |

The 9501 result: with 16 requests, P95 is close to the maximum, which here is the last request of a long burst. Reordering shortened the mean (22.1 → 15.7 s) but not that tail. The protocol fixed the pooled statistic before evaluation, and the per-trace spread is reported here so it isn't hidden.

![P95 A2FT by policy](figures/p4c1/p95_a2ft_by_policy.png)

## 3. Results by workload

Values are means over the traces of a workload; ratios are geometric means of per-trace ratios against FIFO.

| Workload (contention, load) | Policy | P50 / P95 A2FT (s) | P95 A2C (s) | Max wait (s) | Hit share | Recompute tokens | Goodput (req/min ≤ 10 s) | Jain | P95 ratio |
|---|---|---|---|---|---|---|---|---|---|
| **HS** (high, near-saturation), 3 traces | FIFO | 21.3 / 51.4 | 53.7 | 47.0 | 0.00 | 131K | 1.0 | 0.90 | — |
| | RR | 21.3 / 51.4 | 53.7 | 47.0 | 0.00 | 131K | 1.0 | 0.90 | 1.00 |
| | CA | 13.6 / 38.3 | 40.6 | 35.2 | 0.44 | 76K | 1.9 | 0.85 | 0.77 |
| | **CG** | 13.8 / 38.4 | 40.6 | 35.3 | 0.44 | 76K | 1.9 | 0.87 | **0.77** |
| **LS** (low, near-saturation), 3 traces | FIFO | 7.4 / 26.8 | 28.8 | 25.8 | 0.75 | 19.5K | 5.4 | 0.82 | — |
| | RR | 7.9 / 27.2 | 29.0 | 26.8 | 0.75 | 19.5K | 5.2 | 0.92 | 1.02 |
| | CA | 6.9 / 27.1 | 28.9 | 26.1 | 0.75 | 19.5K | 5.6 | 0.79 | 1.01 (1.04 on 9602) |
| | **CG** | 7.4 / 26.8 | 28.8 | 25.8 | 0.75 | 19.5K | 5.4 | 0.82 | **1.00** |
| LN (low, normal) | FIFO / CA / CG | 3.6 / 16.9 for all | 18.4 | 16.4 | 0.81 | 28K | 5.7 / 6.2 / 5.7 | 0.88 / 0.80 / 0.88 | CA 1.00, CG 1.00 |
| NZ (near capacity, near-saturation) | FIFO / CA / CG | 34.0 / 47.6; 35.5 / 48.7; 33.9 / 47.6 | 50.0 / 51.1 / 50.0 | 47.1 / 48.3 / 47.1 | 0.69 | 44K | 1.5 | 0.97 | CA 1.02, CG 1.00 |
| MN (mixed lengths, normal) | FIFO / RR / CA / CG | P95 74.0 / 70.2 / 70.7 / 72.5 | 76.3 / 72.5 / 73.1 / 74.8 | 73.6 / 69.8 / 70.2 / 72.0 | 0.44 / 0.50 / 0.56 / 0.50 | 55K / 47K / 43K / 47K | 1.5 / 1.5 / 3.1 / 2.3 | 0.96 / 0.93 / 0.86 / 0.87 | RR 0.95, CA 0.96, CG 0.98 |
| HO (overloaded stress; no gate) | FIFO / RR / CA / CG | P95 58.2 / 56.3 / 28.4 / 28.4 | 59.9 / 58.0 / 30.0 / 30.1 | 52.7 / 51.6 / 27.9 / 27.9 | 0 / 0 / 0.44 / 0.44 | 131K / 131K / 76K / 76K | 0.9 / 0.9 / 3.6 / 3.6 | 0.94 / 0.94 / 0.97 / 0.97 | CA 0.49, CG 0.49 |

**Other measures:**
- **Throughput:** HS 4.3 vs 4.5 req/min (FIFO vs CA/CG); HO 7.4 vs 9.6. Throughput in the non-overloaded workloads is set mostly by the arrival rate.
- **Completion latency (A2C)** follows A2FT: HS P95 A2C ratio 0.78 (CA and CG).
- **Residency share** (cached ÷ reusable, revisits), HS: 0 under FIFO, 0.70 under CA/CG.

## 4. What the gate did

**CG decisions over all traces:**
- 18 of 160 were gate-on reorderings: HS 9, HO 6, MN 3.
- 61 were waiting overrides. Under near-saturation the oldest head had often waited 20 s, and the override then picks the same request FIFO would.
- 39 were gate-off FIFO choices with ≥ 2 heads.
- 42 had a single head.
- The bypass bound never had to act.

**CG vs CA on HS.** CG made the same high-contention reorderings as CA, and its latency was indistinguishable (CG/CA 1.001). The reorderings CA makes where nothing would be evicted (pure shortest-job-first) contributed nothing measurable on HS.

**Where CA's reorderings cost something:**
- LS 9602: P95 1.04;
- NZ: 1.02;
- CA's Jain index fell to 0.79–0.80 on LS/LN, against 0.82–0.88 for FIFO and CG.

CG avoided all of these by staying FIFO.

**CA's low-contention regression.** It reappeared, but much smaller than P4-C's 1.32: at most 1.04 per trace. P4-C used max_tokens = 1 and 2 s Poisson gaps. P4-C1's streamed outputs add about 2 s of decode to every service slot, which dilutes the cost of deferring a first visit. The cause is the same in both cases: CA defers first visits when nothing would be evicted.

## 5. Scheduler overhead

| Policy | Median time per decision | Max |
|---|---|---|
| CG (including the gate's FIFO simulation) | 0.7–2.1 ms | 4.6 ms |
| FIFO / RR / CA | 0.1–0.3 ms | — |

This is negligible against request service times of 2.5–7 s.

## 6. Observed vs hypothesis

**Observed on this device:**
- Under high contention, gated reordering reduced tail and median waiting (HS mean A2FT about −30%, P50 about −35%) without measurable fairness cost.
- It was inert where nothing would be evicted.

**Hypotheses, not tested:**
- **Generalisation:** to more sessions, longer traces, concurrent requests, other models and devices. With 3 HS traces the CI is wide.
- **Overload:** the HO stress result (0.49) is a single trace with an open-loop overload. It is not a typical-use speedup.

## 7. Limitations

- **Few traces:** 3 traces per primary workload, and 1 per secondary workload. 16 requests per trace, so P95 is close to the maximum.
- **Fixed client settle:** the 1.05 s inherited settle sits in every service slot; it is the same for all policies.
- **First token is streamed:** first-token time includes streaming overhead. It is the user-facing measure.
- **Arrival model:** arrivals are open-loop; the next arrival does not wait for the previous answer.
- **Counterbalancing is incomplete:** HS 9501–9503 used Latin-square orders, but CG ran only in positions 3, 2 and 0.
- **One device, one runtime version, one model.** The runtime's cache store and its 1,792 MiB budget are specific to LM Studio MLX 1.16.0 with a 32K context.
- **SSD writes:** heavy-miss sessions write tens of GB through the engine's cache store (see the profiler report). That volume is part of normal runtime behaviour but is not free.
