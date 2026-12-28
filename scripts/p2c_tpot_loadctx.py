"""P0 TPOT discrepancy, controlled: exact P0 verify prompt under different LOADED context lengths.
python scripts/p2c_tpot_loadctx.py <loaded_ctx_label> [reps] [plain|nonce|alt]   (load the model with lms beforehand)"""
import json, statistics as st, sys, time, uuid
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from adaptive_memory.config import load_config  # noqa: E402
from adaptive_memory.llm.client import LMStudioClient  # noqa: E402
from adaptive_memory.runtime import monitor as mon  # noqa: E402
label, reps = sys.argv[1], int(sys.argv[2]) if len(sys.argv) > 2 else 10
mode = sys.argv[3] if len(sys.argv) > 3 else "plain"
cfg = load_config("runtime.yaml")
c = LMStudioClient(cfg["server"]["base_url"], cfg["server"]["rest_base_url"], 300)
det = [m for m in c.model_details() if m["id"] == cfg["models"]["primary"]][0]
out = open(ROOT / "results/p2c/raw_tpot_loadctx.jsonl", "a")
tp = {"plain": [], "nonce": []}
for i in range(reps):
    kind = mode if mode != "alt" else ("plain", "nonce")[i % 2]
    prompt = "Count from 1 to 10." if kind == "plain" else f"[{uuid.uuid4().hex[:8]}] Count from 1 to 10."
    pw = mon.power_state()
    r = c.chat_stream(cfg["models"]["primary"], [{"role": "user", "content": prompt}],
                      temperature=0.0, top_p=1.0, seed=1234, max_tokens=48, reasoning_effort="none").to_dict()
    row = {"label": label, "rep": i, "prompt_kind": kind, "loaded_context_length": det.get("loaded_context_length"),
           **{k: r.get(k) for k in ("prompt_tokens", "completion_tokens", "ttft_s", "tpot_s", "e2e_s", "n_chunks",
                                    "content")}, "power": pw["power_source"], "battery_pct": pw["battery_pct"],
           "pressure": mon.pressure_level(), "t": time.time()}
    out.write(json.dumps(row) + "\n"); out.flush()
    tp[kind].append(r["tpot_s"] * 1000)
    time.sleep(0.5)
for k, v in tp.items():
    if v:
        print(label, k, "loaded ctx", det.get("loaded_context_length"), "TPOT ms", [round(x, 1) for x in v], "median", round(st.median(v), 1))
