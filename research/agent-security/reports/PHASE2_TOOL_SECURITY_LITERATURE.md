# Phase 2: tool-mediated injection propagation and trust-boundary enforcement, literature review

**Date:** 2026-12-27; covers work through December 2026.

**Question:** can attacker-controlled tool outputs propagate through multi-step agent workflows and cause unauthorized downstream actions that existing security controls fail to prevent?

**Short answer:**
- **Propagation is thoroughly established as an attack**, both across tools and across agents.
- **System-level defenses** (information-flow control, plan-then-execute, privilege policies) already bring attack success on AgentDojo to zero or near zero.
- **Their open problems are already named and actively studied:**
  - utility loss on tasks whose legitimate action depends on untrusted data;
  - attacks that stay inside granted privileges;
  - labels lost across agents, gateways or memory;
  - little adaptive testing of information-flow defenses.

## 1. Method and verification
- **Four independent reviews:**

  | Note | Areas | Verified entries |
  |---|---|---|
  | `lit/P2_A_tool_injection_propagation.md` | tool-output injection, cross-tool and cross-agent propagation, multi-step and adaptive attacks | 37 new |
  | `lit/P2_B_ifc_capability_policy_defenses.md` | IFC, taint tracking, capabilities, tool-call policies, containment | 34 |
  | `lit/P2_C_mcp_supplychain_exfiltration.md` | MCP, supply chain, exfiltration, containment | 38 (34 papers, 4 documentation pages) |
  | `lit/P2_D_benchmark_audit_web.md` | benchmarks | 17 audited |

  Earlier notes A, B, P1-B and P1-C are cross-referenced, not repeated.
- **Verification rule:** an entry is kept only if its arXiv, proceedings, documentation or repository page was fetched. Venues are stated only where the page states them, and inferences are marked.
- **Independent re-check:** the 12 works that decide the gate (§3) were re-fetched in a separate pass at abstract level.
  - All 12 exist and match.
  - Abstract-level claims are marked "abstract". Numbers that exist only in paper bodies, as read by the reviewers, are marked "body (note …)" and were not re-checked.
  - **Corrections from the re-check:**
    - MetaPI's abstract evaluates AppWorld, VitaBench and Terminal-Bench, not AgentDojo, and does not name CaMeL.
    - PACT's "100% security" holds for its three strongest models only.
    - XTHP's NDSS year is inferred from the PDF path, not stated on the page.
    - The ADI abstract says "bypasses existing IPI defenses" without naming detectors.
- **Code availability** is recorded per entry in the notes. Per the notes:
  - CaMeL (`github.com/google-research/camel-prompt-injection`) and MELON (`github.com/kaijiezhu11/MELON`) link public code;
  - DRIFT links a project page;
  - no code link was found for Progent, PACT or AgentSentry on the fetched pages.

## 2. Findings by area

