# Paper A v0.3: reproducibility checklist

| Item | Status | Where |
|---|---|---|
| Hardware described | Yes: Apple M5, 24 GB unified memory, fanless, internal SSD; AC power; thermal handling | Manuscript §2; `ENVIRONMENT.md` |
| Software versions | MLX 0.32.5, mlx-lm/mlx-vlm (mlx-vlm 0.8.3); analysis in Python 3.12 + numpy (pinned) | `ENVIRONMENT.md`, `requirements.lock` |
| Models identified | gemma-4-E4B 4-bit MLX; Qwen3-VL-8B-Instruct MLX 4-bit (model parameters recorded) | `ENVIRONMENT.md`; `results/p4d6/model_params.json` |
| Protocols before data | Yes (internal): committed protocols with gates, amendments dated relative to data | `docs/P4D0_PROTOCOL.md` … `docs/P4D6_PROTOCOL.md` |
| Frozen analysis code | SHA-256 per module in freeze records (S2–S6); S0–S1 frozen by commit | `results/p4d2…p4d6/frozen.json` |
| Seeds | Listed per study in the protocols | Protocols |
| Raw data | Committed | `results/p4d0` … `results/p4d6` |
| Public data | Mooncake multi-turn traces (S0) via a fetch script | `scripts/fetch_mooncake_traces.sh` |
| Synthetic content | All other workload content and co-tenants | Protocols |
| Regenerating tables and figures | `.venv/bin/python experiments/paper_a/build_paper_a.py`, CPU-only; verifies 42 frozen hashes; regenerated 2026-12-26 | `reports/paper_a/CLAIMS_TABLE.md`, `results/paper_a/claims.json`, `reports/figures/paper_a/` |
| Automated test | `tests/unit/test_paper_a_build.py` (claims regenerate identically; 0 hash mismatches) | — |
| Statistics described | Paired block bootstrap (S4: 30 s blocks, 2,000 resamples, seed 4242; each protocol states its own settings); cluster bootstrap for S1; Wilson bounds | Manuscript §2; protocols |
| Negative results reported | All gates, as coded | Manuscript Table 1, §4 |
| Safety events disclosed | 3 swap events, 2 instrument defects, 2 budget overruns | Manuscript §5 |
| Device re-runs | Need identical hardware, AC power, guards and an SSD write budget; not part of the artifact check | Manuscript, Artifact section |
| Release snapshot | `scripts/release/make_release.py --profile paper-a` builds a scrubbed, history-free copy and fails on any leak (dry run 0 leaks) | — |
| Licence | MIT for own code; third-party notices in `THIRD_PARTY_NOTICES.md`. **The copyright holder in `LICENSE` is a project-lead decision** | `LICENSE` |
| Known caveat | Qwen cross-process restore needs explicit position ids in mlx-vlm 0.8.3; audited, and no result affected | `docs/PAPER_A_RESTORE_POSITION_AUDIT.md` |
