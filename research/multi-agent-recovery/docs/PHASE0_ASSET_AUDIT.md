# Phase 0: existing asset audit (2026-12-28)

This repository is a history-squashed copy of the `adaptive-memory` repository (source HEAD `29a26191`). Original commit hashes below refer to that repository; the squashed import here is `f2982b2d`.

**No multi-agent workflow experiment existed before this track.** Handoffs, shared state between agents, root-cause localization and selective re-execution had not been tested.

| Asset (path here) | Last source commit | What it established | Use in this track |
|---|---|---|---|
| `research/llm-failure-recovery/` | `5427e99f` | Retry, durable resume and idempotency keys handle one-shot *model-request* faults (NO-GO, closed) | Conclusion reused, not repeated: every arm here deduplicates released effects. Conventions reused (native tool calls, safety guard, freeze before held-out) |
| `experiments/r1`, `r2`, `r3` | `fbdf693d`, `4aea7a73`, `0d00271e` | Single-agent process and memory recovery (closed) | Background only |
| `computer-use/` orchestrator and reports | `29a26191` | Single-agent browser control; false-success and verification findings | Background: an LLM completeness check on this 8B model rejected valid answers, so false positives are measured here |
| `docs/AGENT_RECOVERY_R0_LITERATURE.md`, `research/agent-security/lit/C_recovery_rollback_unlearning.md` | `b45b0a11`, `df662a72` | Earlier recovery and rollback literature | Superseded for this question by `LITERATURE_AUDIT.md` |
| Everything else (memory, KV cache, RAG, agent security) | — | Unrelated | Excluded, not modified |

**Uncommitted file left alone.** `computer-use/results/phase3/heldout.jsonl` is a partial copy of another project's held-out run, which was still executing in the source repository when this track started. It is not used or committed here. Model experiments in this track waited for that run to finish, because it records latency on the same model server.
