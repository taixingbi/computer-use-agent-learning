# P4-D0 Phase E: resource and failure scenarios, and recovery

**Recovery mechanism: GO.**
- Recovery is SHA-256-verified restore with RECOMPUTE fallback (`kvctl.KVStore.restore` + `ablation.Run.serve`).
- Across Phase C, Phase D and all five Phase E scenarios, it turned every injected missing, truncated or corrupted state into a correct response. There were 0 failed requests and 0 wrong outputs.
- Without it, the same harness served silently corrupted state and lost requests.

Phase E has no gates (protocol section 9). Everything below is descriptive, with small samples: 1 device, 24 requests (19 first turns and 5 revisits) per scenario. The memory budgets and pressure events are simulated by the controller; no OS pressure, OOM or swap was induced.

**Run.** 2026-12-23 19:51–20:01 EST on AC power. Swap 1,604 → 1,596 MB; pressure 1. LM Studio was restored after each scenario. Results: `results/p4d0/ablation/e1..e5/`.

## 1. Scenarios (device `holdout:37`; policies LRU, REACT, PRR)

| Scenario | Policy | P50 / P95 TTFT (s) | Revisit mean (s) | Max wait (s) | Reuse | Failed | Wrong outputs | Recovered | GB written |
|---|---|---|---|---|---|---|---|---|---|
| E1 burst (gaps ÷ 10) | LRU | 2.05 / 6.02 | 2.73 | 5.73 | 0.2 | 0 | 0 | — | 0 |
| | REACT | 1.75 / 2.91 | 1.01 | 2.52 | 0.8 | 1 | 0 | 0 | 1.18 |
| | PRR | 1.81 / 3.31 | 1.27 | 2.92 | 0.8 | 0 | 0 | 1 | 1.20 |
| E2 capacity exhaustion (64 MiB, about 1 state) | LRU | 1.51 / 1.99 | 1.79 | 1.52 | 0.0 | 0 | 0 | — | 0 |
| | REACT | 1.10 / 1.16 | 0.12 | 1.17 | 0.8 | 1 | 1 | 0 | 1.29 |
| | PRR | 1.16 / 1.42 | 0.39 | 1.23 | 0.8 | 0 | 0 | 1 | 1.25 |
| E3 failure storm (30% flips + 20% deletions) | LRU | 1.48 / 1.98 | 1.51 | 1.48 | 0.2 | 0 | 0 | — | 0 |
| | REACT | 1.09 / 1.16 | 0.11 | 1.11 | 0.8 | 1 | 2 | 0 | 1.18 |
| | PRR | 1.18 / 1.38 | 0.87 | 1.22 | 0.4 | 0 | 0 | 3 | 1.13 |
| E4 pressure increase (64 MiB during events) | LRU | 1.57 / 2.08 | 1.58 | 1.59 | 0.2 | 0 | 0 | — | 0 |
| | REACT | 1.09 / 1.20 | 0.12 | 1.11 | 0.8 | 1 | 0 | 0 | 1.23 |
| | PRR | 1.16 / 1.39 | 0.40 | 1.20 | 0.8 | 0 | 0 | 1 | 1.18 |
| E5 wrong predictions (p → 1 − p) | LRU | 1.42 / 1.92 | 1.45 | 1.44 | 0.2 | 0 | 0 | — | 0 |
| | REACT | 1.09 / 1.16 | 0.12 | 1.11 | 0.8 | 1 | 0 | 0 | 1.18 |
| | PRR | 1.16 / 1.29 | 0.37 | 1.20 | 0.8 | 0 | 0 | 1 | 1.18 |

Over-budget MB·s was 0 for every policy and scenario at post-service checks.

## 2. What the scenarios show

- **Ordinary eviction differs from failure.**
  - Under LRU, every lost state is an ordinary eviction followed by a recompute (0.2 or 0 reuse; 4–5 recomputes). It is never a failure.
  - Under REACT, the same deleted file becomes a **failed request**, and corrupted files become **wrong outputs** (E2: 1; E3: 2), with no error raised.
  - Under PRR, both become recoveries: a recompute with a correct output.
