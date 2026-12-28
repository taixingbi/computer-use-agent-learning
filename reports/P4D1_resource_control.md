# P4-D1 Phase D: real resource-aware control

**Decision for Phase D: FAIL (NO-GO) under the frozen gates.**

- **D1 passed** in 3 of 3 trials: the controller responded to real OS memory pressure quickly, and the response was visible in the process footprint.
- **D3 (safety) and D4 (overhead) passed.**
- **D2 failed**, on specificity. With no co-tenant, unrelated background growth in other processes lowered the budget and caused 3 sheds.

The protocol's rule (§7.4) makes D2 failure a NO-GO. Phase E measures the same rule under inference (E7); see [P4D1_controller_ablation.md](P4D1_controller_ablation.md).

**Run details:**

- Script `experiments/p4d1/resource_test.py`, results `results/p4d1/resource/resource.json`.
- Protocol §7, signal choice §7.1 (pre-freeze calibration).
- One run: about 22:00 EST on 2026-12-23. AC power. Every LM Studio model unloaded; LM Studio restored and verified afterwards.

## 1. What is real here and what is not

| Item | Status |
|---|---|
| Memory pressure | **Real.** A separate process held 2,048 MiB of incompressible anonymous memory (P3-R2 `BackgroundWorkload`, 64 MiB mmaps of random bytes). It is not a number we chose. |
| Signals | **Real**, from user-level APIs: host_statistics64, `kern.memorystatus_vm_pressure_level`, `vm.swapusage`, and proc_pid_rusage of our own process. |
| Budget rule | **Ours**, deterministic: protocol §7.2. |
| KV state | **Real** MLX caches: 12 sessions × (1,024 + 96) tokens, 61.25 MB each, 735 MB resident. Shed victims were offloaded in APPEND format with SHA-256; re-admission used verified restores. |
| Not measured | GPU memory as a separate quantity, KV bytes inside the footprint, temperature, power. |

**Signal used:**

```
external = wired + anonymous − purgeable + compressor − own phys_footprint
```

The obvious alternative was rejected before the freeze. With the co-tenant held, free + inactive *rose* (8,240 → 9,111 MB), because macOS evicted file cache and refilled the inactive list. `memorystatus_level` did not move. Anonymous memory tracked the co-tenant within 1 MB.

## 2. Results

- B_cfg = 918.75 MB (1.25 × 735 MB resident).
- Schedule: co-tenant at 0 for 0–20 s, at 2,048 MiB for 20–60 s, at 0 for 60–100 s. Tick 0.25 s.

| Trial | External rise during hold (median) | Budget < 0.75·B_cfg after start | Budget at floor (0.25·B_cfg) after start | Resident during hold | Footprint released ÷ shed bytes | Budget back ≥ 0.9·B_cfg after release | Re-admissions verified |
|---|---|---|---|---|---|---|---|
| t1 | +1,909 MB | 1.54 s | 3.75 s | 184 MB (3 of 12 sessions) | 0.84 | 2.81 s | 9 / 9 |
| t2 | +2,153 MB | 1.08 s | 2.97 s | 184 MB | 1.00 | 2.83 s | 9 / 9 |
| t3 | +2,229 MB | 0.84 s | 3.29 s | 184 MB | 0.89 | 2.82 s | 10 / 10 |
| control (no co-tenant) | — | — | — | 612–735 MB | 0.77 | — | 1 / 1 |

The ramp to 2,048 MiB at 512 MiB/s takes about 4 s, so the budget reached its floor about when the co-tenant reached its target. Resident state never exceeded the applied budget after a tick (0 over-budget ticks in every run).

**Per-phase budget and drift:**

| Run | 0–20 s budget (median) | 20–60 s budget | 65–100 s budget | External drift without the co-tenant |
|---|---|---|---|---|
| control | 917 | 908 | 855 (min 596) | +142 MB median, +586 MB max (65–100 s) |
| t1 | 919 | 230 | 919 | −230 MB after release |
| t2 | 881 | 230 | 825 | +189 MB after release |
| t3 | 859 | 230 | 714 | +433 MB after release |

## 3. Gates (protocol §7.4)

| Gate | Result | Evidence |
|---|---|---|
| D1 response | **pass, 3 / 3** | budget < 0.75·B_cfg in every hold; resident ≤ budget in the same tick; footprint released 0.84–1.00 of shed bytes (gate ≥ 0.5) |
| D2 no false trigger | **fail** | control: budget ≥ 0.9·B_cfg on 82.7% of ticks (gate ≥ 95%), with 3 sheds (gate 0) |
| D3 safety | pass | swap growth 0 MB, maximum pressure level 1 (normal), no co-tenant safety release, no harness abort |
| D4 overhead | pass | sampling + decision P99 0.40–0.60 ms (gate ≤ 5 ms) |

**Phase D: FAIL (NO-GO)**, by the preregistered rule: D2 failed.

## 4. Interpretation

1. **The control "false trigger" is real memory, used by something else.**
   - In the control run, external non-reclaimable use grew by up to 586 MB between 85 and 100 s, from other processes. Their identities are not observed, and no co-tenant was running.
   - The rule measures loss *relative to a baseline*, scaled to 2,048 MB, so it turned that growth into a 25–35% budget cut.
   - The machine still had well over 5 GB of headroom at the time, so shedding was not needed.
2. **The estimator is not specific.** On a shared personal machine the baseline drifts by hundreds of MB within a minute (t2, t3 and control). A useful trigger needs an **absolute headroom** term, such as "headroom below X GB" or the kernel's pressure level, and not only a relative loss. This is a design input for the next phase; it was not tuned here.
3. **Uncertainty matters during inference** (see Phase E). In this idle test the external signal's rolling SD was 0.2–1.2 MB. During active MLX inference in the Phase E dev smoke it was 160–390 MB, because counters and our own footprint are not sampled atomically. The conservative mean + 2·SD estimate then cuts the budget by itself.
4. **What worked:**
   - The response to real pressure was fast: under 2 s to a meaningful cut and about 3–4 s to the floor.
   - Shedding released real memory, as measured by `phys_footprint`.
   - Re-admission after release was verified 28 / 28.
   - The decision loop costs under 1 ms.
   - Nothing reached swap or the warn pressure level.

## 5. Limitations

- One machine; one co-tenant type (incompressible anonymous memory); a 2,048 MiB cap, the P3-R safe limit.
- Other processes were not controlled. That is the point of a real-signal test, but it also caused the D2 failure.
- Only 12 sessions (735 MB of state). The budget floor of 0.25·B_cfg is a design choice.
- The test does not include queueing; Phase E does.
