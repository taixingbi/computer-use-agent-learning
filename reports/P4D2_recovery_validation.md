# P4-D2 Phase F: recovery validation

**Result: Phase F PASS.** F1–F4 hold. Among 35 verified fault cases:

- 35 were served from a correct state;
- 0 were silently wrong.

The positive control shows that the oracle detects the failure verification prevents. An unverified store restored all 5 corrupted states, and the oracle flagged all 5 as silent wrong outputs. With the controller results (gate E5, [P4D2_controller_ablation.md](P4D2_controller_ablation.md)), this supports **recovery: GO** (protocol §9).

**Run details:**

- **Script:** `experiments/p4d2/faults.py`. Results in `results/p4d2/faults/faults.json`; analysis in `results/p4d2/faults/analysis.json` (`analyze_faults.py`).
- **One engine run,** 08:16–08:21 EST, 2026-12-24, after seed 22 (Amendment 2). AC power; every LM Studio model unloaded; restored and verified afterwards.
- **Damage was injected only into our own state files,** under `results/p4d2/faults/work*`, which were deleted at the end.
- **No guard trip and no co-tenant safety event.** Store-level writes 2.11 GB.

## 1. Design

- **Sessions:** 5 repetitions per case, each on a fresh session. A session is a 512-token prefix plus 4 decoded tokens, persisted as a base; then a 96-token turn plus 4 decoded tokens is written as a COMPACT delta (5.7 MB) at offload. Store: verified, SHA-256 per chunk.
- **Oracle (independent of the file checksums):**
  - At offload, an order-invariant integer fingerprint of every K/V buffer (the sum of raw 16-bit words, per layer) is kept in memory.
  - A full restore is correct only if it reproduces that fingerprint and the token history.
  - A fallback (partial restore or recompute) is correct if it is served from the true token history.
  - A restore accepted with a mismatching fingerprint is a **silent wrong** output.

## 2. Results

| Case | n | Served correctly | Silent wrong | Path taken | Median time to a usable state |
|---|---|---|---|---|---|
| Missing state (all chunks deleted) | 5 | 5 | 0 | recompute 5 | 0.56 s |
| Truncated newest chunk | 5 | 5 | 0 | partial restore 5 (valid base + 100 recomputed tokens) | 0.13 s |
| Corrupted newest chunk (256 byte flips) | 5 | 5 | 0 | partial restore 5 | 0.13 s |
| Corrupted base chunk | 5 | 5 | 0 | recompute 5 (no valid prefix) | 0.57 s |
| Failed restore (injected `OSError` in the loader) | 5 | 5 | 0 | recompute 5 | 0.57 s |
| Pressure arriving during restore (real 2,048 MiB co-tenant at maximum rate) | 5 | 5 | 0 | full restore 5, fingerprint match | 0.05 s |
| Pressure disappearing during offload (real 1,536 MiB co-tenant released after the first victim) | 5 | 5 | 0 | 15 completed offloads, all restored with matching fingerprints | — |
| **Positive control:** corrupted newest chunk, **unverified** store | 5 | 0 | **5** | restored without checking | — |

**Pressure during restore** (5 / 5):
- The frozen D2 detector switched on while the restore was in progress.
- The restored session stayed resident and correct.
- The 3 other resident sessions were shed, and our footprint fell by 117–144 MB.

**Pressure gone during offload** (5 / 5):
- The detector switched off 3.15–3.24 s after the co-tenant began releasing.
- The budget first rose 5.00–5.01 s after the detector switched off, matching COOLDOWN = 5 s.
- There was no early re-admission and no oscillation.

## 3. Gates (protocol §9)

| Gate | Result |
|---|---|
| F1: 0 silent wrong in verified cases | **pass** (0 / 35) |
| F2: 100% of verified cases served correctly | **pass** (35 / 35) |
| F3: positive control shows a silent wrong flagged by the oracle | **pass** (5 / 5) |
| F4: pressure during restore | **pass**: active session resident and correct; others shed; footprint release > 0 |
| F4: pressure gone during offload | **pass**: every completed offload restored with a matching fingerprint; cooldown respected |

## 4. Interpretation

- **Every failure mode is caught by verification, and the fallback is always safe:**
  - **Missing, unreadable or base-corrupted state** costs a full recompute, about 0.56 s for 616 tokens.
  - **Damage to a delta** costs only the tokens after the last valid chunk, 0.13 s. This is where incremental persistence pays during recovery.
- **Without verification,** corruption is served silently every time. The P4-D0 and P4-D1 finding holds again, on a new oracle.
- **The pressure cases show that the controller's own rules hold under real timing:** the session being served is never shed, and the budget never comes back before the cooldown.

## 5. Limitations

- **Single-process failures only.** Not tested: a crash of the engine process itself, power loss, or file-system errors beyond our own files.
- **Only two damage patterns** (256 byte flips, truncation), and the injected rate is not a field error rate.
- **Warm restores,** of files just written.
- **The fingerprint** is a sum of 16-bit words, which is order-invariant. In principle a damage pattern could leave the sum unchanged; random flips are very unlikely to do so. The SHA-256 check in the store is the primary defence.
