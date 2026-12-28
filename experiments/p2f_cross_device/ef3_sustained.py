"""E-F3: sustained inference, workloads W0-W4 (P2-F plan §7), metrics in fixed time windows.

W0 idle          : no requests; monitor only (baseline memory / LM Studio RSS / pressure).
W1 sequential    : back-to-back unique 4K-token prompts (P0 prompt builder), 64 output tokens.
W2 alternating   : unique 512 / 16K prompts alternating, 32 output tokens.
W3 interleaved   : 3 sessions round-robin; each turn appends ~300 tokens to that session's prompt (start 2K,
                   reset at 12K with a new session), 32 output tokens -> prefix reuse under interleaving over time.
W4 mixed memory  : the frozen E-F2 reader prompts (struct / rag / oracle, data/p2f/ef2_frozen.jsonl) in frozen
                   order, each preceded by its query embedding call, 128 output tokens (as frozen).
Every request records per-chunk times (decode rate = median non-zero inter-chunk gap; first-chunk times include
server holdback, P2-C §5), E2E, prompt tokens and a resource window. `pmset -g therm` is sampled every window;
throttling is NOT inferred from latency alone.

smoke: 2 min per workload (10 min). full: W0 5, W1 30, W2 10, W3 10, W4 30 min (85 min).
python experiments/p2f_cross_device/ef3_sustained.py --device macbook_air_m5 [--phase smoke|full] [--only W1,W4]
"""
import argparse
import json
import sys
import time
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import ROOT, client, load_config, mon, out_dir, preflight  # noqa: E402
from adaptive_memory.llm.client import LLMError  # noqa: E402
from adaptive_memory.runtime.prompts import PromptBuilder  # noqa: E402

MINUTES = {"smoke": {"W0": 2, "W1": 2, "W2": 2, "W3": 2, "W4": 2},
           "full": {"W0": 5, "W1": 30, "W2": 10, "W3": 10, "W4": 30}}
WINDOW_S = 60


