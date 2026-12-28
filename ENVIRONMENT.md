# Environment recipe (reproducing Paper A, P4-D4 → P4-D6)

**Hardware used:** MacBook Air, Apple M5, 24 GB unified memory, fanless, internal SSD, macOS 26.x. Results are specific to this machine. Thermal drift on a fanless laptop is large (+39% service time over 17 min), so keep AC power connected, the lid open, and `caffeinate -i -s` running.

## 1. Analysis only (no device runs)
Everything in Paper A's tables and figures regenerates from committed results:
```
python3.12 -m venv .venv && .venv/bin/pip install -e '.[dev]'   # or: pip install -r requirements.lock
.venv/bin/python -m pytest -q                                     # unit tests
.venv/bin/python experiments/paper_a/build_paper_a.py             # claim table + figures (verifies frozen hashes)
.venv/bin/python experiments/p4d6/analyze6.py --out /tmp/a6.json  # re-run a frozen phase analysis
```

## 2. Device runs (P4-D4 → P4-D6 harnesses)
- **Runtime:** the MLX experiments run in-process in LM Studio's bundled engine Python (backend `app-mlx-generate-mac26-arm64@45`: MLX 0.32.5, mlx-vlm 0.8.3, mlx-lm 0.31.4.dev). Any Python with these exact versions should behave the same. The allocator findings depend on MLX 0.32.5 semantics.
- **Models:**
  - `lmstudio-community/gemma-4-E4B` 4-bit MLX (P4-D0 → P4-D5);
  - `lmstudio-community/Qwen3-VL-8B-Instruct-MLX-4bit` (P4-D6).

  The harnesses take the model directory from `experiments/p4d1/kvdelta.py` / `experiments/p4d6/env6.py`. Adjust these for your install.
- **Safety:** each phase wrapper (`experiments/p4d*/run_p4d*.sh`) refuses to start without AC power. It records a swap reference and a per-phase SSD write ledger, and it stops on the 4 GiB headroom guard, swap growth, pressure or thermal limits. Do not weaken these. Unbounded MLX caches can push the machine into swap.
- **Writes:** P4-D6 wrote 52 GB of SSD data (device level); P4-D5 wrote 15 GB.
- **Commands:** listed per phase in `README.md` ("Reproduce").

## 3. Release snapshot
`.venv/bin/python scripts/release/make_release.py --out <empty dir outside the repo> [--profile paper-a|full]`
- Writes a history-free copy of the tracked files, with absolute home paths and the local login rewritten.
- Re-scans the copy and fails on any leak.
- Records SHA-256 hashes in `RELEASE_MANIFEST.json`.
- The git history of this working repository is **not** for publication: early commits contain a home path in historical evidence files, which are kept unchanged by policy.
