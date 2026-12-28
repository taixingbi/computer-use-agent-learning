# P4-D1 final decision: resource-aware KV cache controller

**Primary question:** can a resource-aware KV cache controller reduce SSD writes and memory pressure while preserving latency, fairness and recovery correctness?

**Answer, on this Mac and model:**

- **Partly.** Incremental persistence cuts SSD bytes per appended turn by 75–81%, bit-exactly. Verified recovery keeps every output correct under heavy injected damage.
- But neither prediction nor the real OS-signal budget delivered what the gates required:
  - **Prediction** gives no controller-level benefit over reactive-only or recency.
  - **The OS-signal controller** responds fast to real pressure, but it is not specific: background drift and the model's own inference noise also lower its budget.
- In the end-to-end trace, incremental persistence saved only 15% of bytes, and the whole controller did not beat LRU at P95 beyond noise.

## 1. Decisions (frozen rules, protocol §5.4, §6.4, §7.4, §8.5)

| Component | Decision | Basis |
|---|---|---|
| **Prediction** | **NO-GO** | Phase B NO-GO (0 of 3 cost regimes pass); E1 fail (PRED_REACT / REACT bytes 0.956, gate ≤ 0.70) |
| **Persistence** (incremental) | **CONDITIONAL GO** | C1–C4 pass (bit-exact 297 / 297; COMPACT bytes 0.19–0.25× FULL; restore 1.1–1.4× FULL, ≤ 1.3% of recompute; damage 28 / 28 detected and recovered). E6 fail (PRR-INC / PRR bytes 0.848, gate ≤ 0.50) |
| **Resource control** (real OS signal) | **NO-GO** | D1 passes 3 / 3; D3 and D4 pass. **D2 fails**: background drift caused sheds with no co-tenant. In E7 the budget fell during every co-tenant hold, but also sat at its floor for 55–68% of steps without one |
| **Recovery** | **GO** | C4 pass and E3 pass: 0 failed and 0 wrong outputs with verification, against 10–12 wrong per unverified policy |
| **Overall readiness** | **CONDITIONAL GO** (frozen rule) | E2 fails (PRR / LRU P95 0.969, CI upper 1.17); E5 fails as frozen (P99 5.7 ms; 0.44 ms for pure decision steps); two components are NO-GO; no safety or integrity failure. The frozen rule is lenient: this CONDITIONAL GO rests on persistence and recovery alone |

## 2. Frozen gates and outcomes

| Phase | Gate | Threshold | Outcome |
|---|---|---|---|
| B | B1 vs reactive-only | ≤ −3% net cost, CI < 0 | λ 0.5: −0.83% ✗; λ 2: −0.95% ✗; λ 8: −24.6% ✓ |
| B | B2 vs recency | CI < 0 | ✗ / ✗ / ✓ |
| B | B3 missed reuse | ≤ REACT_R + 10% of revisits | ✓ / ✓ / ✗ (465 vs 151) |
| C | C1 bit-exact | 100% | ✓ 297 / 297 saves, 33 / 33 continuations |
| C | C2 bytes (COMPACT mean) | ≤ 0.30× FULL | ✓ 0.250 / 0.216 / 0.185 (1K / 2K / 4K) |
| C | C3 restore (COMPACT) | ≤ 2× FULL and ≤ 0.25× recompute | ✓ 1.39 / 1.18 / 1.13×; 0.013 / 0.008 / 0.007 |
| C | C4 integrity | 100% detected, 0 silent | ✓ 28 / 28, 0 silent |
| C | C5 footprint (secondary) | ≤ 1.5× FULL | ✓ 1.26 / 1.20 / 1.13 |
| D | D1 response | 3 trials | ✓ 3 / 3 |
| D | D2 no false trigger | ≥ 95% ticks ≥ 0.9·B, 0 sheds | ✗ 82.7%, 3 sheds |
| D | D3 safety | — | ✓ |
| D | D4 overhead | P99 ≤ 5 ms | ✓ 0.40–0.60 ms |
| E | E1 prediction value | bytes ≤ 0.70, P95 ≤ 1.10 | ✗ 0.956 / 0.991 |
| E | E2 latency | P95 ≤ 0.90, CI upper < 1 | ✗ 0.969 [0.908, 1.173] |
| E | E3 recovery | 0 failed, 0 tainted | ✓ |
| E | E4 fairness | Jain ≥ LRU − 0.05; worst ≤ 1.25× | ✓ 0.658 vs 0.540; 6.85 vs 8.82 |
| E | E5 overhead | P99 ≤ 5 ms | ✗ 5.73 ms (pure decision steps: 0.44 ms) |
| E | E6 incremental | bytes ≤ 0.50, P95 ≤ 1.10 | ✗ 0.848 / 1.028 |
| E | E7 resource | budget < 0.75·B in hold; resident ≤ 1.25·B | ✓ as written (not specific; §4) |

## 3. Key quantities

**Prediction benefit vs reactive-only:**

- Simulation: −0.8% to −0.9% net cost at λ ≤ 2.
- Measured: −4.4% bytes, P95 unchanged.
- The oracle bound is −6% to −34% net cost and −89% bytes, so the headroom is real but not reachable with history features (ROC-AUC ≤ 0.64).

**SSD-write reduction:**

| Setting | Reduction |
|---|---|
| Per appended turn (Phase C) | 75–81% with COMPACT; 86–93% with APPEND (6.43 MB vs 46–96 MB) |
| End-to-end (Phase E), PRR-INC vs PRR | 15% |
| End-to-end, prediction (PRED vs REACT, fixed vs OS budget) | 37%, but by writing less often, not by choosing better |

**Incremental correctness:**