- **Bursts (E1)** create real queueing. LRU's P95 rises to 6.0 s, and its maximum wait to 5.7 s. Offloading keeps P95 at 2.9–3.3 s, because revisits restore in tens of ms instead of recomputing for 1–2 s. The 3 restores plus 1 recovery under PRR cost about 0.4 s of P95 relative to REACT.
- **Capacity exhaustion (E2)**, with a budget of about one state: LRU's reuse drops to 0. Offload/restore keeps 0.8 reuse at ~1.3 GB of writes. No request failed for lack of memory under PRR. Each state is offloaded and restored instead.
- **Failure storm (E3).** PRR recovered all 3 injected failures it encountered. Reuse fell to 0.4 because recoveries are recomputes, so revisit mean rose to 0.87 s (LRU 1.51 s). Correctness was unaffected.
- **Wrong predictions (E5).**
  - Inverting the probabilities changed nothing measurable. At λ = 2 s/GB, the cost rule offloads almost every victim whatever the prediction: p and 1 − p both mostly exceed the threshold of about 0.13.
  - This is consistent with Phase D, where the predictive stage was nearly inert.
  - The safety property holds regardless of prediction: a wrong prediction costs latency (a recompute) or writes, never correctness.

## 3. Safety of the recovery path

- **No automatic retries with side effects.** A failed restore raises a typed error once. Recovery is a single recompute from the session's own token history, which is local, deterministic and idempotent.
- **Failure injection was confined** to the harness's own work directories, which are deleted after every run (`results/p4d0/**/work_*`, gitignored). No LM Studio or system state was touched.
- **Cost of verification:** SHA-256 adds about 27–53 ms per restore (1K–4K, Phase C) and about 30–40 ms per offload. In Phase D, PRR's controller I/O P99 was 48–79 ms against REACT's 18–37 ms.

## 4. Diagnostic: write/latency trade-off over λ (simulation, post hoc)

**Method.** `experiments/p4d0/lambda_sweep.py` → `results/p4d0/ablation/lambda_sweep.json`.
- The real PRR controller code runs on the 6 Phase D traces against a simulated store.
- Latency is modeled from the Phase C cost fit; queueing is ignored.
- This is **not a measurement** and **not a gate**. Absolute numbers differ from the measured runs; for example, simulated λ = 2 writes 6.6 GB against 5.7 GB measured.

| Predictor | λ (s/GB) | GB written | Writes / never restored | Revisit misses (of 45) | Modeled revisit mean (s) |
|---|---|---|---|---|---|
| frozen rf p300 | 0–1 | 6.81 | 121 / 93 | 5 | 0.30 |
| frozen rf p300 | 2 (frozen) | 6.64 | 116 / 89 | 6 | 0.31 |
| frozen rf p300 | 4 | 1.42 | 21 / 19 | 38 | 0.91 |
| frozen rf p300 | ≥ 8 | 0 | 0 / 0 | 45 | 1.07 (= no offload) |
| oracle (knows a revisit within 300 s) | 0 | 5.84 | 101 / 87 | 1 | 0.19 |
| oracle | 1–8 | 0.71 | 12 / 1 | 3 | 0.22 |
| oracle | ≥ 16 | 0 | 0 / 0 | 45 | 1.07 |

**Reading.**
- Perfect short-horizon reuse knowledge would cut offload writes by about 88% (5.8 → 0.7 GB) while keeping revisit latency near keep-everything levels (0.22 vs 0.19 s).
- The frozen rf predictor offers no such operating point: writes and misses jump together between λ = 2 and λ = 4.
- So the Predict stage's value is bounded by prediction quality, not by the mechanism or the cost rule. The 300 s ROC-AUC of about 0.70 is not enough to separate the roughly 25% of offloaded states that return from the 75% that do not.

## 5. Limitations

- 1 device and 5 revisits per scenario; no CIs.
- Simulated pressure, synthetic text, datacenter-derived timing.
- E5 tests only one form of wrong prediction (inversion).
- Recovery was tested against corruption, truncation, header damage and deletion of our own files. Partial-write crashes and concurrent writers were not tested.
