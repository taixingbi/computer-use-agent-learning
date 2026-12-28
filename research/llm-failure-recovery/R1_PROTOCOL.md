# R1 protocol — baseline characterisation (FROZEN DRAFT, awaiting approval)

**Status:** draft for project-lead approval. **Nothing in this protocol has been run.** The CPU-only infrastructure under `lfr/` has passed only its own unit and smoke tests (`tests/unit/test_lfr_*.py`). Those tests check the harness's positive and negative controls. They are not a baseline comparison.

**Labels:** to avoid confusion with Paper B's B0–B6, this track's baselines are named **L0–L6** and its failure classes **F1–F10** (`FAILURE_TAXONOMY.md`).

## 1. Questions
- **Q1.** For each failure class, which existing recovery baselines restore the task to a correct state? Correct means the task completed, with no duplicate effects and no lost committed work.
- **Q2.** At what cost? Recovery latency, extra tokens and inference cost, retry amplification, and restart or load overhead.
- **Q3.** For continuation after an interrupted stream (F5), and for compatible-model fallback, how far does the continued task diverge from an uninterrupted reference? This is measured by task success and by a step-trajectory match.

R1 is a **characterisation** study. It does not propose or test a new algorithm. Whether a later contribution exists depends on R1 finding a residual that no baseline handles at acceptable cost (`RESEARCH_GAPS.md`).

## 2. Baselines

| id | Baseline | Mechanism | Prior-art anchor |
|---|---|---|---|
| L0 | No recovery | Any failure fails the episode | — |
| L1 | Fixed retry with backoff | Exponential backoff + full jitter, max k attempts, honours `Retry-After`. Re-sends LLM *and* tool requests **without** idempotency keys | RFC 9110 / provider SDK defaults |
| L2 | Retry + idempotency | L1, plus a stable idempotency key per tool step, plus a key-status lookup before re-dispatch | Stripe-style keys; R0 half B |
| L3 | Restart + replay (crash-only) | No in-process retry. Any failure restarts the agent, and the model service if it is down, then re-runs the task **from step 0**. Tool calls are re-dispatched without keys. Control **L3k**: the same with keys | Naive supervisors |
| L4 | Durable checkpoint recovery | Journal (intent/outcome per step) + keys + reconciliation. Resume from the last durable step; re-prefill from the text transcript | Durable execution (Temporal/DBOS-style); Paper B B5 *as substrate only* |
| L5 | Same-model resume | L4, plus continuation of an interrupted generation from the journalled partial text (assistant-prefix), or a provider resumption where offered. Tool-call blocks are never partially resumed | Anthropic and OpenAI docs (lit A T1, T5, T6) |
| L6 | Compatible-model fallback | L4, plus switching to a declared compatible model after the primary's budget is exhausted. Continues **from the text transcript only** (no KV transfer) | Provider fallback (lit A T7), routers / cascades |

### 2.1 Applicability (which baselines apply to which failure classes)
- ● = applies and is a meaningful test.
- ○ = applies but is degenerate: it behaves like a simpler baseline, and the result is reported but not compared.
- — = not applicable.

| Class | L0 | L1 | L2 | L3 | L4 | L5 | L6 |
|---|---|---|---|---|---|---|---|
| F1 reset | ● | ● | ● | ○ | ● | ○ | ○ |
| F2 timeout | ● | ● | ● | ○ | ● | ○ | ○ |
| F3 429 | ● | ● | ● | — | ○ | — | ● (after budget) |
| F4 5xx (500/503 vs 502/504) | ● | ● | ● | — | ○ | — | ● (after budget) |
| F5 partial stream | ● | ● | ● | ○ | ● | ● | ○ |
| F6 model process crash | ● | ● (if it outlasts restart) | ● | ● | ● | ○ | ● |
| F7 loading 503 | ● | ● | ● | — | ○ | — | ○ |
| F8 truncated tool JSON | ● | ● | ● | ○ | ● | — (never partial) | ○ |
| F9 ambiguous completion | ● | ● | ● | ● | ● | ○ | ○ |
| F10 failure after tool, before ack | ● | ● | ● | ● | ● | ○ | ○ |
| F9t tool connection lost after send | ● | ● | ● | ● | ● | ○ | ○ |

