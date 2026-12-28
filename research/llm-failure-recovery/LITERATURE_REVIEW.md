# R0 literature review — Stateful LLM Agent Recovery Under Model and Service Failures

**Compiled:** 2026-12-25, from two independent reviews, each with roughly 45–55 items:
- **half A:** serving fault tolerance, KV checkpoint/restore, interrupted streaming, cross-model continuation;
- **half B:** agent checkpoint/replay, durable workflows, retry/fallback, exactly-/effectively-once tool execution.

They also reuse 32 items from Paper B's R0/R1 reviews (`docs/AGENT_RECOVERY_R0_LITERATURE.md`, `docs/AGENT_RECOVERY_R1_LITERATURE_ADDENDUM.md`), cited by their ids (R0 A11, R1 P1, …).

**Verification:**
- arXiv items were checked against arXiv metadata; venues against the venue page or the arXiv comment; vendor and framework docs were fetched on 2026-12-25.
- Most 2026 arXiv items were read **at abstract level only** and are **not peer reviewed**.
- An independent spot-check of six load-bearing citations was done afterwards (§7).
- Ids below are A-S*, A-K*, A-T*, A-X* (half A) and B* (half B). The full per-item tables, including "what it does not solve", are in `lit/REVIEW_A_*.md` and `lit/REVIEW_B_*.md` (raw review notes, unedited; the corrections from the spot-check in §7 apply to them). This file is the synthesis.

## 1. Serving fault tolerance (provider side)
- **Engine-internal recovery of KV and request state is an active area:**
  - DéjàVu, KV streaming and replication (ICML 2024, A-S1);
  - SpotServe, preemption migration (ASPLOS 2024, A-S2);
  - Llumnix, live migration (OSDI 2024, A-S6);
  - KevlarFlow, background KV replication with 20× lower MTTR (2026 preprint, A-S8);
  - FailSafe, A-S9;
  - GhostServe, erasure-coded KV parity, MLSys 2026 per the arXiv comment (A-S10);
  - LUMEN, coordinated recovery scheduling (A-S11);
  - Concordia, persistent-kernel checkpoints (A-S12).
- Several 2026 papers name **long-running agents** as their motivation (A-S10, A-S12).
- **Engine preemption:** vLLM preempts under KV pressure and in V1 recomputes by default (A-S4, A-S5).
- **Failure data:** one empirical study of public LLM-service outages (ICPE 2025, A-S13 = B36) and one study of production GenAI incidents (B37, preprint).
- **Local readiness semantics:** llama.cpp `/health` returns 503 "Loading model" until the model is ready (A-S14).
- **Boundary:** all of this ends at the engine. None of it defines what the *client or agent* observes (a stream cut after HTTP 200, a lost response, a half-emitted tool call), or how the agent should continue.

## 2. Stateful inference and KV checkpoint/restore
- **Session KV persistence and reuse:**
  - SGLang RadixAttention (NeurIPS 2024, A-K1);
  - vLLM prefix caching (A-K2);
  - CachedAttention / AttentionStore (ATC 2024, A-K3);
  - Pensieve (A-K4; venue not verified);
  - Mooncake (FAST 2025, A-K5);
  - CacheGen (SIGCOMM 2024, A-K6);
  - LMCache (A-K7).
- **Explicit restore-vs-recompute choices:**
  - HCache (EuroSys 2025, A-K9);
  - Cake (A-K10);
  - InferCept (ICML 2024, A-K11) chooses to discard, preserve or swap KV during a *tool-call pause*. It is the closest serving-level treatment of agents, but it models the pause as a latency event, not a failure.
- **Local primitives:** llama.cpp slot save/restore (A-K12) and mlx-lm `save_prompt_cache` (A-K13) save and restore KV without documented validity checks.
- **Validity evidence:** a 2026 case study shows an external KV restore that "succeeds" into an inconsistent state, with the scheduler off by one token (A-K14). Restore therefore needs validation, as Paper A's K4 also found on device.
- **For this track:** KV restore is an *optimisation* for the restart path (taxonomy F6). It is never needed for correctness. Paper A already covers it on this device, and it is not re-studied here.

