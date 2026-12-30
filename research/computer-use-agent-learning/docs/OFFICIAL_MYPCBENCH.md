# Official MyPCBench: integration and feasibility (2026-12-30)

Four-hour study, no training, no paid API, no new synthetic tasks. The earlier decisions D41 and D42 are unchanged.

## 1. What the benchmark is

| | |
|---|---|
| Code | <https://github.com/ljang0/MyPCBench>, commit `937ec49882508223c7ea3f79ead3330c6810feb1` (2026-08-21) |
| Paper | arXiv 2606.16748, Jang, Jang, Koh, Salakhutdinov (2026) |
| License | MIT. The Qwen agent comes from OSWorld (Apache-2.0), the judge from Odysseys (CC-BY-4.0). Nothing from the repository is copied here |
| VM image | Hugging Face dataset `ljang0/mypcbench-qemu-baseline`, revision `9ec6689b7bf34f660d41b8d5aee3d76fcedfe898`, `michael_scott.qcow2`, 5.1 GB, sha256 `b485f047...cf931d`. Matches the publisher's LFS hash. The `SHA256SUMS` file next to it is stale (August build) and does not match |
| Tasks | 184 tasks, 1,129 rubric items; 128 tasks use two or more applications. The official validator passes here |

Parts, and where each one runs:

1. **VM** (x86-64): Ubuntu 24.04, GNOME, 17 web applications with seeded data, LibreOffice, and a control API on port 5000 for screenshots and commands.
2. **Runner** (host, Python): resets the VM, asks the agent for an action, executes it, saves a screenshot per step.
3. **Agent** (host): Claude, OpenAI or Qwen. The Qwen agent talks to any OpenAI-compatible server.
4. **Judge** (host, afterwards): one model call per rubric item, with the action history and up to 200 screenshots. Paper setting: Gemini 3.1 Flash Lite Preview, a paid API. No task has a check by code.

## 2. Correction to the earlier compatibility finding

`BENCHMARK_COMPATIBILITY.md` said MyPCBench cannot run here because it needs `/dev/kvm`. **That was too strong.** The official guide says software emulation works, about 20 times slower, "fine for a single smoke, not for a full run", and the runner falls back to it by itself. KVM is a speed requirement, not a hard one.

The Docker route is still closed: the runner always passes `--device /dev/kvm`, and Docker Desktop here has 7.7 GB for a VM that needs 8 GB.

## 3. Compatibility matrix

| Component | This Mac (M5, 24 GB) | How it was checked |
|---|---|---|
| Task definitions and validator | Works | Run: 184 tasks, all valid |
| Runner, bundle builder | Works, unmodified | Run against a stub VM API |
| Qwen agent (`qwen_cuabash`) | Works, unmodified | Run against a stub model endpoint |
| Judge, full trajectory | Works, unmodified, with any OpenAI-compatible model | Run against a stub model endpoint |
| Image download | Works | Hash verified |
| VM definition (UEFI, disk, network) | Accepted by QEMU 11.2 | Built paused, no guest code run |
| **Full VM boot** | **Works, without KVM.** All 17 applications, the desktop and the control API; needs longer service time limits (section 4) | Run |
| Official no-model sanity check (`dummy`) | Passes in 42 s on a booted VM | Run: login and data check of all 17 applications, screenshot, grading bundle |
| Runner starting the VM itself | Not usable as is: ports 5000 and 3001 are taken on this Mac, `-cpu qemu64` is minimal. `official/boot.sh` starts the VM and the runner attaches in its own reuse mode | Code read |
| Docker backend | Does not work (no `/dev/kvm`) | Code read |
| Paper judge | Blocked: paid API | Code read |

## 4. Running the official VM without KVM

`official/boot.sh` starts the unmodified image with QEMU's software emulation (4 virtual CPUs, 8 GB).

