# P3-A protocol: memory ordering and generator quality (frozen before the held-out run)

## Question

Does the order of memory and evidence in the prompt change answer correctness, and how much session latency does a
cache-friendly fixed order save? The evidence set, the text, the token budget, the generator and the decoding are
identical across orderings. Only the order changes.

## Data

LongMemEval-S (cleaned) reduced haystacks: the answer sessions plus 2 distractor sessions per question, as in P2-B.
Each question is one simulated user with its own memory store.

| Split | Source | Users | Notes |
|---|---|---|---|
| smoke | first 2 dev users × 10 conditions | 2 | Pipeline check only |
| dev | P2-B pilot (previously seen; indices reused read-only) | 20 | 10 of them abstention questions |
| held-out | `datasets/longmemeval/heldout_ids.json`, never used before | 100 | 20 per type: knowledge-update, multi-session, single-session-assistant, single-session-user, temporal-reasoning |

- Single-session-preference is excluded because its gold answers are rubrics.
- The held-out pool has **no** abstention questions, so correct abstention is reported on dev only.
- Protocol files: `datasets/p3a/{dev,heldout}_protocol.json`; sha256 values are in `datasets/p3a/MANIFEST.json`.

## Conditions (2 regimes × 5 orderings = 10)

**Regimes.** Within a regime and query, the evidence set is identical across orderings.

| Regime | Memory block | Raw evidence |
|---|---|---|
| `retrieved` | All active structured memories of the user (≤ 60, query-independent) | Top-10 raw rounds by cosine similarity, each ≤ 400 tokens |
| `full` | Same | All raw rounds of the user's reduced haystack, each ≤ 400 tokens |

**Orderings,** applied within the memory block and within the raw block:

| Ordering | Rule | Cache behaviour across queries |
|---|---|---|
| `rel` | Similarity descending | Dynamic |
| `chron` | Date, then position (the P2-B order; reference for quality) | Fixed per user |
| `stable` | SHA-1 of the text (query- and time-independent) | Fixed per user |
| `spds` | Memory block stable, raw block by relevance | Stable prefix, dynamic suffix |
| `rev` | Similarity ascending | Diagnostic: most relevant item next to the question |

**Prompt.** One user message: fixed instructions | memories | excerpts | current date | question. A single user
message renders locally exactly like the server's rendering (verified), so the P2-G estimator applies.

**Decoding.** temperature 0, seed 1234, max_tokens 128, reasoning off. Gemma 4 E4B, context 32,768, parallel 1;
Nomic embeddings.

## Sessions and scheduling

- **Sessions.** Each user has 3 queries: the user's own graded question plus 2 probe questions borrowed from other
  users of the same split. The probes are answered against the user's store, timed, and not graded. The graded
  position is balanced over 0, 1 and 2.
- **Blocks.** Users run in blocks of 10. Within a block, each condition runs for all 10 users before the next
  condition starts, and the condition order rotates across blocks.
- **Why blocks.** Time and drift are spread evenly across conditions. A user's previous condition is about 9
  sessions old by the time the next one starts, which the server log confirms has been evicted.

## Power policy (user decision 2026-12-17) and safety

- AC power is not required.
- **Start and resume:** on battery, a run starts only at ≥ 30%.
- **Pause:** on battery, a run checkpoints below 20%. The checkpoint happens between sessions, or mid-session, in
  which case the interrupted session is moved to `partial_*.jsonl` and re-run whole on resume.
- **Covariates:** power source, battery %, adapter wattage and Low Power Mode are logged on every request.
- **Memory guards unchanged:** pressure level ≤ 1 at start; abort on the existing SafetyGuard conditions.
- Exactly one generation model is loaded.
- All long runs use `caffeinate -i -s`.
- macOS power settings are never changed.

## Analysis (`experiments/p3a_ordering/analyze.py`, fixed now)

**Quality** (graded rows; per regime):

| Measure | Definition |
|---|---|
| Primary | Strict accuracy on answerable questions |
| Paired test | Each ordering vs `chron`: exact McNemar, Holm-adjusted over the 4 comparisons in the regime; bootstrap 95% CI of the accuracy difference over questions (question = user = cluster) |
| Also reported | The same comparisons vs `rel` |
| Omnibus | Cochran's Q over the 5 orderings |
| Equivalence | "No meaningful loss" is claimed only if the CI lower bound is above −5 pp; otherwise "not shown" |
| Secondary | Normalized accuracy; incorrect abstention on answerable questions; correct abstention (dev only); number of users whose answer is identical across all 5 orderings |
| Position sensitivity | Accuracy by the relative position (thirds) of the first answer-bearing round in the raw block |
| Evidence coverage | Share of answer-bearing rounds included; identical across orderings by construction |

**Latency:**

| Measure | Definition |
|---|---|
| Session latency | Sum over the 3 queries of query embedding + context build + E2E |
| Session comparison | Paired per user vs `rel`; bootstrap CI of the mean difference |
| Per request | TTFT and E2E, P50 and P95 |
| Cache reuse | Measured cached-token fraction of follow-up queries (server log) |
| Estimator check | P2-G record-LRU estimator (budget 1,600 MiB, frozen) exact-match against measured cached tokens |

**Notes on these measures:**
- TTFT is the client-observed streaming time and includes the output holdback (P2-C), so E2E and session latency are primary.
- Power is a covariate: the latency comparisons are reported pooled and restricted to sessions on a single power source.

## Gate criteria

| | Question | Answered yes if |
|---|---|---|
| G1 | Does ordering affect correctness? | Any Holm-adjusted p < 0.05 vs `chron` in a regime, or Cochran's Q p < 0.05 |
| G2 | Do fixed orderings (`chron`, `stable`) cut session latency? | The bootstrap CI of the mean difference vs `rel` is below 0 in the `full` regime (and reported for `retrieved`) |

**Recommendation rules:**
- **P3-C** (cache-aware context selection) is justified if G2 holds and the fixed orderings show no significant
  accuracy loss vs `rel` (Holm p ≥ 0.05). Whether "no meaningful loss" is also shown is stated explicitly.
- **P3-B** is judged on representation evidence from P2-B/P2-D, plus P3-A's comparison of the `retrieved` and
  `full` regimes. That comparison is exploratory: the regimes differ in evidence, not only in order.

## Exploratory items (not gated)

- Regime comparison, `retrieved` vs `full`.
- Results by question type.
- Answer identity across orderings.
