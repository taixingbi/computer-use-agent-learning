# Literature review B: stateful LLM agent recovery under model and service failures

**Track:** when an LLM request or model service fails, how can a stateful tool-using agent recover and continue correctly and efficiently, without duplicating external side effects?
**Scope of this file:** (1) agent checkpoint and replay; (2) durable agent workflows; (3) retry and fallback strategy; (4) exactly-once and effectively-once tool execution. Serving fault tolerance, KV restore, streaming resumption and cross-model state are covered elsewhere.
**Date:** 2026-12-25. Read-only. No repository file was changed.

**Verification policy**
- Every new item (B-IDs) was fetched by me on 2026-12-25 from its arXiv abs page, venue page, official docs or source code, unless marked otherwise.
- Reused items cite their R0/R1 IDs, for example `R0 A11` or `R1 P1`, and were not re-fetched unless stated.
- Confidence codes:
  - **FT** = full text or full docs page read through the fetch tool.
  - **AB** = abstract only.
  - **DOC** = official docs page or source code.
  - **S** = search excerpt only, page not fetched.
- Failure layer codes:
  - **T** = transport (connection, timeout, stream cut);
  - **M** = model service (429/5xx/529, overload, outage, refusal, context-length error);
  - **X** = tool or external service;
  - **P** = agent process crash.
- Many 2026 arXiv items are single-author preprints that are not peer reviewed. No later venue was found for any of them on the abs pages (no journal-ref).

---

## 0. Headline findings

1. **No paper found injects failures of the LLM call itself (429/5xx/529, timeout, stream cut mid-generation) into a stateful tool-using agent and measures correctness and duplicate side effects.**
   - The 2026 recovery preprints inject faults at the **tool** layer:
     - R0 A11 has "429", "503", "outage" and "timeout", but they are returned by the *tool service*.
     - R1 P3 AgentFaultBench has 429/503 from GitLab.
     - R1 P5 RetryBench has a tool timeout.
     - B40 Loud/Quiet Failures has tool timeouts.
   - The others inject **agent-process** crashes:
     - R1 P1 kills the process at the tool-ledger cutpoints.
     - R0 A12 crashes only at LLM-call boundaries. It *explicitly excludes mid-LLM-call crashes* and keeps the server KV cache warm.
   - The model-service layer is treated as reliable or retried opaquely by the SDK in every paper read.
2. **Industry has converged on one implicit design, but it has not been evaluated.**
   - The LLM call is a journaled step or activity whose *result* is recorded (B16–B22, R0 D6/D7). After a crash, only the in-flight step re-runs. Its retry policy belongs to the workflow engine, and the provider SDK's own retries are set to 0 (B17 Temporal cookbook; B34 LiteLLM: "the only retry loop").
   - This gives exactly-once *observation* of a completed LLM response. It gives at-least-once *execution* of the in-flight call: tokens are paid twice, and the second sample can differ.
3. **A "commit point" rule for retrying LLM calls exists in practice but has no formal treatment.**
   - Retries are allowed only before the first byte of output reaches the consumer:
     - gRPC "committed once Response-Headers received" (B26);
     - OpenAI Agents SDK never retries "streamed runs after output has already started" (B3);
     - the Anthropic SDK "doesn't retry an error in a stream" (B33);
     - LiteLLM fails a stream after content reached the caller unless an opt-in prefill continuation is set, which is never applied to tool-call streams (B34).
   - This is the LLM analogue of the output-commit problem (R0 C5).
4. **A retried LLM call can itself carry side effects.** This is the most important under-studied point for our question.
   - Hosted tools run "inside the model provider's call" (B16).
   - Stateful follow-ups (`previous_response_id`, `conversation_id`) "fail closed when replay safety is unknown" (B3).
   - The OpenAI Agents SDK has a *local-side-effect replay veto* for Programmatic Tool Calling (B3).
   - No paper measures duplicate effects caused by retrying the model call, as opposed to retrying the tool call.
5. **Framework resume semantics are weaker than documented.** B11 (Resume Means Resume) machine-checks five frameworks:
   - LangGraph is exactly-once across interrupts but **at-least-once across SIGKILL**;
   - CrewAI re-executes completed methods with effects;
   - concurrent resumers fire a gated effect k times.

   B12 shows that correct rollback still allows double payment. B15 finds checkpoint/resume recovered fully in 1 of 27 public reports.
6. **The retry-storm literature has not been carried over to agents.**
   - Classic distributed-systems results cover single-layer retries, retry budgets, token-bucket throttling and metastability (B23–B31).
   - LLM providers return explicit overload signals: 529 `overloaded_error`, `x-should-retry`, `retry-after`, and spend-cap 429s that "keep failing" (B33).
   - Agent stacks typically layer SDK retries (2 by default) under framework retries (LangGraph 3 attempts; Temporal unlimited by default) under router retries and fallbacks. No study measures amplification or metastability in agent fleets.

---

## 1. Agent execution checkpointing and replay

