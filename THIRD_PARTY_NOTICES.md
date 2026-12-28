# Third-party notices

The MIT licence in `LICENSE` covers this repository's own code, documentation, reports and generated results. It does **not** cover the third-party material listed below, which keeps its own licence.

Checked 2026-12-25 from installed package metadata, the upstream licence files in the local copies, and `datasets/p3k/scifact_manifest.json`.

## Data redistributed in this repository

| Material | Where | Licence | Notes |
|---|---|---|---|
| LongMemEval (derived question banks and haystack text) | `datasets/longmemeval/`, `datasets/p2*/`, `datasets/p3*/` | MIT, Copyright (c) 2024 Di Wu (upstream `LICENSE`) | The text is kept verbatim, including fictional contact details from the benchmark conversations. The upstream licence notice applies to these files |

## Data used but not redistributed

| Material | How obtained | Licence |
|---|---|---|
| Mooncake FAST'25 traces (conversation, tool-agent) | `scripts/fetch_mooncake_traces.sh`, SHA-256 verified; under the git-ignored `data/` | Apache-2.0 (kvcache-ai/Mooncake) |
| BEIR SciFact (claims, abstracts, qrels) | Hugging Face `BeIR/scifact` at the revisions in `datasets/p3k/scifact_manifest.json`; under `data/` | Claims and annotations: CC BY 4.0. Abstracts: ODC-By 1.0 (allenai/scifact `LICENSE.md`) |

## Models (not redistributed)
- `gemma-4-E4B` 4-bit MLX: Google's Gemma licence terms, per its model card.
- `Qwen3-VL-8B-Instruct-MLX-4bit` (lmstudio-community): Qwen licence, per its model card.
- `nomic-embed-text` (GGUF): per its model card.

Model files are read in place from the LM Studio model directory and are never modified or copied into this repository. Check each model card before redistributing any model-derived artifact.

## Software dependencies (not vendored)

| Package | Version used | Licence |
|---|---|---|
| httpx | 0.29 | BSD-3-Clause |
| pydantic | 2.14 | MIT |
| lancedb | 0.42 | Apache-2.0 |
| pyarrow | 26.0 | Apache-2.0 |
| psutil | 7.2 | BSD-3-Clause |
| PyYAML | 6.0 | MIT |
| tokenizers | 0.23 | Apache-2.0 |
| pandas | 3.1 | BSD-3-Clause |
| matplotlib | 3.11 | Matplotlib licence (PSF-based) |
| faiss-cpu | 1.16 | MIT |
| pypdf | 7.4 | BSD-3-Clause |
| numpy | 2.5 | BSD-3-Clause (and bundled permissive licences) |
| pytest (dev) | 9.2 | MIT |
| MLX (engine runtime) | 0.32.5 | MIT |
| mlx-vlm / mlx-lm (engine runtime) | 0.8.3 / 0.31.4.dev | MIT |
| transformers (engine runtime) | 5.26 | Apache-2.0 |
| LM Studio (application and server) | — | Proprietary. Not redistributed; used as an installed application only |

All dependency licences are permissive and compatible with releasing this repository's own code under MIT.
