"""Check whether the 16K fully-cached TTFT (~0.78 s in the sweep) includes server-side stream holdback.
For an identical 16K prompt (primed), compare: (a) streamed first-chunk time with chunk gaps + text,
(b) max_tokens=1 non-streamed end-to-end latency (no holdback possible).
python scripts/p2c_cached_ttft_check.py [reps]"""
import importlib.util, json, statistics as st, sys, time, urllib.request
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("p2c", ROOT / "scripts/p2c_prefix.py")
P = importlib.util.module_from_spec(spec); spec.loader.exec_module(P)
reps = int(sys.argv[1]) if len(sys.argv) > 1 else 5
URL = "http://127.0.0.1:1234/v1/chat/completions"
b = P.Bench("cached_ttft_check", "")
out = open(ROOT / "results/p2c/raw_cached_ttft_check.jsonl", "a")


def raw(text, mt, stream):
    body = json.dumps({"model": b.model, "messages": [{"role": "user", "content": text}], "temperature": 0,
                       "seed": 1234, "max_tokens": mt, "stream": stream, "reasoning_effort": "none"}).encode()
    t0 = time.time(); ts, txt = [], ""
    with urllib.request.urlopen(urllib.request.Request(URL, body, {"Content-Type": "application/json"})) as r:
        if not stream:
            d = json.loads(r.read()); return {"e2e_s": time.time() - t0, "text": d["choices"][0]["message"]["content"],
                                              "completion_tokens": d["usage"]["completion_tokens"]}
        for line in r:
            line = line.decode().strip()
            if line.startswith("data:") and "[DONE]" not in line:
                d = json.loads(line[5:])
                if d.get("choices") and d["choices"][0]["delta"].get("content"):
                    ts.append(time.time() - t0); txt += d["choices"][0]["delta"]["content"]
    gaps = [(y - x) * 1000 for x, y in zip(ts, ts[1:])]
    return {"first_chunk_s": ts[0], "last_chunk_s": ts[-1], "n_chunks": len(ts), "gaps_ms": [round(g, 1) for g in gaps],
            "n_zero_gaps": sum(g <= 2 for g in gaps), "text": txt}


res = {"stream32": [], "nostream1": [], "cold_nostream1": []}
try:
    for rep in range(reps):
        a = b.tok.dec(b.content_of_len([], 50_000 + rep))
        b.send(a, cond="cached_check", rep=rep, kind="prime", max_tokens=1)  # guarded, logged
        s = raw(a, 32, True); s.update(rep=rep, kind="stream32"); out.write(json.dumps(s) + "\n")
        n = raw(a, 1, False); n.update(rep=rep, kind="nostream1"); out.write(json.dumps(n) + "\n"); out.flush()
        res["stream32"].append(s["first_chunk_s"]); res["nostream1"].append(n["e2e_s"])
        print(rep, "stream first chunk", round(s["first_chunk_s"], 3), "zero gaps", s["n_zero_gaps"],
              "text", repr(s["text"][:60]), "| nostream max1 e2e", round(n["e2e_s"], 3), flush=True)
finally:
    b.close()
print("median stream32 first chunk", round(st.median(res["stream32"]), 3), "median nostream max_tokens=1 e2e",
      round(st.median(res["nostream1"]), 3))
