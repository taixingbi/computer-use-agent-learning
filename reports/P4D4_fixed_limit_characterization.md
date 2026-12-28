# P4-D4 Phase B: fixed-limit characterisation

**Run:** 2026-12-24, 13:22–13:40 EST, one engine session (`experiments/p4d4/char4.py` → `results/p4d4/char/char.json`; analysis `experiments/p4d4/analyze_char4.py` → `results/p4d4/char/analysis.json`).
- Two passes, closed loop. Pass 1 order: default, C2048, C1024, C512, C256, C0; pass 2 reversed.
- Seven segments per configuration (protocol §6.1): B1 normal turns, B2 recompute, B3 long context to 4,608 tokens, B4 sequential sessions, B5 KV export + 4 restore cycles, B6 interleaved decoding of 3 sessions, B7 repeated allocation and reuse.
- 37 requests plus the B3, B6 and B7 operations per configuration.

**Result:** every fixed limit bounds the MLX allocator cache: at the limit almost all the time, and above it by at most one ≈ 1 GB buffer until the next allocation. Enforcement gates E1a and E1b pass for all four limits. The limits do **not** bound active memory: weights, KV and in-flight temporaries.

## 1. Cache versus configured limit

| Config | Limit (MiB) | Cache P50 / P95 at 4 Hz (MB) | Max at 4 Hz (MB) | Max of any read (MB) | Overshoot (MB) | Share ≤ limit + 64 MiB | E1a | E1b | Default exceeds limit (segments) |
|---|---|---|---|---|---|---|---|---|---|
| default | 23,347 (memory limit) | — / 4,084 | 5,354 | 5,355 | — | — | — | — | — |
| C2048 | 2,048 | — / 2,053 | 2,086 | 3,026 | 978 | 1.00 | pass | pass | 6 / 7 |
| C1024 | 1,024 | — / 1,026 | 1,063 | 2,008 | 984 | 1.00 | pass | pass | 7 / 7 |
| C512 | 512 | — / 512 | 550 | 1,495 | 983 | 1.00 | pass | pass | 7 / 7 |
| C256 | 256 | — / 256 | 291 | 1,214 | 958 | 1.00 | pass | pass | 7 / 7 |
| C0 | 0 | 0 / 0 | 0 | 0 | 0 | 1.00 | (pass) | (pass) | 7 / 7 |

- **"Any read"** covers the 50 Hz tracker, the 4 Hz sampler, the request boundaries and the segment ends.
- **E1a allowance:** limit + 1,152 MiB. **E1b:** ≥ 95% of 4 Hz samples within limit + 64 MiB.
- **The overshoot is the one-buffer case the source predicts** (`free` recycles whenever the cache is below the limit).
  - It is the same ≈ 960–985 MB at every limit.
  - It occurs right after a B2 recompute, the one request with no decode after it, so no allocation trims the pool before the boundary read.
  - Its size matches the full-sequence logits of a ≈ 1,900-token recompute in one 2,048-token chunk: 1,900 × 262,144 vocabulary × 2 bytes ≈ 0.99 GB.
  - Where a decode follows (every other request), the boundary read is already back at the limit.
- **The default's cache:**
  - grew to 4.0–5.4 GB in B2, B3, B4, B5 and B7;
  - needed **13 Phase B safety clears** (5 in pass 1, 8 in pass 2, at 3.99–5.40 GB cached), so its growth is **censored**. Without the cap it would have grown further (P4-D3: up to 10.7 GB).
- **C2048 is not binding in B1** (normal turns), where the default itself reached only 1,205 MB. Every other limit binds in every segment.

## 2. Process memory and headroom (not bounded by the cache limit)

| Config | Footprint max (MB) | Headroom min (MB) | MLX active max (MB) | MLX peak (MB) |
|---|---|---|---|---|
| default | 12,824 | 3,570* | 8,143 | 8,143 |
| C2048 | 11,080 | 5,157 | 8,143 | 8,143 |
| C1024 | 9,821 | 6,658 | 8,143 | 8,143 |
| C512 | 9,542 | 6,839 | 8,143 | 8,143 |
| C256 | 9,292 | 7,130 | 8,143 | 8,143 |
| C0 | 8,954 | 7,268 | 8,143 | 8,143 |

- **Active memory is identical in every configuration,** as expected: 6,486 MB of weights plus up to 1.66 GB of temporaries and KV during a ≈ 1.9K recompute. The B3 KV at 4,608 tokens is 94 MB.
- The limits lower the **footprint** by the cache difference only. C0 still peaks at 8.95 GB.
- **A fixed cache limit is therefore not a bound on total process memory:** the active peak of a long prefill remains.