| ID | Citation (verified) | What it does | Failure layer | Does NOT solve (vs our question) | Conf. |
|---|---|---|---|---|---|
| R0 A1 | LangGraph persistence docs | Checkpointers persist thread state for fault tolerance | P | (see B1) | DOC |
| B1 | LangChain, "LangGraph checkpointers / durable execution", docs, accessed 2026-12-25. https://docs.langchain.com/oss/python/langgraph/checkpointers | Durability modes:<br>• `exit`: "cannot recover from system failures … mid-execution";<br>• `async`: "small risk that LangGraph does not write checkpoints if the process crashes";<br>• `sync`: persists before the next step.<br>Pending writes of successful nodes in a failed super-step are kept, so they are not re-run. Resume "loads the latest checkpoint and retries unfinished work". Replay re-executes post-checkpoint nodes "including any LLM calls, API requests". Resume only at super-step boundaries. **Upgrades R0 A1's (S) durability-mode details to DOC** | P (and M via node failure) | An unfinished node, including an in-flight LLM call or tool call, is re-run in full. No idempotency or dedup for side effects inside the node. A crash before the first checkpoint "leaves the thread indistinguishable from a thread that was never invoked" | DOC |
| B2 | LangGraph source, `RetryPolicy` and `default_retry_on` (`libs/langgraph/langgraph/types.py`, `_internal/_retry.py`, main branch, fetched 2026-12-25). https://github.com/langchain-ai/langgraph | Node-level retry defaults: `initial_interval=0.5`, `backoff_factor=2.0`, `max_interval=128`, `max_attempts=3`, `jitter=True`.<br>• `default_retry_on` retries `ConnectionError`, `httpx`/`requests` HTTP errors only for 5xx, and any non-listed exception.<br>• It does not retry `ValueError`, `TypeError`, `RuntimeError`, `OSError` and others.<br>**Inference from code, not docs:** provider-SDK exceptions such as `openai.RateLimitError` are not `httpx.HTTPStatusError`, so they fall through to `True` (retried) | M, T, X | It retries the whole node: the LLM call plus any tool effects inside it. This stacks on the SDK's own 2 retries (B32/B33), giving up to 3×3 = 9 LLM attempts. It does not distinguish an overload signal from other errors | DOC (code) |
| B3 | OpenAI, "OpenAI Agents SDK (Python): Running agents / Models — Runner-managed retries", docs, accessed 2026-12-25. https://openai.github.io/openai-agents-python/models/ and …/running_agents/ | • `RunState` serialisation (`to_state().to_string()` / `from_string()`) for paused or cancelled runs. It does not save queued input.<br>• `ModelRetrySettings(max_retries, backoff, policy)` with helpers `network_error()`, `http_status([...])`, `retry_after()`, `provider_suggested()`.<br>• **It never retries** abort errors, "streamed runs after output has already started", or requests with a local-side-effect replay veto (Programmatic Tool Calling).<br>• Provider-marked unsafe failures are blocked unless `approve_unsafe_replay=True` (non-streaming only).<br>• Stateful follow-ups using `previous_response_id`/`conversation_id` "fail closed when replay safety is unknown".<br>• Client SDK retries "do not count toward" runner retries; it recommends `max_retries=0` on the client.<br>• It warns that after a failure "the server may already have processed the request. Check the outcome before you retry" | M, T | **The only framework found that encodes LLM-call replay safety** (first-output commit point; stateful-conversation and side-effect vetoes). There is no evaluation and no durable record of an in-flight attempt; durability is delegated to Temporal, Restate or DBOS. No fallback to another model | DOC |
| B4 | Microsoft, "Microsoft Agent Framework Workflows — Checkpoints", Microsoft Learn, updated 2026-12-18. https://learn.microsoft.com/en-us/agent-framework/workflows/checkpoints | Checkpoint at the end of each superstep: executor state, pending messages, pending requests and responses, shared state. Python ≥1.13 adds entry checkpoints, "making the complete workflow run replayable". `AgentExecutorCheckpointState` includes `pending_agent_requests` ("in-flight agent requests keyed by request ID") | P | The checkpoint granularity is the superstep, so an in-flight model call is lost and re-issued. No retry, idempotency or side-effect semantics are stated. Checkpoint stores are a trust boundary (pickle) | DOC |
| B5 | Microsoft, "AutoGen AgentChat: Managing State" (stable), docs. https://microsoft.github.io/autogen/stable/user-guide/agentchat-user-guide/tutorial/state.html | `save_state`/`load_state`. `AssistantAgent` state = `model_context`; team state = agent states plus manager thread and speaker index | P | No failure-recovery semantics, in-flight calls or side effects mentioned. It is a manual snapshot | DOC |
| B6 | CrewAI, "Flows" (`@persist`), docs. https://docs.crewai.com/en/concepts/flows | `@persist` writes per-method state to SQLite by default. Resume with `kickoff(inputs={"id":…})` or fork with `restore_from_state_id` | P | No retry or side-effect semantics. **B11 found that CrewAI 1.15.2 re-executes completed methods with effects**, contradicting its docs | DOC |
| B7 | Mudasiru, "Deterministic Replay for AI Agent Systems" (agrepl), arXiv 2607.16200, Apr 2026, preprint. https://arxiv.org/abs/2607.16200 | MITM-proxy record/replay of external interactions (a VCR-style cassette). Request-key matching function plus determinism invariant. Fidelity 1.0 on 250 replays; 98.3% median per-step latency cut | T, M (recorded) | For debugging and testing only. No recovery after a live failure. A recorded response can be replayed, but a call that was *in flight* at the failure has no recording | AB |
| B8 | Chawla & Koul, "Chronicle: Cut-Point Replay for Regression Testing of LLM Agents", arXiv 2609.20625, Sep 2026, preprint. https://arxiv.org/abs/2609.20625 | Records non-deterministic boundaries (model calls, tool reads). Cut-point replay serves some from the record and runs others live. Turns incidents into CI tests. Per a search excerpt (S), it does not capture streams (stores the assembled form) or parallel tool calls | M (recorded) | Not recovery. It is relevant as a *mechanism*: journal the model boundary and replay a prefix | AB |
| B9 | Shah, "Causal Agent Replay: Counterfactual Attribution for LLM-Agent Failures", arXiv 2606.08275, Jun 2026, preprint. https://arxiv.org/abs/2606.08275 | Agent run as a structural causal model; intervene and re-run to attribute failure. Search excerpt (S): it reports an action-match rate because hosted models vary even at T=0 | — | Attribution, not recovery. Supports "LLM steps must be recorded, not re-run" (R0 A14) | AB |
| B10 | Nakajima, "The Log is the Agent: Event-Sourced Reactive Graphs for Auditable, Forkable Agentic Systems" (ActiveGraph), arXiv 2605.21997, May 2026, preprint. https://arxiv.org/abs/2605.21997 | Append-only event log is the source of truth; deterministic replay and forking under a "determinism contract". Search excerpt (S): cached LLM responses are keyed by request hash | P (implicit) | Crash recovery and side effects are not addressed in the abstract | AB |
| B11 | Khan, "Resume Means Resume: A Machine-Checked Conformance Contract for Checkpoint, Interrupt, and Resume Semantics in Workflow Persistence Layers", arXiv 2608.03836, Aug 2026 (v3), preprint. https://arxiv.org/abs/2608.03836 | Six-property RESUME CONTRACT (TLA+/TLAPS), an LLM-free harness, and a REMIT sequencer (Verus). Findings:<br>• LangGraph 1.2.9 re-executes durably recorded work after a real SIGKILL ("exactly-once across interrupts, at-least-once across crashes");<br>• CrewAI 1.15.2 re-executes completed effectful methods;<br>• pydantic-graph cannot resume after a mid-node crash;<br>• k concurrent resumers fire a gated effect k times (36 of 40 cells) | P | LLM-free, so model-service failures are out of scope. It is the strongest evidence that framework checkpointing ≠ effect safety. **Use it as a measured baseline for B1/B6** | AB |
| B12 | Wu et al., "Safe to Resume? Breaking Execution Continuity of Agent Execution via Rollback", arXiv 2608.29381, Aug 2026, preprint. https://arxiv.org/abs/2608.29381 | Security study of checkpoint/rollback: "correct rollback does not imply secure recovery". Five failure modes (internal state, external deps, replay, external effects). Attacks on Hermes, Cline and LangGraph, including **double payment** | P (adversarial) | Adversarial, not service-failure-driven. No LLM-call failure | AB |
| B13 | Wu et al., "Crab: A Semantics-Aware Checkpoint/Restore Runtime for Agent Sandboxes", arXiv 2604.28138, Apr 2026, preprint. https://arxiv.org/abs/2604.28138 | eBPF classification of per-turn OS effects. Checkpoints aligned to turns and overlapped with *LLM wait time*. Recovery correctness 8% (chat-only) → 100% | P / sandbox | Sandbox-local effects only. No remote side effects and no LLM-call failure handling | AB |
| B14 | Zhuang et al., "AgentRewind: Recoverable Execution for Long-Horizon LLM Agents", arXiv 2608.14380, Aug 2026, preprint. https://arxiv.org/abs/2608.14380 | Aligned checkpoints of agent context plus a controlled environment; rewind and resume with knowledge of the failed attempt. MettleBench | semantic errors | Semantic error recovery. Service failures and external irreversible effects are not addressed | AB |
| B15 | Hapuarachchi, "Exercised, Rarely Recovered: What Public Reports Say About Recovery in 50 AI Agent Harnesses and Runtimes", arXiv 2611.27090, Nov 2026, preprint (5 pp; Zenodo dataset). https://arxiv.org/abs/2611.27090 | 128 public reports: 19 full recovery, 54 partial, 45 failed. Checkpoint/resume fully recovered 1 of 27. **No harness offers compensation of external effects** | mixed | No breakdown by trigger (LLM-service vs crash) in the abstract. Based on GitHub issues, not a failure rate | AB |
| B44 | Xu et al., "Self-Induced Livelock in LLM Agent Harnesses", arXiv 2612.29384, Dec 2026, preprint. https://arxiv.org/abs/2612.29384 | Compaction-induced loops in coding harnesses. A scripted model reproduces loops in 6 harnesses; a monitor stops 48/48. Notes harnesses hitting step/retry limits after oversized requests; one sent 132M input tokens | M (oversized request), harness | Livelock rather than service failure. Relevant to the *efficiency* side: retries of an oversized request (a context-length error) waste work | AB |
| reuse | R0 R1 ARIES; R0 R2 rr; R0 R3 replay survey; R0 A14 state footprints; R0 A15 Agent libOS; R0 A12 Suneja (crash at LLM-call boundaries; excludes mid-LLM-call crash) | — | — | — | (R0/R1) |

