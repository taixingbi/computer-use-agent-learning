"""E-F2 step 2 (each device): replay the frozen E-F2 prompts (data/p2f/ef2_frozen.jsonl, verified against
datasets/p2f/ef2_MANIFEST.json) on the loaded reader, in the frozen order, one request each, with the P2-B
decoding parameters. Scoring = P2-B strict + normalized (unchanged). struct_fb is composed at analysis time.
Accuracy here is a re-execution of the same 30 questions: it is NOT independent new accuracy evidence.

python experiments/p2f_cross_device/ef2_replay.py --device macbook_air_m5 [--model google/gemma-4-e4b] [--limit N]
"""
import argparse
import hashlib
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import ROOT, client, load_config, mon, out_dir, preflight  # noqa: E402
from adaptive_memory.datasets import longmemeval as L  # noqa: E402
from adaptive_memory.eval.facts import ABSTAIN_RE  # noqa: E402
from adaptive_memory.llm.client import LLMError  # noqa: E402


def load_frozen():
    man = json.loads((ROOT / "datasets/p2f/ef2_MANIFEST.json").read_text())
    raw = (ROOT / man["frozen_file"]).read_bytes()
    if hashlib.sha256(raw).hexdigest() != man["sha256"]:
        sys.exit("frozen prompt file does not match the manifest sha256; stop")
    return [json.loads(l) for l in raw.decode().splitlines() if l.strip()], man["sha256"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--device", required=True, choices=["macbook_air_m5", "mac_mini"])
    ap.add_argument("--model", default=None)
    ap.add_argument("--limit", type=int)
    ap.add_argument("--tag", default="")
    a = ap.parse_args()
    rcfg = load_config("runtime.yaml")
    model = a.model or rcfg["models"]["primary"]
    pf = preflight(a.device, "ef2", model)
    print("preflight", {k: v for k, v in pf.items() if k.startswith("ok")})
    if not pf["ok"]:
        sys.exit("PREFLIGHT FAILED; see preflight_*.json")
    items, sha = load_frozen()
    if a.limit:
        keep = list(dict.fromkeys(it["qid"] for it in items))[: a.limit]
        items = [it for it in items if it["qid"] in keep]
    out = out_dir(a.device, "ef2")
    name = f"answers_{model.replace('/', '_')}{'_' + a.tag if a.tag else ''}.jsonl"
    log = open(out / name, "w")
    c = client(rcfg)
    m = mon.Monitor(0.5).start()
    guard = mon.SafetyGuard(rcfg["safety"])
    violations = 0
    try:
        for n, it in enumerate(items):
            if (r := guard.check() or mon.power_guard()):
                raise SystemExit(f"SAFETY ABORT: {r}")
            t0 = time.time()
            try:
                res = c.chat_stream(model, it["messages"], record_chunks=True, **it["params"])
                rd, err = res.to_dict(), None
            except LLMError as e:
                rd, err = {"content": "", "extra": {}}, str(e)[:300]
            t1 = time.time()
            q = {"question_id": it["qid"], "question_type": it["qtype"], "answer": it["answer"]}
            sc = {**L.score_lme(rd["content"], q, ABSTAIN_RE),
                  "normalized": L.score_normalized(rd["content"], q, ABSTAIN_RE)}
            res_w = m.window(t0, t1)
            viol = (res_w.get("pressure_level_max") or 1) > 1
            violations += viol
            row = {"device": a.device, "model": model, "frozen_sha256": sha, "qid": it["qid"], "cond": it["cond"],
                   "qtype": it["qtype"], "abs": it["abs"], "answer": rd["content"], "gold": str(it["answer"]), **sc,
                   "ctx_tokens": it["ctx_tokens"], "n_items": it["n_items"],
                   **{k: rd.get(k) for k in ("ttft_s", "tpot_s", "e2e_s", "prompt_tokens", "completion_tokens",
                                             "finish_reason", "n_chunks")},
                   "chunk_t": (rd.get("extra") or {}).get("chunk_t"), "error": err, "resources": res_w,
                   "resource_violation": viol, "power": mon.power_state(), "pilot_ref": it["pilot_ref"], "t": t0}
            log.write(json.dumps(row) + "\n"); log.flush()
            print(f"[{n + 1}/{len(items)}] {it['qid']} {it['cond']:6s} strict={sc['strict']} "
                  f"e2e={rd.get('e2e_s') or float('nan'):.2f} pt={rd.get('prompt_tokens')}", flush=True)
    finally:
        m.stop()
        log.close()
    print("done; resource-violation requests:", violations)


if __name__ == "__main__":
    main()
