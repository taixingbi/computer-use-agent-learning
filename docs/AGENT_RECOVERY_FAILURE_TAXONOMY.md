# Agent recovery: failure taxonomy (Paper B, proposal stage)

**Status:** design document, 2026-12-25. No experiment exists or is authorized (D24). Companion to `docs/AGENT_RECOVERY_RESEARCH_PROPOSAL.md`.

**Principle.** Failures differ in two things:
- **what is lost**: model state, task state, or knowledge of the outside world;
- **what can be known afterwards**: whether an action happened.

No single recovery mechanism covers all of them. KV restore (Paper A's verified-offload result) recovers *model state* only. It says nothing about whether a tool call already changed the world.

## 1. State layers an agent can lose

| Layer | Examples | Where it lives | Recoverable from |
|---|---|---|---|
| L1 Model state | KV cache, prompt-cache residency | GPU / unified memory | Verified SSD checkpoint (Paper A K1, K4) or recompute from the transcript |
| L2 Conversation state | Transcript, system prompt, retrieved context | Process memory | Durable transcript log |
| L3 Task state | Plan, step index, intermediate results, pending tool calls | Process memory (often implicit in L2) | Durable execution log, *if one is kept* |
| L4 External state | Files written, messages sent, API mutations | Outside the agent | Only by observation (reconciliation) or by an idempotent tool protocol |

## 2. The eight failure classes

| # | Class | Typical triggers | Detection signal | Layers lost | Key uncertainty after the failure | Candidate recovery | Mechanism that is **wrong** here |
|---|---|---|---|---|---|---|---|
| F1 | **Memory pressure and resource exhaustion** | Allocator growth, KV growth, co-tenant, prefill spike (Paper A); admission refusal; OOM kill | Headroom, swap, projection refusal (Δ5-style), runtime error | L1 (if shed); L2–L3 if the process dies | Was the in-flight request served before the shed? | Pre-emptive verified checkpoint; shed to SSD; admission deferral; resume after restore | Blind retry at once: it re-triggers the same pressure. Recompute under pressure: Paper A R2 shows it lowers the memory minimum further |
| F2 | **Process crash and forced termination** | Segfault, SIGKILL, OS jetsam, user quit, laptop sleep or power loss | Missing heartbeat, exit status, stale lock file | L1–L3 (unless durable) | Which steps completed? Was the last tool call issued? | Restart plus replay from the durable execution log; restore L1 from a verified checkpoint or recompute | Restart from the beginning of the task: loses work and duplicates side effects |
| F3 | **Lost or corrupted KV state** | Truncated or bit-flipped checkpoint, missing chunk, I/O error, version skew | Fingerprint / SHA-256 mismatch, manifest check | L1 only | None about the world; only whether the state is trustworthy | Verified restore with partial restore and recompute fallback (Paper A K4) | Unverified restore: silently wrong state (every Paper A control) |
| F4 | **Network interruption** | Remote tool or API unreachable, timeout, DNS failure | Timeout, connection error | None locally | **Did the request reach the server before the cut?** | Retry with an idempotency key; query the remote for status; exponential back-off | Plain retry of a non-idempotent call: a possible duplicate effect |
| F5 | **Tool execution failure** | Tool error, invalid arguments, permission denied, tool crash | Error return or non-zero exit | None (or partial output) | Did the tool partly apply its effect before failing? | Classify the error as retryable or not; repair arguments; roll back if supported; escalate | Treating every error as retryable |
| F6 | **Partial task completion** | Any interruption mid-plan (F1, F2, F4) | Execution log shows open steps | L3 (if implicit) | Which sub-goals are done? Are completed results still valid? | Resume from the last committed step; re-validate results whose inputs may have changed | Re-running completed steps without checking for effects |
| F7 | **Ambiguous external side effects** | Crash or timeout between "issue" and "acknowledge" of a side-effecting call | Log has an *intent* record without a matching *outcome* | L4 knowledge | Whether the effect happened, once, more than once, or not at all | Reconcile by observation (read back), idempotency key lookup, or ask the user; never guess | Assuming "not done" (duplicates) or "done" (loss) |
| F8 | **Agent planning or execution failure** | Wrong plan, loop, hallucinated tool, goal drift, model error | Step budget exceeded, validator failure, repeated state | None (the state is intact but wrong) | Is the current state a valid basis to continue? | Replan from a validated checkpoint; bounded retries; human escalation | State recovery of any kind: restoring a wrong state faithfully reproduces the error |

## 3. How the classes interact
- **F1 → F2.** Pressure can become a crash (OOM kill). The recovery path must assume L1–L3 may be gone.
- **F2 or F4 → F7.** Any interruption during a side-effecting call produces ambiguity. This is where duplicate effects come from.
- **F3 inside F1 / F2 recovery.** The checkpoint used to recover may itself be damaged. Verification sits on the recovery path, not beside it.
- **F8 is orthogonal.** It is a correctness failure of the agent, not of the infrastructure. Mechanisms for F1–F7 must not mask it: a "successful" resume of a wrong plan is not a recovery.

## 4. Initial research scope (proposal §3)

| Class | In initial scope? | Reason |
|---|---|---|
| F1 | **Yes** | Direct continuation of Paper A. Measurable on device with the existing guards |
| F2 | **Yes** | The main source of lost task state and of F7 ambiguity |
| F3 | **Yes** (as a component) | Mechanism and evidence exist (Paper A K4). Reused, re-validated |
| F6 | **Yes** | The task-level outcome of F1/F2 |
| F7 | **Yes, the side-effect duplication part** | Defines the correctness bar beyond KV |
| F4 | Later (simulated only) | Needs a remote; start with an injected fault on a local mock server |
| F5 | Later | Mostly tool-specific error handling |
| F8 | **Out of scope** for the mechanism; **in scope as a confound** to measure | Requires planning research. Must be separated in the metrics so that infrastructure recovery is not credited with fixing it |