---

## 2. Durable agent workflows and how they treat LLM calls

| ID | Citation (verified) | LLM call treated as | Retry semantics | Side effects | Does NOT solve | Conf. |
|---|---|---|---|---|---|---|
| R0 D6 / D7 | Azure Durable Functions constraints; Temporal Activity docs | — | — | Activities "may be executed multiple times"; idempotency is recommended | — | (R0) |
| B16 | Temporal, "OpenAI Agents SDK integration" (Python), docs, accessed 2026-12-25; GA 23 Mar 2026 per Temporal blog (S). https://docs.temporal.io/develop/python/integrations/openai-agents | Each model call is an **Activity**: "retry durably and are not repeated during Workflow replay". Defaults: `start_to_close_timeout` 60 s, `heartbeat_timeout` 10 s. Streaming is an experimental streaming Activity | `retry_policy` configurable; default not stated on the page (B18 general default) | `activity_as_tool` for I/O. `@function_tool` runs in the workflow and must not do I/O. **Hosted tools run "inside the model provider's call"**. MCP servers are *not* durable. A lost sandbox gives non-retryable `SandboxLost` | An in-flight model Activity is re-executed after a timeout or worker loss, so the cost is paid twice and the sample may differ. Hosted-tool effects inside a retried model call are not deduplicated | DOC |
| B17 | Temporal, AI Cookbook "Hello World (OpenAI Responses, Python)", docs. https://docs.temporal.io/ai/cookbook/hello-world-openai-responses-python | Generic Activity wrapping `responses.create`, `start_to_close_timeout` 30 s | Default Temporal policy; **OpenAI client `max_retries=0`** "moves the responsibility for retries from the OpenAI client to Temporal" | — | The default policy has **no non-retryable errors and unlimited attempts**, so a 400 or context-length error or a spend-cap 429 is retried forever unless configured (my inference from B18 + B33) | DOC |
| B18 | Temporal, "Retry Policies" (encyclopedia), docs. https://docs.temporal.io/encyclopedia/retry-policies | — | Initial 1 s, coefficient 2.0, max interval 100 s, **max attempts unlimited**, no non-retryable errors by default. Use Schedule-To-Close to bound retries | Activity code should tolerate re-execution | Overload-aware retry (retry budget, `x-should-retry`) is not built in | DOC |
| B19 | DBOS, "AI Quickstart" and "Steps" tutorial (Python), docs. https://docs.dbos.dev/ai/ai-quickstart ; https://docs.dbos.dev/python/tutorials/step-tutorial | "Annotate your main agentic loop as a durable workflow and each LLM and tool call … as a step." Completed model calls are replayed "from their checkpoints instead of re-contacting the provider" | Step defaults: `retries_allowed=False`, `max_attempts=3`, `interval_seconds=1`, `backoff_rate=2`, `max_interval_seconds=3600`. Retries are in memory: "DBOS checkpoints only the step's final outcome". A crash mid-retry restarts the step from attempt 1 unless `durable_retries=True` | No idempotency guidance on the page | At-least-once for the in-flight step is implied, not stated. Pydantic-AI DBOS does not support streaming inside workflows (S) | DOC |
| B20 | Inngest, "Agent tool loops" (AI patterns), docs. https://www.inngest.com/docs/ai-patterns/agent-tool-loops | Each LLM call in `step.run()`. `step.ai.infer` offloads inference to Inngest (S, blog) | "When an LLM call fails (rate limit, timeout, network error), Inngest retries just that step. Previous iterations, tool results — everything else is preserved." Defaults not stated on the page | Tools retry independently; "a failing tool doesn't re-run the LLM call" | No idempotency guidance; at-least-once per step | DOC |
| B21 | Restate, "AI agents" overview and "OpenAI Agents SDK" integration, docs. https://docs.restate.dev/ai ; https://docs.restate.dev/ai/sdk-integrations/openai-agents-sdk.md | Model and tool calls are "durable steps" (`DurableRunner` persists LLM responses). After a crash, "only the steps that were running start again". One request at a time per session | Not documented on these pages | Tool steps wrapped in `run_typed`; no idempotency discussion. R0 D9 covers ingress idempotency keys | Same at-least-once window for the in-flight step | DOC |
| B22 | AWS, "Handling errors in Step Functions workflows", docs. https://docs.aws.amazon.com/step-functions/latest/dg/concepts-error-handling.html | A Task state (e.g. a Bedrock or Lambda call) | Retrier defaults: `IntervalSeconds` 1, `MaxAttempts` 3, `BackoffRate` 2.0, **`JitterStrategy` default `NONE`**, no `MaxDelaySeconds` cap by default. No retry unless a `Retry` field is set. `Catch` → fallback state. Retry counts reset on redrive | — | With R0 D8: Standard is exactly-once "unless you have specified Retry". Default no-jitter conflicts with B23 | DOC |
| reuse | R0 D1 Sagas; D2 Beldi; D3 Boki; D4 Halfmoon; D5 Durable Functions semantics; D8 Step Functions workflow types; D9 Restate durable execution | | | | | (R0) |

