"""Build a scrubbed, history-free release snapshot of this repository (Paper A blocker B4).

The working repository and its git history are never modified: historical evidence files that contain an
absolute home-directory path stay as committed. The snapshot is a fresh copy of the *tracked* files in which
  - every absolute macOS home path (/Users/<name>/...) is rewritten to ~/... ,
  - the current user's home directory and login name (read at run time, never stored here) are redacted,
  - e-mail addresses are redacted,
and a manifest with the SHA-256 of every exported file plus the list of rewritten files is written.
The snapshot is then re-scanned and the build fails if anything personal remains.

Usage:
  .venv/bin/python scripts/release/make_release.py --out <empty dir outside the repo> [--profile paper-a|full]
"""
import argparse, getpass, gzip, hashlib, json, os, re, subprocess, sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))

# paper-a: everything needed to read, rerun and re-analyse P4 (plus shared code); full: every tracked file
PAPER_A_PREFIXES = ("README.md", "LICENSE", "THIRD_PARTY_NOTICES.md", "ENVIRONMENT.md", "pyproject.toml", "requirements.lock",
                    "configs/", "src/", "scripts/", "tests/", "experiments/", "docs/", "reports/", "datasets/",
                    "results/p4", "results/paper_a/")
TEXT_EXT = {".py", ".md", ".json", ".jsonl", ".txt", ".log", ".csv", ".tsv", ".yaml", ".yml", ".toml", ".sh", ".lock", ".cfg", ".ini", ""}
HOME_RE = re.compile(r"/Users/[A-Za-z0-9._-]+/")
EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
EMAIL_ALLOW = {"noreply@anthropic.com"}   # commit-trailer address, not personal


def tracked():
    out = subprocess.run(["git", "-C", ROOT, "ls-files", "-z"], capture_output=True, check=True).stdout
    return [p for p in out.decode().split("\0") if p]


def personal_patterns():
    home, user = os.path.expanduser("~"), getpass.getuser()
    pats = [re.escape(home)]
    if len(user) >= 4:   # avoid redacting short common substrings
        pats.append(r"\b" + re.escape(user) + r"\b")
    return [re.compile(p, re.I) for p in pats]


VERBATIM_EMAIL_PREFIXES = ("datasets/",)  # third-party benchmark text (LongMemEval) holds fictional addresses; kept verbatim


def scrub(text, pats, emails=True):
    n = 0
    text, k = HOME_RE.subn("~/", text); n += k
    for p in pats:
        text, k = p.subn("[REDACTED]", text); n += k
    def em(m):
        return m.group(0) if m.group(0).lower() in EMAIL_ALLOW else "[REDACTED-EMAIL]"
    text2 = EMAIL_RE.sub(em, text) if emails else text; n += int(text2 != text)
    return text2, n


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--profile", default="paper-a", choices=["paper-a", "full"])
    a = ap.parse_args()
    out = os.path.abspath(a.out)
    if out.startswith(ROOT + os.sep) or out == ROOT:
        sys.exit("--out must be outside the repository")
    if os.path.exists(out) and os.listdir(out):
        sys.exit("--out must be empty or absent")
    pats = personal_patterns()
    files = tracked()
    if a.profile == "paper-a":
        files = [f for f in files if f.startswith(PAPER_A_PREFIXES)]
    manifest, rewritten, total = {}, [], 0
    for rel in files:
        src, dst = os.path.join(ROOT, rel), os.path.join(out, rel)
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        data = open(src, "rb").read()
        if os.path.splitext(rel)[1].lower() in TEXT_EXT:
            try:
                t = data.decode("utf-8")
                t2, n = scrub(t, pats, emails=not rel.startswith(VERBATIM_EMAIL_PREFIXES))
                if n and t2 != t:
                    rewritten.append(rel); data = t2.encode("utf-8")
            except UnicodeDecodeError:
                pass
        open(dst, "wb").write(data)
        manifest[rel] = hashlib.sha256(data).hexdigest(); total += len(data)
    # re-scan the snapshot: text files fully; .gz decompressed; other binaries for path/user bytes only
    leaks = []
    for rel in manifest:
        b = open(os.path.join(out, rel), "rb").read()
        ext = os.path.splitext(rel)[1].lower()
        if ext == ".gz":
            try:
                b, ext = gzip.decompress(b), ".txt"
            except OSError:
                pass
        if ext in TEXT_EXT:
            s_ = b.decode("utf-8", "ignore")
            bad = HOME_RE.search(s_) or any(p.search(s_) for p in pats)
            if not bad and not rel.startswith(VERBATIM_EMAIL_PREFIXES):
                bad = any(m.group(0).lower() not in EMAIL_ALLOW for m in EMAIL_RE.finditer(s_))
        else:
            s_ = b.decode("latin-1")
            bad = HOME_RE.search(s_) or any(p.search(s_) for p in pats)
        if bad:
            leaks.append(rel)
    head = subprocess.run(["git", "-C", ROOT, "rev-parse", "--short", "HEAD"], capture_output=True, text=True).stdout.strip()
    json.dump({"source_commit": head, "profile": a.profile, "n_files": len(manifest), "bytes": total,
               "rewritten_files": rewritten, "leaks_after_scrub": leaks, "sha256": manifest},
              open(os.path.join(out, "RELEASE_MANIFEST.json"), "w"), indent=1)
    print(json.dumps({"files": len(manifest), "MB": round(total / 1e6, 1), "rewritten": len(rewritten), "leaks": leaks}))
    sys.exit(1 if leaks else 0)


if __name__ == "__main__":
    main()