## 3. Interrupted streaming and HTTP semantics (primary sources are specs and vendor docs)
- **RFC 9110 §9.2.2:** non-idempotent requests (POST, used by every LLM API) "SHOULD NOT" be retried automatically unless the client knows the request is idempotent or can detect that it was never applied. §10.2.3 defines Retry-After; RFC 6585 defines 429 (A-T9, A-T10).
- **WHATWG SSE:** defines `Last-Event-ID` reconnection, but LLM APIs do not use it to resume (A-T11).
- **OpenAI:**
  - Treat streamed text as provisional until `response.completed`.
  - A stream without a terminal event counts as interrupted.
  - *Background mode* streams can be resumed with `starting_after` (A-T1, A-T2).
  - Error guidance: honour `Retry-After`/`Retry-After-Ms` and `x-should-retry` (A-T3).
- **Anthropic:**
  - Errors can arrive *after* HTTP 200, inside the stream; "the SDK doesn't retry an error in a stream"; 529 `overloaded_error`; spend-cap 429s that keep failing (A-T4 = B33).
  - **Error-recovery guidance:** continue by putting the partial output back into the conversation. **"Tool use and thinking blocks cannot be partially recovered"** (spot-checked verbatim; A-T5).
  - *Resumable Messages* (beta) uses server-issued resumption tokens for *planned* pauses, and warns that "a retry can run server tools again" (A-T6).
  - A refusal-only fallback, `available_on_other_model`, lets another model take over the turn (A-T7).
- **Gemini docs:** retry 429/5xx with backoff and jitter. No resumption mechanism was found in the pages read (A-T8).
- **Benchmarks closest in spirit:**
  - ReliabilityBench (A-T12) injects *tool/API* faults;
  - IHBench (A-T13) measures correct-step resume after *user* interruptions in voice agents.
- **No paper was found** that measures how continued output after a service interruption differs from the uninterrupted output.

## 4. Cross-model continuation
- **KV transfer between models is supported only narrowly:**
  - across fine-tunes or adapters of one base model: DroidSpeak, NSDI 2026 (A-X1); aLoRA (A-X2);
  - across sizes within one family with matching KV shapes, approximately: A-X4, A-X5, A-X6;
  - between models built to share a cache: ICaRus (A-X3).
- **Across families or tokenizers, no KV transfer exists.** Continuation is from text only.
- **Routers and cascades are per query, not failure-triggered mid-trajectory:** FrugalGPT (A-X8), RouteLLM (ICLR 2025, A-X9), Hybrid LLM (A-X10), AutoMix (A-X11).
- **Router fallback in practice:**
  - LiteLLM retries, then falls back. It continues mid-stream on a fallback model only by opt-in, and *never* for tool-call, thinking or JSON streams (B34).
  - OpenRouter falls back on any error (B35).
- **Handoff contract:** *Do Not Restart* (B41) defines a residual-completion contract for cross-model handoff (accepted choices, realised effects, open obligations), but it is triggered by cost, not failure.
- **Multi-turn fragility:** multi-turn performance drops about 39% vs single-turn (ICLR 2026, A-X12). This is indirect evidence that a mid-conversation switch is risky, but model switching itself is untested.

## 5. Agent checkpoint/replay and durable workflows
- **Framework checkpointing:** LangGraph (B1, B2), the OpenAI Agents SDK `RunState` (B3), Microsoft Agent Framework (B4), AutoGen (B5), CrewAI (B6).
- **Machine-checked contract tests (*Resume Means Resume*, B11, spot-checked):**
  - LangGraph is "at-least-once across crashes" after a real SIGKILL;
  - CrewAI "re-executes completed effect-bearing methods";
  - concurrent resumers fire effects k times.
- **Related evidence:**
  - rollback can still allow double payment (B12);
  - checkpoint/resume fully recovered 1 of 27 public reports (B15);
  - sandbox-effect checkpointing (Crab, B13) and semantic rewind (AgentRewind, B14);
  - record/replay for testing (agrepl B7, Chronicle B8, event-sourced agents B10).
