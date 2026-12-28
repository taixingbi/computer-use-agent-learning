# P4-D5 final decision: active memory and KV-cache scaling under a bounded MLX allocator

**Dates:** 2026-12-24, 18:56–22:10 EST: about 3 h 15 min of the 7 h allowed. Work stopped when the questions were answered.

**Protocol:** `docs/P4D5_PROTOCOL.md`.
- Pre-registered at `b4f3ea7`, before any Phase B result was inspected.
- Frozen at `d37aab4`, before any primary run.
- Amendment 1 at freeze. Amendment 2 during seed 81 (instrument defect; nothing changed). Amendment 3 before Phase E (session order).
- Primary results at `b3fd07a`.

**Analysis:** `experiments/p4d5/analyze5.py`, hashes verified against `results/p4d5/frozen.json` before each analysis. Output: `results/p4d5/primary/analysis.json` (Phase C) and `results/p4d5/analysis_final.json` (with fault tests and Phase E).

**Primary question.** After bounding the MLX allocator cache to 512 MiB, does growth in live KV state or concurrent agent sessions create a meaningful memory-management problem that a dynamic KV controller can solve better than simple static policies?

**Answer: no, on this model and machine.**
- Live KV grows at 16 KiB per token and never exceeded 0.99 GB at any headroom minimum.
- The remaining guard events are set by co-tenants, prefill transients and background memory.
- A static 512 MiB KV budget with verified SSD offload was the only policy that kept the safety margin in every primary seed. It left nothing material for an adaptive controller to recover.

## 1. Decisions (frozen rules, protocol §8)

| Component | Decision | Basis |
|---|---|---|
| **KV scaling** | **NO-GO** | Phase C: UNB (all KV resident) tripped once and missed the 4,608 MiB margin once (K-a holds), but live KV at those instants was 838 and 987 MB, below 1,024 MB (**K-b fails**). No Phase E variant meets K-a, K-b and K-c: every Phase E trip was at 190–442 MB of live KV |
| **Static KV management** | **CONDITIONAL GO** | OFF512 passes i–v: 0 trips, no swap, 50 / 50 served, 0 silent wrong, Jain 0.84–0.98, max wait ≤ 22 s. Its P95 vs UNB of 1.68 [0.58, 2.43] fails the non-inferiority bound 1.25 (vi). CAP6 tripped; LRU512 failed fairness and max wait (75–80 s). **Best static policy: OFF512** |
| **Adaptive control necessity** | **NO-GO** | Phase D not entered (§8.3): N1 false (KV NO-GO) and N2 false. The best static policy's P95 lower bound is 0.58 (needs > 1.10); goodput upper bound 1.09 (needs < 0.95); writes 1.23 GB per run (needs > 3 GB). Either condition alone would keep Phase D closed |
| **Recovery correctness** | **INCONCLUSIVE** as coded; **CONDITIONAL GO** under the corrected R3 reading | R1 pass: 95 / 95 restores fingerprint-equal, 0 silent wrong. R2 pass: 18 / 18 injected faults detected and recovered with the reference continuation; the control without verification gave 3 / 3 silent wrong. R4 pass: weights intact in 22 runs. R3 fails as coded: 2 of 2,572 re-checks, both the Amendment 2 instrument defect. R5 fails: agreement 0.915 / 0.919 for the recompute policies; lineage-clean agreement 1.000 |
| **Overall research continuation** | **NO-GO** | Adaptive necessity NO-GO, with static management CONDITIONAL GO (§8.6). **Recommendation: close dynamic memory-controller development and move to a paper-readiness assessment** |

## 2. Answers to the six questions

**1. With the MLX allocator bounded, does live KV growth create meaningful real memory pressure?**
**Not at the pre-registered level, and not as the cause of any observed guard event.**
- **Size:** live KV is 20 MiB + 16 KiB per token per state (24 of 42 layers hold KV; 20 of those are 512-token sliding windows). That is 1 GiB per ≈ 60K resident tokens, against 6.5 GB of weights.
- **Realistic regimes:** live KV reached 0.4–1.1 GB with 8–14 states (WA, WR); 1.26 GB with 6 long sessions (WL); 1.67 GB with 11 × 8K states with no co-tenant (Phase B, still 1.5 GB above the guard).
- **It does contribute:** in Phase C, UNB missed the margin in 2 of 3 seeds where OFF512 missed none.
- **But it is not the driver:**
  - the headroom gap between the policies (0.5–1.4 GB) was as large as background variation;
  - every trip coincided with a 2 GiB co-tenant hold and a prefill transient (1.7–2 GB at 2K-token chunks; 3.1 GB at 32K);
  - in Phase E, trips occurred at 190–442 MB of KV.

**2. Does KV offloading beat recomputation?** **Yes, decisively, by every measure.**
- **Microbenchmark (B7):** verified restore is 80–230× faster than recompute from 1K to 16K tokens (0.02–0.14 s cold vs 1.7–31 s), with bit-identical KV.
- **Matched workload:** OFF512 / LRU512 P95 TTFT 0.20 [0.05, 0.49], miss-request TTFT 0.05×, goodput 2.1×.
- **Recompute also makes memory worse:** CAP6 and LRU512 held less KV than UNB yet had lower minimum headroom, because a re-prefill brings the largest transient. CAP6 tripped inside one.

