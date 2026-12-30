# Benchmark compatibility on this machine (2026-12-29)

Machine: arm64 macOS, 24 GB, no paid APIs, no cloud. **No official benchmark was run, so this study contains no official benchmark result.** Details and sources: `LITERATURE_BENCHMARKS.md`.

| Benchmark | Can it run here? | Checked how |
|---|---|---|
| MyPCBench | No. x86-64 virtual machine that needs `/dev/kvm`, 8 GB each; graded by a paid LLM judge | Official paper and README; no QEMU installed here |
| OS-RecoveryEval | No. Same environment | Paper; I could not find its repository |
| iOSWorld | Closest fit: runs natively on macOS with Xcode. **Not run**: Xcode 27.3 is installed, but the iOS Simulator component is missing (`simctl` fails), which needs an administrator setup and a large download. The default judge is paid but can be replaced | `simctl` run here; paper and README |
| OSWorld | Possible in principle through VMware Fusion with an ARM guest; not attempted (new software, tight memory next to an 8B model) | Official documentation |
| OSWorld 2.0, WebArena | Docker-based; arm64 not verified by this study | Documentation |

**What was used instead:** a new simulated desktop with nine applications (`cual/env.py`), used through typed tools, and the same applications as web pages in a real isolated Chrome (`cual/gui.py`).

**What was taken from MyPCBench:** one user with one set of applications, tasks that cross them, distractor records, and tasks that both read and write.

**What differs:** typed tools instead of screenshots in the main experiment, 2-15 calls instead of up to 100 turns, and grading by code instead of a judge. The results therefore speak about finding, deciding and acting on information. They say nothing about reading screenshots, and little about very long tasks.

**To run iOSWorld later (needs the user):** install the iOS Simulator runtime from Xcode's settings, then replace its judge with checks on application state where possible.

**Checked again 2026-12-30:** unchanged. MyPCBench at `937ec498` still needs Linux with `/dev/kvm`; the `docker` command now exists here, but that does not provide KVM on this machine. Its default judge is still a paid model. `simctl` still fails, so iOSWorld cannot run. The task list was read to choose types of request for the follow-up study; no official task was run.

**Corrected 2026-12-30 (D43): MyPCBench does run on this Mac.** The two entries above are wrong about KVM: it makes the virtual machine fast but is not required. The official image runs with QEMU's software emulation. The paid default judge is still a limit. Details: `OFFICIAL_MYPCBENCH.md`.