Agent-process crash (Paper B's territory) is **not** a class here. It appears only inside F10, where the failure is *of the agent's connection or process after a tool executed*. R1 does not re-measure Paper B's memory-fault results.

## 3. Testbed tiers
- **Tier M (mock, CPU-only).** The `lfr/mock_llm.py` endpoint runs a scripted, deterministic policy that emits the task's reference tool calls. Faults are injected by a deterministic schedule. All ten classes are exact, timing is controlled, and runs are cheap. This tier gives **Q1** and the token, request and amplification parts of **Q2**.
- **Tier L (local model; needs separate approval).** A fault-injecting loopback proxy (`lfr/proxy.py`, using the same fault code) sits in front of a local OpenAI-compatible server.
  - **Not** the everyday LM Studio instance: it uses a separate server process and port, so the LM Studio configuration (`qwen/qwen3-vl-8b`, context 8192, parallel 4) is never touched.
  - F6 needs a restartable service, so it is only possible with a separately launched server.
  - This tier gives real latency, load time and divergence (**Q3**).
  - It is model-based, so it is **not authorized** until approved.
- No cloud or paid API is used in any tier.

## 4. Task suite
- **Families.** Families `outbox`, `kv` and `file` follow the R1 harness formats. The new generator `lfr/tasks.py` uses the same schema as the frozen `experiments/r1/oracle.py`. That oracle is imported read-only.
- **Steps.** A task has 3–4 tool steps and one LLM request per step, plus a final request. Steps mix idempotent (`kv_set`, `fs_write`) and non-idempotent (`kv_incr`, `fs_append`, `outbox_send`) effects.
- **`chain` family.** A six-step family, which puts more LLM requests at risk per task.
- **Instructions.** Synthetic only. No personal data.

## 5. Fault schedule (deterministic, matched)
- **Injection point.** For each (task, class), one injection point is drawn deterministically from the seed:
  - the LLM request ordinal k (F1–F9);
  - or the tool step j (F9-tool, F10);
  - and the phase where relevant: before the first byte, mid-stream after m chunks, or after the last byte.
- **Matching.** Every baseline sees the **same** (task, class, point) triples.
- **Recurrence.** Faults are one-shot by default. A *persistent* variant (for F3, F4 and F7) repeats until a declared number of requests or a declared time, to exercise budgets and fallback.

**Seed namespaces (new, disjoint from Paper B's 1000–4999):**

| Namespace | Seeds | Use |
|---|---|---|
| LFR-dev | 10000–10999 | Infrastructure development and smoke tests (already used) |
| LFR-cal | 11000–11999 | Calibration of timeouts, budgets and backoff. Frozen before LFR-test is opened |
| LFR-test | 12000–12999 | Primary R1 evaluation |
| LFR-hold | 13000–13999 | Reserved for any later method (R2+). Unused in R1 |

**Calibration (LFR-cal only).** The calibrated parameters are:
- `T_connect`, `T_ttfb`, `T_idle`;
- backoff base, cap and maximum attempts;
- the global retry budget;
- the fallback threshold.

They are chosen as the smallest values meeting a 99% no-false-timeout rate on fault-free calibration runs (tier M) or measured service times (tier L). They are frozen in `results/lfr/r1_calibration.json` before any LFR-test seed runs.

## 6. Oracle (independent of the agent)
1. **External effects:** the frozen R1 `oracle.judge` over the tool server's atomic ledger, plus its `replay()` re-checker. It reports duplicates, omissions, collateral effects, state and lost committed work. The agent's self-report is used only to score over-claiming.
2. **LLM-side accounting:** the mock endpoint (or the proxy) keeps its **own** request log: request id, attempt, tokens in and out, outcome, and whether the request reached generation. From it come:
   - **retry amplification** = server-side requests ÷ logical requests;
   - **extra tokens**: input and output tokens beyond the fault-free run of the same seed;
   - **inference cost** = tokens × a declared unit price. Tier M uses a nominal 1.0 per 1K tokens; no real prices.
3. **Divergence (Q3):**
   - tier M: whether the step trajectory equals the reference plan;
   - tier L: task success plus trajectory edit distance against a fault-free run of the same seed and model (greedy decoding).

## 7. Metrics
| Metric | Definition |
|---|---|
| Success | Oracle category `recovered` |
| Correct tool execution | No omissions, no collateral effects, and `state_ok` |
| Duplicates | Effects applied above their required count (and redundant idempotent applications, reported separately) |
| Lost committed work | Re-sends of effects that were durable before the failure |
| Recovery latency | From fault onset to the first successful response of the affected step |
| Additional tokens, additional inference cost | Relative to the fault-free run of the same seed |
| Retry amplification | Server requests ÷ logical requests; also the peak concurrent retries under the persistent variant |
| Load/restart overhead | F6 and F7: time until the service is ready (tier L only) |
| State consistency | Agreement between the journal and the ledger after recovery (no orphaned intents) |
| Fallback quality degradation | L6 success and trajectory divergence vs the primary model's fault-free run |

## 8. Statistics plan
- **Per cell (baseline × class):** success with a **Wilson 95%** interval. For zero counts, the upper bound is Clopper–Pearson.
- **Paired comparisons** on matched triples: **exact McNemar** (L1 vs L2, L2 vs L4, L4 vs L5, L4 vs L6), Holm-corrected within each family of comparisons.
- **Latency and tokens:** median with a percentile-bootstrap 95% interval (10,000 resamples, fixed seed). Paired differences are reported per triple.
- **Sample size (tier M):** 4 families × 15 tasks × 11 classes (F1–F10 and F9t) × 2 injection points = 1,320 triples per applicable baseline. The Wilson half-width at p = 0.5 is then about ±2.7 points overall and ±9 points per class (n = 120). A full tier-M pass over 8 baselines is about 10,560 episodes; at about 0.6 s each (measured in the smoke tests) that is about 2 h of CPU, with kilobytes of disk per episode.
- **Tier L** is sized after calibration and stated in its own approval request.
- **Rules:**
  - No stopping rule on outcomes.
  - Every episode is reported. Missing or errored episodes count as failures and are listed.
  - No criterion changes after LFR-test opens.

## 9. Pre-declared expectations (for transparency; several hold *by construction*)
These are design checks, not discoveries.

| Expected result | Why |
|---|---|
| L0 fails every class | By construction |
| L1 recovers F1–F4 and F7, but **duplicates** under F9-tool and F10 | Blind tool retries without keys |
| L2 removes those duplicates | Key-status reconciliation, under the A1–A5 target assumptions |
| L5 reduces extra tokens on F5 relative to L4, at some divergence risk | Continues the partial instead of regenerating |
| L6 recovers persistent F3, F4 and F6, at a quality cost | Tier L only can measure it |

**The scientifically open quantities:**
- costs: latency, tokens, amplification;
- divergence (L5, L6);
- interaction effects: a stream cut mid tool call (F5 × F8), or ambiguous completion on a stateful API profile (F9).

## 10. Safety and resources
- Tier M is CPU-only on loopback. It writes kilobytes per episode, needs no model and no GPU, and does not touch LM Studio.
- Tier L, if approved:
  - uses a separate server process;
  - observes the memory guards from Paper B practice (4 GiB headroom guard, capped MLX cache, AC power, `caffeinate -i -s`);
  - is bounded by a declared wall-clock and SSD budget.
- No root, no system cache flushing, no swap induction.

## 11. Implementation notes and limitations (tier M harness, `lfr/`)
- **Symptoms vs classes.** The client observes only symptoms: `refused`, `reset`, `timeout`, `partial`, `http429`, `loading`, `http5xx`, `http4xx`, `bad_output`. Several classes share a symptom. F1 and F9 both look like a reset; F9 and a 502 after the upstream finished differ from F1 only in the server's ground-truth log. Recovery uses symptoms only, and the checker judges against ground truth.
- **Agent restarts are simulated in-process.** On restart, a new runtime object sees only the on-disk journal and the servers. This is weaker than Paper B's process kills. A process-kill variant is needed before any claim about crash durability.
- **Model-service crash (F6) is a real process exit** of the mock service. Restart keeps the port and adds a load phase: `/health` returns 503 "Loading model".
- **Provider profiles** are simulated:
  - `honour_request_id`
  - `stateful`: server-side turns are counted
  - `hosted_tools`: the mock executes the tool against the tool server inside the model call

  These are stand-ins for vendor semantics (lit A-T6, B3, B16), not measurements of any provider.
- **Proxy (`lfr/proxy.py`).** It forwards upstream without streaming and re-streams the result, so upstream token timing is not preserved. It refuses non-loopback upstreams. It is tested against the mock only.
- **Cold start.** One intermittent first-episode start-up delay (19–35 s) was seen on this machine during development and did not reproduce under profiling (0.54 s). It is environmental. Tier-M latency metrics must discard the first episode per process or report it separately.
- **Harness validation done (CPU-only, LFR-dev seeds only):** `tests/unit/test_lfr_components.py` (23 tests) and `tests/unit/test_lfr_smoke.py` (23 tests). Each mechanism has a positive and a negative control on one matched episode:
  - L0 fails;
  - L1 recovers transients;
  - L1 duplicates under F9t and L2 does not;
  - L3 duplicates under F10 and L4 reconciles;
  - L5 continues a partial stream;
  - L4 restarts a crashed service;
  - L6 falls back under a persistent 503;
  - a hosted-tool model-call retry duplicates unless a stable request id is honoured;
  - a stateful-API retry duplicates a server-side turn;
  - traces are deterministic;
  - frozen Paper B files are unchanged.

  **These are not a baseline comparison, and no rates are reported.**

## 12. Approval needed
1. Run tier M on LFR-cal and then LFR-test (CPU-only). This is the first full baseline comparison.
2. Tier L: choose a server (an already-installed MLX/mlx-vlm server or llama.cpp; no new installs without approval), a model, and budgets.
3. Whether the `chain` family and the persistent-fault variant are in scope.

## 13. Approval and Amendment 1 (pre-data, 2026-12-25)
**Approved by the project lead:** "Approve tier M R1 on the mock, CPU-only". Tier L is not approved.

These choices make the protocol concrete. They were written down **before any LFR-cal or LFR-test episode ran**.

1. **Scope.**
   - **Primary block P:** all four families (chain is in the §8 sample size) and the one-shot fault design. Default profile `{}`.
   - **Pre-approval.** While this amendment was being drafted, the project lead added: "always approve similar requested above". It is read as pre-approving CPU-only mock blocks of the same kind. It does *not* cover tier L, model runs, submission, pushing or installs. Under it, two pre-declared **secondary blocks** are added. They are analysed separately and never pooled with P:
     - **S1, persistent faults:** F3, F4 (503) and F7 with `repeat = 6`, which is above the 4-attempt budget. Two points per (task, class), drawn as in item 2. This block exercises L6 fallback. Its prediction is that L4 fails where L6 recovers.
     - **S2, simulated provider profiles (C3):** classes F9 and **F4g** (a 502 after the upstream finished, `upstream_done`). Profiles:
       - `hosted_tools`;
       - `hosted_tools + honour_request_id`;
       - `stateful`.
       
       One point per (task, class): the first point of item 2. **Outcome measures:**
       - duplicate external effects;
       - duplicate server-side turns (stateful);
       - duplicate generations.
       
       These are simulated provider semantics. They are not measurements of any real provider.
   - **Consequence for P:** L6 fallback triggers only when a primary's budget is exhausted. Under one-shot faults this is expected to be rare, so L6 ≈ L4 by construction in P.
2. **Injection points.** For each (task, class), two **distinct** points are drawn without replacement: `Random("lfr-pts|<cls>|<seed>|<n_steps>").sample(range, 2)`. The range is as in `faults.schedule`. Fault parameters are the `faults.DEFAULT_PARAMS` defaults:
   - F2 hang 1.0 s;
   - F3 retry-after 50 ms;
   - F4 status 503;
   - F5 cut after 2 chunks;
   - F7 loading 0.3 s;
   - F6 reload 0.2 s.
3. **Seeds.**
   - LFR-cal: 11000–11014 per family.
   - LFR-test: 12000–12014 per family.
   - The retry-jitter seed is shared by all baselines of a triple: `seed*1000 + class_index*10 + point`.
4. **Calibration rule** (tier M concretisation of §5). This replaces "smallest values meeting a 99% no-false-timeout rate":
   - **Timeouts:**
     - T_connect = clamp(10 × p99 of connect time, 0.1 s, 0.5 s);
     - T_read = clamp(10 × max(p99 time to first content, p99 inter-chunk gap), 0.1 s, 0.5 s).
     - These are measured over three fault-free repetitions of every request of the 60 LFR-cal reference conversations.
   - **Validation:** 480 fault-free LFR-cal episodes (8 baselines × 60 tasks) must show a false-timeout rate ≤ 1%, counted as any timeout or partial symptom. If they do not, double T_read (at most 3 times) and re-validate.
   - **Fixed, not tuned:** backoff base, cap and maximum attempts, the retry budget and the fallback threshold stay at the harness defaults (base 0.02 s, cap 0.5 s, 4 attempts, budget 10 / 0.1, fallback after the attempt budget).
   - **Freezing:** the result is written to `results/lfr/r1_calibration.json` and committed before LFR-test opens.
5. **Applicability.** Every baseline runs every class. Cells marked "—" or "○" in §2.1 are reported, but excluded from the paired comparisons.
6. **Fault-free references.**
   - **Block P:** each LFR-test task also runs fault-free under each baseline, 480 episodes. These give the extra-token baseline and a false-timeout check.
   - **Block S2:** each profile gets the same kind of fault-free reference run.
   - **Planned totals:**
     - P: 10,560 faulted episodes plus 480 references;
     - S1: 2,880 episodes;
     - S2: 2,880 faulted episodes plus 1,440 references.
7. **Order and warm-up.**
   - Triples run in a fixed shuffled order, with all 8 baselines of a triple run back to back, so drift spreads evenly across baselines.
   - One unscored fault-free warm-up episode runs at process start.
   - **Three worker processes.** Each takes an interleaved shard of triples, and all 8 baselines of a triple run in the same worker. They run under `caffeinate -i -s` on AC power. Recovery latency on the mock is dominated by deterministic backoff, timeouts and reload phases, so cross-worker contention is expected to be small. Latency is reported as measured and not adjusted.
   - **Harness errors.** An exception in the harness itself, such as a port race on an F6 service restart, is recorded as status `harness_error`. It counts as a failure and is listed.
8. **Recovery latency.**
   - **Onset:** the trace time of the first fault symptom (`llm_err`, `tool_err` or `agent_crash`).
   - **Recovery:** the first later `llm_ok`, `tool_ok`, `tool_hosted` or `reconcile` with status `applied`.
   - Computed for recovered episodes only.
   - To expose these times, `lfr/episode.py` now also returns `trace.timing`. This is the only change to frozen-draft code, and the hashes are updated in `R1_FREEZE.json` under `amendment_1`.
9. **Reproducibility check.** After the run, a deterministic 2% subsample of LFR-test episodes is re-run. Its canonical trace digests must match. Any mismatch is reported.
10. **Exit criteria** (ROADMAP R1, frozen now as written). Proceed to R2 only if at least one of these holds:
    - a ≥ 20% median cost gap (latency or extra tokens) between two correct baselines on some applicable class;
    - a class or interaction on which every applicable baseline fails;
    - a material L5/L6 divergence rate, meaning ≥ 5% of the recovered episodes.
11. **Storage.** Per-episode work directories are deleted after their record is extracted. Records go to `results/lfr/r1m/<phase>/episodes.jsonl`, and compact traces to `traces.jsonl.gz`.
