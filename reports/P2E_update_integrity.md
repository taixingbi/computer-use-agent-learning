# P2-E: Update integrity (merge-overwrite fix), MacBook Air M5, Gemma 4 E4B

**Bottom line.** The update-integrity method (M2u) achieves its deletion goal on the held-out test. Its QA improvements on dev **do not generalize**.

- **Deletion integrity holds.** Across 16 held-out dialogues, M2u leaves **0** active memories that contain forgotten content; every other method leaves 8.
- **QA does not improve.** On the frozen test, M2u used alone scores 0.820 QA against 0.980 for the plain P1 pipeline (M0). With raw-evidence fallback (M5u) it scores 0.955, which is not better than M0 or M5.
- **Dev rounds overfitted.** The three dev iterations took M2u from 0.83 to 1.00 on dev. Test diagnostics show two failures that dev did not expose, both reported below.

The P2-A test results are unchanged; this run uses its own datasets (`datasets/p2e/`).

## Data and protocol

| Item | Value |
|---|---|
| Generator | `src/adaptive_memory/datasets/synth_update.py`, synthetic only. Entity pools are disjoint from P2-A apart from generic words |
| Dev | seed 20000, template C, 8 dialogues, 132 facts, 100 questions (sha256 `00a09a2a…`) |
| Test (frozen) | seed 30000, template D (different phrasings), 16 dialogues, 264 facts, 200 questions (sha256 `f2dca1f3…`, checked before the run). **Run once.** |
| Categories | atomic, multi-fact, partial update (sister's city; employer only, job kept), numeric update (rent), precise numbers (bike frame), temporal update (reschedule), conflict (home city, departure phrasing), negation, preference, forget |
| Methods | M0 = P1 pipeline; M3 = P2-A structured + canonical write + evidence; M5 = M3 + raw-evidence fallback; **M2u** = structured update prompt + slot-level `update_integrity` + forget cascade + merge-on-update (dev2) with date-aware validation (dev3); **M5u** = M2u + raw-evidence fallback |
| Runtime | Gemma 4 E4B, temperature 0, seed 1234, AC power, `caffeinate`. Same QA scorer as P2-A (unchanged) |
| Statistics | paired exact McNemar per question; 95% CIs from a dialogue-clustered bootstrap (5,000 resamples). Results are exploratory: one model, synthetic data |

## Dev history (dev only; no test data used)

| Round | Change to M2u | M2u QA | M5u QA | Fact recall | Stale memories | Forgotten leaks |
|---|---|---|---|---|---|---|
| dev1 | slot-level update integrity + forget cascade (code from commit 93cb286) | 0.83 | 0.97 | 0.932 | 5 | 0 |
| dev2 | + **merge-on-update**: LLM rewrites the old memory changing only the superseded detail, accepted only if a deterministic check passes | 0.99 | 1.00 | 0.989 | 5 | 0 |
| dev3 | + dates counted as single units in the check; "date/time/day" ignored when comparing slot names | 1.00 | 1.00 | 1.000 | 1 | 0 |

**dev1 baselines:** M0 0.88, M3 0.77, M5 0.96.

**dev1 failure analysis.** Every M2u QA error came from two patterns:
1. A same-slot UPDATE replaced "The user's sister Rosalind lives in Valparaiso" with "Rosalind moved to Cluj", so the sister relation was lost.
2. On a partial update the job title was correctly protected, but the change was stored as a separate "switched employers" record next to the stale employer.

**dev2 residual.** Reschedules left the old date active: 5 stale memories. The merge was rejected because the validator split ISO dates into separate numbers, and because the slot names `bike_fitting` and `bike_fitting_date` did not match.

**dev3 residual.** One stale reschedule remains (edev-003). It was left unfixed, and the method was frozen.

The dev1, dev2 and dev3 runs are kept in `results/p2e/dev_dev{1,2,3}/`; `--no-merge` reproduces dev1.

## Frozen test results (16 dialogues, 200 questions; `results/p2e/test_final/`)

| Metric | M0 | M3 | M5 | M2u | M5u |
|---|---|---|---|---|---|
| QA accuracy | **0.980** | 0.775 | 0.970 | 0.820 | 0.955 |
| Answerable accuracy | 0.977 | 0.744 | 0.966 | 0.795 | 0.949 |
| Abstention accuracy | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 |
| Forget questions | 8/8 | 8/8 | 8/8 | 8/8 | 8/8 |
| Fact recall (store) | **0.983** | 0.858 | 0.858 | 0.892 | 0.892 |
| Fact precision (store) | 0.940 | 0.878 | 0.878 | **0.962** | **0.962** |
| Entity preservation | **0.992** | 0.898 | 0.898 | 0.875 | 0.875 |
| Date preservation | 0.875 | 1.000 | 1.000 | 1.000 | 1.000 |
| Stale memories (store) | **0** | 7 | 7 | 6 | 6 |
| **Active memories leaking forgotten content** | 8 | 8 | 8 | **0** | **0** |
| Raw turns of forgotten content still retrievable by fallback | n/a | 0 | 0 | 0 | 0 |
| LLM calls per turn | 2.16 | 2.47 | 2.47 | 2.44 | 2.44 |
| Ingest seconds per turn (mean) | 4.56 | 7.98 | 7.98 | 7.23 | 7.23 |
| Answer seconds (median) | 1.31 | 1.18 | 1.51 | 1.25 | 1.47 |
| Fallback rate | – | – | 0.300 | – | 0.225 |

### Paired comparisons (answer correctness, test)

| Comparison | Difference | 95% CI (dialogue bootstrap) | Discordant (a only / b only) | Exact McNemar p |
|---|---|---|---|---|
| M2u − M3 | +0.045 | [+0.000, +0.094] | 27 / 18 | 0.23 |
| M5u − M5 | −0.015 | [−0.035, +0.005] | 2 / 5 | 0.45 |
| M5u − M0 | −0.025 | [−0.050, +0.000] | 4 / 9 | 0.27 |
| M2u − M0 | −0.160 | [−0.205, −0.116] | 3 / 35 | <0.001 |
| M5u − M2u | +0.135 | [+0.105, +0.167] | 27 / 0 | <0.001 |
| M5 − M0 | −0.010 | [−0.040, +0.020] | 4 / 6 | 0.75 |

On this test set, P2-A's finding that the fallback (M5) beats the P1 pipeline (M0) by +0.044 does **not** replicate: the difference is −0.010. Here M0 is much stronger than on dev, with fact recall 0.983 against 0.864 on dev, because template D's phrasing suits the P1 extractor.

### Per-category test accuracy

| Category | M0 | M3 | M5 | M2u | M5u |
|---|---|---|---|---|---|
| partial_update | 31/32 | 5/32 | 26/32 | 15/32 | 23/32 |
| partial_update_preserved | 32/32 | 18/32 | 32/32 | 29/32 | 32/32 |
| preference | 16/16 | 16/16 | 16/16 | **0/16** | 16/16 |
| conflict | 16/16 | 13/16 | 16/16 | 16/16 | 16/16 |
| temporal_update | 14/16 | 16/16 | 16/16 | 16/16 | 16/16 |
| negation | 15/16 | 16/16 | 16/16 | 16/16 | 16/16 |
| atomic/entity, missing, numeric, precise number, forget | all methods ≥ 15/16 | | | | |

## Test failure diagnosis (post hoc; NOT used to change the frozen method)

1. **Preferences: M2u extraction is empty (16/16 turns).** "Nothing beats Georgian-Armenian cooking for me" (template D) produced no records from the update-oriented extraction prompt. The prompt lists slot names, none of which is a preference. M3 uses the same structured fields with the P2-A prompt and captured all 16. This is a prompt-generalization failure, invisible on dev because the dev phrasing ("X is my absolute favourite") extracts fine.
2. **Merge validator accepts an *additive* update as a replacement.** "The user's sister is Henrike" followed, in the same turn, by "The user's sister is in Cuenca": the LLM chose UPDATE, and the merge "The user's sister is in Cuenca" dropped the name. The check allows one lost key unit (meant for the replaced value), so it accepted. The correct rule allows a loss only when the new fact supplies a value of the same kind. Merge totals on test: 61 accepted, 14 rejected.
3. **Relocation and reschedule recorded as ADD.** Phrasings such as "Henrike relocated to Ljubljana. (date: 2026-03-30..2026-04-05)" and "rescheduled to 17 April" sometimes became ADDs next to the old value, leaving 6 stale memories. QA mostly still chose the newer value (temporal_update 16/16), but the store is not clean. This matters for P3, where stale content may not enter the prompt.

Any fix for items 1–3 needs a **new held-out split** to be evaluated. Re-scoring this test set after changing the method would be tuning on test.

## Deletion and evidence integrity

- **Forget cascade.** M2u deletes the target memory and every active memory that names the forgotten entity, in the same transaction. On test, **0** active memories leaked forgotten content, against 8 for M0, M3 and M5. That is the only P2-E effect that holds on held-out data.
- **Raw evidence.** For M3, M5, M2u and M5u, 0 raw turns containing forgotten content remained retrievable, and the M5/M5u fallback answered 8/8 forget questions correctly with no leak.
- **Version history.** Superseded and deleted versions keep provenance, timestamps and evidence links (lineage, version, created_at and evidence_verified are unit-tested). Per the P2 deletion audit, old LanceDB versions and the SQLite rows of superseded and tombstoned memories still hold the content. Only `hard_purge` removes it. **No permanent-deletion claim is made** for the default tombstone mode.

## Conclusions

1. **The original merge-overwrite flaw (F1)** is fixed at the mechanism level: unit tests and dev cover slot integrity, merge with preservation checking, and the lineage kept on supersede. On held-out data, the full M2u pipeline introduces new failures (items 1–2) and does not improve QA.
2. **Use M2u only for deletion integrity.** The forget cascade generalizes; the update-oriented extraction prompt and the merge validator do not yet.
3. **For P3.** The invariant "no stale or deleted content in the prompt" cannot be met by any method tested here; all of them have 6–8 stale memories or leaks. P3 needs a store-correctness gate as well as answer accuracy.

## Files

- Data: `datasets/p2e/{p2e_dev.json, p2e_test.json, MANIFEST.json}`
- Runs: `results/p2e/dev_{smoke,dev1,dev2,dev3}/`, `results/p2e/test_final/` (raw.jsonl, summary, paired.json, figures, failure_examples.json); consoles `results/p2e/console_*.log`
- Code: `memory/p2_methods.py` (slot_key, same_slot, drop_departures, MERGE_SYSTEM, key_units, merge_ok, merge_update), `memory/pipeline.py` (merge_update / update_integrity / forget cascade), `scripts/p2a_fidelity.py --dataset p2e`
- Tests: `tests/unit/test_p2e.py` (9 tests)
