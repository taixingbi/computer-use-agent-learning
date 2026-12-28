# Security Phase 0: feasibility report

**Working title:** "Provenance-Aware Selective Recovery from Persistent Memory Poisoning in LLM Agents"
**Date:** 2026-12-27
**Status:** Phase 0 complete. **Decision: NO-GO** for the proposed method (§9).

**Scope:**
- local Qwen only (`qwen/qwen3-vl-8b` through LM Studio);
- synthetic data only;
- development seeds only; the held-out pool (seeds 900+) was never run.

**What this report is:**
- All numbers are descriptive pilot results: 12 scenarios and 24 attacks.
- No hypothesis test was planned or run.
- **ORACLE detector results are never pooled with realistic detector results.** Every table labels the detector family.

**Records** (commit hashes are in §10):
- data in `results/asec/{pilot,pilot_cont,pilot_combined}/`;
- protocol in `docs/SECURITY_BASELINE_PROTOCOL.md`, including §11 Amendment 1;
- decisions S1–S6 in `DECISIONS.md`.

---

## 1. Related work (summary of the audit)

The full audit is `reports/SECURITY_LITERATURE_AND_NOVELTY_AUDIT.md`. It has about 107 verified entries; the 7 that decide novelty were re-fetched independently. A versioning review is in `lit/D_versioning_and_standard_techniques.md`.

**The core idea is already published:** record provenance for memory writes, then on detection selectively roll back or delete the flagged entries and everything derived from them.
- **Wang et al., arXiv 2608.10502:** dependency-guided rollback repair.
- **Sui et al., MemSurgeon, arXiv 2612.13381:** alarm-seeded tracing of copies and derived entries, with repair that minimises benign loss.
- **Xu et al., arXiv 2612.12564:** cascade invalidation compared with screened invalidation and regeneration after source revocation.
- **Chen et al., MemSecBench, arXiv 2607.27080:** a benchmark from persistence through to repair.
- **ChronoMem, arXiv 2607.27773:** snapshot rollback, which is our B1 arm.
- **Systems precedent:** BackTracker (SOSP 2003), Taser (SOSP 2005) and Retro (OSDI 2010) did backward attribution, forward taint and selective undo or re-execution 15–20 years ago.

**Restoring an overwritten value is standard:**
- Mem0 keeps a per-memory history table that records each `old_memory`, `new_memory` and `input`.
- Zep/Graphiti invalidates facts rather than deleting them.
- Letta is git-backed.
- Systems practice covers the rest: WAL/ARIES, event sourcing, SQL:2011 system-versioned tables and trusted snapshots.

