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

After a return to the snapshot the VM's clock is behind at first and catches up during a run. Take a new snapshot every day, because the seeded dates are moved only at boot.

## 5. Local models and the official interface

- **Input:** one 1280x800 screenshot per step. With the agent's own resizing that is 1,000 tokens on Qwen3-VL.
- **Output:** one XML tool call per step (`computer_use` or `bash`), coordinates on a 0-1000 grid. This is Qwen3.5's format; Qwen3-VL and Gemma are not models the authors tested.
- **Context:** about 3,400 tokens for the first step, 7,700 with 5 screenshots, 24,000 with the default 20 (estimated). The 8,192 tokens used in our earlier studies hold only about 4 screenshots plus an answer. Both models support far more; memory is the limit.
- **Format result:** the clicks land correctly, but **Qwen3-VL-8B does not fit the official format**. It writes `click` instead of `left_click`, and it leaves out `text` and `keys`, so nothing is typed. The official parser drops such calls without telling the model, which then repeats them. The authors' agent is made for Qwen3.5; Qwen3-VL was trained on JSON tool calls. With the same prompt in JSON (`TOOLFMT=json` in `official/alias_run.py`) the arguments are there. This says nothing about the model's ability to plan or decide.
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

A fourth trap, about time: the Qwen agent pastes text through `xclip`, which keeps the control API's output pipe open. Every typed text then blocks for 120 s, although it arrives. The cause lies in the image and the agent, not in emulation; whether it also happens on a KVM host was not tested.

## 7. Runs on official tasks

Tasks, applications and data are official. **None of these is an official score:** the paper judge was not used, the step cap was lower (25-30 instead of 100), and the host differs (section 4). The five cross-application tasks were fixed before any run; there was time for three.

Qwen3-VL-8B, 4 bits, LM Studio, context 16,384, temperature 0, 8 screenshots and 2,048 output tokens at most.

| Agent configuration | Task | Steps | What happened | Task done? |
|---|---|---|---|---|
| **Official agent, unmodified** | `cua_only-f001` (check in, boarding pass) | 29 | Every step asked for `click`, which the official parser drops; the VM received no action | No |
| XML + action names | `situated_action-f012` (Zelle Pam $100) | 8 | Reached the search field, then "typed" without a text 5 times, 120 s each | No |
| XML + action names + typing fix | `retrieval-f009` (New York hotel and flight codes) | 21 | The last 15 steps: typing without a text and a key press without a key | No |
| **JSON tool calls** | `situated_action-f012` | 10 | Found Pam in the chat, then **sent her a message "I owe you a hundred bucks" and reported success**. Never opened the bank; no transfer in its database | No |
| JSON, repeated | `situated_action-f012` | 8 | Same wrong action and same false report; first 4 steps identical, then different wording | No |
| **JSON tool calls** | `retrieval-f009` | 21 | Opened a restaurant email, then switched "Show details / Hide details" 16 times | No |
| **JSON tool calls** | `situated_action-f007` (book a table, add to calendar) | 19 | Clicked the date field 17 times; Firefox opens no picker there. No reservation | No |

Outcomes were read from the screenshots, the action log and the application databases (`official/statediff.py`), not from a model judge.

**What this shows:** official tasks run from reset to a gradable result on this Mac, and the outcome of the one repeated task was the same twice. **What it does not show:** a success rate. Three tasks, one model, short runs and a changed tool format are far too few. As leads only: two of three runs with a working format ended in repeated actions, as in D42, and one stopped after doing a different thing than asked.

**Local judge (not official):** the official judge code with Qwen3-VL-8B and the last 8 screenshots graded all seven runs twice (29 rubric items per pass, no judge errors, about 1-3 minutes per run).

| Runs | Pass 1 | Pass 2 |
|---|---|---|
| `situated_action-f012`, JSON, both runs | 44%, 44% | 44%, 44% |
| The other five | 0% | 0% |

- **Stability:** none of the 29 verdicts changed between the passes. This is a weak test: 25 of the 29 items are plain failures.
- **Correctness:** checked by Claude against the outcomes recorded above, not by a human. The 25 failed items agree with them. Of the 4 passed items, 2 are wrong: in both runs the judge accepted the chat message as the memo of a transfer that never happened, and it repeated this in the second pass. The other 2 are debatable: Pam was found in the contacts, but no transfer followed. So the 44% should be 22% at most.
- **Use:** debugging only. The judge is also the agent's own model, there was no successful run to test it on, and a stable error is still an error. Verdicts: `results/official/local_judge/pass1` and `pass2`.

