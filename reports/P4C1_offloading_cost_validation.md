# P4-C1 KV-offloading cost validation

**Decision (protocol §9.4): GO, with a stated device-cache caveat.**
- **Measured:** every cost, with 5 repetitions at each of 2K, 4K and 8K.
- **Correctness:** restored outputs were identical to recomputed outputs in 15 of 15 repetitions (16 greedy tokens; max |Δlogit| = 0.0).
- **Cold reads:** every cold read was verified cold for the OS page cache (`mincore`: 0 resident pages immediately before the read, 30 of 30 reads).
- **Break-even:** computed from measured costs.

**Caveat:** reads of a file written milliseconds earlier are partly served by the storage controller's cache, which the OS cannot see. A supplementary test bounds that effect (§3).

**Setup:**
- **Isolation:** all LM Studio models unloaded and nothing else generating.
- **Environment:** the installed MLX engine's own Python (mlx 0.32.5), used read-only, with Gemma 4 E4B 4-bit. There is no runtime fork, and every file was ours, under `results/p4c1/offload`, and removed afterwards.
- **Code:** `experiments/p4c1/offload_cost.py`, `experiments/p4c1/ssd_aging.py`, `experiments/p4c1/run_offload.sh`.
- **Results:** `results/p4c1/offload/cost.json`, `ssd_aging.json`.
- **Timing and restore:** 2026-12-23 00:20–00:31; LM Studio restored and verified.

## 1. What is measured (and what is not)

**Measured:** the KV cache state of a prefix (every layer's keys and values, as the model's own cache objects hold them):
- exported with `mx.save_safetensors`;
- written to the internal SSD;
- dropped from memory;
- read back and rebuilt with `from_state`;
- then used for the suffix and 16 greedy tokens, compared with a cache recomputed from scratch.

**Not counted as offloading:** prompt text, OS swap, and the LM Studio engine's own disk store. The store's behaviour comes from source and logs (P4-C audit).

## 2. Results (medians of 5 repetitions)

| | 2K | 4K | 8K |
|---|---|---|---|
| KV state in memory (= reclaimed on drop) | 112 MiB | 164 MiB | 228 MiB |
| File size | 117 MB | 172 MB | 239 MB |
| Serialize + write (`save_safetensors`) | 15.3 ms | 20.4 ms | 27.3 ms |
| `fsync` | 0.37 ms | 0.36 ms | 0.36 ms |
| Warm read (pages resident) | 13 ms | 12 ms | 15 ms |
| Cold raw read, F_NOCACHE (OS-cold verified) | 10.6 ms | 16.1 ms | 20.6 ms |
| **Cold restore** (`mx.load` + `from_state` + eval, OS-cold verified) | **13.9 ms** | **17.8 ms** | **21.8 ms** |
| Warm repeated restore (5×, same file), mean (CV) | 4.7 ms (0.05) | 7.5 ms (0.03) | 8.9 ms (0.04) |
| Suffix (128 tokens) on the restored cache | 0.13 s | 0.15 s | 0.18 s |
| Recompute, standalone prefill (CV) | 1.94 s (0.01) | 4.41 s (0.03) | 11.2 s (0.10) |
| Recompute, LM Studio (P4-C1 eval: cold minus cached first token) | n/a | 1.83 s | 3.89 s |
| Restore speedup vs standalone recompute | 140× | 248× | 516× |
| 16 KiB random F_NOCACHE reads (cold file): P50 / P95 | 0.08 / 0.53 ms | 0.09 / 0.12 ms | 0.09 / 0.12 ms |

**Page-cache behaviour, measured with `mincore`:**
- The file is 100% resident after `save_safetensors`, and after a warm read.
- An F_NOCACHE read **still leaves 98% of the pages resident**. F_NOCACHE does not keep data out of the cache on this macOS version.
- `msync(MS_INVALIDATE)` on our own fsynced file dropped residency to 0% every time. No root, no system-wide flush.

