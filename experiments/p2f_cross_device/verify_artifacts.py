"""Compare model artifact hashes of two devices (results/p2f/<dev>/model_hashes.json). Exit 1 on any difference.
python experiments/p2f_cross_device/verify_artifacts.py [macbook macmini]"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
a, b = (sys.argv[1:3] if len(sys.argv) > 2 else ("macbook", "macmini"))
A = json.loads((ROOT / f"results/p2f/{a}/model_hashes.json").read_text())
B = json.loads((ROOT / f"results/p2f/{b}/model_hashes.json").read_text())
report, ok = {}, True
for mid in sorted(set(A) | set(B)):
    fa, fb = A.get(mid, {}).get("files", {}), B.get(mid, {}).get("files", {})
    diff = sorted(f for f in set(fa) | set(fb) if fa.get(f, {}).get("sha256") != fb.get(f, {}).get("sha256"))
    report[mid] = {"files": len(fa), "identical": not diff and bool(fa), "differing_files": diff}
    ok &= report[mid]["identical"]
(ROOT / "results/p2f/comparison").mkdir(parents=True, exist_ok=True)
(ROOT / "results/p2f/comparison/artifact_identity.json").write_text(json.dumps(report, indent=1))
print(json.dumps(report, indent=1))
sys.exit(0 if ok else 1)