class Runner:
    def __init__(self, device, phase):
        self.cfg = load_config("runtime.yaml")
        self.mcfg = load_config("memory.yaml")
        self.model = self.cfg["models"]["primary"]
        self.c = client(self.cfg)
        self.out = out_dir(device, "ef3")
        self.phase, self.device = phase, device
        ov = json.loads((out_dir(device, "ef0") / "template_overhead.json").read_text())["template_overhead"] \
            if (out_dir(device, "ef0") / "template_overhead.json").exists() else 9
        self.pb = PromptBuilder(self.cfg["models"]["primary_tokenizer_dir"], ov)
        self.mon = mon.Monitor(0.5).start()
        self.guard = mon.SafetyGuard(self.cfg["safety"])
        tag = "" if phase == "full" else "_smoke"
        self.log = open(self.out / f"raw_sustained{tag}.jsonl", "w")
        self.win = open(self.out / f"windows{tag}.jsonl", "w")
        self.params = dict(temperature=0.0, top_p=1.0, seed=1234, reasoning_effort="none")

    def check(self):
        r = self.guard.check() or mon.power_guard()
        if r:
            raise SystemExit(f"SAFETY ABORT: {r}")

    def req(self, wl, msgs, max_tokens, meta):
        self.check()
        t0 = time.time()
        try:
            res = self.c.chat_stream(self.model, msgs, record_chunks=True, max_tokens=max_tokens, **self.params)
            d, err = res.to_dict(), None
            d.pop("content"); d.pop("reasoning_content")
        except LLMError as e:
            d, err = {}, str(e)[:300]
        t1 = time.time()
        ch = (d.pop("extra", {}) or {}).get("chunk_t") or []
        gaps = [(b - a) * 1000 for a, b in zip(ch, ch[1:])]
        nz = sorted(g for g in gaps if g > 2)
        row = {"device": self.device, "workload": wl, "t0": t0, "t1": t1, **meta,
               **{k: d.get(k) for k in ("prompt_tokens", "completion_tokens", "ttft_s", "e2e_s", "finish_reason")},
               "decode_gap_ms": nz[len(nz) // 2] if nz else None, "n_zero_gaps": len(gaps) - len(nz),
               "error": err, "resources": self.mon.window(t0, t1)}
        self.log.write(json.dumps(row) + "\n"); self.log.flush()
        return row

    def window_flush(self, wl, w0, w1, rows):
        def med(v):
            v = sorted(x for x in v if x is not None)
            return v[len(v) // 2] if v else None
        rec = {"workload": wl, "w0": w0, "w1": w1, "n": len(rows), "errors": sum(bool(r["error"]) for r in rows),
               "e2e_med_s": med([r["e2e_s"] for r in rows]), "ttft_med_s": med([r["ttft_s"] for r in rows]),
               "decode_gap_med_ms": med([r["decode_gap_ms"] for r in rows]),
               "prompt_tokens_sum": sum(r["prompt_tokens"] or 0 for r in rows),
               "resources": self.mon.window(w0, w1), "therm": mon.power_state()["thermal_note"],
               "power": {k: v for k, v in mon.power_state().items() if k != "thermal_note"}}
        self.win.write(json.dumps(rec) + "\n"); self.win.flush()
        print(f"{wl} window n={rec['n']} e2e_med={rec['e2e_med_s']} gap_med={rec['decode_gap_med_ms']} "
              f"plvl={rec['resources'].get('pressure_level_max')}", flush=True)

    def run(self, wl, minutes, gen):
        end = time.time() + minutes * 60
        w0, rows = time.time(), []
        while time.time() < end:
            if wl == "W0":
                self.check(); time.sleep(5)
            else:
                rows.append(next(gen))
            if time.time() - w0 >= WINDOW_S:
                self.window_flush(wl, w0, time.time(), rows)
                w0, rows = time.time(), []
        self.window_flush(wl, w0, time.time(), rows)

    # ---- request generators ----
    def unique(self, n_tok, seed):
        text, _ = self.pb.build(n_tok, seed=seed, nonce=uuid.uuid4().hex[:12])
        return [{"role": "user", "content": text}]

    def w1(self):
        i = 0
        while True:
            i += 1
            yield self.req("W1", self.unique(4096, 800_000 + i), 64, {"i": i, "target_tokens": 4096})

    def w2(self):
        i = 0
        while True:
            i += 1
            n = 512 if i % 2 else 16384
            yield self.req("W2", self.unique(n, 810_000 + i), 32, {"i": i, "target_tokens": n})

    def w3(self):
        from adaptive_memory.runtime.prompts import synthetic_text
        sess = {}
        i = 0
        while True:
            s = i % 3
            if s not in sess or self.pb.n_tokens(sess[s]) > 12_000:
                sess[s] = f"[session {uuid.uuid4().hex[:12]}]\n" + synthetic_text(110, 820_000 + i)  # ~2K tokens
            sess[s] += "\n" + synthetic_text(16, 830_000 + i)    # ~300 tokens appended per turn
            msgs = [{"role": "user", "content": sess[s] + "\n\nTask: summarise the newest entry in one line."}]
            i += 1
            yield self.req("W3", msgs, 32, {"i": i, "session": s})

    def w4(self):
        items = [json.loads(l) for l in open(ROOT / "data/p2f/ef2_frozen.jsonl")]
        i = 0
        while True:
            it = items[i % len(items)]
            i += 1
            self.c.embed(self.mcfg["embedding_model"], [f"search_query: {it['question']}"])
            yield self.req("W4", it["messages"], it["params"]["max_tokens"],
                           {"i": i, "qid": it["qid"], "cond": it["cond"]})

    def close(self):
        self.mon.stop()
        (self.out / f"monitor{'' if self.phase == 'full' else '_smoke'}.jsonl").write_text(
            "\n".join(json.dumps(s) for s in self.mon.samples))
        self.log.close(); self.win.close()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--device", required=True, choices=["macbook_air_m5", "mac_mini"])
    ap.add_argument("--phase", default="smoke", choices=["smoke", "full"])
    ap.add_argument("--only", default="W0,W1,W2,W3,W4")
    a = ap.parse_args()
    cfg = load_config("runtime.yaml")
    pf = preflight(a.device, "ef3", cfg["models"]["primary"])
    print("preflight", {k: v for k, v in pf.items() if k.startswith("ok")})
    if not pf["ok"]:
        sys.exit("PREFLIGHT FAILED; see preflight_*.json")
    r = Runner(a.device, a.phase)
    gens = {"W0": None, "W1": r.w1(), "W2": r.w2(), "W3": r.w3(), "W4": r.w4()}
    status = {"device": a.device, "phase": a.phase, "started": time.time(), "completed": [], "aborted": None}
    try:
        for wl in a.only.split(","):
            r.run(wl, MINUTES[a.phase][wl], gens[wl])
            status["completed"].append(wl)
    except SystemExit as e:
        status["aborted"] = str(e)
        print(status["aborted"])
    finally:
        r.close()
        status["ended"] = time.time()
        (r.out / f"status{'' if a.phase == 'full' else '_smoke'}.json").write_text(json.dumps(status, indent=1))
    sys.exit(1 if status["aborted"] else 0)


if __name__ == "__main__":
    main()
