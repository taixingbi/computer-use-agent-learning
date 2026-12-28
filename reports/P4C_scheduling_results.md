# P4-C: contention-aware scheduling results

**Date:** 2026-12-22. Four evaluation sessions, 16:04–18:32, all on AC power.
- **Protocol:** `docs/P4C_PROTOCOL.md`, frozen and committed (`3e7b4e6`) before any evaluation request. Design code hash `472d0535ae858e62`.
- **Analysis:** `experiments/p4c/analyze.py primary` → `results/p4c/primary.json`.
- **Figures:** `reports/figures/p4c/p95_a2ft_by_policy.png`, `estimator_pred_vs_obs.png`.
- **Development smoke:** `results/p4c/smoke`, gates C1–C6 all PASS. It is not pooled with evaluation data.

## 1. Decision: **CONDITIONAL GO** (by the frozen rule)

| Gate | Result | Value |
|---|---|---|
| V (validity) | PASS | 4/4 sessions pass integrity: 960/960 requests aligned, 36/36 policy runs verified, 36/36 resets with the expected runtime, guards before every request, no stops, no skipped traces. 6/6 HC8C traces complete |
| OPP (decision opportunities) | PASS | 81% of FIFO dispatches on HC8C had ≥ 2 sessions waiting; CA chose differently from FIFO in 24% of its dispatches |
| **H1 (primary)** | **PASS** | Pooled P95 A2FT, CA ÷ FIFO = **0.567** [0.443, 0.665] (paired cluster bootstrap over 6 traces) |
| F1 (no starvation) | PASS | CA's max queue wait was below FIFO's in all 6 traces (17–46 s vs 35–77 s) |
| F2 (fairness) | PASS | Worst-session mean A2FT, CA ÷ FIFO, geometric mean = 0.48 |
| **NR (non-regression)** | **FAIL** | LC4: CA ÷ FIFO P95 = **1.32** (the threshold is 1.10). NC8Z 1.07; MIXC 0.40; HC8C 0.53 |
| E (estimator) | PASS | **864/864** scored requests: model B's prediction at decision time equalled the server-reported cached tokens (chunk-floored). This held for every policy |

The rule gives CONDITIONAL GO because H1, F1 and F2 pass while NR fails. Cache-aware scheduling helps a great deal under contention, but it must be gated so that it does not act when contention is low. The NR failure was registered in advance as a known risk (protocol §2); no policy was tuned to avoid it.

## 2. Primary workload HC8C (6 × 8K sessions, cyclic order, bursty arrivals)

Values are means over 6 traces; ratios are pooled with a 95% CI.

| Measure | FIFO | RR | CA | CA ÷ FIFO |
|---|---|---|---|---|
| **P95 arrival-to-first-token** | 55.3 s | 54.2 s | 29.9 s | **0.567 [0.443, 0.665]** |
| Mean A2FT | 31.0 s | 30.8 s | 13.5 s | 0.435 [0.335, 0.532] |
| P50 A2FT | 32.3 s | 32.1 s | 11.9 s | 0.318 [0.198, 0.431] |
| P95 arrival-to-completion | — | — | — | 0.567 [0.443, 0.665] (one output token) |
| P95 queue wait | 50.6 s | 49.7 s | 27.3 s | 0.601 [0.406, 0.714] |
| P95 dispatch TTFT | 4.67 s | 4.47 s | 4.25 s | 0.872 [0.734, 0.976] |
| P50 dispatch TTFT | 4.28 s | 4.27 s | **0.99 s** | — |
| Requests with ≥ 1 cached chunk | 6% | 6% | **63%** | — |
| Revisits fully restored | 8% | 8% | **83%** | — |
| Cliff-affected revisits per trace | 16.5 | 16.5 | 3.0 | — |
| Throughput (requests per minute) | 10.1 | 10.2 | 15.0 | — |
| Goodput (A2FT ≤ 10 s, per minute) | 1.7 | 1.7 | 7.0 | — |
| Max queue wait | 54.9 s | 53.7 s | 30.2 s | — |
| Waiting-time overrides per trace | — | 13.8 | 5.2 | — |
| Jain index of per-session mean A2FT | 0.969 | 0.968 | 0.900 | — |

**Per trace.** CA's P95 was below FIFO's in **6/6** traces:

| Trace | FIFO P95 | CA P95 |
|---|---|---|
| 9001 | 42.1 s | 16.0 s |
| 9002 | 38.2 s | 19.5 s |
| 9003 | 34.6 s | 24.6 s |
| 9004 | 67.2 s | 40.3 s |
| 9005 | 76.5 s | 44.8 s |
| 9006 | 73.0 s | 34.1 s |

**Mechanism.**
- Under FIFO, the cyclic order over 6 × 434 MiB of prefixes thrashes the 1,792 MiB LRU store. Almost every revisit misses (4.2 s prefill), and the queue grows faster than it drains.
- CA serves the sessions whose prefixes model B predicts are resident first. Each such request costs about 1 s instead of about 4.3 s, and serving it refreshes that prefix.
- The hit rate rises tenfold, throughput rises by 48%, and waiting falls for everyone.
- The waiting-time override (20 s) bounds deferral, and CA's maximum wait was lower than FIFO's in every trace.

**Fairness.**
- Jain's index falls from 0.97 to 0.90: sessions are treated less evenly.
- But no session is worse off. The worst session's mean A2FT under CA is 0.48× FIFO's, and every session's mean fell (36 of 36 session–trace pairs).

