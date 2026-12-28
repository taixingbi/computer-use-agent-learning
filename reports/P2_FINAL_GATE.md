# P2 final gate: GO/NO-GO for P3

**Scope.** P2-A memory fidelity, P2-B LongMemEval pilot, P2-C prefix reuse, P2-D reader capability, P2-E update integrity, and the deletion audit. Everything ran on one device (MacBook Air M5, 24 GB, LM Studio/MLX) with Gemma 4 E4B (Qwen3-VL-8B as a second reader in P2-D) and synthetic data or public LongMemEval only. Results are exploratory: small n, one device, local string scoring, and no validated judge.

## Recommendation

**Conditional GO for a narrowed P3: cache-aware memory organization**, evaluated as fixed baselines B0–B4 first, and **only after the P2-F cross-device gate**.

**NO-GO for a learning controller** (bandit or RL) at this point. The quality signals it would optimize are not yet reliable:
- no human-validated LongMemEval judge;
- P2-E dev gains that did not transfer to test;
- no method free of stale or deleted content in the store.

## Gate questions

### 1. Does evidence-preserving memory improve answer accuracy? Mixed; not established

| Evidence | Result |
|---|---|
| P2-A test (16 dialogues, 182 questions) | Structured + raw-evidence fallback (M5) 0.940 vs P1 pipeline (M0) 0.896: +0.044, dialogue-bootstrap CI [+0.011, +0.079], McNemar p = 0.15. M5 vs structured-only M3: +0.071, p < 0.001 |
| P2-E test (16 dialogues, 200 questions, new template) | **Not replicated:** M5 − M0 = −0.010 [−0.040, +0.020]; M5u − M0 = −0.025 [−0.050, 0.000]. The fallback still rescues structured memory: M5 − M3 = +0.195, M5u − M2u = +0.135, both p < 0.001 |
| P2-B LongMemEval pilot (n = 70 answerable) | Struct + fallback 0.457 vs Raw RAG 0.414 (p = 0.45). Structured alone 0.300. Oracle 0.400 |
| P2-D (Qwen reader) | Struct + fallback 0.543 vs Raw RAG 0.529. The stronger reader does not help structured-only memory (0.329) |

**Conclusion.**

- **What does hold:** raw evidence is necessary to recover what extraction loses. The fallback consistently and significantly fixes structured-only memory.
- **What is not shown:** that evidence-preserving memory beats a simple pipeline or plain RAG. The difference sits within ±0.05 and changes sign across test sets.
- **Where the binding limits are:**
  - reader capability on LongMemEval (P2-D: Qwen +0.17 on oracle evidence);
  - extraction recall, which depends on phrasing (P2-E: M2u extraction got 0/16 on test preference questions);
  - store hygiene: every method kept 6–8 stale or forgotten items on P2-E test, except that M2u and M5u had 0 forgotten leaks.

### 2. Does partial prefix reuse give meaningful latency benefits? Yes, on this device; inferred from timing

- **Sweep.** TTFT on 16K prompts falls roughly in proportion to the shared prefix: 12.8 s (0%) → 7.7 s (50%) → 2.1 s (90%) → 0.78 s streamed (100%). The fully cached latency without holdback is 0.37 s.
- **Paired ratios.** Matched in time, the measured-to-prime ratio tracks the uncached fraction: 0.79 / 0.55 / 0.30 / 0.14.
- **Fit.** TTFT ≈ 1.20 s + 0.728 ms × uncached tokens (R² 0.97).
- **Fragility.** One edit near the start, or a reorder, removes the whole benefit (14–15 s).
- **Caveats:**
  - one device and one runtime;
  - no cache-hit telemetry;
  - absolute cold TTFT drifts by up to 1.6× with sustained load (9.2 → 15 s; no OS thermal warning recorded, so no throttling claim);
  - at short contexts the absolute gain is small (≈ 1 s at 4–6K tokens).

### 3. Does stable memory organization help under realistic multi-session workloads? Latency: yes. Quality: untested

- **P2-C 8-turn workload (4–6K tokens).** A stable memory block gave a mean TTFT of 0.82 s on turns 1+ and a session E2E of 15.9 s. Relevance re-ranking each turn gave 4.15 s and 39.1 s; tail placement gave 3.80 s and 36.9 s, about 2.5× slower.
- **What is not measured.** The workload used synthetic filler memories with no QA, so the accuracy and staleness cost of a stable layout is unknown. That is P3's first experiment (B0–B4, `docs/P3_CACHE_AWARE_MEMORY.md`), under the rule that no stale, conflicting or deleted memory may stay in the prompt to protect the prefix.

### 4. Is a cache-aware adaptive controller justified by measured results? Not yet

