# P2-F cross-device evaluation: runbook

All scripts reuse the existing implementations: `scripts/p0_runtime.bench` (E-F0), `scripts/p2c_prefix`
(E-F1), `scripts/p2b_longmemeval.build_msgs` (E-F2 prompts), `runtime/monitor` (guards), and
`runtime/cost_model` (E-F4). Outputs go to `results/p2f/<macbook|macmini>/<ef0..ef3>/`, with cross-device
analysis in `results/p2f/comparison/`.

## Measurement rule (from P2-C §5)

- **TTFT** comes only from `max_tokens=1` requests. The streamed first-chunk time includes an
  output-dependent server holdback.
- **Decode rate** is the median non-zero inter-chunk gap. Client (last − first)/(n − 1) TPOT is biased by the
  ~16-token end-of-stream burst.

## Mac mini prerequisites (need the user; nothing here is automated)

1. **Access.** Either Remote Login (SSH) on the mini with a hostname and username, or Claude Code running on
   the mini. The repository has no remote, so it has to be transferred (for example, a `git bundle` over the
   LAN or AirDrop).
2. **LM Studio.** `brew install --cask lm-studio`, then start the app once and run `lms server start --port 1234`.
   The server binds to localhost; do not enable "serve on local network".
3. **Models.** Install the same artifacts: `lms get` for gemma-4-E4B-it-MLX-4bit and Qwen3-VL-8B-Instruct-MLX-4bit
   (lmstudio-community). Nomic is bundled. The MacBook has LM Studio 0.4.31+1 and MLX engine
   mlx-llm-mac-arm64-apple-metal-nax-advsimd@1.16.0; the mini should run the same versions where its chip allows.
4. **Data.** `data/longmemeval/` (public dataset) and `data/p2f/ef2_frozen.jsonl` (git-ignored) are transferred
   with the repository. `ef2_replay.py` verifies the sha256 in `datasets/p2f/ef2_MANIFEST.json`.
5. **Discovery and identity checks:**
   ```
   python -m adaptive_memory.runtime.device_profile mac_mini --out results/p2f/macmini --hashes
   python experiments/p2f_cross_device/verify_artifacts.py macbook macmini   # must exit 0
   ```
   Then fill `configs/devices/mac_mini.yaml` from the profile; do not assume the chip.

## Run order (each device, Gemma only loaded: `lms load google/gemma-4-e4b -c 32768 --parallel 1 -y`)

```
python experiments/p2f_cross_device/ef0_calibration.py --device <dev> --phase smoke   # then --phase full
python experiments/p2f_cross_device/ef1_prefix.py      --device <dev> --phase smoke   # then --phase full
python experiments/p2f_cross_device/ef2_replay.py      --device <dev> --limit 3 --tag smoke   # then without
python experiments/p2f_cross_device/ef3_sustained.py   --device <dev> --phase smoke   # 10 min, then --phase full
python experiments/p2f_cross_device/analyze.py
python experiments/p2f_cross_device/ef4_costmodel.py
```

Every runner writes a preflight file. It refuses to start unless exactly one LLM is loaded, memory pressure
is normal (level 1) and the power guard passes. Safety aborts leave their raw files in place.

`ef2_freeze.py` runs once, on the MacBook, and has already run. It refuses to overwrite.