**Synthesis for topic 2.** Every durable-execution engine read here records a completed LLM response and skips it on replay. It re-executes an in-flight one: a model call is an activity, retried at least once. None of them addresses three points:
- a model response that was **generated and billed but lost** (lost ack, the B24/E-series "connection drops after server processing" case);
- **hosted or server-side tools** executed inside the model call (B16);
- **provider-side conversation state** mutated by the lost call (B3).

The industry rule "disable SDK retries, let the engine retry" (B17, B34) is the single-layer retry rule of B24 and B25. It is stated without evaluation.

---

## 3. Retry, backoff, budgets, fallback

| ID | Citation (verified) | Key content | Failure layer | Does NOT solve | Conf. |
|---|---|---|---|---|---|
| B23 | Brooker, "Exponential Backoff and Jitter", AWS Architecture Blog, 4 Mar 2015 (updated May 2023). https://aws.amazon.com/blogs/architecture/exponential-backoff-and-jitter/ | Under OCC contention, compares no-jitter, Full, Equal and Decorrelated jitter. "The no-jitter exponential backoff approach is the clear loser"; Equal is worst among jittered; Full uses the least work. Jitter does not change the N² nature of the work | T, M (contention) | No state, no side effects, no overload signal from the server | FT (curl) |
| B24 | Brooker, "Timeouts, retries, and backoff with jitter", Amazon Builders' Library, 2019. Now https://builder.aws.com/content/3EumjoZascWd1oZiEgL8ORlv3qE/timeouts-retries-and-backoff-with-jitter | "Retries are selfish". "retry at a single point in the stack": 5 layers × 3 retries gives 243× load. Local token-bucket retry limiting (AWS SDK, 2016). "APIs with side effects aren't safe to retry unless they provide idempotency." Timeout = chosen false-timeout percentile (e.g. p99.9) | T, M | LLM latency is heavy-tailed and output-length dependent, so percentile timeouts are ill-defined per call (open) | FT |
| B25 | Forero Cuervo, "Handling Overload", ch. 21 in *Site Reliability Engineering* (Beyer et al., eds.), O'Reilly 2016. https://sre.google/sre-book/handling-overload/ | Per-request budget of ≤3 attempts. Per-client retry ratio < 10%. Retry only at the layer immediately above the rejecting one. An "overloaded; don't retry" error. Request criticality propagated downstream | M (overload) | No stateful client; no side effects | FT |
| B26 | Eisen & Gribkoff, "gRPC Retry Design" (proposal A6), status Implemented. https://github.com/grpc/proposal/blob/master/A6-client-retries.md | `maxAttempts` ≤5; jittered (±0.2) backoff; `retryableStatusCodes` limited to codes showing the server did not process the request. Throttling token bucket (fail −1, success +tokenRatio; suppress at ≤ maxTokens/2). Hedging. `grpc-retry-pushback-ms`. **An RPC is committed once Response-Headers are received, so there is no retry after that** | T, M | The commit-point rule is for RPC bytes, not semantic output. Hedging LLM calls doubles cost and possibly side effects | DOC |
| B27 | Envoy, `config.cluster.v3.CircuitBreakers.Thresholds.RetryBudget`, docs. https://www.envoyproxy.io/docs/envoy/latest/api-v3/config/cluster/v3/circuit_breaker.proto | Retry budget: `budget_percent` default 20% of active requests, `min_retry_concurrency` default 3. `max_retries` circuit breaker default 3 | M | Proxy-level only; no per-agent or per-task budget | DOC |
| B28 | Bronson, Aghayev, Charapko, Zhu, "Metastable Failures in Distributed Systems", HotOS '21 (ACM), 2021. https://doi.org/10.1145/3458336.3465286 | Framework of trigger → sustaining effect. §2.1 "Request Retries" is a canonical sustaining effect; the remedy is load reduction or retry limits | M | — | **S** (ACM page 403; venue and authors confirmed by search excerpts and by B29 citing it) |
| B29 | Huang, Magnusson, Muralikrishna, Estyak, Isaacs, Aghayev, Zhu, Charapko, "Metastable Failures in the Wild", USENIX OSDI '22, pp. 73–90. https://www.usenix.org/conference/osdi22/presentation/huang-lexiang | 22 metastable failures from 11 organisations; at least 4 of 15 major AWS outages. Two trigger types and two amplification types (names not on the abstract page). Search excerpt (S): retry was the most common sustaining effect (>50%) | M | No LLM or agent workloads | AB |
| B30 | Alvaro, Isaacs, Majumdar, Muniswamy-Reddy, Salamati, Soudjani, "Formal Analysis of Metastable Failures in Software Systems", arXiv 2510.03551, Oct 2025, preprint. https://arxiv.org/abs/2510.03551 | CTMC models of request-response systems with retries. Metastability via escape probabilities and eigenvalues; recovery-time prediction | M | No stateful agents | AB |
| B31 | Mehan & Saluja, "Retry Amplification in Distributed Systems: A Systematic Analysis of Retry Policies and Their Role in Cascading Failures", arXiv 2608.25403, Aug 2026, preprint. https://arxiv.org/abs/2608.25403 | Retry amplification factor (RAF). 200 Python microservices: 60.9% have a configuration without backoff; 1 of 113 randomises delay. Naive retry under correlated failures drops success 55.4% → 41.5%. Adaptive Retry Budgeting | M | No LLM-specific measurement | AB |
| B32 | OpenAI, `openai-python` README, GitHub. https://github.com/openai/openai-python | Default `max_retries=2`. Retries connection errors and 408/409/429/5xx, "only when the body can be safely resent". Exponential backoff with jitter. Default timeout 10 min; timeouts are retried twice | T, M | Blind to agent state: a retry after a server-side "processed but lost" response re-generates and re-bills. Stacks with framework retries | DOC |
| B33 | Anthropic, "Python SDK" and "Claude API errors" docs. https://platform.claude.com/docs/en/cli-sdks-libraries/sdks/python ; https://platform.claude.com/docs/en/api/errors | • Default 2 retries (3 attempts) for connection errors, timeouts, 408/409/429/5xx.<br>• **Honours `x-should-retry`** and `retry-after`; else backoff 0.5–8 s.<br>• Non-streaming timeout 10 min; a started stream fails after 5 min with no data.<br>• Errors: 529 `overloaded_error`; 500 `api_error` ("Don't retry if … `x-should-retry` is `false`"); 504/`timeout_error`; spend-cap 429 "has no `retry-after` header and keeps failing".<br>• **"The SDK doesn't retry an error in a stream."** Mid-stream errors arrive after HTTP 200. In some SDKs a server-closed stream "ends with no error. Check that a `message_stop` event arrived."<br>• Request IDs for support | T, M | It provides the signals (`x-should-retry`, 529, spend-cap code) that an agent-level policy could use. No idempotency key on the Messages API was seen in the pages read (see Unverified U3) | DOC |
| B34 | LiteLLM, "Router reliability (retries, fallbacks, cooldowns)", docs. https://docs.litellm.ai/docs/router/learn/reliability | • Router is "the only retry loop" (sets provider `max_retries=0`). Retries within the model group (possibly another deployment), then order levels, weighted failover, then fallbacks (`max_fallbacks` 5).<br>• Context-window and content-policy errors go straight to their fallback.<br>• Cooldowns: deployment `cooldown_time`, else `Retry-After`, else router default 5 s.<br>• **Streams:** retry or fallback only if no content reached the caller. After content, the stream fails unless `enable_mid_stream_fallback_continuation`, which continues via prefill on a fallback model and is "never" applied to streams with tool calls, thinking, or JSON mode | M, T | A fallback switches models mid-trajectory with no semantic-equivalence check. Stateful agent context and side effects are out of scope | DOC |
| B35 | OpenRouter, "Model fallbacks", docs. https://openrouter.ai/docs/guides/routing/model-fallbacks | "Any error can trigger the use of a fallback model": context length, moderation, rate-limiting, downtime. Priced at the model actually used; a free-to-paid fallback is billed | M | Mid-stream fallback not specified. No state or side-effect semantics | DOC |
| B36 | Chu, Talluri, Lu, Iosup, "An Empirical Characterization of Outages and Incidents in Public Services for Large Language Models", ICPE 2025 (ACM/SPEC), arXiv 2501.12469. https://arxiv.org/abs/2501.12469 | Status-page data, 8 services, 3 providers (OpenAI, Anthropic, Character.AI). Claude fails more often than ChatGPT but resolves faster. Weekly/monthly periodicity; failure co-occurrence. Dataset on Zenodo | M (outage) | Incident-level only. No request-level error rates or agent impact | AB |
| B37 | Yan et al. (13 authors, Microsoft et al.), "An Empirical Study of Production Incidents in Generative AI Cloud Services", arXiv 2504.08865, Apr 2025 (v2 Aug 2025), preprint. Venue not confirmed. https://arxiv.org/abs/2504.08865 | 4 years of incidents at a major GenAI cloud. Search excerpts (S): performance degradation 49.8% of incidents; human detection more common (38.3% vs 13.7%); longer mitigation than non-GenAI | M | Provider-side; no client or agent recovery | AB |
| B38 | Wang, Wu, Li, Lyu, Wang, Cheung, "Recovery Gone Too Far: Understanding and Repairing Risky Fallback in LLM Agents", arXiv 2611.19886, Nov 2026, preprint. https://arxiv.org/abs/2611.19886 | Tool errors (incl. rate limits and timeouts) push agents to substitute tools that cross action boundaries (e.g. a force-push). 304 scenarios from 55 CVEs. Boundary violations in 96.8% of risky scenarios. `nrepair` monitor cuts violations up to 76% | X (tool 429/timeout) | Tool-layer. Shows that *semantic fallback* after a failure is itself a side-effect risk; model-level fallback (B34/B35) is not studied | AB |
| B39 | Trofimov & Novikov, "Agent Recovery Gone Wrong: Measuring Harm Beyond Duplicate Calls", arXiv 2611.31554, Nov 2026, preprint. https://arxiv.org/abs/2611.31554 | AppWorld code-executing agents: ~24.6% of partial executions are followed by harmful recovery. A duplicate-call rule catches 75% of duplications but 41% of harm. Model-supplied operation IDs did not reduce harm | X (partial execution) | No LLM-service or crash fault | AB |
| B40 | Kraishan, "Loud Failures, Quiet Failures: Fault Detection and Recovery in Tool-Using Language Model Agents", arXiv 2610.10062, Oct 2026, preprint. https://arxiv.org/abs/2610.10062 | 4 tool-layer faults (timeout, missing tool, schema drift, corrupted value), 1,920 trials, 6 models. Agents notice explicit errors more than plausible wrong values. Repeated calls after a fault. Search excerpt (S): free-tier models were dropped after repeated **rate-limit** failures, which the experiment treated as infrastructure noise, not a condition | X (M incidental) | Excludes model-API faults by design, which is evidence of the gap | AB |
| B41 | Deng, Zhong, Zhao, Zhou, "Do Not Restart: Residual Completion for Stateful Agent Handoffs", arXiv 2609.13800, Sep 2026 (v4), preprint. https://arxiv.org/abs/2609.13800 | Cross-model handoff preserving accepted choices, realized effects and open obligations (CFRC). 22–35% cost at comparable accuracy | (routing, not failure) | Triggered by cost routing, not failure. **Pointer for the cross-model-state reviewer**: the same contract would be needed for failure-driven fallback (B34/B35) | AB |
| reuse | R0 A11 "sdk-retry" wrapper cut EOS 72% → 50% (this is *tool*-call retry); R1 P5 RetryBench (tool timeout retry permission) | | X | | (R1) |

