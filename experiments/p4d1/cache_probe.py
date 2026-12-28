"""P4-D1 Phase C pre-implementation validation (dev seeds only): cache layer types of gemma-4-E4B via make_cache(),
RotatingKVCache buffer semantics after multi-token and 1-token updates, and a small bit-exactness check of every
DeltaStore mode. Synthetic word-list text; files only under the output directory; removed at the end."""
import json, os, shutil, sys
os.environ["HF_HUB_OFFLINE"] = "1"; os.environ["TRANSFORMERS_OFFLINE"] = "1"
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE); sys.path.insert(0, os.path.join(os.path.dirname(HERE), "p4c1"))
import mlx.core as mx
import offload_cost as OC
from mlx_vlm import load
import kvdelta as D

out_path = sys.argv[1]; out = {}
work = os.path.join(os.path.dirname(out_path), "probe_work"); os.makedirs(work, exist_ok=True)
model, proc = load(OC.MODEL_DIR); lm = model.language_model; tok = getattr(proc, "tokenizer", proc)
cache = lm.make_cache()
out["layer_types"] = {}
for c in cache:
    n = type(c).__name__; out["layer_types"][n] = out["layer_types"].get(n, 0) + 1
out["n_layers_cache"] = len(cache)
out["rot_params"] = sorted({(c.max_size, c.keep) for c in cache if type(c).__name__ == "RotatingKVCache"})
ids = lambda s, n: tok.encode(OC.text(s, n * 2))[:n]

def eq(c1, c2):
    bad = 0
    for a, b in zip(c1, c2):
        sa, sb = a.state, b.state
        if (sa[0] is None) != (sb[0] is None): bad += 1; continue
        if sa[0] is None: continue
        if sa[0].shape != sb[0].shape or not (mx.array_equal(sa[0], sb[0]).item() and mx.array_equal(sa[1], sb[1]).item()):
            bad += 1
        if getattr(a, "offset", None) != getattr(b, "offset", None): bad += 1
    return bad

res = {}
for mode in ("full", "chunked", "append", "compact"):
    st = D.DeltaStore(lm, os.path.join(work, mode), mode=mode)
    ref = D.DeltaStore(lm, os.path.join(work, mode + "_ref"), mode="full")
    rows = []
    seq = [ids(900, 700)] + [ids(901 + k, 96) for k in range(6)]
    for k, chunk in enumerate(seq):
        st.extend("a", chunk); ref.extend("a", chunk)
        if k in (1, 3, 4, 6):                                # decode steps (1-token updates) inside the history
            t1, _ = st.decode("a", 5); t2, _ = ref.decode("a", 5)
        n, _ = st.offload("a"); ok, _, info = st.restore("a")
        bad = eq(st.s["a"].cache, ref.s["a"].cache)
        rows.append({"step": k, "written": n, "ok": ok, "bad_layers": bad, "info": info})
    st.extend("a", ids(990, 8)); ref.extend("a", ids(990, 8))
    g1, _ = st.decode("a", 16); g2, _ = ref.decode("a", 16)
    rows.append({"final_cont_equal": g1 == g2})
    res[mode] = rows; st.drop_all(); ref.drop_all()
    print(mode, rows, flush=True)
out["modes"] = res
# rotating buffer after 1-token decode steps
c = lm.make_cache(); lg = st._prefill(c, ids(950, 600)); mx.eval(lg)
r = [x for x in c if type(x).__name__ == "RotatingKVCache"][0]
out["rot_after_prefill"] = {"offset": r.offset, "_idx": r._idx, "L": r.keys.shape[2], "temporal": D._temporal(r)}
for _ in range(3):
    lg = st._prefill(c, [int(mx.argmax(lg, -1).item())])
out["rot_after_3_decode"] = {"offset": r.offset, "_idx": r._idx, "L": r.keys.shape[2], "temporal": D._temporal(r)}
shutil.rmtree(work)
json.dump(out, open(out_path, "w"), indent=1, default=str)
print(json.dumps({k: v for k, v in out.items() if k != "modes"}, default=str))
