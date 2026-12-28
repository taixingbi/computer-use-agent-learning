# P3-C: Cache-aware adaptive context selection (fixed resource limits)

**Gate outcome (frozen rules): NO-GO for the adaptive controller as frozen.**

| Criterion | Result |
|---|---|
| C1 vs `topk` | Fails |
| C2 vs `full` | Fails |
| C3 safety | Passes |

The draft gate also fails on both criteria.

The controller is about half the latency of top-K retrieval at equal measured accuracy. But it does not show non-inferiority within −5 pp. It is more accurate than the chronological full-evidence baseline, but 20% slower than it. Against the simplest cache-friendly baseline, `stable` (an append-only working set), it gives no detectable improvement.

Everything was run on one MacBook Air M5 (24 GB) on AC power:
- LM Studio with the MLX engine;
- Gemma 4 E4B at 32K context, parallel 1;
- Nomic v1.5 embeddings.

The protocol is `docs/P3C_PROTOCOL.md`. Its frozen hashes are in `datasets/p3c/MANIFEST.json`, and it was committed at `9952ace` before the held-out run.

## 1. Why P3-C was run (decision D1)

P3-R found no detectable resource-pressure effect within the tested safe operating range. That outcome was not covered by P3-R's pre-registered decision rules. P3-R's gate definitions are preserved unchanged.

The decision to run P3-C with fixed resource limits is recorded in `docs/RESEARCH_DECISIONS.md` as research decision D1. It is a later research decision, not a passed P3-R gate. Reactive and predictive resource-aware controllers are deferred, not abandoned. P3-R does not show that memory pressure is irrelevant. It shows only that no effect was detected inside the guarded range.

## 2. Calibration (dev data only; `results/p3c/calibration.json`)

| Item | Result |
|---|---|
| Prompt-cache capacity per loaded context | Fitted budgets of 432, 780 and 1,652 MiB at 8K, 16K and 32K. That is about 0.92× the engine's own disk-cache budget (0.11 GiB per 2K) at every context. Estimator exact-match was 0.994, 1.000 and 1.000 on the capacity runs. P2-G's single value of 1,600 MiB lies inside the 32K argmax range [1552, 1752]. |
| Re-check on the P3-R dev R4 traces | 0.917 exact, unchanged from 1,600 MiB. The remaining mismatch is one high-occupancy block where the estimator predicts eviction too early. It errs on the conservative side, and the mechanism is not fully captured. |
| Cached-prefix TTFT error | P2-G underpredicted cached-prefix TTFT by 0.15–0.31 s. The fix adds a correction term (0.285 s base, plus small per-1K terms for cached and uncached tokens), fitted on P3-R dev R3 + R4. Cached MAE fell from 0.265 to 0.033 s in-fit, and from 0.226 to 0.057 s on the separate capacity runs. |
| Memory cost | The measured 112 MB per 1K prompt tokens (plus 794 MB fixed) is retained. |
| Prompt cap | 10,000 tokens. It follows from 5,000 MB minimum available − 1.25 × (794 + 112·P/1K) ≥ 2,600 MB. A dispatch guard re-checks the same rule before every request. |
| Unexpected finding: cold-prefill slowdown | In back-to-back capacity runs, cold TTFT rose about 30% after roughly 15 requests and then stayed flat: 16K went from 1.35 to 1.81 s and 32K from 2.92 to 3.72 s; 8K showed no change. Time per output token stayed flat and no thermal warning was recorded. The onset coincides with the prompt cache filling. The cause could not be separated, so this is not attributed to thermals. The controller handles it with an online drift scale (median of the last 5 observed ÷ predicted ratios). |

## 3. Workload and strategies

- **Personas.** Four LongMemEval users are pooled into one memory. Their sessions must all predate their questions (date rule). Raw history is about 20–32K tokens per persona.
  - Dev: 16 personas from the P3-A held-out users.
  - Held-out: 24 personas from 270 never-used ids, in 12 single units and 6 interleaved pairs (seed 5201).
  - Because of the date rule, question types are not balanced across personas.