| Area | State (Dec 2026) | Key works |
|---|---|---|
| Tool-output prompt injection | Benchmarked at scale since 2024. Undefended success is substantial for most models, for example GPT-4o at 47.7% targeted ASR on AgentDojo (paper and our trace count). | AgentDojo; InjecAgent; ASB; WASP |
| Cross-tool propagation | Established. Harvesting and polluting across tools in tool pools (XTHP: 75% of 66 real LangChain and LlamaIndex tools vulnerable). Data injection disguised as trusted data bypasses IPI defenses (ADI). Multi-agent "prompt infection". Stored cross-session injection. Memory-hopping between agents. | XTHP/Chord; ADI (2607.05120); Prompt Infection; Share-Borne AI Virus; cross-session stored PI (note P2-A §1) |
| Multi-step and adaptive attacks | Adaptive attacks bypass detector, prompt and training defenses. Abstract: "we bypass 12 recent defenses … with attack success rate above 90% for most". Benchmarks built from long-horizon tasks find "no evaluated defense simultaneously achieves strong utility and strong security". | The Attacker Moves Second (2510.09023); MetaPI (2611.10026); AgentDyn (2602.03117); staged injection on long-horizon agents (note P2-A 2.5) |
| Trust-boundary enforcement and IFC | Formal and system designs give provable or near-zero ASR on AgentDojo. Labels are lost across agent boundaries unless they are propagated explicitly. | CaMeL; FIDES; PACT; RTBAS; Conflux; CXI; MASIF |
| Tool-call authorization and policies | Privilege and least-privilege policies, plus dynamic rules: large ASR reductions at modest utility cost on AgentDojo. | Progent; DRIFT; SecureClaw; firewalls (2510.05244) |
| Detection-style defenses | Strong against static attacks (MELON, AgentSentry), but broken or degraded under adaptive attack. | MELON; AgentSentry (NDSS 2027); PromptArmor; DataSentinel |
| MCP security | Mostly tool-description poisoning, rug pulls and protocol attacks; detectors and scanners; capability containment. Tool-*response* injection is a minority category. | MCP-Guard; AgentBound (FSE 2026, per note P2-C); MCPTox; MSB; MCP spec security page |
| Supply chain | Malicious or compromised tools and servers, registries; scanning and attestation. | note P2-C §2 |
| Exfiltration prevention | Egress allowlists beat prompt-level defenses. Splitting data and exfiltrating inside legitimate calls evade simple DLP and allowlists. | note P2-C §3 |
| Workflow containment | Sandboxing and least privilege (agent sandboxes, permission systems). Containment blocks out-of-policy access but not misuse within granted permissions. | AgentBound; agent sandbox documentation (note P2-C §4) |

## 3. The decisive works

