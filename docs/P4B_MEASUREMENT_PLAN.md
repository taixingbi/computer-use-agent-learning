# P4-B measurement plan

**Companion to:** `docs/P4B_PROTOCOL.md`. Proposal only; nothing has been run.

**Instruments (all reused):**
- the P4-A `ObservabilitySampler` at 4 Hz;
- the P3-L Runner (dispatch guard, SafetyGuard, sleep detection);
- server-log alignment (`lms_cache_log`);
- the frozen P2-G `RecordLRUEstimator` (kv 4 MiB, rot 10 MiB, budget 1,600 MiB, window 2 chunks).

## 1. What the runtime exposes (checked 2026-12-21 against the current server log)

| Evidence | Server-log line | Scope | Class | Use in P4-B |
|---|---|---|---|---|
| Cached / uncached tokens per request | `Prompt cache restore: cached_tokens=… uncached_tokens=… lifetime_efficiency=…` | **Per request** | measured | Residency R, estimator agreement A |
| Disk-store usage | `VLM prompt cache disk usage: used_mib cap_mib lifetime_evicted_mib records lifetime=model_load` | **Aggregate**, emitted at saves (not every request) | measured | Store fill, eviction volume; corroboration only |
| Disk-store budget | `VLM prompt cache disk budget: stage=provisional cap_gib=30.00`, then the 1,792 MiB working cap | Per model load | measured | Recorded |
| Store lifetime | `VLM prompt cache disk store: lifetime=model_load storage=temporary cleanup=model_unload_or_process_exit` | Per model load | measured | Justifies the empty cache at each experiment-session start |
| Per-record or per-session eviction events | **None in the log** | — | **unavailable** | Inferred only (§3) |
| In-RAM KV-cache contents or size | **None** | — | **unavailable** | Not claimed |

**Consequence:** the runtime does **not** directly expose which session's prefix was evicted. A missing prefix can only be **inferred**: a per-request cached-token shortfall, attributed by the frozen estimator.

## 2. Per-request record

| Field | Source | Class |
|---|---|---|
| request_id (nonce), experiment_session, cell (L, N, pattern, rep), logical session ID, visit index within session, global request order, block index, position in block | Runner | design |
| kind: `warmup`, `sentinel`, `session_probe` (non-streamed, max 1), `session_stream` (streamed, max 64) | Runner | design |
| revisit flag; expected reusable prefix E(L); prefix identity (hash of the session prefix's chunk keys, `ck`) | Runner / `cache_state.key_hex` | derived |
| Reuse distance: distinct other sessions, and requests, since this session's previous visit | Runner | derived |
| Prompt tokens (server, local), match flag | Server / tokenizer | measured |
| rt_cached, rt_uncached | Server log, aligned | measured |
| P2-G predicted cached tokens (replay over all requests of the experiment session in order) | Estimator | inferred |
| TTFT (non-streamed: e2e of max_tokens = 1); stream TTFT, E2E, TPOT (streamed subset) | Client | measured |
| Seconds per 1K uncached tokens | Derived (TTFT ÷ uncached × 1000) | derived; **only interpreted for rt_cached = 0** |
| Elapsed time since the first request; cumulative active inference time; time since the previous request ended | Runner clock (as in the thermal soak) | measured |
| First-after-idle (warm-up) flag; first-session-request-in-block flag | Runner | design |
| Disk-store used MiB, lifetime evicted MiB, records: last line before the request, only lines after this experiment session's model load | Server log | measured (aggregate) |
| Within the request window: LLM footprint, GPU driver allocation and in-use memory, GPU device utilisation, OS thermal state (max), available memory (min), swap used (max), pressure, page-ins | Sampler | measured (footprint includes Metal; footprints and GPU memory are not summed) |
| Display asleep (any sample), power source | Sampler / pmset | measured |
| In-flight count at dispatch (must be 1) | Sampler state | measured |
| Error, retries, dispatch-guard waits or skip | Runner | measured |

**Per block:**
- sentinel seconds per 1K tokens, its ratio to the cool baseline, and the thermal flag;
- the block's thermal state, display state and power state.

**Per experiment session:**
- the cool-start record (wait, thermal state);
- the 3 cool-baseline sentinels;
- idle baselines;
- model-load time and footprint;
- the restore check.

## 3. Eviction evidence: classification per revisit

| Class | Rule | Interpretation |
|---|---|---|
| **Full hit** | rt_cached = E(L) | Prefix resident |
| **Capacity eviction (inferred)** | rt_cached < E(L) **and** rt_cached = P2-G prediction | Shortfall explained by the disk-store record LRU at the frozen budget |
| **Unexplained shortfall** | rt_cached < P2-G prediction | Not explained by the capacity model: possible unmodelled RAM-side behaviour, budget change or runtime change. Counted against H2 |
| **Unexpected hit** | rt_cached > P2-G prediction | Estimator too pessimistic. Counted against H2 |

**Disk-store counters are corroboration, never per-session evidence:**
- `lifetime_evicted_mib` rises on every cold write once the store is full: stale records from earlier cells, sentinel writes and first visits all evict;
- a rising counter during a cell is **necessary** for capacity eviction in that cell, but **not sufficient**;
- reported per cell: eviction volume (MiB) and store fill at cell start and end.

**Simple cache miss vs eviction.** A session's first visit is a miss by construction (E = 0), and is not a revisit. Only revisits can show eviction.

## 4. Derived cell-level quantities

- **R** (ratio estimator) and **T** (geometric-mean ratio against ISO), with cluster-bootstrap CIs (protocol §4).
- **Predicted R and class** from the estimator replay.
- **Fairness:** Jain index J = (Σx)² / (n·Σx²) over sessions' mean revisit TTFT, per cell × rep.
- **Cold-prefill rate:** from first visits and sentinels, per block. Checks that revisit misses cost what a cold prefill costs.
- **Thermal:** sentinel ratio summary; share of flagged blocks.

## 5. Pre-analysis validation checks (run before any outcome is looked at)

1. **Alignment:** fraction of requests aligned with the server log; prompt-token match rate.
2. **In-flight:** never above 1.
3. **Warm-ups:** rt_cached = 0, and the store's records count does not grow across a warm-up (confirms that ≤ 200-token prompts write nothing).
4. **Fresh cache:** the first request after each model load has rt_cached = 0, and the first usage line shows a near-empty store.
5. **Sentinels and first visits:** rt_cached = 0 (cold by construction).
6. **Power and display:** AC throughout; display awake throughout.

A failed check is reported before any outcome. Checks 3–5 failing means the runtime behaves differently than assumed, and the protocol is paused for review.

## 6. Files

All files go under `results/p4b/<experiment-session>/`:
- **Kept as in P4-A:** `raw_*.jsonl`, `annotated_*.jsonl`, `alignment_*.json`, `phases.jsonl`, `status.json`, `preflight*.json`, `analysis.json`.
- **Large files:** `samples_*.jsonl` is gzipped for commit and the uncompressed version ignored.
- **Design output:** `results/p4b/feasibility.json`, created now.
- **Figures** go to `reports/figures/p4b/`:
  - residency map (R by N × L, one panel per pattern);
  - TTFT ratio map;
  - per-request cached tokens vs prediction;
  - timeline with sentinel ratio.