- **Turn script.** 10 turns per persona in the order first, repeat, new topics, returning topics. This covers repeated questions, topic changes, returning topics and growing history. Interleaved pairs alternate two personas over 20 requests. Decoding is greedy with up to 128 tokens.
- **Strategies.** All strategies share the same retrieval index and prompt layout, and the same 10K cap.

| Strategy | What goes in the prompt |
|---|---|
| `topk` | Top-10 raw rounds, re-retrieved every turn |
| `full` | Extracted memories plus the most recent raw rounds that fit the cap, fixed once per session |
| `compact` | Extracted memories only |
| `hybrid` | Memories plus the top-5 query excerpts |
| `stable` | An append-only working set that resets when it would exceed the cap |
| `adaptive` | Picks among {topk, hybrid, extend, reset, full} each turn |

- **The adaptive controller** (`src/adaptive_memory/policies/context_selection.py`):
  - Evidence requirement: the top-5 retrieved rounds must be present.
  - Feasibility: the prompt must fit the cap and the headroom rule.
  - Cost: predicted cached and uncached tokens come from the cache estimator, and TTFT from the corrected cost model.
  - Objective: the current turn's predicted TTFT plus a one-step lookahead, weighted by the session's online reuse rate.
  - It never uses gold answers, gold evidence or future requests.

## 4. Dev findings (before the freeze)

1. **Picking the cheapest option per turn never pays off.** Without lookahead, the controller chose `hybrid` on 158 of 160 turns, because it was always the cheapest for the current turn. It never built a reusable prefix. Session latency was 25.1 s, against 17.7 s for `stable` and 16.3 s for `full`.
2. **A one-step lookahead fixes this on dev.** The objective adds the predicted next-turn cost, weighted by the observed reuse rate. Session latency fell to 15.9 s, with accuracy 0.431 and coverage 0.80. The lookahead was added after seeing dev data, and the protocol records that.
3. **The gate was revised before the freeze.** The draft gate required the controller to be faster than `full`. But `full` is fast because it drops most query evidence (coverage 0.36 on dev). The revised gate has three criteria:
   - **C1 (vs `topk`):** latency upper CI < 1, Holm p < 0.05, and accuracy lower CI > −0.05.
   - **C2 (vs `full`):** accuracy lower CI > 0, and latency upper CI ≤ 1.10.
   - **C3:** no safety aborts, and no over-cap or integrity violations.

   On dev, the revised gate gave CONDITIONAL GO: C1 held, and C2 failed narrowly (latency upper CI 1.105). The 1.10 margin was deliberately left unchanged. The draft gate's outcome is reported next to the revised one.

## 5. Held-out results (`results/p3c/analysis_heldout.json`)

**Run integrity:**
- 1,440 of 1,440 requests completed, all on AC power at 100% battery, with Low Power Mode off.
- 0 errors, 0 skips, 0 guard waits, 0 over-cap prompts, 0 integrity violations and 0 safety aborts.
- Prompt-token counts matched the local tokenizer on every request, and all 1,440 requests were aligned with the server log.
- 20 answers hit the 128-token limit (`full` 5, `compact` 6, `stable` 5, `adaptive` 4). They were scored as written.

**Per strategy.** n = 240 questions per strategy; "Cached" is the server-reported share of prompt tokens served from cache.

| Strategy | Acc. (strict) | Acc. (normalized) | Evidence coverage | Incorrect abstention | TTFT P50 / P95 (s) | E2E P50 (s) | Prompt mean / max | Cached | Retrieval (s) | Session (s) | Peak footprint (MB) |
|---|---|---|---|---|---|---|---|---|---|---|---|
| topk | 0.358 | 0.383 | 0.86 | 0.40 | 3.31 / 3.80 | 3.56 | 4,127 / 4,850 | 0.03 | 0.038 | 36.0 | 9,579 |
| full | 0.271 | 0.321 | 0.23 | 0.45 | 0.54 / 4.94 | 0.76 | 7,870 / 8,618 | 0.88 | — | 15.2 | 9,838 |
| compact | 0.292 | 0.275 | 0.00 | 0.43 | 0.43 / 0.90 | 0.64 | 1,475 / 3,104 | 0.77 | — | 8.8 | 9,269 |
| hybrid | 0.325 | 0.367 | 0.71 | 0.26 | 1.88 / 2.41 | 2.22 | 3,366 / 4,723 | 0.34 | 0.038 | 23.9 | 9,527 |
| stable | 0.333 | 0.383 | 0.72 | 0.26 | 0.62 / 2.37 | 1.50 | 6,783 / 9,923 | 0.84 | 0.037 | 17.4 | 9,949 |
| **adaptive** | **0.358** | **0.400** | 0.71 | **0.24** | 0.66 / 2.23 | 1.66 | 3,550 / 7,111 | 0.65 | 0.039 | 18.0 | 9,685 |

