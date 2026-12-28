"""Paper A build: the generated claim table must be reproducible from committed results."""
import json, os, subprocess, sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))


def test_build_regenerates_identical_claims(tmp_path):
    before = open(os.path.join(ROOT, "results/paper_a/claims.json")).read()
    subprocess.run([sys.executable, os.path.join(ROOT, "experiments/paper_a/build_paper_a.py")], check=True, capture_output=True)
    after = open(os.path.join(ROOT, "results/paper_a/claims.json")).read()
    assert before == after
    d = json.loads(after)
    assert all(not h["mismatch"] for h in d["hash_check"])
    assert d["claims"]["qwen_verdicts_coded"]["C4 KV not material under the bound"] == "reverses"
