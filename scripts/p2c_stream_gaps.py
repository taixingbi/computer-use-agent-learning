"""P0 TPOT discrepancy: record per-chunk arrival times of the raw SSE stream (no client abstraction).
Shows whether the server buffers tokens (late first chunk + zero-gap burst at the end).
python scripts/p2c_stream_gaps.py [reps]"""
import json, statistics as st, sys, time, urllib.request, uuid
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from adaptive_memory.runtime import monitor as mon  # noqa: E402
reps = int(sys.argv[1]) if len(sys.argv) > 1 else 5
URL, MODEL = "http://127.0.0.1:1234/v1/chat/completions", "google/gemma-4-e4b"
out = open(ROOT / "results/p2c/raw_stream_gaps.jsonl", "a")
summ = {}
for i in range(reps):
    for kind in ("plain", "nonce", "long_list", "cities", "plain_nostream"):
        prompt = {"plain": "Count from 1 to 10.", "nonce": f"[{uuid.uuid4().hex[:8]}] Count from 1 to 10.",
                  "long_list": "List the numbers from 1 to 60, separated by commas.",
                  "cities": "Write a numbered list of 60 invented city names, one per line.",
                  "plain_nostream": "Count from 1 to 10."}[kind]
        stream = kind != "plain_nostream"
        mt = 256 if kind == "long_list" else 128 if kind == "cities" else 48
        body = json.dumps({"model": MODEL, "messages": [{"role": "user", "content": prompt}], "temperature": 0,
                           "seed": 1234, "max_tokens": mt, "stream": stream, "reasoning_effort": "none",
                           "stream_options": {"include_usage": True}}).encode()
        t0 = time.time(); ts, usage, text = [], None, ""
        if not stream:
            with urllib.request.urlopen(urllib.request.Request(URL, body, {"Content-Type": "application/json"})) as r:
                d = json.loads(r.read())
            e2e = time.time() - t0
            row = {"rep": i, "kind": kind, "prompt_tokens": d["usage"]["prompt_tokens"],
                   "completion_tokens": d["usage"]["completion_tokens"], "e2e_s": e2e,
                   "text": d["choices"][0]["message"]["content"], "pressure": mon.pressure_level(), "t": time.time()}
            out.write(json.dumps(row) + "\n"); out.flush(); summ.setdefault(kind, []).append(row); time.sleep(0.5)
            continue
        with urllib.request.urlopen(urllib.request.Request(URL, body, {"Content-Type": "application/json"})) as r:
            for line in r:
                line = line.decode().strip()
                if not line.startswith("data:") or "[DONE]" in line:
                    continue
                d = json.loads(line[5:])
                if d.get("usage"):
                    usage = d["usage"]
                if d.get("choices") and d["choices"][0]["delta"].get("content"):
                    ts.append(time.time() - t0); text += d["choices"][0]["delta"]["content"]
        gaps = [(b - a) * 1000 for a, b in zip(ts, ts[1:])]
        nz = [g for g in gaps if g > 2]
        ct = (usage or {}).get("completion_tokens")
        row = {"rep": i, "kind": kind, "prompt_tokens": (usage or {}).get("prompt_tokens"), "completion_tokens": ct,
               "n_chunks": len(ts), "first_chunk_s": ts[0], "last_chunk_s": ts[-1], "gaps_ms": [round(g, 1) for g in gaps],
               "n_zero_gap_tail": len(gaps) - len(nz), "client_tpot_ms": (ts[-1] - ts[0]) / (ct - 1) * 1000,
               "median_nonzero_gap_ms": st.median(nz) if nz else None, "text": text,
               "pressure": mon.pressure_level(), "t": time.time()}
        out.write(json.dumps(row) + "\n"); out.flush()
        summ.setdefault(kind, []).append(row)
        time.sleep(0.5)
for k, rs in summ.items():
    if k == "plain_nostream":
        print(k, "ct", rs[0]["completion_tokens"], "e2e_s", round(st.median(r["e2e_s"] for r in rs), 3)); continue
    print(k, "ct", rs[0]["completion_tokens"], "first_chunk_s", round(st.median(r["first_chunk_s"] for r in rs), 3),
          "client_tpot_ms", round(st.median(r["client_tpot_ms"] for r in rs), 1),
          "median_nonzero_gap_ms", round(st.median(r["median_nonzero_gap_ms"] for r in rs), 1),
          "zero_gap_tail", st.median(r["n_zero_gap_tail"] for r in rs))
