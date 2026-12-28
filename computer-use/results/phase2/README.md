# Phase 2 raw results

All runs: qwen/qwen3-vl-8b (LM Studio), local fixture site only. Typed text is redacted to its length. No screenshots or browser profiles are included.

| file | content |
|---|---|
| `w2_replay.json` | 2A deterministic replay of the 9 Phase 1 W2 runs (180/180 steps reproduced) |
| `probe_v2_run0.json` | 2A decision probes and counterfactual notes |
| `dev_pilot{1,2,3}.jsonl` (+ `.meta.json`) | development pilots (dev split only; used for fixes) |
| `heldout.jsonl` (+ `.meta.json`) | held-out evaluation: 15 tasks × B0–B3 × ports 41731/52469 (120 runs) |
| `heldout_C_only.jsonl` | held-out C_only ablation (30 runs, same ports) |
| `heldout_summary.{md,json}` | summary, pre-registered checker |
| `heldout_summary_rescored.{md,json}`, `heldout_with_C_only_rescored.{md,json}` | summaries after the NOT_FOUND regex fix (`--rescore`) |
| `regress_bench_det.json` | Phase 1 deterministic bench (B0 path), 5 trials |
| `regress_bench_llm_B3.json`, `regress_bench_llm_B0_*.json` | Phase 1 LLM bench conditions under `--orch B3` and B0 |

Inspect with `python -m computer_use.phase2.traceview <file.jsonl>` and `python -m computer_use.phase2.summarize <files> [--rescore]`.