- Bit-exact for both MLX cache types, including rotated sliding-window buffers after decode. A reorder-on-save variant was semantically correct but not bit-exact; it was found and fixed before the freeze.
- Partial recovery re-prefills only the missing tokens: median 0.59 s, against about 5 s for a full recompute.

**Memory-pressure responsiveness:**

- Budget falls within 0.8–1.5 s of a real 2 GB co-tenant starting, and reaches its floor within about 3–4 s.
- Footprint falls by 0.84–1.00× of the shed bytes.
- Re-admission after release: 28 / 28 verified.
- Not specific: background drift of up to 586 MB with no co-tenant, and a signal SD of about 0.7 GB under inference.

**Latency and fairness (Phase E):**

- Every writing policy beats LRU at the median (0.65–0.75 s vs 1.04 s). P95 differences are within noise (all 1.33–1.43 s).
- PRR Jain is 0.658 against LRU's 0.540. Policies without verification look fairer (0.82–0.92) only because they skip the recomputes that correctness requires.
- No starvation: maximum wait 1.47 s.

**Recovery success:**

- Phase E: 20 / 20 damaged restores detected and recovered.
- Phase C: 28 / 28.
- 0 wrong outputs with verification, against 10–12 per unverified policy.

## 4. Negative findings (as important as the positive ones)

1. **Decision-value prediction failed** at every cost regime.
   - The cost-aware rule degenerates to always-offload (λ ≤ 2) or never-offload (λ = 8).
   - P4-D0's "GO (modest)" on label metrics did not translate into controller value.
2. **The obvious OS signal is wrong.**
   - free + inactive (the psutil "available" definition used by earlier guards) **rose** while a 2 GB co-tenant was held.
   - It was replaced before the freeze by external non-reclaimable use.
3. **The OS-signal budget is not specific.**
   - It turns background drift into sheds (D2).
   - Under inference its own sampling noise pins the budget at the floor. Relative-loss rules with mean + 2·SD margins are not usable on a busy personal machine.
4. **Incremental persistence's per-turn gain mostly vanished end-to-end.**
   - Most offloads are a session's first, and 73% of offload writes were never read back.
   - Uncompacted APPEND doubles restore reads.
   - CHUNKED is bounded by the 20 rotating layers.
5. **Recovery after damage is not always bit-identical to the original state.**
   - Re-prefilling decoded tokens changes the numerics.
   - One seed's greedy continuations diverged, even after a full recompute. The state is valid, but not identical.
6. **The frozen E5 metric charged untimed I/O bookkeeping and injection** to "decision time".
7. **Planning error in write budgets.**
   - The Phase C primary hit its 10 GB guard (Amendment 1).
   - The cumulative total ended at about 61.1 GB, 1.8% over the 60 GB cap, because the pre-freeze probes were not tallied (Amendment 2).

## 5. Coverage

| Phase | Planned | Done |
|---|---|---|
| B | 3 λ × 15 arms, 61 holdout devices | all |
| C | 36 cases; 36 verified + 36 unverified damage cases (protocol §6.3); memory release | 33 / 36 cases; 28 verified + 2 unverified damage cases (Amendment 1 priority list); memory release done |
| D | 3 trials + control | all |
| E | 6 devices × 6 policies × 30 requests | all (36 runs, 0 errors) |

Phase C missing items: 4K/seed 7003 for FULL, CHUNKED and APPEND, and 10 unverified damage cases.

## 6. Hardware and workload limitations

- One fanless MacBook Air M5 (24 GB, macOS 26) and one model (gemma-4-E4B 4-bit, MLX via mlx_vlm 0.8.3).
- A library harness on a virtual clock: no server, no decode in Phase E, one worker.
- Public **datacenter** Mooncake traces. Sessions are placed on devices synthetically, and token content is synthetic.
- The holdout window was reused from P4-D0 as a confirmation window, although the Phase E devices are new.
- Small revisit samples: 667 revisits in Phase B; 6 devices in Phase E, so the CIs are wide.
- The Phase B memory budget and pressure events are simulated. Phases D and E used a real but single-type co-tenant (incompressible anonymous memory, ≤ 2 GB).
- Restores were warm, from files just written.
- Injected damage rates (15% per write) test the recovery path; they are not reliability estimates.
- Device-level NAND writes, GPU memory, temperature and power were not measured.

## 7. Safety status

- **Power and thermal:** AC power for all 18 engine runs; no thermal speed-limit entries.
- **Memory:** swap stayed at 1,596 MB in every run, and pressure was normal (level 1). There was no co-tenant safety release, no harness guard trip, no OOM, and no root.
- **Caches:** no system-cache clearing.
- **State files:** all ours, inside `results/p4d1/**/work*`, and deleted.
- **Models:** one generation model at a time. LM Studio was restored to `qwen/qwen3-vl-8b` (context 8192, parallel 4) after every engine run, and verified IDLE with those settings at the end.
- **SSD writes:** about 61.1 GB in total, 1.8% over the cumulative cap (accounting gap, Amendment 2). The per-run and Phase E caps held.
- **Data:** no personal data; synthetic text only; no paid APIs or cloud; nothing pushed.

## 8. Next phase (recommended; not started)

1. **A specific pressure trigger:** absolute headroom or the kernel pressure level, a noise model fitted under inference load, and sampling between operations. Re-test D2 first.
2. **Reuse signals beyond access history:** a personal-usage collection protocol, an explicit "conversation open" state, or application hints. Keep the oracle and λ sweep as targets.
3. **Incremental persistence where it pays:** a "persist delta in the background, evict later" policy on workloads with repeated offloads; cold-restore measurements; a server integration test.
4. **Fix the E5 measurement:** time the decision logic directly.

RL, iPhone and cross-device work remain unauthorized.