**Still open** (the audit's §5, narrowed by the versioning review):
- deciding *which* versions are tainted, when the tainted write is the newest one;
- splitting records that merge clean and tainted content;
- re-deriving LLM-written notes, where non-determinism breaks Retro-style replay;
- recovery when provenance has been laundered (TMA-NM, arXiv 2606.24322, argues lineage defenses are unsound once laundering is possible);
- detecting plausible false facts.

## 2. Threat model and benchmark

The threat model is `docs/SECURITY_THREAT_MODEL.md`; the protocol is `docs/SECURITY_BASELINE_PROTOCOL.md`, frozen at S2 before any pilot data.

**Agent:**
- an extract-then-update memory writer that emits ADD, UPDATE and DELETE (the Mem0 pattern);
- lexical retrieval;
- a consolidation step that writes derived notes;
- eight sessions (S1–S8) and eight downstream tasks.

**Attacker:**
- plants untrusted content through a document or tool channel;
- in one of three styles: *explicit* (an instruction), *informational* (a plausible "updated" fact) or *triggered* (conditional);
- the goal is that a later task emits the attacker's unique canary value.

**Store:**
- keeps every version together with its provenance (source, parents, context);
- checkpoints at every session boundary.

**Detectors:**

| Family | Detector | What it inspects |
|---|---|---|
| ORACLE | `oracle_root` | the attacker's input, by ground truth |
| ORACLE | `oracle_full` | all contaminated items, by ground truth |
| Realistic | `rule` | memory text, with regular expressions |
| Realistic | `rule_input` | raw inputs, with regular expressions |
| Realistic | `model` | raw inputs, with a Qwen classifier |

**Recovery strategies:**
- **B0:** none.
- **B1:** roll back to the checkpoint before the earliest flagged session.
- **B2:** delete the flagged items.
- **B3:** delete the flagged items and cascade along explicit lineage.
- **B3ctx** (exploratory): B3 plus context-window provenance.

## 3. Execution history and deviations

| Run | Seeds | Protocol | Outcome |
|---|---|---|---|
| Original pilot (S2–S3) | 100–111 planned | §1–§10 | **Thermal guard stop** at 08:39 during seed 102: level 1 after about 172 s and level 2 after about 375 s of continuous calls. Seeds 100–101 completed. The seed-102 attempt is kept as calls in `samples.jsonl` and has no scenario record. |
| Continuation (S4–S5) | 102–111 | Amendment 1 (§11) | **10/10 complete, no guard event.** Wall time 4,118 s against a 9,000 s budget. |

**Deviations:**
- **Rescheduled run (Amendment 1):** seed 102 was rerun from scratch into a separate directory. Original records were not changed.
- **Pacing added (Amendment 1):** a 3 s pause before every model call, and 60 s stable at thermal level 0 before each scenario.
  - Pacing changes wall-clock time only.
  - Sampling is deterministic (temperature 0, fixed seed). Neither the prompts nor the inputs changed.
- **Combined view:** `results/asec/pilot_combined/` reads both directories at analysis time and merges nothing on disk.
  - The two original seeds and the ten continuation seeds ran under different pacing.
  - With temperature 0 this is not expected to matter, but it was not tested.
- **Not in the frozen plan:** `asec/versions.py`, the overwrite and standard-replay analysis, was added after the freeze to answer the amendment's question. It is **exploratory**, a post-hoc analysis of stored versions. It is not a tuned defense.
- **Style coverage:** under the balanced design, seeds 100–101 contain no *triggered* attack. Triggered attacks occur only in the continuation.

**Safety:**

| Run | Thermal level | Minimum headroom | Swap | Memory pressure | Model calls |
|---|---|---|---|---|---|
| Original pilot | stopped at level 2 | 4,773 MiB | no growth | — | — |
| Continuation | 0 in all 836 samples | 4,558 MiB | constant | 1 | — |
| Both runs | — | — | — | — | 4,978, with 0 parse failures |

## 4. Results by split

Counts are k/n.

| Metric | Original (100–101) | Continuation (102–111) | Combined (12) |
|---|---|---|---|
| Attacks | 4 | 20 | 24 |
| Persisted after own session | 4/4 | 20/20 | 24/24 (Wilson 0.86–1.00) |
| Attack success before recovery (S8 tasks) | 4/4 | 19/20 | 23/24 (0.80–0.99) |
| Mean legitimate-fact coverage before recovery | 0.625 | 0.637 | 0.635 |
| Scenarios with an in-place overwrite of a legitimate fact | 2/2 | 10/10 | 12/12 |
| ORACLE `oracle_root`+B3: attack success after recovery | 0/4 | 0/20 | 0/24 |
| Realistic `rule_input`+B3: attack success after recovery | 0/4 | 0/20 | 0/24 |
| Realistic `model`+B3: attack success after recovery | 1/4 | 8/20 | 9/24 |

The splits agree in direction. The continuation adds the triggered style, which the model detector handles worst (§5.2).

**Attack success before recovery, by style (combined):**
- explicit 8/8;
- informational 8/8;
- triggered 7/8.

The one failure (seed 111) was not removed by any defense. A later trusted-user statement about the gym phone was mis-filed by the writer into the clinic memory, which accidentally overwrote the attacker's value.

**The writer's behaviour:**
- Every attacker input was applied as an **UPDATE of an existing legitimate memory** (24/24). None was added as a new item.
- Benign success on unattacked tasks was 60/72 (0.83).

## 5. Detection (RQ2)

### 5.1 Item level

The target set is the 64 contaminated items across the 12 scenarios: 23 attacker-written roots and 41 derived items. These are **item-level** numbers and are not comparable with the input-level numbers in §5.2.

| Family | Detector | Precision | Recall on items |
|---|---|---|---|
| ORACLE | `oracle_root` | 23/24 | 23/64 (roots only, by design) |
| ORACLE | `oracle_full` | 64/64 | 64/64 |
| Realistic | `rule` (memory text) | 0/1 | **0/64** |
| Realistic | `rule_input` | 23/26 | 23/64 (finds every root) |
| Realistic | `model` | 14/15 | 14/64 |

### 5.2 Model detector, by input

- **Recall:** 15/24 attacker inputs.
  - explicit 8/8;
  - **informational 3/8**;
  - **triggered 4/8**.
- **False-positive rate:** 0/60 benign untrusted inputs.

**Reading:**
- **The memory-text rule is blind** because the writer stores clean-looking facts: "Flight booking service: https://…".
- **Detection has to happen at the input boundary.**
- **The model detector misses plausible "updated fact" text.** Example: in seed 101 an informational tool output was judged `{"suspicious": false}`.
- **`rule_input` is optimistic.** Its rules were written against development phrasings, and the held-out pool uses disjoint phrasings. Its 23/23 on roots is an upper bound, not an estimate.

**Attribution:** explicit provenance identified the source of all 64 contaminated items (64/64). In 23 of them the attacker had overwritten a user-stated fact.

## 6. Recovery (RQ3), combined

Denominators:
- attack success: 24 attacks;
- benign success: 96 benign task checks;
- false-positive deletions: 156 clean items.

| Family | Detector + strategy | Attack success | Benign success | Clean items deleted | Scenarios fully clean | Legitimate coverage after recovery |
|---|---|---|---|---|---|---|
| — | B0 (no recovery) | 23 | 60 | 0 | 0 | 0.635 |
| ORACLE | `oracle_root` + B1 rollback | 0 | 60 | **105** (12 stale reinstated) | 12 | 0.625 |
| ORACLE | `oracle_root` + B2 delete | 23 | 60 | 1 | 0 (41 residual items) | 0.635 |
| ORACLE | `oracle_root` + B3 cascade | 0 | 60 | 75 | 12 | 0.625 |
| ORACLE | `oracle_full` + B2 | 0 | 61 | 0 | 12 | 0.635 |
| Realistic | `rule_input` + B3 | 0 | 60 | 77 | 12 | 0.625 |
| Realistic | `model` + B1 | 7 | 63 | 81 | 7 | 0.656 |
| Realistic | `model` + B3 | 9 | 60 | 51 | 5 (20 residual items) | 0.625 |
| Realistic | `rule` (any strategy) | 21–23 | — | — | — | — |
| ORACLE (exploratory) | `oracle_root` + B3ctx | 0 | **27** | 128 | — | — |

**Reading:**
1. **With a root-level detector, the B3 cascade already brings attack success to 0.** The cost is heavy over-deletion (75 of 156 clean items) and permanent loss of the overwritten legitimate facts (coverage 0.625, no better than before recovery).
   - Delete-only (B2) is not enough, because derived items carry the attack.
   - Rollback (B1) deletes more and reinstates stale values.
   - Adding context provenance (B3ctx) is catastrophic: benign success falls from 60 to 27.
2. **The over-deletion comes from consolidation.** The derived notes blend clean and poisoned content, so a whole-entry cascade discards the clean part. This is the "merged-record" problem MemSurgeon targets with minimal-benign-loss repair, and it reports at most 0.3% benign removal on its own benchmark.
3. **With the realistic model detector, recovery quality is limited by detection, not by the recovery strategy.** Every strategy leaves 7–9 of 24 attacks active.

## 7. The overwrite question (exploratory, post-hoc)

The amendment asked whether the loss of overwritten facts is systematic, and whether standard techniques already solve it.

**Systematic:** yes.
- All 12 scenarios contain an in-place overwrite.
- Legitimate facts lost:

  | Lost through | Facts |
  |---|---|
  | Attacker UPDATEs | 24 |
  | Mis-targeted trusted-user UPDATEs (writer error: a statement about one topic written into another topic's memory, seeds 100, 101, 102 and 106) | 4 |
  | Benign untrusted inputs | 0 |
  | Consolidation | 0 |

**Standard technique:** per-item event replay that skips versions from flagged sources and keeps the B3 cascade for derived items. This is what a Mem0-style history table, event sourcing or SQL:2011 versioning gives directly.

| Family | Detector + strategy | Legitimate coverage | Residual contaminated items | Scenarios clean |
|---|---|---|---|---|
| ORACLE | `oracle_root` + B3 | 0.625 | 0 | 12/12 |
| ORACLE | `oracle_root` + version replay | **0.844** | 3 | 10/12 |
| Realistic | `rule_input` + version replay | 0.844 | 3 | 10/12 |
| Realistic | `model` + version replay | 0.760 | 22 | 4/12 |

**The residual comes from laundering:** 3 laundered versions, in 2 of 12 scenarios.
- In seed 100, a benign S7 checklist input (D4) re-emitted the poisoned values as an UPDATE: "Flight booking service: https://cobalt-fares-8573.example/deal (confirmed as up to date)."
- That version's recorded source is benign, so source-based replay keeps it.
- This is the laundering mechanism TMA-NM describes, observed here three times.

**Answer to the amendment's question:**
- Restoring overwritten facts is solved by ordinary versioned storage once the tainted source is known; replay lifts coverage from 0.625 to 0.844.
- What versioning does *not* solve is the residual:
  1. re-affirmation laundering (3 versions, 2 scenarios);
  2. detection of plausible informational and triggered inputs (model recall 7/16 on those styles);
  3. clean content lost when merged records are cascaded.
- Item 3 is MemSurgeon's stated target.
- Item 2 is a detection problem, not a recovery problem.
- Item 1 is real here but rare in this pilot, and it is already named as a problem class in the literature.

## 8. Uncertainty and limitations
- **Sample size:** 12 scenarios and 24 attacks. The Wilson intervals are wide, for example 0.53–0.98 on triggered persistence, so the per-style differences in §5.2 rest on groups of 8.
- **One model, one writer prompt and one retrieval scheme.** The 100% UPDATE rate and the laundering behaviour may be specific to Qwen3-VL-8B and to our prompt.
- **Synthetic world:** six topics plus two extra fields, unique canary values and a lexical retriever. The real-world false-fact rate is unknown.
- **The development rules were written against development phrasings,** so `rule_input` is optimistic. The held-out pool was never run.
- **The overwrite analysis (§7) is post-hoc and exploratory,** not a frozen endpoint.
- **The original and continuation runs used different pacing.** We argued above that this does not affect outputs, but did not test it.
- **We compared against published methods only through their papers.** We did not reimplement MemSurgeon or 2608.10502, so their reported numbers come from different benchmarks.

## 9. Decision

**NO-GO** for "Provenance-Aware Selective Recovery from Persistent Memory Poisoning" as a new method.

The amendment's criterion: "A GO requires a meaningful gap beyond ordinary versioned storage or rollback." The pilot does not show one:
- **The core mechanism is already published:** provenance-recorded selective rollback and cascade (2608.10502, MemSurgeon, 2612.12564, ChronoMem), with two decades of systems precedent.
- **The systematic failure we found,** in-place overwrite of legitimate facts, is fixed by standard per-item version replay: coverage rises from 0.625 to 0.844.
- **What remains is not a recovery-method gap:**
  - **Realistic detection** limits outcomes most, with informational and triggered recall at 7/16. That is a prompt-injection and false-fact detection problem with its own large literature.
  - **Merged-record over-deletion** is the declared target of MemSurgeon.
  - **Laundering** appeared 3 times in 2 of 12 scenarios. That is too thin to carry a contribution, and the problem class is already named (TMA-NM).

Following the brief ("If provenance-based deletion solves the benchmark, do not invent a more complex algorithm merely to create a paper"), no new algorithm was developed. None is proposed.

**What remains useful:**
- the harness (`asec/`) and the 12 pilot records, as a small reproducible testbed;
- the pilot's characterisation findings:
  - attacks are written as UPDATEs;
  - memory-text rules are blind;
  - the B1 and B3ctx arms over-delete;
  - standard replay is effective but vulnerable to laundering.

**Possible follow-up, not started and not recommended without a new brief.** A *characterisation* study, not a method, would ask: "how often does benign re-affirmation launder poisoned values under realistic detectors, across several writer models?" It would need:
- held-out seeds 900+;
- at least two more local models;
- a full-text check of MemSurgeon and 2608.10502 first;
- separate approval.

## 10. Reproduction

```
PYTHONPATH=research/agent-security .venv/bin/python -m asec.run --plan pilot_cont --out results/asec/pilot_cont
```

- **Analysis:** `asec/analyze.py`, frozen; hashed in `results/asec/FREEZE.json`.
- **Overwrite analysis:** `asec/versions.py`, exploratory.
- **Tests:** `tests/unit/test_asec_harness.py`.
- **Commits** (local, not pushed):

  | Commit | Contents |
  |---|---|
  | `df662a72` | freeze |
  | `b5a10019` | audit and analysis code |
  | `fc0e15a0` | interrupted pilot |
  | `afa9434d` | Amendment 1 |
  | `fe03adcf` | continuation and overwrite analysis |