- **Durable execution engines** treat each LLM call as a journalled step or activity: Temporal (B16–B18), DBOS (B19), Inngest (B20), Restate (B21), Step Functions (B22). A *completed* response is recorded and not repeated on replay. An *in-flight* call is re-executed, so the model is paid twice and may produce a different sample.
- **Retry ownership and defaults:**
  - Temporal recommends `max_retries=0` on the provider client and lets the engine retry, **with unlimited attempts by default** (B17, B18).
  - DBOS checkpoints only a step's final outcome; in-memory retries restart from attempt 1 after a crash (B19).
- **Hosted tools run "inside the model provider's call" (B16).** A retried model call can therefore repeat effects.

## 6. Retry, backoff, budgets and effectively-once
- **Classic results:**
  - full jitter beats no jitter (B23);
  - "retry at a single point in the stack": 5 layers × 3 retries gives 243× load (B24);
  - per-request ≤ 3 attempts and a per-client retry ratio < 10% (Google SRE, B25);
  - gRPC retry throttling, hedging, and the **commit point at Response-Headers** (B26);
  - Envoy retry budgets (B27);
  - metastable failures, with retries as the canonical sustaining effect (B28 HotOS '21, search-confirmed only; B29 OSDI '22; B30);
  - retry amplification in microservices (B31, preprint).
- **SDK defaults:**
  - OpenAI: 2 retries, only "when the body can be safely resent" (B32).
  - Anthropic: 2 retries; honours `x-should-retry` and `retry-after`; no retry inside a stream (B33).
  - **OpenAI Agents SDK (B3, spot-checked):** it never retries "streamed runs after output has already started *in a way that would make replay unsafe*". Stateful follow-ups using `previous_response_id`/`conversation_id` "fail closed when replay safety is unknown". `approve_unsafe_replay` cannot authorise streamed retries or local side effects. This is the only framework found that encodes LLM-call replay safety, and it is not evaluated.
- **Effectively-once:**
  - Stripe idempotency keys (R0 E1, B42);
  - the IETF Idempotency-Key header, still an Internet-Draft, -09, Nov 2026 (B43);
  - Kafka EOS, outbox, end-to-end argument (R0 E2–E5);
  - output commit (R0 C5).
- **2026 agent side-effect preprints:**
  - A11 *Where Does Exactly-Once Live?*: tool-layer 429/503/timeout; Prop. 1 says verification-only cannot be exact under late commit;
  - P1 *Idempotency Is Not Recovery*: no live model; "96 previously captured model responses … replayed" (spot-checked);
  - P2 *Safe Continuation*;
  - P3 AgentFaultBench: unplanned infrastructure interruptions treated as missing data;
  - P5 RetryBench;
  - A16 UndoBench;
  - B38 *Recovery Gone Too Far*: tool-error fallback crosses action boundaries;
  - B39: duplicate-call rules miss most harm;
  - B40: tool faults only; rate-limited models dropped as noise.
- **A12 *Measuring Session State Recovery for Crashed LLM Agents* (spot-checked):** "Crashes are injected by terminating the agent sub-process at a chosen LLM call boundary." It does not exercise tool-interrupted cases. **Mid-LLM-call crashes are not exercised. This is implied by the design, not stated as an exclusion.**

## 7. Verification notes and caveats
- **Spot-check (independent fetch, 2026-12-25)** of B11, A12, B3, A-T5, A-S10 and R1 P1:
  - Supported in substance: B11, A-T5, A-S10, P1.
  - B3: the first claim needed narrowing, applied above.
  - A12: the "excludes mid-LLM-call crashes" wording was narrowed to "not exercised", applied above.
- **GhostServe:** arXiv id 2605.00831, but the listed v1 submission date is 26 Mar 2026. Recheck the id and date before citing.
- **Unverified or excluded:**
  - TGI and Triton health semantics;
  - venues for Pensieve, CacheBlend, FrugalGPT and FastServe;
  - arXiv 2612.08359 (its title and abstract disagree);
  - provider idempotency keys for *model* requests: none found in the pages read, which is absence in what was read, not verified absence;
  - Bronson HotOS '21 (search excerpts only);
  - the LiteLLM default `num_retries`.
