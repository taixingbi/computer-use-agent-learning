"""P0 runtime calibration.

Usage:
  python scripts/p0_runtime.py verify          # discovery, generation, streaming, embeddings + artifact record
  python scripts/p0_runtime.py smoke           # 512/1024/2048, few reps, both prefix conditions
  python scripts/p0_runtime.py full            # 512..16384 x 20 reps, both prefix conditions

Prefix-cache conditions (we do NOT control or observe the server KV/prefix cache directly):
  unique_prefix : every request starts with a fresh random nonce and different filler, so no
                  prefix can be shared with any earlier request. This is "no prefix reuse", NOT a
                  cold-start of the process/model/OS caches.
  warm_prefix   : the identical prompt is sent once as a discarded priming request, then
                  repeated N times. Prefix reuse is *possible*; whether it happened is inferred
                  from TTFT only (server reports no cached-token count).
"""
from __future__ import annotations

import argparse
import json
import sys
import time
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from adaptive_memory.config import load_config  # noqa: E402
from adaptive_memory.llm.client import LLMError, LMStudioClient  # noqa: E402
from adaptive_memory.runtime import monitor as mon  # noqa: E402
from adaptive_memory.runtime.artifacts import record_environment  # noqa: E402
from adaptive_memory.runtime.prompts import PromptBuilder  # noqa: E402

OUT = ROOT / "results" / "p0"


def dec_params(cfg):
    d = cfg["decoding"]
    return dict(temperature=d["temperature"], top_p=d["top_p"], seed=d["seed"],
                max_tokens=d["max_tokens"], reasoning_effort=d["reasoning_effort"])


def calibrate_overhead(client, cfg, tok_dir) -> dict:
    pb = PromptBuilder(tok_dir, 0)
    probes = ["x", "Hello there.", "Maintenance log: the courier delivered seven crates."]
    rows = []
    for p in probes:
        r = client.chat(cfg["models"]["primary"], [{"role": "user", "content": p}],
                        **{**dec_params(cfg), "max_tokens": 1})
        rows.append({"text": p, "local_tokens": pb.n_tokens(p), "server_prompt_tokens": r.prompt_tokens,
                     "overhead": r.prompt_tokens - pb.n_tokens(p)})
    ov = {r["overhead"] for r in rows}
    return {"probes": rows, "template_overhead": rows[0]["overhead"], "consistent": len(ov) == 1}


def verify(client, cfg):
    env = record_environment(client, {"primary": cfg["models"]["primary_tokenizer_dir"],
                                      "secondary": "~/.lmstudio/models/lmstudio-community/Qwen3-VL-8B-Instruct-MLX-4bit",
                                      "embedding": "~/.lmstudio/.internal/bundled-models/nomic-ai/nomic-embed-text-v1.5-GGUF"})
    env["power"] = mon.power_state()
    env["unavailable_metrics"] = mon.UNAVAILABLE
    (OUT / "environment.json").write_text(json.dumps(env, indent=2))
    checks = {}
    ids = [m["id"] for m in env["openai_models"]]
    checks["discovery"] = {"ok": all(cfg["models"][k] in ids for k in ("primary", "secondary", "embedding")), "ids": ids}
    msgs = [{"role": "user", "content": "Reply with exactly: READY"}]
    for key in ("primary", "secondary"):
        try:
            r = client.chat(cfg["models"][key], msgs, **{**dec_params(cfg), "max_tokens": 16})
            checks[f"generation_{key}"] = {"ok": bool(r.content.strip()), "content": r.content, "usage": r.raw_usage,
                                           "e2e_s": r.e2e_s}
        except LLMError as e:
            checks[f"generation_{key}"] = {"ok": False, "error": str(e)}
    r = client.chat_stream(cfg["models"]["primary"], [{"role": "user", "content": "Count from 1 to 10."}],
                           **{**dec_params(cfg), "max_tokens": 48})
    checks["streaming_primary"] = {"ok": r.ttft_s is not None and r.completion_tokens is not None, **r.to_dict()}
    # thinking default check (documents why reasoning_effort=none is pinned)
    p = {**dec_params(cfg), "max_tokens": 32}
    p.pop("reasoning_effort")
    r = client.chat(cfg["models"]["primary"], [{"role": "user", "content": "Count from 1 to 5."}], **p)
    checks["thinking_default_without_reasoning_effort"] = {"prompt_tokens": r.prompt_tokens,
                                                           "reasoning_tokens": r.reasoning_tokens}
    lat = []
    for i in range(10):
        t0 = time.perf_counter()
        v = client.embed(cfg["models"]["embedding"], [f"search_document: synthetic sentence number {i}"])
        lat.append(time.perf_counter() - t0)
    t0 = time.perf_counter()
    vb = client.embed(cfg["models"]["embedding"], [f"search_document: item {i}" for i in range(32)])
    checks["embeddings"] = {"ok": len(v[0]) > 0, "dim": len(v[0]), "single_latency_s": lat,
                            "batch32_latency_s": time.perf_counter() - t0, "batch32_n": len(vb)}
    checks["template_overhead"] = calibrate_overhead(client, cfg, cfg["models"]["primary_tokenizer_dir"])
    (OUT / "verify.json").write_text(json.dumps(checks, indent=2))
    ok = all(v.get("ok", True) for v in checks.values() if isinstance(v, dict))
    print(json.dumps({k: v.get("ok") for k, v in checks.items() if isinstance(v, dict)}, indent=1))
    print("overhead:", checks["template_overhead"]["template_overhead"], "consistent:",
          checks["template_overhead"]["consistent"])
    return ok