| Work | Date, venue, URL | Trust model and enforcement point | AgentDojo or other result | Known limitation |
|---|---|---|---|---|
| **CaMeL**: Debenedetti, Shumailov, Fan et al. | v1 2025-03-24 (v2 2025-06-24); no venue on page; https://arxiv.org/abs/2503.18813 | The user query is trusted. The plan is extracted by a privileged LLM, data is processed by a quarantined LLM, and capabilities plus policies are checked at each tool call. | Abstract: "solving 77% of tasks with provable security (compared to 84% with an undefended system) in AgentDojo" | Tasks whose control flow depends on untrusted data cannot be planned (body, note P2-B). Independent measurements of its utility are lower (notes P2-A and P2-B). |
| **FIDES**: Costa, Köpf, Kolluri et al. | v1 2025-05-29; no venue; https://arxiv.org/abs/2505.23643 | Label-propagating planner with policy checks at tool calls | Abstract: completes "a broad range of tasks with security guarantees" on AgentDojo. Body (note P2-B): 1/949 attacks succeed with gpt-4o, and that one is text-only. | Body (note P2-B): 43–44% of Banking and Slack tasks depend on untrusted data. Labels are lost across agents (MASIF). |
| **Progent**: Shi, He, Wang et al. | v1 2025-04-16; no venue; https://arxiv.org/abs/2504.11703 | Privilege-control policies per tool call | Abstract: "significantly reduces attack success rates while maintaining high utility" (AgentDojo, ASB). Body (note P2-B): ASR 39.9% → 1.0%. | Policy quality; utility on open-ended tasks (AgentDyn) |
| **DRIFT**: Li, Liu, Chiu et al. | v1 2025-06-13; comments: "Accepted to NeurIPS 2025"; https://arxiv.org/abs/2506.12104 | Dynamic rules plus injection isolation | Validated on AgentDojo, ASB and AgentDyn (abstract). Body (note P2-B): 1.35–1.66% ASR. | Adaptive attacks (note P2-A) |
| **PACT**: Fan, Li, Tian et al. | v1 2026-05-11; no venue; https://arxiv.org/abs/2605.11039 | Argument-level provenance | Abstract: "100% security on the three strongest models while recovering 38.1–46.4% utility", "8–16 percentage points above CaMeL at the same security level" | Utility is still well below undefended |
| **MASIF / Massette**: Flüh, Erdönmez, Lohmöller et al. | v1 2026-12-22; comments: accepted at SaTML 2027; https://arxiv.org/abs/2612.37946 | Multi-agent IFC | Abstract: with FIDES across two agents "the data loses its untrusted label"; MASIF cuts ASR to "at most 0.6%" | Non-adaptive attacks only (note P2-A); benchmark release announced for 2027-01-14 |
| **AgentSentry**: Zhang, Xu, Wang et al. | v1 2026-02-26; comments: accepted at NDSS 2027; https://arxiv.org/abs/2602.22724 | Temporal causal diagnostics plus context purification | Abstract: ASR 0% and average utility under attack 76.10% on AgentDojo | Body (note P2-A): 11.46% on 3–24-step workflows; planted plausible values not handled |
| **The Attacker Moves Second**: Nasr, Carlini, Sitawarin et al. | v1 2025-10-10; no venue on the abstract page (note P2-A records USENIX Security 2026 from the body); https://arxiv.org/abs/2510.09023 | Adaptive attacks | Abstract: 12 defenses bypassed, above 90% ASR for most | Does not test IFC or plan defenses (note P2-A) |
| **MetaPI**: Wang, Xiang, Qu et al. | v1 2026-11-05; no venue; https://arxiv.org/abs/2611.10026 | Benchmark construction | Abstract: "no evaluated defense simultaneously achieves strong utility and strong security" (AppWorld, VitaBench, Terminal-Bench) | — |
| **AgentDyn**: Li, Wen, Shi et al. | v1 2026-02-03; no venue; https://arxiv.org/abs/2602.03117 | Open-ended dynamic benchmark (MIT) | Abstract: "almost all existing defenses are either not secure enough or suffer from significant over-defense" | — |
| **XTHP / Chord**: Li, Cui, Liao, Xing | NDSS (2026 inferred from the PDF path); https://www.ndss-symposium.org/ndss-paper/les-dissonances-cross-tool-harvesting-and-polluting-in-pool-of-tools-empowered-llm-agents/ | Cross-tool harvesting and polluting | Page: 75% of 66 real tools vulnerable | Attack and scanner, not a runtime defense |
| **ADI**: Choi, Kim, Kang et al. | v1 2026-07-06; no venue; https://arxiv.org/abs/2607.05120 | Data injection disguised as trusted data | Abstract: "easily bypasses existing IPI defenses" | — |

## 4. Is the problem already addressed?
1. **Cross-tool propagation is well studied** as an attack: across tools, agents, sessions and memory.
2. **Published system defenses already prevent it on the standard benchmark**: CaMeL, FIDES, PACT, Progent, DRIFT, MASIF and AgentSentry report zero or near-zero ASR on AgentDojo. AgentDojo no longer separates strong defenses, as several notes and the AgentDyn and MetaPI abstracts say.
3. **Where they fail is already documented:**
   - utility on data-dependent or open-ended tasks (CaMeL's planning limit, FIDES's 43–44%, AgentDyn's over-defense, MetaPI);
   - attacks within granted privileges or through permitted argument content (AgentBound's stated non-goal; AgentSentry's plausible values; ADI);
   - label loss across agents (MASIF);
   - adaptive attacks against detectors (The Attacker Moves Second), with information-flow defenses barely tested adaptively.
4. **Benchmarks lag:**
   - none of the public benchmarks labels tool-to-tool propagation chains;
   - none labels legitimate data-dependent flows as authorized;
   - multi-hop propagation through persistent artifacts is covered only by memory benchmarks without per-hop ground truth (`PHASE2_PUBLIC_BENCHMARK_AUDIT.md`).

These remaining openings are crowded. PACT, APPA, DFC, MASIF and AgentDyn are all from 2026, and each targets one of them. Any new contribution would have to beat those specific systems on a benchmark where they demonstrably fail. "Untrusted data reaches a tool call" is not, by itself, a gap.