\* **Safety note** (protocol Amendment 1, item 3):
- the default's headroom fell to 3,570 MB for about 1 s inside a pass-2 B2 recompute, because the Phase B cap acts after each request;
- swap did not grow (−24 MB over the session), pressure stayed normal and the compressor stayed ≤ 0.93 GB.

## 3. Latency and throughput (confounded by thermal drift; descriptive only)

**Per-configuration service time (s) for the same 37 requests:**

| Config | Pass 1 | Pass 2 | Pass mean |
|---|---|---|---|
| default | 36.3 (position 1 of 12) | 50.3 (12) | 43.3 |
| C2048 | 38.6 (2) | 49.6 (11) | 44.1 |
| C1024 | 38.4 (3) | 49.0 (10) | 43.7 |
| C512 | 41.6 (4) | 48.8 (9) | 45.2 |
| C256 | 42.7 (5) | 48.1 (8) | 45.4 |
| C0 | 45.3 (6) | 47.5 (7) | 46.4 |

- **Service time rose with session time in both passes,** whatever the configuration:
  - pass 1 from 36.3 to 45.3 s;
  - pass 2, in reverse order, from 47.5 to 50.3 s.
- The same holds for B7 prefill means (1.06 → 1.34 s) and B3 extension steps.
- **The drift is thermal.** It is +39% over 17 minutes. The OS thermal pressure level reached "heavy" in the next session's smoke run on this fanless machine (Amendment 1).
- **The drift is concave** (steep early, flatter later). That biases the pass mean against the configurations in the middle of the session (C0, C256, C512).
- **So Phase B cannot estimate the latency cost of a limit.** The pass means are an upper bound on it: at most about 2% for C2048 and C1024, about 4–5% for C512 and C256, and about 7% for C0.
- The audit probe (no drift between adjacent stages) put the C0 cost at 2–3% for prefill and recompute.
- **The test of latency and throughput is Phase E.** There the design is open loop, every comparison is on matched requests, the order is balanced, and each run has a speed probe.

| Config | Pooled TTFT P50 / P95 (s) | Throughput (tokens per second of service) |
|---|---|---|
| default | 0.153 / 1.872 | 418 |
| C2048 | 0.149 / 1.873 | 411 |
| C1024 | 0.147 / 1.865 | 415 |
| C512 | 0.138 / 2.222 | 401 |
| C256 | 0.139 / 2.272 | 399 |
| C0 | 0.130 / 2.495 | 391 |

- **KV restore** (B5, load + evaluate): 2–6 ms per state at every limit.

## 4. Cache hits and recomputations

- **They are fixed by the closed-loop design,** identical for every configuration. Per configuration:
  - 11 turns on a resident session (B1);
  - 3 recomputes plus 3 turns (B2);
  - 8 new sessions (B4);
  - 8 restore turns (B5);
  - 16 B7 prefills.
- **The allocator's internal reuse is not observable.** The API has no hit counter, so it is inferred only from cache growth.

## 5. Correctness (details in `P4D4_correctness.md`)

| Check | Result |
|---|---|
| Items compared against pass-1 default | 803, **0 mismatches** (tokens of every request, B3 long-context decode, B6 interleaved streams, B7 tokens and KV fingerprints) |
| B7 repetitions | Identical to the first repetition in every run |
| Live KV of the B1/B2 session through B3/B4 trimming | 12 / 12 unchanged |
| KV restores | 96 / 96 fingerprint-equal to the export; continuations identical across configurations |
| Weights fingerprint | Unchanged after all 12 configuration runs |
| Exceptions | None, including C0 |

## 6. Writes and safety

| Item | Value |
|---|---|
| Device writes (all processes) | 1.295 GB, plus 0.102 GB for the smoke run |
| Process writes | 1.00 GB, of which 1.05 GB was KV state files (12 × 87 MB), deleted |
| Swap | 3,509 → 3,485 MB |
| Pressure | Normal |
| Power | AC throughout |
| Session stops | None |

## 7. Answers for Phase B

1. **Does the configured limit bound cached allocator memory?** Yes: to the limit except for one buffer (≤ 984 MB here) between a large free and the next allocation.
2. **Does it bound total process memory?** No. Active peaks (8.1 GB) are identical at every limit, and only the cache share of the footprint changes.
3. **Is any limit unsupported or unsafe?** No. All four limits, and 0, ran without error or cap.
4. **Do limits change outputs?** No (§5).
5. **Is there a latency cost?** Not measurable here because of thermal drift. The upper bound is a few percent; the test is in Phase E.