---

## 4. Exactly-once and effectively-once tool execution

### 4.1 Classical and standards items

| ID | Citation | Key content | Does NOT solve | Conf. |
|---|---|---|---|---|
| R0 E1 | Stripe API "Idempotent requests" | Key, 24 h retention, parameter-mismatch error | Needs server cooperation | (R0) |
| B42 | Leach, "Designing robust and predictable APIs with idempotency", Stripe blog, 22 Feb 2017. https://stripe.com/blog/idempotency | Three failure cases: connection never established; failure mid-server-work; success then dropped response (the last two are ambiguous). Idempotency keys; exponential backoff with jitter; "consistently, safely, responsibly" | The LLM call itself is the ambiguous request in our setting, and providers expose no equivalent key (U3) | FT |
| B43 | Jena, Dalal, Tishkin, "The Idempotency-Key HTTP Header Field", IETF httpapi WG, **draft-ietf-httpapi-idempotency-key-header-09, 21 Nov 2026; active I-D, Standards Track, WG Document, IESG "I-D Exists", expires 25 May 2027; not an RFC.** https://datatracker.ietf.org/doc/draft-ietf-httpapi-idempotency-key-header/ | Unique opaque key (UUID recommended); optional payload fingerprint. **409** if the original is still processing; **422** on key reuse with a different payload; optional expiry SHOULD be published; 400 if a required key is missing | Not ratified. Retention and durability are left to the resource. In-flight 409 means the client must still wait or poll (cf. A11 Prop. 1) | DOC |
| R0 E2 / E3 | Kafka KIP-98 / Confluent EOS blog | Producer IDs, sequence numbers, transactions, fencing | Exactly-once ends at the Kafka boundary | (R0) |
| R0 E4 | Transactional outbox | Intent written with state; at-least-once relay plus idempotent consumer | — | (R0) |
| R0 E5 | End-to-end argument | Dedup is correct only at the endpoints | — | (R0) |
| R0 C5 | Elnozahy et al. rollback-recovery survey | **Output-commit problem** | — | (R0) |

