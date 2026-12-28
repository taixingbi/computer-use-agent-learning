# P4-D5 Phase D: is adaptive KV control necessary? (Phase D skipped by the frozen rule)

**Protocol:** §8.3 (pre-registered at `b4f3ea7`, frozen at `d37aab4`).
**Decision:** computed by `experiments/p4d5/analyze5.py` on the Phase C primary data (`results/p4d5/primary/analysis.json`).

## 1. Entry rule and its evaluation

Phase D runs only if both N1 and N2 hold.

| Condition | Definition | Evaluated value | Holds? |
|---|---|---|---|
| **N1** | KV scaling is GO or CONDITIONAL GO | NO-GO on the primary seeds. K-a holds (UNB margin miss in seed 82, trip in seed 83); **K-b fails** (live KV at those instants 987 and 838 MB < 1,024 MB); K-c holds (OFF512 safe in both seeds) | **No** |
| **N2** | the best static policy has a material cost | Best static policy = OFF512. P95 TTFT vs UNB lower CI 0.58 (needs > 1.10). Goodput upper CI 1.09 (needs < 0.95). Writes 1.23 GB per run (needs > 3 GB) | **No** |

**Phase D was not run.** By the frozen rule, **adaptive-control necessity is NO-GO** for the tested regime.

**The decision does not depend on N1.**
- If a Phase E variant moves KV scaling to CONDITIONAL GO (§8.2-1), N1 becomes true.
- N2 is a Phase C quantity, and it is false: the best static policy has no material latency, throughput or write cost that an adaptive controller could recover.
- So Phase D stays skipped either way (verified in `P4D5_robustness.md`).

## 2. Ceiling on what an adaptive controller could have gained

An adaptive KV controller can at best do two things:
- keep everything resident when there is no pressure, behaving like UNB;
- shed to a safe bound under pressure, behaving like OFF512.

So its possible benefit over the best static policy is bounded by the OFF512 − UNB difference in the blocks with no pressure, plus OFF512's write volume.

| Possible benefit | Measured size (Phase C) |
|---|---|
| Latency | OFF512 / UNB P50 1.12 [1.00, 1.28]; P95 1.68 [0.58, 2.43] (probe-adjusted per seed 0.93 / 1.33 / 0.97). An oracle controller could remove at most the 0.03–0.15 s per restored miss, on ~45% of revisits |
| Throughput | goodput 0.95 [0.83, 1.09]: no measurable loss |
| Safety | OFF512 already: 0 trips, margin met in 3 / 3 seeds. An adaptive policy that holds more KV when unpressured would have *less* margin when pressure arrives, because P4-D2 measured detection 2 s after the 1 GiB point and shedding is not instant |
| Writes | ≤ 1.35 GB per run; an adaptive policy offloading only under pressure could save part of it. 1.2 GB per 5 min of heavy agent traffic is ~14 GB per hour of continuous use: real but bounded, and already inside the pre-registered 3 GB-per-run gate (the SSD's endurance rating was not measured) |

**Prior evidence.** P4-D2 tested the closest design (D2: frozen detector; the configured budget while OFF, a cut to 25% of it while ON, with offload) under the same co-tenant family.
- Reaction was NO-GO.
- It was slower than a fixed budget (P95 1.35× [1.01, 1.68]).
- It wrote only 13% less.

Nothing in P4-D5 suggests that the bounded allocator changed that.

## 3. What was not built

- **MINPA** (headroom-threshold policy) was pre-registered only as a fallback, if D2R failed for a reason a simpler rule could avoid. D2R was never run, so neither was built.
- **No detector tuning, retraining or new controller code was written in P4-D5.**

## 4. Conclusion for brief questions 3 and 4

| Question | Answer |
|---|---|
| **Q3.** Does any static KV policy fail in a regime where adaptive control succeeds? | **Not observed.** OFF512 had no failure in Phase C. The policies that failed (UNB and CAP6 trips; CAP6 and LRU512 margin misses and latency) failed for reasons a static fix removes: unbounded residency, or recompute as the miss path. A trigger for adaptive control was never met |
| **Q4.** Is the benefit large enough to justify controller complexity? | **No.** The measurable ceiling is ≤ 0.15 s per restored miss and ≤ ~1.3 GB of writes per heavy run. Neither reaches the pre-registered 10% P95 or 50% writes level as a benefit an adaptive policy could obtain without losing OFF512's safety margin |
