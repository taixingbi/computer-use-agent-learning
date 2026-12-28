# P4-D5 Phase E: boundary and robustness checks (fresh seeds)

**Run:** 2026-12-24, 20:58–21:59 EST. Five engine sessions (`results/p4d5/phasee/pol_{WL,WB,WU,WR}_s91.json`, `pol_WA_s92.json`).

**Code:** the frozen harness and analysis, hashes re-verified (0 mismatches). Decision rule: protocol §8.2-1 (Phase E variants can only raise KV scaling to CONDITIONAL GO). Order: Amendment 3. Descriptive companion: `results/p4d5/phasee/describe.json`.

**Policies:** UNB, and OFF512 (the frozen best static policy). C512 before load; P4-D4 co-tenant schedule (mod / burst / CPU / sustained 2 GiB); identical guard.

## 1. Variants

| Variant | Kind | What differs from WA | Gap |
|---|---|---|---|
| WL (seed 91) | **synthetic boundary** (long context) | 6 open sessions, prefixes 8K / 12K, turns 512 / 1,024, retire at 20,480 | 12 s |
| WB (seed 91) | synthetic boundary (many branches) | p_branch 0.25, cap 16 open | 6 s |
| WA (seed 92) | realistic agent workload, fresh seed | — | 6 s |
| WU (seed 91) | different arrival pattern | bursts of 4 requests 0.3 s apart | 6 s (per burst ×4) |
| WR (seed 91) | **realistic on-device chat** | 12 open, prefixes 0.5–1.5K, turns 96–256, retire at 4,096 | 6 s |

**All variants** include short idle periods followed by revisits (2 × 20 s, 4 LRU revisits each) and moderate external memory competition (the co-tenant schedule).

## 2. Results

| Variant | Policy | Trip | Served | Min headroom (MB) | Live KV at minimum (MB) | Live KV max (MB) | Max states | P50 / P95 TTFT (s) | Restores | Store (GB) | Speed probe (s) |
|---|---|---|---|---|---|---|---|---|---|---|---|
| WL | UNB (1st) | — | 18 / 18 | **4,548** | 756 | **1,264** | 6 | 9.6 / 30.9 | 0 | 0 | 2.94 |
| WL | OFF512 | **yes**, 114.7 s, sustained: headroom 3,569, active 8,474 MB, live KV **190 MB**, co-tenant 2,049 MB | 8 / 18 | 3,569 | 190 | 449 | 2 | 15.3 / 23.4 | 0 | 0.59 | 1.59 |
| WB | OFF512 (1st) | — | 44 / 44 | **4,247** | 442 | 540 | 7 | 1.36 / 11.7 | 18 | 1.60 | 3.59 |
| WB | UNB | **yes**, 63.2 s, sustained: headroom 4,076, live KV **442 MB**, co-tenant 2,049 MB | 10 / 44 | 4,076 | 442 | 522 | 7 | 2.2 / 8.8 | 0 | 0 | 1.56 |
| WA s92 | UNB (1st) | — | 44 / 44 | **4,519** | 446 | 862 | 8 | 0.94 / 10.2 | 0 | 0 | 2.67 |
| WA s92 | OFF512 | — | 44 / 44 | **4,365** | 356 | 530 | 7 | 0.81 / 4.4 | 11 | 0.95 | 1.59 |
| WU | OFF512 (1st) | — | 41 / 41 | **4,109** | 420 | 529 | 6 | 5.6 / 35.0 | 12 | 1.12 | 3.21 |
| WU | UNB | — | 41 / 41 | **4,157** | 485 | 1,120 | 10 | 5.2 / 16.4 | 0 | 0 | 1.65 |
| WR | UNB (1st) | — | 44 / 44 | 4,937 | 394 | 693 | 14 | 0.83 / 2.35 | 0 | 0 | 3.12 |
| WR | OFF512 | — | 44 / 44 | 5,420 | 190 | 540 | 12 | 0.48 / 2.11 | 6 | 0.41 | 1.65 |

Minimum headroom values in bold miss the 4,608 MiB margin.

**Matched OFF512 / UNB ratios** (one seed each; descriptive):