**3. Does any static KV policy fail in a regime where adaptive control succeeds?**
**Not observed, and not plausible from the evidence.**
- OFF512 had no failure in the primary regime.
- Its one Phase E trip (WL, long prompts) happened with 190 MB of live KV, during a 12K-token prefill under a 2 GiB co-tenant. No KV policy, adaptive or static, removes that transient.
- Phase D was not entered.

**4. Is the benefit large enough to justify controller complexity?** **No.**
- **Ceiling:** an oracle that keeps everything resident when unpressured saves at most the 0.03–0.15 s per restored miss (OFF512 median TTFT is ~12% above UNB), plus OFF512's ~1.2 GB of writes per heavy 5 min run.
- **It would also give up the margin:** that is what made OFF512 the only safe policy, given P4-D2's 2 s detection delay.
- **Prior evidence:** P4-D2 already measured the closest design as slower than a fixed budget, for 13% fewer writes.

**5. Is there a defensible new research contribution?**
**Yes, as an empirical systems study with negative results. Not as a new controller.** The defensible claims, for this model and device:
- **a.** A decomposition of on-device LLM memory risk under MLX:
  - the allocator cache dominates and is fixed by a static bound (P4-D3 / P4-D4);
  - live KV is small in KV-shared, sliding-window models;
  - prefill transients and co-tenants set the remaining minima.
- **b.** Static bounding plus verified offload is sufficient; recompute-based eviction is harmful (slower and higher-peak).
- **c.** A verified-persistence method: offload-time fingerprints, SHA-256 manifests, partial recovery, a positive control. It had 0 silent errors in 95 restores and 18 faults, against 3 / 3 without verification.
- **d.** A pre-registered, frozen-gate methodology with honest negative outcomes across P4-D0–P4-D5.

**Limits:** one model, one fanless 24 GB machine, sequential serving, synthetic content, three primary seeds.

**6. Should this research line continue or close?**
**Close dynamic memory-controller development.**
- Keep: `set_cache_limit(512 MiB)` before load, plus a static live-KV budget with verified offload, as the runtime configuration.
- Move to a paper-readiness assessment.
- Untested **static** levers remain for the residual risk: prefill chunk size or last-position logits, and deferring long prompts while memory is held by a co-tenant. These are engineering follow-ups, not controller research.

## 3. Coverage

| Phase | Runs | Report |
|---|---|---|
| A audit and pre-registration | 1 engine probe | `P4D5_initial_audit.md` |
| B scaling | 1 session (B1–B7) + 1 smoke run | `P4D5_kv_scaling.md` |
| C static baselines | seeds 81–83 × UNB, CAP6, LRU512, OFF512 (12 runs) + 2 dev smoke sessions (seed 80) | `P4D5_static_baselines.md` |
| D adaptive necessity | **not run** (frozen entry rule) | `P4D5_adaptive_necessity.md` |
| Correctness and recovery | fault session (18 cases + 3 controls) + instrumentation in every run | §5 |
| E robustness | 5 sessions × UNB and OFF512 (WL, WB, WU, WR seed 91; WA seed 92) | `P4D5_robustness.md` |

- **Engine sessions:** 13 (audit 1, Phase B 2, Phase C 2 smoke + 3 primary, fault 1, Phase E 5).
- **Not run:**
  - Phase D (rule);
  - MINPA (contingent on D2R);
  - the B2 reuse sub-step (the projection stopped B2 at 20 states first; B4 and B7 cover it);
  - B6 at 4K × 8 rows (refused by the projection);
  - a continuous-batching server (none in the installed runtime; batching measured as a microbenchmark only).

## 4. Key measurements

| Quantity | Value |
|---|---|
| Weights (active after load) | 6,486 MB; headroom after load 8.9–9.7 GB |
| Live KV per state | 20 MiB + 16 KiB per token (32 MB at 512, 152 MB at 8K, 536 MB at 32K) |
| Prefill transient over weights | 1.0 GB (1K) / 1.73 GB (2K–4K) / 2.3 GB (16K) / 3.1 GB (32K) |
| Allocator cache | 512 MB, plus one buffer briefly (max 828 MB) |
| Branches | 0 bytes at fork; a full copy on first write (+92.6 MB at 4K), every time |
| Batched concurrency | throughput ×1.22–1.56 at B = 4–8; KV = B × per-state; peak + ≤ 1 GB; mean first token no earlier |
| Restore vs recompute | 80–230× faster (1K–16K), bit-identical |
| Phase C trips (UNB / CAP6 / LRU512 / OFF512) | 1 / 1 / 0 / 0 of 3 |
| Phase C margin met | 1 / 0 / 1 / 3 of 3 |
| Live KV at the minimum of any run | ≤ 0.99 GB (Phase C); ≤ 0.76 GB (Phase E) |
| OFF512 cost vs UNB | P50 TTFT 1.12 [1.00, 1.28]; P95 1.68 [0.58, 2.43] (driven by run position, §6); goodput 0.95 [0.83, 1.09]; 0.41–1.60 GB of writes per run (Phase C mean 1.23 GB) |