def loaded_context(client, model) -> int | None:
    for m in client.model_details():
        if m.get("id") == model:
            return m.get("loaded_context_length")
    return None


def bench(client, cfg, phase: str, out: Path = OUT, overhead: int | None = None, ttft_probe: bool = False,
          record_chunks: bool = False, power_guard: bool = False, meta: dict | None = None,
          lengths: list[int] | None = None, reps: int | None = None):
    """P0 benchmark. Defaults reproduce P0 exactly. P2-F (E-F0) reuses it with:
    out: results directory (never results/p0); overhead: template overhead measured on this device;
    ttft_probe: before every measured request, send a max_tokens=1 request (a fresh unique prompt for
      unique_prefix; the same prompt for warm_prefix), whose stream ends at the first token, so its TTFT
      cannot include server-side token holdback (P2-C §5);
    record_chunks: keep per-chunk arrival times; power_guard: abort when off AC / battery below floor."""
    b, model = cfg["benchmark"], cfg["models"]["primary"]
    lengths = lengths or (b["smoke_lengths"] if phase == "smoke" else b["full_lengths"])
    reps = reps or (b["smoke_repetitions"] if phase == "smoke" else b["full_repetitions"])
    ov = overhead if overhead is not None else \
        json.loads((OUT / "verify.json").read_text())["template_overhead"]["template_overhead"]
    pb = PromptBuilder(cfg["models"]["primary_tokenizer_dir"], ov)
    params = dec_params(cfg)
    ctx = loaded_context(client, model)
    out.mkdir(parents=True, exist_ok=True)
    raw_path = out / f"raw_{phase}.jsonl"
    log = open(raw_path, "w")
    events = []
    m = mon.Monitor(cfg["monitor"]["sample_interval_s"]).start()
    guard = mon.SafetyGuard(cfg["safety"])
    run_id = time.strftime("%Y%m%dT%H%M%S")
    aborted = None
    consecutive_err = 0
    try:
        for L in lengths:
            if ctx is None or L + params["max_tokens"] + b["context_margin_tokens"] > ctx:
                ev = {"event": "skip", "target_tokens": L, "loaded_context": ctx,
                      "reason": "context exhaustion risk (target + max_tokens + margin > loaded context)"}
                events.append(ev); print(ev); continue
            for cond in b["conditions"]:
                plan = []
                if cond == "warm_prefix":
                    text, pred = pb.build(L, seed=10_000 + L)
                    plan.append(("prime", text, pred))
                    plan += [("measure", text, pred)] * reps
                else:
                    for r in range(reps):
                        if ttft_probe:   # separate fresh prompt: probing the measured prompt would warm it
                            pt, pp = pb.build(L, seed=hash((L, r, run_id, "probe")) & 0xFFFFFFF,
                                              nonce=uuid.uuid4().hex[:12])
                            plan.append(("ttft_probe", pt, pp))
                        text, pred = pb.build(L, seed=hash((L, r, run_id)) & 0xFFFFFFF, nonce=uuid.uuid4().hex[:12])
                        plan.append(("measure", text, pred))
                if cond == "warm_prefix" and ttft_probe:
                    plan = plan[:1] + [x for m_ in plan[1:] for x in (("ttft_probe",) + m_[1:], m_)]
                rep = 0
                for kind, text, pred in plan:
                    reason = guard.check() or (mon.power_guard() if power_guard else None)
                    if reason:
                        aborted = {"event": "abort", "reason": reason, "target_tokens": L, "condition": cond}
                        raise StopIteration
                    pw = mon.power_state()
                    t0 = time.time()
                    row = {**(meta or {}), "run_id": run_id, "phase": phase, "model": model, "target_tokens": L,
                           "predicted_prompt_tokens": pred, "condition": cond, "kind": kind,
                           "rep": rep if kind in ("measure", "ttft_probe") else -1,
                           "decoding": params if kind != "ttft_probe" else {**params, "max_tokens": 1},
                           "loaded_context": ctx,
                           "power_source": pw["power_source"], "battery_pct": pw["battery_pct"],
                           "thermal_note": pw["thermal_note"], "wall_start": t0}
                    try:
                        res = client.chat_stream(model, [{"role": "user", "content": text}],
                                                 **({**params, "max_tokens": 1} if kind == "ttft_probe" else params),
                                                 **({"record_chunks": True} if record_chunks else {}))
                        row.update(res.to_dict()); row["error"] = None
                        row.pop("content"); row.pop("reasoning_content")
                        row["output_chars"] = len(res.content)
                        row["prompt_token_error"] = (res.prompt_tokens or 0) - L
                        row["prefill_tps"] = (res.prompt_tokens / res.ttft_s) if res.ttft_s else None
                        row["decode_tps"] = (1 / res.tpot_s) if res.tpot_s else None
                        consecutive_err = 0
                    except (LLMError, json.JSONDecodeError) as e:
                        row["error"] = str(e)[:500]; consecutive_err += 1
                    t1 = time.time()
                    row["wall_end"] = t1
                    row["resources"] = m.window(t0, t1)
                    log.write(json.dumps(row) + "\n"); log.flush()
                    print(f"{phase} L={L} {cond:13s} {kind:7s} rep={row['rep']:2d} "
                          f"pt={row.get('prompt_tokens')} ct={row.get('completion_tokens')} "
                          f"ttft={row.get('ttft_s') or float('nan'):.3f} tpot={row.get('tpot_s') or float('nan'):.4f} "
                          f"e2e={row.get('e2e_s') or float('nan'):.2f} plvl={row['resources'].get('pressure_level_max')} "
                          f"err={row['error']}", flush=True)
                    if consecutive_err >= 3:
                        aborted = {"event": "abort", "reason": "3 consecutive request errors", "target_tokens": L}
                        raise StopIteration
                    if kind == "measure":
                        rep += 1
                    time.sleep(b["inter_request_sleep_s"])
    except StopIteration:
        events.append(aborted); print("ABORT:", aborted)
    finally:
        m.stop()
        log.close()
        (out / f"monitor_{phase}.jsonl").write_text("\n".join(json.dumps(s) for s in m.samples))
        (out / f"events_{phase}.json").write_text(json.dumps({"run_id": run_id, "events": events,
                                                              "aborted": aborted is not None}, indent=2))
    return aborted is None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("phase", choices=["verify", "smoke", "full"])
    a = ap.parse_args()
    cfg = load_config("runtime.yaml")
    OUT.mkdir(parents=True, exist_ok=True)
    client = LMStudioClient(cfg["server"]["base_url"], cfg["server"]["rest_base_url"], cfg["server"]["timeout_s"])
    ok = verify(client, cfg) if a.phase == "verify" else bench(client, cfg, a.phase)
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