**Gemma 4 E4B** did not run on tasks. It was asked for the next step in five recorded states. Format: 4 of 5 usable; the first reply in XML used wrong tags and would be dropped. The only click it gave missed the target by one row and would have opened another chat; Qwen's click in the same state was right. Too few to judge, but clicking must be checked before Gemma is used.

## 8. Requirements for a larger evaluation

| | This Mac, as set up here | Linux with KVM |
|---|---|---|
| Hardware | 24 GB memory shared by VM (8 GB) and model (about 7 GB); nothing else heavy at the same time | per VM: 4 virtual CPUs, 8 GB memory, about 15 GB disk (official); the model on another machine or a GPU |
| Time per step | 20-30 s (10 s of it waiting for pages) | not measured |
| One task at 25 steps | 8-10 minutes | |
| All 184 tasks at 25 steps | about 26-31 hours | |
| All 184 tasks at the official 100 steps | up to about 4-6 days | |
| Judge | official: paid API, 1,129 calls with images. Local: free, not validated | same |

A sample of 30 tasks at 25 steps takes about 5 hours on this Mac, one evening per model.

## 9. Decision

**CONDITIONAL GO** for a small official evaluation; D41 and D42 stand.

| Criterion for GO | Met? |
|---|---|
| At least one official task completes end to end | Yes: reset, agent, trajectory, bundle; graded only by a local judge |
| Execution and grading reproducible | Execution: yes on one repeated task (same outcome). Official grading: **not tested**, it needs a paid API |
| A larger evaluation is feasible | About 30 tasks per evening. All 184 at the official step cap: not on this Mac |

Conditions, both solvable: (1) an approved budget for the paper judge, or a local judge checked against human labels; (2) a model that fits the official agent, or an adapter reported as such.

This is a statement about infrastructure. It is not evidence for or against a trainable gap, and no training is proposed.

## 10. Reproduce

```bash
brew install qemu                                   # 11.2.0 used here
git clone https://github.com/ljang0/MyPCBench && git -C MyPCBench checkout 937ec498
python3.12 -m venv mpb && mpb/bin/pip install openai requests pillow httpx
mkdir -p ~/.cache/mypcbench-vm                      # put in it:
#  mypcbench.qcow2   michael_scott.qcow2 from the dataset revision in section 1; check its sha256
#  OVMF_CODE.fd, OVMF_VARS.fd   the _4M files of Ubuntu's package ovmf_2024.02-2_all.deb
cd research/computer-use-agent-learning/official
./boot.sh prepare                                   # once: longer service limits, about 1 minute
./boot.sh start                                     # wait about 10 minutes, until port 43000 answers /health
./boot.sh ssh 'systemctl list-units "mypcbench*" --all --state=failed,activating'   # must be empty
#  reload the three browser tabs, then:
./boot.sh save
export MPB=/path/to/MyPCBench PY=/path/to/mpb/bin/python
./run.sh dummy dummy $MPB/tasks/smoke_one/one.json 4 out/dummy          # no model needed
$PY pick.py $MPB tasks                                                  # the five fixed tasks
TOOLFMT=json RUNNER=$PWD/alias_run.py SLEEP=8 STEPS=25 LIMIT=500 \
  ./batch.sh qwen/qwen3-vl-8b out/json tasks/situated_action-f012.json  # LM Studio, context 16384
$PY statediff.py BASE.tgz out/json/situated_action-f012                 # what changed in the applications
./judge_local.sh qwen/qwen3-vl-8b out/json                              # local judge, not official
./boot.sh stop
```

`BASE.tgz` is `/data` of the clean snapshot: `./boot.sh ssh 'tar czf - -C / data --exclude=data/worlds --exclude=data/vms' > BASE.tgz`. The stub test without a VM is in `stub.py`.

## 11. Deviations and incomplete work

- The stop was moved from 17:33 to 19:00 with the user's approval, so that another project's timing measurements were not disturbed.
- QEMU and the 5.1 GB image were installed with the user's approval. Homebrew also upgraded shared libraries; it finished later than announced to the other project (after 14:00).
- Three batches were stopped and restarted after a fault in this setup or the interface was found: 3 s settle time (pages still loading), 120 s typing delay, XML format. Their finished tasks are in the table. The 3 s batch was stopped after 2 steps and has no entry. In the third, `situated_action-f012` was started but not finished.
- The second local judging pass was stopped at 18:37 for lack of time and done after the study, 20:15-20:34 the same evening, together with two passes over the four runs not judged before.
- Not run: two of the five fixed tasks (`contradiction-f011`, `aggregation-f004`), the paper judge, Gemma on official tasks, the official 100-step cap, any repeat with sampling.