Minimum available memory during the run was 4,350 MB (`full`). Adaptive's controller overhead was 0.043 s per turn.

**Adaptive versus each baseline.** 18 units; latency is the geometric-mean session ratio (adaptive ÷ baseline), so below 1 means adaptive is faster. Intervals are unit-cluster bootstrap 95% CIs. P-values are exact sign-flip tests; Holm correction is applied to the two primary comparisons only.

| Baseline | Latency ratio [95% CI] | p (Holm) | Accuracy diff [95% CI] | Coverage diff |
|---|---|---|---|---|
| **topk** (primary) | 0.483 [0.443, 0.543] | <0.001 (<0.001) | +0.000 [−0.075, +0.082] | −0.15 |
| **full** (primary) | 1.203 [1.118, 1.289] | <0.001 (<0.001) | +0.088 [+0.036, +0.144] | +0.49 |
| stable | 1.044 [0.981, 1.114] | 0.30 | +0.025 [0.000, +0.070] | −0.00 |
| hybrid | 0.736 [0.670, 0.828] | <0.001 | +0.033 [0.000, +0.087] | +0.01 |
| compact | 2.225 [1.987, 2.430] | <0.001 | +0.067 [−0.021, +0.152] | +0.71 |

**By mode** (secondary):
- Single personas, vs `full`: latency 1.14 [1.03, 1.29], accuracy +12.5 pp [+5.0, +21.7].
- Interleaved pairs, vs `full`: latency 1.27 [1.19, 1.35], accuracy +5.0 pp [−1.7, +10.0].
- Vs `topk`, adaptive is faster in both modes (0.54 and 0.43). Its accuracy CI includes −10 pp in both modes.

**Gate:**

| Criterion | Test | Result |
|---|---|---|
| C1 vs `topk` | Latency and Holm parts | Met |
| | Accuracy lower CI −0.075 > −0.05 | **Not met** |
| C2 vs `full` | Accuracy lower CI +0.036 > 0 | Met |
| | Latency upper CI 1.289 ≤ 1.10 | **Not met** |
| C3 | Safety | Met |
| Draft gate | Faster than both baselines; non-inferior to both | Not met; not met |
| **Decision** | | **NO-GO for the adaptive controller** |

**Controller behaviour.**
- Choices: 168 reset and 72 extend. Every turn-0 and turn-1 choice was extend; from turn 2 on, reset dominates (75–100% per turn). It never chose `topk`, `hybrid` or `full`.
- The cache estimator's online exact-match was 1.0.
- The controller's online TTFT error was 0.119 s MAE, with the drift scale applied.

![quality vs latency](figures/p3c/quality_latency_heldout.png)
![cached by turn](figures/p3c/cached_by_turn_heldout.png)

## 6. Interpretation and negative findings