| Step | Time measured here |
|---|---|
| Desktop visible | about 2.5 minutes |
| Seeded dates shifted to today (3,228,925 rows, 42 databases) | about 6 minutes |
| All applications and the control API ready | about 10 minutes after start |
| Snapshot of the ready VM | 3 s |
| Return to the clean snapshot before each task | seconds, instead of a 10-minute boot |
| One application page, server response | about 0.7 s |

**A trap that a health check does not catch.** The service that moves all seeded dates to today has a limit of 120 s. Under emulation it needs about 6 minutes, so systemd kills it, the other services start anyway, and the VM looks healthy with partly shifted data. Date-dependent tasks would then be graded against wrong data. `boot.sh prepare` adds a layer over the image that only raises the time limits of the 28 benchmark services; `run.sh` refuses to start if any benchmark service failed.

**Differences from the official setup,** all on the host side: software emulation instead of KVM, QEMU's `max` CPU instead of the host CPU, longer service limits, browser tabs reloaded once before the snapshot (they had opened before the applications were up), return to a snapshot instead of a reboot between tasks, and 10 s instead of 1 s between an action and its screenshot, because pages load more slowly. Tasks, applications, data, runner and judge code are unmodified.

After a return to the snapshot the VM's clock is behind real time by the age of the snapshot. Take a new snapshot every day.

## 5. Local models and the official interface

- **Input:** one 1280x800 screenshot per step. With the agent's own resizing that is 1,000 tokens on Qwen3-VL.
- **Output:** one XML tool call per step (`computer_use` or `bash`), coordinates on a 0-1000 grid. This is Qwen3.5's format; Qwen3-VL and Gemma are not models the authors tested.
- **Context:** about 3,400 tokens for the first step, 7,700 with 5 screenshots, 24,000 with the default 20 (estimated). The 8,192 tokens used in our earlier studies hold only about 4 screenshots plus an answer. Both models support far more; memory is the limit.
- **Default settings that do not fit here:** 32,768 output tokens and 20 screenshots. Both can be changed by environment variables (`MYPCBENCH_QWEN_MAX_TOKENS`, `MYPCBENCH_QWEN_IMAGE_MAX`, `MYPCBENCH_QWEN_FOLD_SIZE`); every change must be reported.
- **Reasoning:** the agent sends `enable_thinking`. Qwen3-VL-8B has no such switch in LM Studio (D42). Gemma would need `reasoning_effort`, which the agent does not send.
- **Decoding:** temperature 0 with presence penalty 1.5. The penalty may reduce the repetition loops seen in D42; not tested.
- **Published reference:** Qwen 3.5 9B completes 6.5% of the tasks perfectly, 24.1% of rubric items. An older 8B model at 4 bits should be expected to score near zero, so perfect-task rate would hardly separate small models; rubric rate might.

**A local judge** is technically possible: set `MYPCBENCH_RUBRIC_JUDGE_MODEL` and `OPENAI_BASE_URL`. Its scores are not official and must be labelled as local. A 30-step run needs about 30,000 image tokens for each rubric item, and a model judging its own runs is not independent. It would have to be compared with human labels first.

## 6. Three ways to get a wrong number without noticing

Found by running the official code against stubs:

1. **Judge errors count as failures.** With the judge unreachable, the grader prints `judged score=0.00`; each rubric item silently holds "Connection error". A local judge that overflows its context would look like an agent that fails everything. Always read `osworld_full_traj_result.json` for "Error judging".
2. **`result.txt` = 1.0 does not mean the agent ran.** An agent that crashed on its first model call was still marked complete. Look for `PREDICT_CRASH` in `traj.jsonl`.
3. **The judge can change by itself.** Without a Gemini key, but with an Anthropic or OpenAI key set, the grader uses a different judge and a different method (per step). It prints a warning only.

Also: the runner copies `OPENAI_API_KEY` into the VM for chat replies by simulated people. `official/env.sh` removes real keys, so those replies are off.