### 4.2 The 2026 agent side-effect preprints: what they establish by failure layer

All reused from R0/R1; I did not re-fetch them. The point of this table is to separate **LLM-call failure** from **tool failure** from **agent crash**.

| Paper | LLM-call failure (timeout/429/5xx/stream cut of the model request) | Tool failure | Agent-process crash | Relevance to our question |
|---|---|---|---|---|
| R0 A11 Li, "Where Does Exactly-Once Live?" (2609.29095) | **Not injected.** Nine hosted models through one gateway; the 429/503/outage/timeout modes are *tool* faults. Its "sdk-retry" wrapper retries tool calls (EOS 72% → 50%) | 12 modes incl. late commit, redelivery, partial batch. Prop. 1: verification-only cannot be exact under late commit without an in-flight bound. Keys plus guard cut duplicates 28% → 4%. 90% overclaim | No | Prop. 1 transfers directly to a timed-out **LLM call with hosted/server-side tools**: if the call may still commit, no observation-only retry is safe |
| R0 A12 / R1 Suneja et al. (2612.00477) | **Explicitly excluded** (no mid-LLM-call crash; server KV warm) | Assumes tool results are persisted before delivery | Yes, at LLM-call boundaries only | Shows a transcript snapshot with tool results is lossless *between* calls. Says nothing about a failed or lost call |
| R1 P1 Xu, "Idempotency Is Not Recovery" (2611.23353) | No live LLM: 96 pre-captured responses replayed | F1–F10 at reserve/in-flight/dispatch/capture/commit | Yes (process termination) | Substrate for tool-side effectively-once. The model is replaced by a recording, which makes it exactly the B7/B8 mechanism |
| R1 P2 Wang, "Safe Continuation" (2612.02524) | Not injected; hosted models assumed reliable | Post-commit response loss; transient interruption | Process-local state loss (swept 10–90%); a real OS crash is not a primary result | "Operational ambiguity" formalism applies to a lost LLM response that may have triggered server-side actions |
| R1 P3 Gupta, AgentFaultBench (2611.20711) = R0 A17 | Not injected; 61 unplanned "infrastructure interruptions" (possibly incl. LLM-service) were treated as **missing data** | 429/503/403 from GitLab | No | Evidence that real LLM-service failures happen in such studies and are discarded rather than studied |
| R1 P4 Dokme et al., SecondChance (2611.31586) | No | Natural agent errors | No (restore from a trajectory prefix) | Semantic recovery is weak even with perfect state (16–27%) |
| R1 P5 Liu et al., RetryBench (2610.15884) | No | One tool timeout with three hidden worlds | No | Cleanest statement of key assumptions (retention, coalescing, no protection for earlier un-keyed requests) |
| R0 A16 Sah et al., UndoBench (2610.05622) | Not stated (abstract) | Before mutation / partial / after commit before ack; naive retry duplicates in 53% | Not stated | — |
| R0 A9 Atomix; R0 A10 LogAct; R0 A15 Agent libOS; R0 A13 PromptCrash | Not covered (abstract level) | Transactional or intent logging over tools | A13: crash consistency of files | — |
| B11 Resume Means Resume | LLM-free harness | — | Real SIGKILL | Frameworks are at-least-once across crashes |
| B39 Agent Recovery Gone Wrong | No | Partial code-block execution | No | Duplicate detection misses most harm |

