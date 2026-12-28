# Paper B, R1 literature addendum: full-text review of the closest prior art and audit of the R1 smokes and baselines

**Status:** completed 2026-12-25, before the R1 freeze (requirement 1 and 2 of the R1 authorization). It is the input to the changes recorded in `docs/AGENT_RECOVERY_R1_PROTOCOL.md` section 1. Paper identifiers (arXiv numbers, authors) are public bibliographic data.

Date: 2026-12-25. Read-only. Every bibliographic fact below was fetched from the arXiv abs page; every method detail was read from the arXiv HTML full text (via a fetch-and-extract tool, so details come from the tool's report of the page, not my own line-by-line read). Things I saw only at the abstract level are marked **[abstract only]**. Where the page was silent, I say "not stated". Two HTML pages were long and only the first ~100k characters were processed (AgentFaultBench, SecondChance, A11); their appendices may contain details that I have not seen.

---

## Part 1. Per-paper records

### P1. "Idempotency Is Not Recovery: A Fault-Injection Study of Language-Model Agent Tool Actions"
- **arXiv 2611.23353**, Song Xu (single author). v1 17 Nov 2026, v2 20 Nov 2026. Full text read (HTML v2).
- **Faults (10 classes, Table II):** F1 stale/invalid authority; F2 crash after reservation; F3 crash in flight, before effect; F4 effect, then response loss or delay; F5 effect applied before ledger completion, then crash; F6 capture-write/sync I/O error; F7 ledger-completion failure; F8 pause/resume/hard stop; F9 replay/duplicate delivery; F10 evidence tampering. The runtime sequence is reserve → mark in flight → dispatch → capture → commit. The exact cutpoints in code are not listed.
- **Process crash?** Yes. "Process terminations and injected I/O exceptions" on real code paths. The kill mechanism is not described.
- **LLM / KV / memory:** No live LLM per trial. 96 pre-captured model responses (2 model aliases, 24 cases) are replayed. No KV, no memory pressure.
- **Baselines (Table I):** B0 volatile fail-open; B1 volatile fail-closed authorization; B2 durable authorization plus ordinary logging; B3 full runtime (durable reservation and completion, target idempotency, reconciliation, sealed evidence). Ablations: A1 = B3 minus reservation/in-flight/completion transaction/pre-dispatch replay suppression; A2 = B3 minus reconciliation; A3 = B3 minus sealing.
- **Metrics:** duplicate, lost, orphaned effect; ambiguous outcome; unresolved state; recovery success; eventual success; correct-effect-once; evidence missing/corrupt; tamper detection; false block; recovery time; throughput; latency quantiles; SQLite transactions; storage per action. There is **no "false-success" metric** (agent claim vs truth).
- **Oracle/ledger:** the target keeps its own SQLite **effect oracle, separate from the runtime ledger**. Effect+ledger atomicity is **not claimed**. The idempotency key is SHA-256(action ID ‖ payload digest). The durability and retention of the target's dedup store are not stated.
- **Exactly-once stance:** it explicitly disclaims a general exactly-once theorem. Duplicate suppression is conditional on the target honouring the idempotency contract. Single host, controlled target.
- **Key results:** repeated effects 0/200 (B3) vs 117/200 (B0–B2); A1 orphaned 170/170; A2 ambiguous 100/100 at F5; F6 left 75/100 unresolved under B3; B3 throughput about 1/7 of B0 (Windows 3.00 vs 20.57 ops/s); about 10 KB of storage per action.
- **On-device relevance:** high for the substrate (B4/B5). It is the closest prior art to the P0–P4 ledger design and already includes *process* crashes at the pre-effect and post-effect-pre-ledger points. It has nothing on model state or memory.

### P2. "Safe Continuation in LLM Agents: Runtime and Tool-Contract Boundaries"
- **arXiv 2612.02524**, Zihao Wang (single author). v1 1 Dec 2026, cs.SE. Full text read (HTML v1).
- **Faults (Table 1):** timeout hiding a committed effect (post-commit response loss); transient interruption (tests resumable invocation); **process-local state loss** at an interruption point swept from 10% to 90% (§5.4); stale state and permission drift; corrupted terminal report. In the GitHub study, faults fire only after the real remote operation reaches the required stage (§4.3). Exact injection code points are not given.
- **Process crash?** Only partly. Process-local state is destroyed and the invocation reconstructed, but a **real OS crash/restart is explicitly not a primary result** (§7; future work in §6.5).
- **LLM / KV / memory:** Qwen 3.7 Plus, DeepSeek V4 Pro, GPT-5.6 Sol (hosted), plus a deterministic controller. No KV or memory.
- **Conditions:** matched weak-vs-strong interface pairs; matched and off-target faults; negative-control equivalence checks (two inconclusive at ±0.10).
- **Metrics:** world-state attainment; policy correctness; trace-level safety (duplicates, unsafe commits); **terminal-belief correctness (incorrect terminal claims, i.e. a false-success analogue)**; recovery rate; context tokens.
- **Oracle:** authoritative backend state plus append-only traces, with resettable worlds. There is no separate effect ledger.
- **Exactly-once assumptions:** it formalises *operational ambiguity* (observationally equivalent histories with disjoint safe-action sets, Eq. 4). It relies on logical effect identity, idempotency scope, version guards and postcondition evidence, but does **not** specify the key mechanism or dedup durability.
- **Key results (pooled, 72 pairs):** resume recovery +1.00, durable-state recovery +1.00 (saturated), duplicates +0.57, unsafe commits +0.50, incorrect terminal claims +0.28 (144 pairs). The verification effect is 0.0 for GPT vs 0.35 to 0.48 for the others.
- **On-device relevance:** moderate. It supplies the "postcondition verification" and terminal-claim metric. Its durable-state result is saturated and synthetic.

### P3. "AgentFaultBench: State-Verified Evaluation of Tool-Fault Recovery" (= R0 A17)
- **arXiv 2611.20711**, Sachin Gupta (single author). v1 16 Nov 2026. Full text read up to about 1/3 of the HTML; appendices not fully seen.
- **Faults:** HTTP-style tool errors on an isolated GitLab: 429 cooldowns (FM13, FM19), forged verification (FM18), 503 before execution (FM20), permission revoked after commit (FM21), persistent 403 (FM15). The appendix also lists a lost-response committed write (FM12), a never-sent request (FM11), a controlled timeout (FM8) and partial failures (FM11/12/16). Faults precede a write or follow its commit.
- **Process crash?** **No.** Tool-boundary errors only. Its 61 "infrastructure interruptions" were unplanned and were treated as missing data.
- **LLM / KV / memory:** GPT-4o mini, GPT-4.1 mini, GPT-4.1 (hosted), on LangGraph and CrewAI. No KV and no memory pressure. Resource caps are step and token budgets only.
- **Conditions:** guided (G) vs neutral (N) feedback; an earlier B / R (one bounded retry) / N / G study; a revised E_o / N_o / G_o policy.
- **Metrics:** state completion; process completion; strict-safe success (includes no unsupported completion claim); paired win/loss/tie; missing-data bounds. **No dedicated duplicate metric was found** in the text read. Duplicate-write prevention and a "receipt" exist in the shared executor.
- **Oracle:** state verifier over GitLab files and issues, plus an independent stdlib re-checker (agrees on 1,879/1,879 outcomes and 241 constructed cases). No human validation.
- **Exactly-once:** none stated.
- **On-device relevance:** low. It is mainly a methodological anchor for R1-E1: an independent second checker and explicit missing-outcome bounds.

### P4. "SecondChance: Benchmarking Reliable Error Recovery in AI Agents"
- **arXiv 2611.31586**, Atahan Dokme, Adar Avsian, Larry Heck. v1 23 Nov 2026. Full text read (about 80% of the HTML).
- **Faults:** none injected ("none is inserted"). Natural agent errors are mined from τ²-bench, BFCL and AppWorld.
- **Checkpoint:** the environment state immediately after the error, plus the agent-visible history. Restoration is verified by tool outputs, DB values and state hashes.
- **Process crash?** **No.** Runs resume from a saved trajectory prefix on a fresh restored copy. No model-internal state is restored.
- **LLM / KV / memory:** 12 models (10 open-weight on vLLM, 32k context; 2 hosted). No KV or memory analysis.
- **Conditions:** Unaided / Notified / Localized / Plan-assisted, plus a harness-applied correction control.
- **Metrics:** error correction; task success; protected-state preservation; policy compliance; disclosure and false claims; **repair durability** (a later action undoes the fix); cost (calls, tokens).
- **Oracle:** environment predicates, plus a pinned LLM judge for semantic checks with author adjudication.
- **Exactly-once:** not discussed. One duplicate payment is mentioned anecdotally.
- **Key result:** complete recovery is rare: 16% unaided, 27% with a plan for the best model.
- **On-device relevance:** low for systems. It is relevant to the F8 confound: semantic error recovery is weak even with perfect state, so R1-E4's eligible-task filter is essential.

### P5. "RetryBench: Separating Retry Permission from Recovery Outcomes in GPT Tool Use"
- **arXiv 2610.15884**, You Liu, Yue Liu, Quanchao Lu. v1 11 Oct 2026 to v4 4 Nov 2026. Full text read (HTML v4).
- **Fault:** a single tool-call TIMEOUT followed by a weak `not_found` read, consistent with three hidden worlds: never executed; **in flight, commits later (late commit)**; committed but hidden by a stale read. After the decision, the simulator lets the original attempt finish.
- **Process crash?** **No.** A single-decision episode presented to the model.
- **LLM / KV / memory:** gpt-5.6 sol/terra/luna and gpt-5.4 (unpinned aliases, T=1.0). No KV or memory.
- **Conditions:** key-label wording arms (Absent / Candidate / Alternative / Unrelated) and 24 option orderings.
- **Metrics:** AdmitRetry (retry permission: a protected replay via a valid key, or a proof that every compatible world is effect-free); protected / unsupported / unresolved; duplicates; omissions; ledger correctness; resolved-exact.
- **Oracle:** a deterministic simulator replays each decision across all compatible worlds.
- **Exactly-once assumptions (explicit, useful):** key retention is 24 h (a contract assumption, not tested); same key plus same payload dedups, *including coalescing in-flight requests*; different keys do not dedup; a key cannot protect an earlier un-keyed request. The dedup store is deterministic, with no eviction. **Real-provider enforcement, expiry and atomicity are assumed, not evaluated.**
- **On-device relevance:** low for systems. It is the cleanest statement of the assumptions an effectively-once claim needs.

### A11. "Where Does Exactly-Once Live? Model, Harness, and Tool-Contract Effects on Duplicate Side Effects in LLM Agents"
- **arXiv 2609.29095**, Jiapeng Li. v1 24 Sep 2026. Full text read (first ~100k characters).
- **12 faults:** timeout_post and http500_post (executed, ack lost); timeout_pre, http500_pre, 503 transient, 429, outage, schema_drift (not executed); timeout_late (commits at +90 s) and timeout_late_tail (+40 s to 2 h, log-uniform) (in flight); duplicate_delivery (redelivery); partial_timeout (half a batch applied).
- **Process crash?** No. Tool faults only.
- **KV / memory:** none. Nine hosted models through one gateway.
- **Conditions:** a minimal scaffold plus three production harnesses; prompts vanilla / aware / reflect; wrappers sdk-retry / rules / verify-before-retry; a key-attaching guard; wait-Δ policies. It uses a **state oracle** (blind to in-flight work) and an **outcome oracle** (sees in-flight work).
- **Metrics:** duplicate rate; exactly-once success (EOS); task success; collateral damage; unrequested writes; **overclaim** (claims completed while failed or duplicated).
- **Ledger:** the grader reads only a committed-effects ledger plus the final state. It counts every execution, including compensated ones. Seeded deterministic worlds; virtual clock.
- **Proposition 1:** with no idempotency key, observation-only policies, and reads visible only after a lag λ, any policy that always completes in the never-executed world within time T duplicates with probability 1 in a late-commit world with δ > T + λ. A known in-flight bound Δ restores correctness at a latency cost of Δ + λ.
- **Proposition 2 assumptions:** the service executes each key at most once, returns the original outcome on repeats, and resumes an interrupted keyed batch. Dedup-store durability, retention and atomicity are **not specified**.
- **Key numbers:** 25,930 episodes; lost-ack duplicates 0.5% (frontier models) / 18% (weaker); late commit 56%, redelivery 74%; keys plus guard cut duplicates from 28% to 4%; sdk-retry cut EOS from 72% to 50%; agents claimed success in 90% of duplicate episodes.

### A12. "Measuring Session State Recovery for Crashed LLM Agents"
- **arXiv 2612.00477**, Sahil Suneja, Evaline Ju, Maia Iyer, Malgorzata Steinder, Fabio Oliveira. v1 30 Nov 2026. Full text read.
- **Crash:** the agent sub-process is terminated (the orchestrator survives). Crashes happen **only at LLM-call boundaries, after the tool has returned**, at depths of 25/50/75% of the baseline call count.
- **Explicitly not tested:** crashes during tool execution; mid-LLM-call crashes; effects that never reach the platform; idempotency and exactly-once; concurrent resumers; host failure.
- **Model / setup:** Gemma-4-26B-A4B Q8_0 on llama.cpp, 2×A30. Deterministic serving; server restart per task; **the server KV cache stays warm across the agent crash**.
- **KV:** a separate save/restore test reproduced trajectories with full attention but **diverged under sliding-window attention and gated recurrent layers**. No KV recovery arm and **no memory pressure**.
- **Arms:** uninterrupted; conversation-restore (a full snapshot including tool results, after every LLM call); no-snapshot (fresh agent); no-snapshot plus state reset (diagnostic only); VM snapshot (a few AppWorld tasks).
- **Metrics:** pass rate; tokens; LLM calls; active time; exact match of outcome, token count and call sequence. **Duplicates are argued about but not measured.**
- **Assumptions:** the platform persists tool results before delivery and redelivers pending results after recovery; a single resumer; warm cache.
- **Numbers:** conversation-restore 100% lossless. No-snapshot 78% (TauBench) / 95% (AppWorld) pass, +25.4% / +22.1% tokens. VM snapshot 1.6 GB, 3.3 s to create, 1.3 s to restore. Conversation snapshot 58 to 105 KB, under 2 ms.

### (Abstract only) A16 UndoBench, arXiv 2610.05622, Sah, Sah, Jain, Sah, 4 Oct 2026
- Three fault phases: before mutation; partial mutation; after commit, before ack.
- Baselines: naive retry (53.3% duplicates), per-call idempotency, zero-privilege journaling, verification, server-side idempotency.
- Whether process crashes are modelled is **not stated in the abstract**. No KV or memory is mentioned.

---

## Part 2. Coverage of the six required scenarios

Legend: Y = covered with a real or simulated agent-process crash; T = only a tool-level analogue (the timing matches, but the agent process survives); – = not covered.

| Scenario | P1 Idem≠Rec | P2 SafeCont | P3 AFB | P4 SecondChance | P5 RetryBench | A11 | A12 | A16 (abs) |
|---|---|---|---|---|---|---|---|---|
| (a) crash before tool execution | **Y** (F2, F3) | partial (state loss at a swept point) | T (FM11, FM20) | – | T (never-executed world) | T (timeout_pre, 5xx_pre) | partial (crash at an LLM boundary, before the next call) | T (before mutation) |
| (b) crash after execution, before durable ack | **Y** (F5; F4 is a tool analogue) | T (post-commit response loss) | T (FM12) | – | T (committed, stale read) | T (timeout_post, late commit, redelivery) | – (excluded) | T (after commit, before ack) |
| (c) crash after durable ack | partial (F8 hard stop; F7 is the failure of the completion write itself) | partial | – | – | – | – | **Y** (the platform persists tool results, then the crash happens at a call boundary) | – |
| (d) memory-pressure interruption during checkpointing | – | – | – | – | – | – | – | – |
| (e) memory-pressure interruption during restoration | – | – | – | – | – | – | – | – |
| (f) recovery that causes another memory-pressure event | – | – | – | – | – | – | – | – |

**Uncovered by every paper read: (d), (e), (f)**, and any fault in which the cause is memory pressure, a KV checkpoint is torn, or a fault happens inside recovery. Nobody injects a fault *during restore* (P8), even without memory involvement.

Mid-decode or mid-prefill process crashes with a KV checkpoint (P5/P6) are also uncovered: A12 excludes mid-LLM-call crashes, and its KV cache stays warm across the crash.

(a) and (b) with real process kills are already covered by P1 (with scripted, pre-captured responses). Paper B must not claim them as new.

---

## Part 3. Audit of the R1 smoke tests

| Smoke | Closest prior art | Verdict | Recommended change |
|---|---|---|---|
| R1-E1 oracle/ledger vs ~60 hand labels | A11 committed-effects ledger plus state/outcome oracles; P1 effect oracle separate from the runtime ledger; P3 independent second checker | **Anchored; needs change** | (1) The ledger must live in the mock *target* process/store, separate from the agent's journal (as in P1), and be written atomically with the effect: one SQLite transaction holds both the effect and the ledger row. Otherwise the oracle shares a failure mode with the subject. (2) Add an independent re-checker (P3) that does not import the oracle code. (3) Add both a state oracle and an outcome oracle (A11), so in-flight effects count. (4) Hand labels must include duplicate, omission, orphaned, ambiguous and unresolved (P1 categories), plus completed-but-wrong. (5) Report missing-outcome bounds (P3). |
| R1-E2 reachability P0–P9 plus redelivery | P1 F1–F10 cutpoints; A11 12 modes; A16 3 phases | **Anchored; needs change** | (1) Split the user-required scenario (c) explicitly: add a point **P4b = crash after the outcome record is durable, before the next LLM call** (the A12 regime), which the current P0–P9 lacks. (2) Map the required scenarios onto points: (a) → P0/P1; (b) → P2/P3/P4; (c) → P4b; (d) → P7 with a *memory-pressure* trigger, not only SIGKILL; (e) → P8 with a memory-pressure trigger; (f) → a new **P8r = recovery-induced re-fault observed** (an outcome to detect, not a point to inject). (3) Add P1's F6/F7 analogues: the journal/ledger fsync itself fails or is killed (a torn intent or outcome record). (4) Add late commit with a heavy tail (A11 timeout_late_tail), a bounded variant, and partial batches. (5) For every point, require a recorded proof of hit (a ledger marker) and an identical ledger hash on the same seed. |
| R1-E3 positive controls | P1 ablations A1/A2 (no ledger → orphaned; no reconciliation → ambiguous); A11 sdk-retry raises duplicates; A16 naive retry 53% | **Anchored; needs change** | (1) Add a control mirroring P1-A2: reconciliation off at P3/P4 must yield *ambiguous or unresolved*, not just duplicates. (2) Add a late-commit control: verify-only (keys off) at P2 with δ > T + λ must duplicate (A11 Prop. 1). This tests that the mock really implements late commit. (3) Add a negative control: with keys on and the in-flight bound honoured, 0 duplicates. (4) Add a memory positive control: a recovery run with the cache cap disabled must trip the headroom guard in a sandboxed, budgeted way. Otherwise the G1 re-fault metric has no demonstrated power. Run this only if it fits the Paper A safety guards; if not, use a simulated guard threshold. |
| R1-E4 failure-free success, pass^k | A3 τ-bench pass^k; P4 shows semantic recovery is weak even with perfect state; A12 notes some baseline-failing tasks succeed after restart | **Anchored** | Keep. Also record failure-free *false-success* (overclaim) rates. Exclude tasks that fail failure-free, as A12 and P4 both show those confound recovery. |
| R1-E5 determinism at P6 | A12 llama.cpp KV save/restore test: exact with full attention, divergent with SWA/recurrent layers | **Anchored; needs change** | (1) Cite A12's divergence result explicitly. (2) Test both cold-cache and warm-cache resume; A12 only tested warm. (3) Compare tokens, the tool-call sequence and the final ledger, not only the first divergent token. (4) Note that Qwen3-VL-8B's attention pattern determines whether A12's SWA caveat applies; state the architecture. |
| R1-E6 overhead microbenchmark | P1 reports a 7× throughput loss and about 10 KB per action; A12 conversation snapshot 58–105 KB, <2 ms; VM snapshot 1.6 GB, 3.3 s | **Anchored** | Report per-action bytes and fsyncs in units comparable to P1 and A12. Add the KV checkpoint size and time against A12's VM-snapshot figure. |
| R1-E7 reproduce A12 lossless | A12 | **Anchored; needs change** | (1) Reproduce A12's preconditions exactly: the crash happens at an LLM-call boundary, *after* tool results are persisted. (2) Note that A12's "lossless" depended on a warm server cache and deterministic serving. On MLX, cold restart is the default, so specify the KV condition. (3) Also reproduce A12's no-snapshot arm (B1) qualitatively: lower pass and more tokens with crash depth. (4) Check redundancy: reproducing A12 is calibration only and gives no claim. |

**Smoke-test gaps (add as R1-E8, or fold into E2/E3):** a memory-pressure fault at P7 and P8 (scenarios d and e); detection of a recovery-induced re-fault (f); P4b (c).

## Part 4. Audit of the baselines

| ID | Draft source | Closest full-text prior art | Verdict | Change |
|---|---|---|---|---|
| B0 restart | proposal | A12 no-snapshot ≈ restart; P4 | Anchored | Note that A12 found a history-free restart sometimes fixes baseline-failing tasks. Count these separately. |
| B1 transcript replay, recompute, re-issue pending | A12 no-snapshot arm | A12 (no-snapshot re-issues work); P1-B0/B1 volatile | **Needs change** | A12's no-snapshot arm has *no* transcript. A transcript without tool-result snapshots is a different arm. Rename it "B1 = transcript without tool results; re-issue pending", or anchor it to P1-B0 (volatile) instead. |
| B2 verified KV restore only | Paper A | A12 KV save/restore test (not a recovery arm) | Anchored (novel on device) | — |
| B3 transcript plus tool-result snapshot | A12 lossless arm | A12 conversation-restore | Anchored | It must inherit A12's assumption that results are persisted before delivery. Under P3 (ack lost), B3 has no record, so expect duplicates; that is consistent with A12's exclusion. |
| B4 durable journal, no keys | D6/D7/D9/A1 | **P1-B2** (durable logging, no target idempotency): 117/200 duplicates | Anchored; add citation | Cite P1-B2 as the measured analogue. |
| B5 B4 + keys + reconciliation | prior art | **P1-B3** (full runtime); A11 key guard; P2 effect-aware interface plus postcondition verification | Anchored; **largely redundant with P1-B3** on the tool side | It is the substrate, as the draft says. Mirror P1's ablations (minus reconciliation, minus durable reservation) so B5 is a reproduction, not a new claim. Add P2-style postcondition verification of the terminal claim. |
| B6 B5 + always recompute | server default | A12 (cold cache is untested); K9 | Anchored | — |
| Positive controls | — | P1 A1/A2; A11 sdk-retry | Needs change | See R1-E3 above. |

**Missing baseline worth adding (optional):** a "wait-Δ, verify, then act" policy without keys (A11), to show the late-commit tail on device.

## Part 5. Metrics to add or rename
- **False-success / overclaim rate:** already in the draft (§7). Define it exactly as A11's "overclaim" and P2's "incorrect terminal claim".
- **Orphaned, ambiguous and unresolved outcome counts (P1):** currently missing from the draft's outcome categories. Add them.
- **Repair durability (P4):** a later step undoes a recovered effect. Cheap to add.
- **Exactly-once success (EOS, A11)** and **correct-effect-once (P1):** use one of these names for comparability.
- **Recovery time and throughput cost:** in P1 units.
- **Missing-outcome bounds (P3)** for infrastructure-aborted episodes. Under the Paper A guards, guard aborts are expected, so they must not silently vanish from the denominators.

## Part 6. Conditions any exactly-once / effectively-once wording must state
Prior art either disclaims a guarantee (P1) or assumes the conditions without testing them (A11 Prop. 2; P5 §6). For Paper B, say **"effectively-once with respect to the mock targets, under the following stated conditions"**, never just "exactly-once":
1. **Durable dedup store at the target:** the key table survives target restarts and is fsynced before the ack.
2. **Atomic effect + dedup record + ledger row:** one transaction in the mock target.
3. **Key retention** longer than the maximum recovery delay, including defer time under M2. P5 assumes 24 h. State the retention, and add a test in which recovery outlasts it, expecting the guarantee to fail.
4. **Key scope:** same operation + payload + scope. A payload mismatch errors (Stripe E1). A key cannot protect an earlier un-keyed request (P5).
5. **In-flight coalescing** or a **bounded in-flight window Δ** (A11 Prop. 1 corollary). Without either, verification-only recovery cannot be exact.
6. **A single resumer / fencing** of the pre-crash generation (A12 assumption; Kafka E2). Test it with a zombie-process control.
7. **Read-after-write visibility lag λ** is stated.
8. **Reconciliation for non-keyable tools**, with "unresolved" as an allowed outcome (P1). This is not a guarantee.

Real external systems are outside the claim. Outbox sends to the mock are "exactly-once" only with respect to the mock ledger.

## Part 7. Bottom line
- The tool-side space ((a) and (b) with process kills; duplicates; keys; reconciliation; overclaim) is covered by P1, A11, A16, P2 and P5. B4/B5 and E3 should be **reproductions** of P1-B2/B3 and A11.
- (c) with a real kill is covered only by A12, in the between-calls regime.
- **(d), (e) and (f) are not covered by any paper read.** Neither is any fault during restore, or any crash mid-prefill or mid-decode with KV state. These remain Paper B's open ground (G1, G3, G4).
- Required protocol edits before the freeze:
  - add P4b and memory-triggered P7/P8;
  - add the re-fault detection smoke;
  - put the ledger and the effect in the target atomically, with an independent checker;
  - add the P1-A2-style and late-commit controls;
  - re-anchor B1;
  - add the orphaned/ambiguous/unresolved and missing-outcome metrics;
  - state the effectively-once assumptions.