**For:**
- prefix-reuse savings are large and predictable from uncached tokens (Q2);
- layout choice changes session latency 2.5× (Q3);
- reader choice is a real quality–latency axis (P2-D: Qwen gives +0.11–0.17 accuracy on raw-evidence conditions at about 2.7× prefill time).

**Against or unknown:**
- no measurement yet that adapting beats the best *fixed* layout on both quality and latency;
- the latency model is not yet validated on a second device (P2-F);
- quality labels are noisy (strict vs lenient differ by 0.07–0.14; human labels pending).

**Required before an adaptive controller:**
1. P2-F shows that prefix benefits and the cost model transfer, with or without per-device recalibration.
2. B0–B4 fixed baselines are evaluated on a new interleaved-QA synthetic dataset, with store-correctness gates.
3. Human labels validate the LongMemEval scorer on the blinded P2-B/P2-D templates.

## Failure taxonomy (updated)

| ID | Failure | Where observed | Status |
|---|---|---|---|
| F1 | Merge-overwrite: an UPDATE replaces a multi-attribute memory and loses facts | P2-A (M2/M3 location recall 0.56) | Mechanism fixed (slot integrity + merge with preservation check). Not shown to improve QA on held-out P2-E |
| F2 | Departure phrasing stored as a fact ("left X") next to the new value | P2-A | `drop_departures` on dev; the residual is part of P2-E's 6 stale items |
| F3 | Relative dates lost or not resolved | P2-A M0 date preservation 0.56 (P2-E test 0.875) | Structured methods 1.00 with code-side resolution |
| F4 | Deleted content survives in old LanceDB versions and SQLite rows | Deletion audit | `hard_purge` removes the bytes; tombstone mode does not. No permanent-deletion claim |
| F5 | Forgotten entity survives in other memories | P2-E: 8 leaks for M0, M3, M5 | Forget cascade: 0 leaks for M2u/M5u on test (holds) |
| F6 | Merge validator accepts an *additive* update as a replacement (drops a name) | P2-E test (post hoc) | Open; needs a new held-out split |
| F7 | Update-oriented extraction prompt drops preference statements in unseen phrasing | P2-E test, 0/16 | Open; dev did not show it (dev saturation and overfitting) |
| F8 | Reschedule or relocation stored as ADD; old value stays active (stale) | P2-E dev3 (1), test (6) | Open; matters for the P3 prompt-correctness invariant |
| F9 | Reader abstains or aggregates wrongly over long multi-session evidence | P2-B/P2-D: Gemma 2/19 multi-session on oracle | Reader-capability limit (Qwen 8/19, 11/19 on answer turns) |
| F10 | Stronger reader answers unanswerable questions | P2-D Qwen: correct abstention 0.90 (0.80 with struct + fallback) | Trade-off; report alongside accuracy |
| F11 | Encouraging prompt harms the small reader | P2-D Gemma −0.21, p = 0.001 | Keep the strict "I don't know" rule |
| F12 | Streamed TTFT/TPOT misreport: server holds back the first chunk and flushes about 16 tokens at the end | P2-C §5 | Measurement rule: TTFT from `max_tokens=1`; decode rate from median inter-chunk gap. P0 interpretation corrected (artifacts unchanged) |
| F13 | Cold-prefill drift with sustained load on a fanless device | P2-C §4 | Time-matched pairing; drift features in the cost model |
| F14 | Underpowered adapter drains the battery under GPU load | safety events (8 W adapter) | Power guard: AC and adapter ≥ 30 W, else 20% floor |

## Statistics and process

- **Paired comparisons:** exact McNemar, with bootstrap CIs (clustered by dialogue for synthetic data; over questions for LongMemEval).
- **Held-out discipline:** each held-out test (P2-A, P2-E) ran once, after dev-only changes were frozen. P2-E dev reached 1.00 and did not transfer, which is reported as a negative result.
- **No official LongMemEval scores.** The local judge is not validated. Blinded annotation templates exist (`results/p2b/pilot/human_label_template.csv`, `results/p2d/pilot/annotation_blinded.csv`) and are unlabelled.
- **Safety.** Safety events are in `results/p2/safety_events.jsonl`. No safety abort occurred during the P2-C/D/E measurement runs. Long runs used `caffeinate -i -s`, which leaves display sleep allowed.

## LM Studio state

The user's original configuration was Qwen3-VL-8B loaded at context 8192, parallel 4, with Gemma unloaded. P2-F's MacBook runs need Gemma at 32768 / parallel 1, so the original state will be restored after the MacBook-side P2-F runs, not at this gate.

## Reports

`P2A_memory_fidelity.md`, `P2B_longmemeval_pilot.md`, `P2C_prefix_reuse.md`, `P2D_reader_capability.md`, `P2E_update_integrity.md`, `P2_deletion_audit.md`. P3 preparation is in `docs/P3_CACHE_AWARE_MEMORY.md`.