**Conclusion for 4.2.** The tool side, the crash side and the between-calls snapshot side are densely covered. The **model-request side is a blind spot**. These questions are not measured:
- whether a timed-out, 5xx'd or stream-cut model request has
  - (i) produced tool calls that the harness already started executing (a stream cut after a `tool_use` block began),
  - (ii) executed hosted or server-side tools,
  - (iii) advanced provider-side conversation state;
- how retry or fallback in each case affects duplicates, overclaim, cost and trajectory divergence.

---

## 5. Gaps observed (relative to "recover from LLM-service failures correctly, efficiently, without duplicate effects")

- **G-B1. A fault-injection study at the model-request layer.** Inject 429 (with and without `retry-after`; spend-cap variant), 500/529 with `x-should-retry`, a connect timeout, a read timeout after the server finished (lost response), and a stream cut at token k. In particular, cut the stream *inside or just after a tool-call block*. Measure duplicates, overclaim, task success, tokens and latency.
  - None of B3/B16–B22/B32–B35 or the R0/R1 papers does this.
  - B40 and R1 P3 dropped such failures as noise.
- **G-B2. A formal and empirical "commit point" for LLM calls.** The rule "retry only before first output" (B3, B26, B33, B34) is a heuristic. An agent may already have acted on partial output: a streamed tool call executed eagerly, or a UI action. A per-call commit-point semantics, analogous to the RPC Response-Headers commit (B26) and the output-commit problem (R0 C5), is not defined or tested for agents.
- **G-B3. Side effects inside the model call.** Hosted tools (B16), provider-side conversation state (B3) and Programmatic Tool Calling (B3) make a model call effectful. Retrying it is then a duplicate-effect risk. Provider idempotency keys for model requests were not found (U3), so A11 Prop. 1 implies that blind retry cannot be exact.
- **G-B4. Retry layering and amplification in agent stacks.** The defaults stack: SDK 2 retries (B32/B33) × LangGraph 3 attempts (B2) × Temporal unlimited (B18), or a router (B34). The SRE/Builders'-Library rules (B24, B25) and retry budgets (B26, B27, B31) are not evaluated for multi-step agents, where a "request" is a whole trajectory. No agent-fleet metastability study (B28–B30) was found.
- **G-B5. Overload-aware recovery policy.** Providers expose machine-readable signals:
  - `x-should-retry`;
  - 529;
  - spend-cap 429 with no `retry-after` ("keeps failing");
  - context-length errors.

  No agent recovery policy is evaluated that maps these to retry / wait / fallback model / checkpoint-and-defer / ask the user, with a per-task retry budget.
