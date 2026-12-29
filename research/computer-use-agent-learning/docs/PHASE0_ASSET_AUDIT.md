# Phase 0: asset audit (2026-12-29)

Repository commit at the start: `6b2e123d`. The new study is a directory in this repository, not a new one: it imports code from two existing tracks, and a directory keeps that history.

| Asset | Source commit | Use here |
|---|---|---|
| `research/multi-agent-recovery/mafr/llm.py` | `96a59776` | **Imported.** LM Studio client with a response cache |
| `research/multi-agent-recovery/mafr/world.py` | `b3037b06` | **Imported**: value normalisation only |
| `computer-use/src/computer_use/browser.py` | `629877c9` (source repository `25ec97d1`) | **Imported.** Isolated headless Chrome for the browser check |
| `computer-use/` phase 2 and 3 tasks and reports | `629877c9` | Background. Navigation and lookup tasks, one model; an LLM-kept state raised success 13/30 to 20/30, and success claims became less honest |
| `research/multi-agent-recovery/cav/tasks.py` families | `bdececed` | **Not reused**: their results have been inspected. All 13 families here are new |
| `research/multi-agent-recovery/results` (D39) | `6b2e123d` | Background: a single agent solved 21 of 48 tasks and most failures broke a constraint on its own result. This motivates the study |

Excluded as unrelated: memory and KV-cache work, Papers A and B, LFR, agent security. Personal LLM adaptive-memory code is not used.