**Correction to P4-C.** The P4-C proof of concept reported a "cold" restore of 32–41 ms using F_NOCACHE. By this check, its `mx.load` step read pages the earlier F_NOCACHE read had left resident. The P4-C restore figures are therefore not verified cold. The P4-C conclusion (restore ≪ recompute) still holds.

## 3. Device-level cache: supplementary bounds

`ssd_aging.py` uses random-byte files of the same sizes. It is supplementary: outside the frozen §12 procedure, and it does not change the decision rule.

| Measurement (8K-size file, 239 MB) | Median of 3 |
|---|---|
| Write + `fsync` | 19 ms |
| Write + **F_FULLFSYNC** (flushes the drive's write cache; durable) | **120 ms** (4K: 86 ms; 2K: 59 ms) |
| OS-cold read right after a flushed write | 35 ms (6.9 GB/s) |
| OS-cold read after 2 GB of other flushed writes and a 60 s wait ("aged") | **48 ms (5.0 GB/s)** |
| §12 cold read (written with `fsync` only, read about 20 ms later) | 21 ms (11.6 GB/s) |

**Interpretation.**
- **What macOS `fsync` does:** it does not flush the drive cache. A §12 read issued milliseconds after an `fsync`-only write is partly served from the storage controller's cache, and its 11.6 GB/s is above what an aged read achieves.
- **Bounds for a cold 8K KV restore:** about **22 ms** (recently written) to about **50 ms** (aged: 48 ms read plus about 2 ms deserialization).
- **Write cost:** about **28 ms**, not durable, to about **120 ms**, durable.
- **What this cannot rule out:** without root, NAND-level reads after longer ageing can't be excluded from being slower still. The aged figure is the slowest seen, not a proven worst case.

## 4. Break-even reuse probability

OFFLOAD beats EVICT when **p × (t_recompute − t_restore) > t_write**. Assumptions:
- SSD occupancy and wear are not priced (μ = 0).
- Recompute is LM Studio's measured cold-prefill cost, not the slower standalone prefill.
- One reuse at most.

| Prefix | Optimistic (fsync write, recent restore) | **Conservative (F_FULLFSYNC write, aged restore)** |
|---|---|---|
| 4K | 0.021 / (1.83 − 0.018) = **1.1%** | 0.086 / (1.83 − 0.036) = **4.8%** |
| 8K | 0.028 / (3.89 − 0.022) = **0.7%** | 0.120 / (3.89 − 0.050) = **3.1%** |
| 2K (recompute from P4-B: about 0.82 s) | about 1.9% | about 7.5% |

With the standalone prefill as recompute, the conservative break-even is 1.1–3.1%.

**Conclusion.** On this device, offloading a reusable prefix pays if it has more than a few percent chance of being reused. Restore is 1–2% of recompute even under conservative assumptions. The engine's own store already exploits this within its 1.75 GiB budget. These costs say what an explicit OFFLOAD tier *beyond* that budget would cost.

## 5. Decision

| Criterion (§9.4) | Required | Observed |
|---|---|---|
| Repetitions per size | ≥ 5 | 5 (2K, 4K, 8K) |
| Restored outputs identical | Every repetition | 15/15 (Δlogit 0.0) |
| Cold reads verified (`mincore` = 0 before the read) | ≥ 80% | 100% (15 raw, 15 restore) |
| Break-even computed from measured costs | Yes | Yes (§4) |
| Read + restore < recompute | Required | 22–50 ms vs 1.8–3.9 s |

**GO under the frozen rule.** The caveat is stated rather than hidden: "cold" means OS-cold, and device caching makes the frozen-procedure read times optimistic by up to about 2.3× (§3).

**Limitations:**
- One SSD, one model, prefixes ≤ 8K.
- The standalone state (228 MiB at 8K) is about half of what the engine store keeps per 8K prefix (434 MiB).
- Bulk reads are sequential, in 64 MiB chunks. Small-read latencies are for single 16 KiB reads.
- SSD controller caching beyond 60 s of ageing is not characterized.