1. **Adaptive versus `topk`: faster at equal measured accuracy, but non-inferiority is not shown.** Adaptive halves session latency at the same point accuracy (0.358 vs 0.358). The accuracy CI is too wide to establish non-inferiority within −5 pp with 18 units and 240 questions. Adaptive also has 15 pp less evidence coverage than `topk`, because 5 query excerpts replace 10. That this costs no accuracy here is an observation; it is not demonstrated equivalence.
2. **Adaptive versus `full`: more accurate, but slower than the margin allows.** `full` pays one cold prefill of about 5 s and then reuses a fixed 7.8K block at 97% cached. It is fast because its evidence never changes, which also gives the lowest coverage (0.23) and accuracy. Adaptive resets its working set on most turns after turn 1. Each reset costs about 1.7–2.0 s of cold prefill on the reset turns (see the TTFT-by-turn figure).
3. **The controller added nothing over `stable`.** Latency ratio was 1.04 [0.98, 1.11] and accuracy +2.5 pp [0, +7]. In practice the lookahead controller reproduces the append-and-reset behaviour of the `stable` baseline with smaller prompts. Measured in session latency, the online cost model and lookahead give no detectable gain over that heuristic. This is the main negative finding.
4. **The dev result did not transfer.** On dev, adaptive vs `full` was 0.99 [0.91, 1.105]; on held-out it was 1.20 [1.12, 1.29]. `full` behaved almost identically on both sets (TTFT P50 0.53 vs 0.54 s). Adaptive was slightly slower on held-out: turn-0 prompts were about 3.2K vs 2.8K tokens, and per-turn TTFT was a little higher. The dev pass of the 1.10 margin was already marginal, with 16 personas. No further cause was established, and held-out data was not used to look for one beyond these descriptive comparisons.
5. **The cost-model correction did not transfer to these workloads.** On P3-C prompts, the corrected model still underpredicts:
   - Cached-prefix MAE is 0.197 s with a +0.155 s bias on held-out (0.204 s on dev), against 0.03–0.06 s on the calibration data.
   - Cold MAE is 0.573 s, against a ~0.55 s bias that the correction does not address.

   The online drift scale absorbed most of this for the controller (0.119 s MAE). Even so, the offline-calibrated model is not accurate enough on new prompt shapes without online correction.
6. **The capacity calibration was not exercised.** At 32K loaded context the workload never approached cache capacity. Both the calibrated budget and P2-G's 1,600 MiB scored 1.0. P3-C therefore gives no evidence for or against the calibration.
7. **Accuracy is low for every strategy (0.27–0.36 strict).** This reflects the 4B-parameter reader and the pooled 4-user personas, as also seen in P2-D and P3-A. Gains of about 3 pp are within noise at this sample size.

## 7. Limitations

- One device, model, runtime and power state (AC only). Mac mini evaluation remains deferred.
- `full` is capped at 10K tokens, so it covers only the most recent rounds. It is the strongest *cache-friendly* chronological baseline under the safety limits, not a true full-history baseline.
- Personas pool four LongMemEval users, which is an artificial mixture. The date rule also skews question types.
- Requests within a unit run strictly one after another (parallel 1). There is no cache contention between sessions; that is roadmap item 4.
- The lookahead and the gate revision were both decided after dev, before the freeze, and are documented in the protocol. The held-out set was used once.
- The cold-prefill slowdown in the capacity runs remains unexplained.
- Resource readings are coarse (vm_stat and process footprint). No GPU utilisation, temperature, power draw or internal cache-hit counters were measured or claimed. Cached-token counts come from the LM Studio server log.

## 8. Recommendation at the P3-C gate

Under the frozen rules, the cache-aware adaptive controller is **NO-GO**. The held-out pool used here is now spent for tuning purposes.

What carries forward:
- **The calibrated cost components:** cache capacity, cached TTFT correction, 10K cap and dispatch guard. These are validated and safe; the 1,440-request run had no guard trips.
- **The baseline finding:** on this hardware, `stable` (append-only with reset) and `hybrid` are the strong practical baselines. `stable` has 0.72 coverage at 17.4 s per session, against 36.0 s for `topk`.
- **A specific negative result:** the online-cost controller does not beat `stable`, and it loses to `full` on latency through repeated cold resets.

Proposed next steps, for approval (none started):
1. Proceed with roadmap item 2 (dynamic memory lifecycle), using `stable` and `hybrid` as the context-selection baselines instead of the adaptive controller.
2. Optionally, pre-register a P3-C2 aimed at reset cost. For example, a two-tier prompt where memories form a never-reset prefix and query evidence goes in a suffix. It would need a newly drawn held-out pool; about 170 never-used ids remain, subject to the date rule.
3. Revisit cost-model generalization (the cold and cached bias on new prompt shapes) before any controller relies on offline predictions without online correction.

LM Studio was restored afterwards to `qwen/qwen3-vl-8b`, 8K context, parallel 4. No frozen P2-G, P3-A or P3-R artifacts were modified.