## 5. Correctness and recovery (reported separately from completion and latency)

| Check | Result |
|---|---|
| Restored KV (R1) | 95 / 95 restores (48 Phase C, 47 Phase E) fingerprint-equal to the offload-time state; 0 silent wrong; 0 fallbacks needed |
| Missing / corrupted state (R2) | delete newest chunk, truncate, corrupt delta: partial restore + 516 recomputed tokens, 0.58–0.60 s. Corrupt base, all files missing, I/O failure: full recompute, 3.2–4.2 s. 18 / 18 continuations equal the undamaged reference. Without verification: 3 / 3 silent wrong (KV and tokens) |
| Live KV (R3) | 2,570 / 2,572 idle re-checks equal. The 2 failures (seed 81, CAP6 and LRU512, `s0` at 75.6 s) are a branch request recomputing its parent without a version bump (Amendment 2). They are explained by the records (`describe.json`, `explained_by_parent_recompute`) |
| Weights (R4) | sliced fingerprint unchanged after all 22 policy runs, the Phase B session and the fault session |
| Deterministic continuations (R5) | OFF512 vs UNB: 1.000 (258 matched requests, C + E). CAP6 0.915, LRU512 0.919: every mismatch follows a recompute of that session; lineage-clean agreement 1.000 |
| Request completion vs correctness | requests that never ran (UNB 21 and CAP6 26 in seed 83, after trips; Phase E WB UNB 34, WL OFF512 10) are survival outcomes, not incorrect outputs |

## 6. Negative findings and limitations

1. **Recompute-based KV bounding is worse than no bounding on this device.** It is slower (P95 2–6×), saturates (LRU512 max wait 75–80 s), and lowers the memory minimum through re-prefill transients.
2. **OFF512 is not universally safe.** One Phase E trip (WL: 12K-token prefill under a 2 GiB co-tenant). OFF512 and UNB also missed the 4,608 MiB margin in 3 and 3 of the 5 Phase E sessions (UNB once more by a trip).
3. **The static latency gate failed on noise as much as on cost.**
   - A first-in-session slowdown persisted after the 120 s warm-up: probe 2.4–3.6 s against 1.56–1.9 s.
   - It decides the sign of the OFF512 / UNB latency ratio. Raw P95 ratios:
     - 0.43–0.90 when UNB ran first (Phase C seed 81; Phase E WA, WL, WR);
     - 2.00–2.57 when OFF512 ran first (Phase C seed 82; Phase E WB, WU);
     - 1.17 when neither did (Phase C seed 83).
   - Three seeds and ~110 matched requests cannot resolve a P95 difference of this size.
4. **Instrument defect (Amendment 2).** `DeltaStore.recompute` does not bump the state version, so the frozen R3 re-check raised 2 false alarms. Recovery is therefore INCONCLUSIVE by the frozen code. It is not a correctness failure.
5. **The 1 GiB KV materiality bar was missed narrowly once** (987 MB, seed 82). The conclusion does not hinge on it: no Phase E trip had more than 442 MB of KV.
6. **Not tested:**
   - other models, especially without KV-sharing or sliding windows, where KV per token is larger;
   - smaller-memory devices;
   - continuous-batching servers;
   - real user content;
   - contexts beyond 32K (one state) or 20K (sessions).

## 7. Safety and SSD writes

**Run conditions:**
- AC power throughout; lid open; `caffeinate -i -s`.
- C512 set before every model load (readback 536,870,912 B).
- No root, no global cache flush; only our own files' pages were dropped.

**Guard and stops:**
- The lowest headroom observed was 3,511 MB, at the guard stop of CAP6 in seed 83. Every breach was caught by the guard.
- Swap never grew in any run: 3,262 MB at start, 2,942 MB at the last session.
- Pressure level ≤ 1. Thermal level ≤ 2; the stop at 3 never triggered.
- No session stops, and no wrapper refusals.

**SSD writes (device level, all processes, every run counted, smoke runs included):**

| Phase | Device writes (GB) | Threshold (GB) |
|---|---|---|
| A | 0.063 | 1 |
| B | 0.919 | 3 |
| C | 5.934 | 10 |
| D (fault tests) | 2.551 | 4 |
| E | 5.525 | 5 (the last session started at 4.96 GB and ended 0.53 GB over the threshold; the threshold is a refusal check, Amendment 3) |
| **Total** | **14.99** | budget 25 (refusal at 20) |

Process-level writes were 12.2 GB, and store bytes (our KV files, all deleted) 12.7 GB.

**Cleanup:** no experiment process, co-tenant or work directory remains.

**LM Studio:** restored after every session to qwen/qwen3-vl-8b, context 8192, parallel 4; final health check in §8.

## 8. End state

LM Studio was verified at 22:08 EST (`results/p4d5/lmstudio_final.json`): qwen/qwen3-vl-8b, context 8192, parallel 4, status idle. The health prompt "Reply with the single word OK." returned "OK" (finish reason stop, 0.2 s).

The repository is committed locally; nothing is pushed.
