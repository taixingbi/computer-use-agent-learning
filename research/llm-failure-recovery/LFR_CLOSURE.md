# LLM Failure Recovery track: closure

**Status: NO-GO / Characterisation Complete** (2026-12-26). Decisions D28 (track opened), D29 (tier M), D30 (tier L).

**Sources:**
- `R1_TIERM_RESULTS.md` and `results/lfr/r1m/test/analysis.json`;
- `R1L_PROTOCOL.md`, `R1L_FREEZE.json`, `R1L_RESULTS.md` and `results/lfr/r1l/analysis.json`.

**Scope.** This track is separate from Paper B and shares no claims or experiments with it. No further experiment is planned or authorized.

## 1. Fault classes tested
| Class | Tier M (mock, 18,240 episodes) | Tier L (real local model, 456 episodes) |
|---|---|---|
| F1 reset, F2 timeout, F3 429, F4 5xx, F7 loading, F8 truncated JSON | Tested (block P, one-shot) | Not tested. These classes do not involve the model's decisions |
| F5 partial stream | Tested | **Tested** (Q1) |
| F6 model-service crash | Tested: a real exit of the *mock* process | **Not tested.** It would have meant killing the everyday LM Studio |
| F9 ambiguous completion | Tested | **Tested** (Q1): a real generation, then a reset injected by the proxy |
| F10 agent failure after effect | Tested | **Tested** (Q1), simulated in-process |
| F9t tool connection lost after send | Tested | Not tested (it does not depend on the model) |
| Persistent F3/F4/F7 | Tested (S1) | Persistent F4 503 **tested** (Q3a whole task; Q3b mid-task) |
| Simulated provider profiles (hosted tools, dedup, stateful) | Tested, **simulated** (S2) | **Not testable** (Q2) |

## 2. Which mechanisms were sufficient, and which failed
- **Sufficient for every one-shot class tested:** L4, durable journal resume with idempotency keys, reconciliation and service restart. It recovered 120/120 per class on the mock and 24/24 per class on the real model, with 0 duplicates.
- **Sufficient except for service crash and agent failure:** L2, retry with a stable request id, idempotency keys and a key lookup. L2 has no mechanism for those two cases.
- **Sufficient for a persistent outage of the primary:** L6, L4 plus fallback to a compatible model. On the mock it recovered 120/120 for F3 and F4. On the real model it was task-correct in 24/24 and 12/12, while L4 managed 0/36.
- **Failed:**
  - L0 (no recovery) failed everywhere.
  - L1 (retry without keys) duplicated in 87/120 mock F9t episodes, and it cannot recover F10.
  - L3 (crash-only replay without keys) duplicated: 59–98/120 per class on the mock, and 22/24 under F10 on the real model.
  - Every client-side mechanism failed against *simulated* provider-executed tools, unless the provider deduplicated by request id.
- **Same-model resume of a cut stream (L5):** no benefit on the mock (+4 tokens against L4), and not testable on LM Studio.

## 3. What real-model testing confirmed
- **Outcomes reproduce the mock.** Outcome categories on the real model matched tier M in 312/312 matched episodes.
- **Recovery did not change the model's decisions.** After retry, resume or restart, tool selection, arguments and order were identical to the fault-free run in every task-correct episode (0/242). Two fault-free runs per task were identical in 24/24.
- **Fallback did not change them either.** Gemma's decisions after a fallback, including a takeover of Qwen's transcript mid-task, matched the Qwen reference in 36/36.
- **Real costs are higher than on the mock, but rank the same way:**
  - regeneration tokens about 3.6× the mock's;
  - about 2 s per call;
  - about 6 s per cold-fallback model swap, because the two models cannot be resident together under the memory guard.

## 4. What remains untested (preserve these statements verbatim in any write-up)
1. **Provider-executed tools were not validated on a real provider.** The tier-M hosted-tool result is simulated. LM Studio's server-side MCP could not reach a local ledger without changing the everyday settings or exposing a public server (Q2: NOT TESTABLE).
2. **The tested agent tasks specified exact tool actions.** The instructions list every call, so the model's job was close to transcription.
3. **Zero decision divergence does not establish reliability for open-ended agents.** The results hold at temperature 0, with one runtime and one model pair, on scripted-plan tasks.
4. **The primary model was not actually crashed during tier L.** Every fault was injected by the proxy or the runtime. The persistent-outage blocks injected 503s, and the model was unloaded only to make room for the fallback.

**Also untested:**
- F6 on a real service, and L5 on a real runtime;
- agent restarts as real process kills (they were in-process);
- sampling at temperature above 0;
- other runtimes and paid provider APIs (excluded by project rules).

## 5. Why the frozen GO criteria were not met
- **Tier M (ROADMAP R1 exit criteria):**
  - **(a) Cost gap of at least 20% between correct baselines:** the largest was 2.5%.
  - **(b) A class where every applicable baseline fails:** none in block P. It was met only in simulated S2, and it was predicted by construction.
  - **(c) L5/L6 divergence of at least 5%:** it was 0/1,320.
- **Tier L (R1L_PROTOCOL §6):** a GO needed any one of the following, and none held:
  - C4 decision divergence of at least 5% above the noise floor: it was 0;
  - fallback correctness lost: it was preserved, 36/36;
  - fallback divergence of at least 5%: it was 0;
  - real–mock disagreement of at least 5%: it was 0/312.
  - C3 was not testable.

## 6. Disposition
- **The track is closed.**
- **Code and data stay as the artifact:**
  - `research/llm-failure-recovery/lfr/` and `results/lfr/`;
  - tests in `tests/unit/test_lfr_*.py`.
- **No paper is planned.** A short technical note is possible on request. Its framing would be "existing recovery mechanisms suffice for one-shot and persistent model-request faults; tested on a mock and validated on one local model".
- **Its novelty is weak.** AgentChaos and AES already inject model-request faults (`LITERATURE_REVIEW.md` §8).
- **Re-opening needs project-lead approval.** The only open question, C3 (effectful model calls), needs real provider semantics.
