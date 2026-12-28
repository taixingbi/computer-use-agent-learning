"""P4-D1 Phase C part 2 (protocol Amendment 1): the remaining persistence items, in the preregistered priority
order, inside a write budget given on the command line.

  EPY experiments/p4d1/persist_part2.py <out.json> <budget_gb>

The case functions are the unchanged Phase C functions in persist_tests.py. An item is skipped (and listed in
"skipped") if its estimated writes would exceed the remaining budget.
"""
from __future__ import annotations

import json
import os
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import persist_tests as PT  # noqa: E402  (sets the environment, imports mlx, mlx_vlm, kvdelta)

GB = 1e9
# estimated GB per case, from the part-1 measurements (2K: FULL 5 saves 0.353, CHUNKED 0.210, APPEND/COMPACT 0.143;
# 4K COMPACT 8-turn case 0.32; memory-release test 0.7)
EST = {"full": 0.36, "chunked": 0.22, "append": 0.15, "compact": 0.15}


def plan():
    items = []
    for seed in PT.SEEDS:                                         # (a)
        for mode in ("append", "compact"):
            for case in ("flip_base", "flip_mid", "delete_mid", "truncate_last"):
                items.append(("damage", mode, seed, case, True, EST[mode]))
    for mode in ("full", "chunked"):                              # (b)
        for case in ("flip_newest", "delete_newest"):
            items.append(("damage", mode, 7001, case, True, EST[mode]))
    items.append(("memory", None, None, None, None, 0.7))         # (c)
    for seed in (7002, 7003):                                     # (d)
        items.append(("case", "compact", seed, 4096, None, 0.33))
    for mode in ("full", "chunked", "append", "compact"):         # (e)
        cs = ("flip_base", "flip_mid", "delete_mid", "truncate_last") if mode in ("append", "compact") else ("flip_newest", "delete_newest")
        for case in cs:
            items.append(("damage", mode, 7001, case, False, EST[mode]))
    return items


def main():
    out_path, budget = sys.argv[1], float(sys.argv[2])
    work = os.path.join(os.path.dirname(out_path), "work_persist2")
    os.makedirs(work, exist_ok=True)
    model, proc = PT.load(PT.OC.MODEL_DIR)
    lm = model.language_model
    tok = getattr(proc, "tokenizer", proc)
    w = PT.D.DeltaStore(lm, work); w.extend("w", PT.ids(tok, 1, 1024)); w.evict("w"); PT.mx.clear_cache()
    out = {"budget_gb": budget, "cases": [], "damage": [], "memory_release": None, "written_total": 0, "skipped": []}
    try:
        for kind, mode, seed, x, verify, est in plan():
            if (out["written_total"] / GB) + est > budget:
                out["skipped"].append([kind, mode, seed, x, verify])
                continue
            if kind == "damage":
                r, b = PT.damage_case(lm, tok, work, mode, seed, x, verify)
                out["damage"].append(r)
                print("dmg", mode, seed, x, verify, r["outcome"], r["detected"], r["cont_equal"], flush=True)
            elif kind == "memory":
                rows = PT.memory_release(lm, tok, work)
                out["memory_release"] = rows
                print("mem", rows, flush=True)
                b = int(0.7 * GB)                                  # not tracked by memory_release(); charge the estimate
            else:
                c, b = PT.run_case(lm, tok, work, mode, x, seed)
                out["cases"].append(c)
                print(mode, x, seed, [(r["written"] // 1000, r["bad_layers"]) for r in c["rows"]], c["cont_equal"], flush=True)
            out["written_total"] += b
    finally:
        shutil.rmtree(work, ignore_errors=True)
        json.dump(out, open(out_path, "w"), indent=1, default=str)
    print(json.dumps({"written_gb": out["written_total"] / GB, "skipped": len(out["skipped"])}), flush=True)


if __name__ == "__main__":
    main()
