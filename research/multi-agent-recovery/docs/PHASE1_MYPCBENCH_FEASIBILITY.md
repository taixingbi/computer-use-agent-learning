# Phase 1: MyPCBench feasibility (2026-12-28)

**Decision: the official environment was not run. This track uses MyPCBench-*inspired* tasks written for this project. No number in this track is a MyPCBench result.**

Sources: [site](https://mypcbench.com/), [paper](https://arxiv.org/abs/2606.16748), [repository](https://github.com/ljang0/MyPCBench) at `937ec498`, read but not executed.

| Question | Finding |
|---|---|
| Tasks | 184 tasks on 17 web apps, one persona, MIT licence. Counting `apps_involved` in the repository: 56 tasks use 1 app, 73 use 2–3, 34 use 4–6, 21 use 7 or more |
| Environment | 5.1 GB amd64 QEMU image; needs Linux, `/dev/kvm`, about 8 GB RAM per VM |
| This machine | arm64 macOS, 24 GB, no QEMU or Docker installed. Without KVM the guest is software-emulated, which the docs call about 20× slower. An 8 GB VM beside the 6 GB model would break this project's 4 GiB memory-headroom rule |
| Grading | LLM judge only (`gemini-3.1-flash-lite-preview`, API key required). Programmatic checks were retired. Paid APIs are out of scope, and a judge is a poor instrument for exact state restoration |
| Reset and checkpoint | Whole-VM reset between tasks; no mid-task checkpoint found |
| Multi-agent | None in the benchmark or paper |
| Expected model level | The closest size match, Qwen 3.5 9B, solves 2.7% of tasks in the paper. An 8B model would mostly fail for GUI reasons, hiding handoff failures |

**Smoke test: not attempted.** It would have required installing an emulator and a 5 GB image, and running an 8 GB emulated VM while another project's latency-measuring run was active. The booting behaviour on Apple Silicon therefore remains unknown.

**What was kept from MyPCBench:** persona-style tasks spanning several applications, dependencies through application state as well as messages, distractor records, and tasks that both read and write.

**What was changed:** API tools instead of a GUI, 4–7 steps instead of 44–69, deterministic state grading instead of a judge, and a fixed role decomposition. Results therefore speak to coordination and recovery, not to GUI control.

**Related work on the same benchmark:** OS-RecoveryEval (arXiv 2610.27645) already studies detection, localization and repair of 619 natural single-agent failures on all 184 tasks (see `LITERATURE_AUDIT.md`).