- **No full-text reading** of the 2026 preprints. Before any manuscript, the closest items must be read in full: A11, A12, P1, P2, B3, B11, B34, B41, InferCept and the Anthropic and OpenAI recovery docs.

## 8. Correction after full-text check (2026-12-25, after the first commit of this review)
A full-text read (HTML) of A11, A12, P1, P2, AgentFaultBench (P3) and ReliabilityBench (A-T12) confirmed that **none of them injects model-request faults**. All their faults are at the tool/service boundary or are agent-process crashes. **But their related-work sections cite two papers that both earlier review halves missed:**
- **AgentChaos** — Tan, G. et al., *AgentChaos: Chaos Engineering for Agent Systems via Programmatic Fault Injection*, arXiv 2608.06790 (Aug 2026), ASE 2026 (per the arXiv page).
  - **Injects faults into LLM API responses at the HTTP layer,** on `content` and `tool_calls`. Fault types: Error, Timeout, Empty, Truncate, Corrupt, Schema.
  - **Systems:** AutoGen, MAD, MapCoder, EvoMAC and a tool-using agent.
  - **Metrics:** pass@1, call counts and failure modes (aborted / reported / silent).
  - **Not covered:** it does not measure duplicate external side effects, idempotency or post-recovery state, and it does not compare recovery strategies. Per the page summary, stream cuts are not injected as such.
- **Agent Error Simulator (AES)** — Bateman, K. et al., *Agent Error Simulator: Fault Injection for Testing Recovery in Agentic Workflows*, IEEE eScience 2026, DOI 10.1109/escience70237.2026.00052 (abstract page only).
  - A transparent proxy on agent-to-model HTTP traffic, injecting format, logic and tool-call faults into a planner–worker–aggregator workflow.
  - The abstract does not mention side effects or idempotency. The full PDF was not read.

**Consequence.** Gap G1 as first written ("no fault injection at the LLM request layer") is **false** and has been narrowed in `RESEARCH_GAPS.md` and `PRIOR_ART_MATRIX.md`. What remains open is model-request faults **combined with** external side-effect correctness and a recovery-baseline comparison. **Second pass (same day):**
- **AgentChaos:** full HTML read (§§1–8). It **does not** measure side effects, idempotency or lost work, and does not evaluate recovery mechanisms. It only observes retries: "faulty responses trigger repeated retries" (§5.2), with AutoGen tool calls 0.47 → 3.07. Retrying incomplete responses is listed as future work.
- **AES:** full PDF read (eScience 2026, pp. 383–390). Format and logic faults rewrite the model's HTTP response; tool_call faults return a tool-side HTTP error. The metric is absolute numeric error on a Riemann-sum workflow. The paper states that its "focus is orthogonal: rather than implementing recovery, it characterizes baseline model behavior" (§II-C). No side effects, no comparison of recovery strategies.
- **MAS-FIRE:** arXiv 2602.19843 (abstract only). Semantic faults through prompt modification, response rewriting and routing manipulation; a tiered taxonomy of fault-tolerant behaviours; no retry / resume / fallback comparison.
- **AgentChaosBench:** arXiv 2608.14680, *When Agentic Executions Fail: Detecting and Localizing Runtime Faults from Telemetry*. It diagnoses faults from 275 traces; it does not inject faults (search result only).
- **WAREX:** arXiv 2510.03285 (Kara, Faisal, Nath; TMLR per the MSR page). Network-layer *website* failures for web-agent benchmarks: environment/tool side, not the model request (search result only).
- **SSCBench:** arXiv 2610.11514, He et al., Oct 2026, *Evaluating the Evidential Validity of Fault-Injection Tests for Tool-Using LLM Agents*. Faults are at the **tool** layer: modified tool outputs, and a suppressed write with a false success acknowledgement. It measures whether the agent adopts the faulty assertion, not external-state correctness, and compares no recovery strategies. The abstract and the first 40% of the HTML were read verbatim; the rest is from a summary.

**Net result.** As far as these checks reach, no paper combines model-request faults with external side-effect correctness and a recovery-baseline comparison. The narrowed G1/C1 stands. Its novelty is still only a combination of existing pieces: AgentChaos-style injection plus an A11/P1-style ledger oracle.