- **G-B6. Fallback-model continuation correctness.** Routers switch models after errors (B34, B35). LiteLLM refuses mid-stream continuation for tool-call streams. B41 shows that a handoff needs a residual contract, but it is cost-triggered. Correctness and side-effect safety of a *failure-triggered* fallback mid-trajectory are unmeasured. This overlaps the cross-model reviewer.
- **G-B7. An in-flight LLM attempt record.** DBOS checkpoints only a step's final outcome (B19). LangGraph re-runs unfinished nodes (B1). B11 shows at-least-once across crashes. No system durably records "LLM attempt started with request hash H, provider request-id R" so that recovery can query or reuse it rather than re-generate. Whether provider background-mode or retrieve-by-id APIs make this possible belongs to the streaming-resumption reviewer.
- **G-B8. Efficiency accounting.** Tokens and latency wasted by retries, by re-execution of in-flight steps after a crash, and by fallbacks are not reported anywhere in a comparable unit. A12 reports +22–25% tokens for a no-snapshot restart only.

---

## 6. Unverified or excluded

- **U1.** Bronson et al. HotOS '21 (B28): the ACM DL and PSU Pure pages returned 403, and dblp was bot-blocked. Title, authors and venue are consistent across multiple search excerpts and B29's abstract ("builds on Bronson et al."). The DOI 10.1145/3458336.3465286 is from my request URL and was not confirmed by a fetched page. Treat it as S.
- **U2.** Huang et al. OSDI '22 amplification-type names and the ">50% retry" statistic come from search excerpts only.
- **U3.** **Provider idempotency for model requests.** I found no Idempotency-Key support documented for the OpenAI Responses/Chat or Anthropic Messages APIs in the pages read. This is absence in the pages read, not verified absence. Check the API references directly before claiming it.
- **U4.** Anthropic Python SDK README on GitHub: the landing page did not show the retry section. Values are taken from the official platform docs page (B33) instead.
- **U5.** LiteLLM default `num_retries`: the official page does not state it; a mirror says 0 and a search excerpt says 2. Not used.
- **U6.** Temporal OpenAI Agents integration GA date (23 Mar 2026) and Inngest `step.ai.infer` retry behaviour: blog or search excerpts only.
- **U7.** Venue for Yan et al. 2504.08865 (B37): FSE 2025 is suspected but not confirmed.
- **U8.** Seen but not fetched or cited: Concordia (arXiv 2606.23521, serving-level checkpointing; for the serving reviewer); Belayer (2608.14635, RL training); "Repeating Work Can Lower Energy per Successful Goal in LLM Agents" (2611.10315); RippleCP (2610.09088); "Same Winners, Different Success Rates" (2609.34215); Sentry (2610.02994); FAILS (2503.12185, LLM incident collection framework); AgentRR (2505.17716, record-and-replay for experience reuse); LOOP skill engine (2605.14237); "Model or Harness?" (2607.28802); and GitHub issues in small harnesses (surogates #609, seal-harness #369) about provider stalls and stream caps. That last group is anecdotal evidence that stream-timeout handling is ad hoc.

---

## 7. Counts

- **New items: 44 (B1–B44).** I fetched 43 of them. B28 is search-confirmed only (S).
  - Docs and source code: 21 items (B1–B6, B16–B22, B26, B27, B32–B35, B43, plus B2 as code).
  - Full blog or book chapter read: 4 items (B23, B24, B25, B42).
  - arXiv or venue abstract only: the rest.
- **Reused from R0/R1: 32**, cited by ID and not re-fetched.
  - R0: A1, A9–A16, C5, D1–D9, E1–E5, R1–R3.
  - R1: P1–P5.