**RR.** RR behaves like FIFO here (P95 ratio 0.97 [0.91, 1.01]), because the arrivals are already cyclic. Its 14 overrides per trace only restore oldest-first order.

## 3. Secondary workloads

| Workload | CA ÷ FIFO P95 (geometric mean, 2 traces) | CA ÷ FIFO mean | RR ÷ FIFO P95 | Hit share F / R / C |
|---|---|---|---|---|
| LC4 (4 × 4K, uniform, Poisson; everything fits) | **1.32** | 0.94 | 1.24 | 0.83 / 0.83 / 0.83 |
| NC8Z (5 × 8K, Zipf, bursty; near capacity) | 1.07 | 0.87 | 0.93 | 0.77 / 0.79 / 0.79 |
| MIXC (3 × 8K + 4 × 4K, cyclic, bursty) | **0.40** | 0.35 | 1.05 | 0.10 / 0.06 / 0.67 |
| **G-overall** (equal-weight geometric mean of the four workloads) | **0.74** | 0.58 | — | — |

**Why LC4 regresses (and NC8Z slightly):**
- When everything fits, CA cannot raise the hit rate (0.83 for every policy). It can only reorder.
- "Fewest predicted uncached tokens" then behaves like shortest-job-first. It defers compulsory first visits (cold 4K prefills) behind cheap revisits until the 20 s override fires.
- This lowers the median and the mean (LC4 P50 1.9 s vs 4.1 s) but lengthens the tail.
- The regression is concentrated in one trace: LC4-9101 had P95 19.2 s (CA) vs 10.9 s (FIFO), with a max wait of 20.5 s, i.e. the override bound. LC4-9102 was identical under all policies.
- With 2 traces per secondary workload, these ratios are imprecise. The gate is applied as frozen.

**Was the regression caused by:**
- too few decision opportunities? No: about 40% of LC4 dispatches had ≥ 2 sessions waiting;
- fairness constraints? Partly: the override is what caps the damage;
- inability to change residency? Yes: in LC4 there is no avoidable cache loss to remove.

The gain exists only where scheduling can change residency.

## 4. Did the capacity model generalize?

**Yes.**
- Predictions were made one step ahead, at decision time, from the policy's own dispatch history, with no access to server state.
- Model B matched the server-reported cached tokens on 864/864 scored requests across FIFO, RR and CA orders.
- This includes the cliff-heavy HC8C and MIXC runs and orders the model had never seen (CA reorders).
- P4-B-V validated it on fixed cell orders; P4-C extends this to scheduler-generated, arrival-driven orders.
- Model B was not refitted.

## 5. Resources, thermal state and first-after-idle

| Session | Swap growth | Pressure max | OS thermal max | GPU in-use max | Sentinel ratio max (flagged blocks) |
|---|---|---|---|---|---|
| eval_s1 | 152 MB | 1 | 1 | 8,763 MB | 1.040 (0/9) |
| eval_s2 | 109 MB | 1 | 1 | 8,763 MB | 1.020 (0/9) |
| eval_s3 | 72 MB | 1 | 1 | 9,226 MB | 1.025 (0/9) |
| eval_s4 | 87 MB | 1 | 1 | 8,816 MB | 1.090 (1/9) |

- **Swap growth** stayed below the 512 MB guard in every session. It is larger than in P4-B-V (≤ 81 MB) and remains unexplained.
- **OS thermal state** reached 1 ("fair") in each session. This alone does not show throttling. The policy order was counterbalanced, so any time trend is balanced across policies.
- **First after idle.** 75 dispatches came after ≥ 2 s of empty queue. Their dispatch TTFT was 1.12× that of same-class requests (geometric mean, descriptive). This is consistent with the P4-B-V warm-up effect. Every run's warm-up request was excluded by design.

## 6. Limitations

1. **Open-loop arrivals and overload.**
   - Arrivals are open-loop, so several turns of one session can be queued at once.
   - HC8C is overloaded under FIFO: arrivals outpace miss-dominated service, with waits up to 77 s.
   - Interactive chat is closed-loop, so the size of the gain depends on load.
   - The result shows what scheduling can recover near and past the capacity cliff, not a typical-use speedup.
2. **One output token per request.** Completion is therefore close to first token. Decode cost, streaming and long generations are outside scope.
3. **Fixed per-request client settle of 1.05 s.** It is kept from the validated probe path for sampler windows and log alignment. It is part of every policy's service time and inflates absolute waits equally.
4. **Narrow runtime and device.** One machine, one model, one runtime, one request in flight, 4K/8K prefixes; no concurrency.
5. **Small samples for secondary workloads.** There are 2 traces per secondary workload, so NR rests on two traces each. The primary result rests on 6 traces (144 requests per policy).
6. **The policy is greedy, and the override is fixed.**
   - CA is greedy (fewest predicted uncached tokens), with a fixed 20 s override.
   - Contention gating, a learned or adaptive override, or eviction-aware scoring were **not** tried. They would need a new pre-registration.
7. **Hot entry not modelled.** The engine's single hot entry is not modelled separately. Model B models the disk store, and agreement was exact.

## 7. What a follow-up would need (not started)

**A contention-gated CA.** It would act only when model B predicts that the queued sessions' working set exceeds the store budget, and use FIFO otherwise. It addresses exactly the NR failure. It must be pre-registered and evaluated on new seeds, with LC4-type and NC8Z-type workloads given more traces.