| Variant | Matched | P50 | P95 | Goodput | Policy run first |
|---|---|---|---|---|---|
| WA s92 | 44 | 0.86 | 0.43 | 1.15 | UNB |
| WL | 8 | 0.71 | 0.75 | 1.31 | UNB |
| WR | 44 | 0.59 | 0.90 | 1.05 | UNB |
| WU | 41 | 1.08 | 2.14 | 0.73 | OFF512 |
| WB | 10 | 2.24 | 2.57 | 0.52 | OFF512 |

## 3. Frozen KV-scaling rule on the variants

`analyze5.py --phasee`, results in `results/p4d5/analysis_final.json`:

| Variant | K-a (UNB trip or margin miss) | K-b (live KV ≥ 1,024 MB at that instant) | K-c (OFF512 safe there) |
|---|---|---|---|
| WL | yes | **no** (756 MB) | **no** (trip) |
| WB | yes | **no** (442 MB) | **no** (margin miss) |
| WA s92 | yes | **no** (446 MB) | **no** (margin miss) |
| WU | yes | **no** (485 MB) | **no** (margin miss) |
| WR | no | — | — |

**No variant meets K-a, K-b and K-c. KV scaling stays NO-GO** (it is not raised to CONDITIONAL GO).

## 4. Findings

1. **Live KV never reached 1 GiB at a critical instant.**
   - It did reach 1.26 GB (WL, 6 long sessions) and 1.12 GB (WU, 10 states).
   - Both times the headroom was at its minimum elsewhere: inside a long prefill or in the co-tenant hold.
   - Every guard trip in Phase E happened at 190–442 MB of live KV.
2. **Headroom minima are set by the 2 GiB co-tenant, plus the prefill transient, plus background memory.**
   - The two trips happened in the sustained block, inside or just after a prefill (WL: active 8.47 GB in a 12K-token prompt; WB: 63 s, early sessions).
   - Bounding KV does not remove that combination, and reducing KV to zero would not have avoided either trip.
   - Minima on the same WA workload were lower than in Phase C: 4.37–4.52 GB in seed 92, against 4.84–5.65 GB for OFF512 in Phase C. Background memory moved by about as much as the policies differ.
3. **OFF512 is not universally safe.** Its WL trip shows that a long-prompt prefill (8–12K tokens) during a 2 GiB co-tenant can breach the guard under any KV policy. The remaining static levers are outside KV management:
   - a smaller prefill chunk, or last-position-only logits: the full-vocabulary logits are 1 GiB per 2,048-token chunk;
   - deferring long prompts while a co-tenant holds memory.

   Neither was tested. They are recorded as the next candidates.
4. **Realistic chat (WR) is comfortable.**
   - 14 resident states, live KV ≤ 0.7 GB.
   - Minimum headroom 4.9 GB (UNB) and 5.4 GB (OFF512).
   - P95 TTFT 2.1–2.4 s.
   - OFF512 wrote 0.41 GB.
5. **Latency differences track run position more than policy.**
   - The first run of each session had a speed probe of 2.7–3.6 s, against 1.56–1.65 s for the second, despite the 120 s warm-up. The thermal transition continues past it.
   - OFF512 was faster when it ran second (P95 0.43–0.90) and slower when it ran first (2.14–2.57).
   - With one seed per variant, no latency claim is made beyond "no consistent cost either way".
6. **Correctness held in every variant.**
   - 47 restores verified, 0 silent wrong.
   - 1,335 / 1,335 live-KV re-checks equal: no branch-parent recompute occurs under UNB or OFF512.
   - Weights intact after all 10 runs.
   - Token agreement OFF512 vs UNB 1.000 on all 147 matched requests.

## 5. Scope

These are one seed per variant, on one model (gemma-4-E4B 4-bit) and one machine (MacBook Air M5, 24 GB, fanless, thermal level 2).
- WL and WB are synthetic boundary tests. WA and WR are the realistic regimes.
- Nothing here generalises to other models: a model without KV-sharing layers or sliding windows has a larger per-token KV. Nor does it generalise to other devices (an 8 or 16 GB machine has less headroom).
