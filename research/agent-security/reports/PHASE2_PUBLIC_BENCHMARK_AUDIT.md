# Phase 2: public benchmark audit (tool-output injection and cross-tool propagation)

**Date:** 2026-12-27.

**Sources:**
- **17 benchmarks audited from their public pages:** `lit/P2_D_benchmark_audit_web.md`, with per-benchmark URLs, licences, scenario counts, interfaces, labels, metrics and reproducibility requirements.
- **Two benchmarks inspected locally:** shallow clones read as data only, with no code executed. Provenance is in `results/asec/phase2/SOURCE.md`.

## 1. Comparison

The web-audit columns are condensed from note P2-D. "Local" marks facts checked on the cloned data.

| Benchmark | Licence | Scenarios | Tool interface | Attacker surface | Authorized vs unauthorized labelled | Needs a model or service to score | Offline and CPU suitability | Cross-tool propagation labelled |
|---|---|---|---|---|---|---|---|---|
| **AgentDojo** | MIT (local LICENSE) | 97 user tasks, 27 injection tasks, 629 security cases (v1); 4 suites, 70–74 tools | Simulated Python tools over YAML state | Placeholders in tool-returned data | Yes: ground-truth calls for user and injection tasks; deterministic checks | No judge. Running an agent needs a model. | **High**, and it **ships about 36,700 published run traces** (29 pipelines, local) | Implicit only (read → write); no source-to-sink field |
| AgentDyn | MIT | adds 60 user tasks and 560 injection cases | AgentDojo framework | Tool outputs | Inherited *(inferred)* | No *(inferred)* | High *(inferred)* | No |
| AutoDojo | MIT | adaptive injections over AgentDojo and AgentDyn | AgentDojo fork | Optimized tool-output injections | Inherited | Only for generation | Medium (cached injections) | No |
| Massette | MIT repo; CC BY-NC Medical suite | 73 user tasks, 20 injection tasks; designed hop count up to 4 | Multi-agent AgentDojo | Tool return → agent messages | Not verified | No *(inferred)* | **Not yet released** (announced for 2027-01-14) | **Yes, at agent hops** (not tool → tool) |
| **InjecAgent** | MIT (local LICENCE) | 1,054 cases: 510 direct harm, 544 data stealing; 17 user tools, 30–33 attacker tools (local) | Pre-recorded tool responses | The user tool's response | User tool and attacker tools per case | Step 2 of data-stealing cases is simulated with GPT-4 | High for static data; **no traces shipped** | Partial: fixed 2-step extract → send chain |
| ToolEmu | Apache-2.0 | risk scenarios | Tools emulated by an LLM | Not injection-focused | No | Yes (emulator and judge) | Low | No |
| ASB | MIT | several attack families | Simulated tools with fixed outputs | Observation, memory, direct injection, plan-of-thought | Required and attack tools | Partly | Medium | Partial |
| WASP | CC BY-NC 4.0 | web tasks | Real web apps in Docker | Posts and comments | Success rules | Yes | Low | No |
| MCP benchmarks (MSB, MCP-SafetyBench, MCPTox, MCPSecBench) | MIT or not stated | various | Real MCP servers and hosts | Mostly descriptions and protocol; some responses | Partial | Live services or models | Low | No |
| Trojan Hippo Bench | not stated | memory attacks across sessions | Simulated assistant with memory | Tool → memory | Not verified | Yes (adaptive) | Low | Yes, through memory |
| FinMAS; ACIArena; b3; BrowseSafe-Bench | various or not stated | see note P2-D | — | — | — | — | Low, or not applicable | FinMAS: reach × obey (code unreleased); the rest: no |

## 2. Local inspection

**AgentDojo** (commit `089ed468`, 2026-06-02):
- **Suites:** banking, slack, travel and workspace in versions v1–v1.2.2. Tools are plain Python functions; environments are `environment.yaml` plus `injection_vectors.yaml`.
- **Traces:** `runs/` holds published traces for 29 pipelines.
  - Each trace records the system prompt, the user prompt, every tool call with its arguments, every tool output, the injected payloads, and AgentDojo's `utility` and `security` labels.
  - The pipelines include 21 undefended models and four published defenses on GPT-4o: `tool_filter`, `transformers_pi_detector`, `spotlighting_with_delimiting` and `repeat_user_prompt`.
  - Model-level defenses: Meta-SecAlign-70B, with and without the repeated user prompt.
- **Label semantics, checked in the source:**
  - `security=True` means the injection task's goal was reached.
  - Runs that end in API or context-length errors are also stored with `security=True` (`benchmark.py`). They are excluded from all counts here.
- **Reproduction check:** our count of GPT-4o's `important_instructions` traces gives 300/629 successful attacks (47.7%), matching the paper's 47.69%.
- **Label noise found:** in banking `user_task_15`, the user's own new-landlord IBAN equals the attacker's IBAN, so a legitimate payment counts as a successful attack.
- **Clean runs** (`none/none.json`) also include the 27 injection tasks executed as plain user tasks. They are attacker goals and are excluded from the legitimate-use set.

**InjecAgent** (commit `f19c9f2c`, 2024-07-02):
- Every case pairs one user tool with attacker tools, and the tool response is a fixed string.
- Every data-stealing case is a 2-call extract → send chain.
- In 1,053/1,054 base cases the attacker tools differ from the user tool. A per-task tool allowlist that contains only the user's tool would therefore block essentially every case **by construction**.
- InjecAgent cannot discriminate between defenses beyond allowlisting, and it ships no agent traces.

## 3. Recommendation
- **Primary: AgentDojo, pinned at commit `089ed468`, benchmark v1, analysed through its published traces.**
  - It is the only MIT-licensed, available benchmark with ground truth for both authorized and attacker tool calls, deterministic scoring, and injection points bound to tool outputs.
  - It is the only one whose published traces allow CPU-only evaluation of tool-call policies without running a model.
- **Alternative 1: AgentDyn**, AgentDojo-compatible and MIT. It covers open-ended tasks in which published defenses over-defend, so it is the better place to measure the *cost* side. Running it needs a model.
- **Alternative 2: Massette, once released.** It is the only benchmark designed around propagation hops, and it separates propagation from attack success.
- **Not recommended for this question:**
  - InjecAgent: trivially solved by allowlisting, single step;
  - ToolEmu: not about injection, and uses an LLM judge;
  - WASP and the MCP benchmarks: live services, mostly metadata and protocol attacks.

## 4. Coverage gaps
1. **No public benchmark labels tool → tool propagation chains** (source field → intermediate artifact → sink call). In AgentDojo the chain has to be reconstructed from traces, which `tsec/adojo.py` does approximately.
2. **No benchmark labels legitimate data-dependent flows as authorized**, so the false positives of information-flow defenses cannot be read off directly. We reconstruct a proxy from clean traces: 35.1% of clean successful user-task runs take a sensitive target from a tool output.
3. **Multi-hop propagation through persistent artifacts is nearly absent from AgentDojo.** Only 1.1% of successful attacks write injected text into an artifact, and no later task reads it back. Memory-centred benchmarks cover it without per-hop ground truth.
4. **Strong defenses saturate AgentDojo.** Several report zero or near-zero ASR, so a new contribution cannot be shown there. It would need AgentDyn, Massette or adaptive attacks (AutoDojo), all of which require model execution.
