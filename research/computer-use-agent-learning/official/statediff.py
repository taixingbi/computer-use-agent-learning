"""What did a run change in the apps? Compares the databases saved by batch.sh with the clean snapshot.
Independent of any model judge. usage: statediff.py BASE.tgz RUNDIR...   (each RUNDIR holds changed.tgz)"""
import sqlite3, sys, tarfile, tempfile
from pathlib import Path

NOISE = ("_seed", "_meta", "sqlite_", "session", "fts", "sync_cursor", "member_state", "_members", "workspaces", "portfolio_history", "search_idx", "search_doc", "search_data", "search_content")   # bookkeeping tables


def rows(root):
    """{(database, table): {first column: {column: value}}}"""
    out = {}
    for db in sorted(Path(root, "data").glob("*.sqlite")):
        con = sqlite3.connect(db)
        for (t,) in con.execute("select name from sqlite_master where type='table'").fetchall():
            if any(n in t for n in NOISE): continue
            try:
                cur = con.execute(f'select * from "{t}"'); names = [d[0] for d in cur.description]; seen = {}
                for r in cur: seen[r[0] if r[0] not in seen else repr(r)] = dict(zip(names, r))
                out[db.stem, t] = seen
            except sqlite3.Error: pass
        con.close()
    return out


def diff(old, new):
    """Added rows, removed rows and changed cells per table. Columns that changed in more than half of the rows of a table
    with at least 4 rows are left out: the applications rewrite those (time stamps, order) on their own."""
    out = {}
    for t in sorted(set(old) | set(new)):
        a, b = old.get(t, {}), new.get(t, {}); both = [k for k in b if k in a]
        ch = {k: {c: (a[k].get(c), v) for c, v in b[k].items() if a[k].get(c) != v} for k in both}
        for c in {c for x in ch.values() for c in x}:
            if len(both) >= 4 and sum(c in x for x in ch.values()) > len(both) / 2:
                for x in ch.values(): x.pop(c, None)
        stamp = lambda c: c.endswith("_at") or c in ("last_seen", "timestamp")
        r = {"added": [b[k] for k in b if k not in a], "removed": [a[k] for k in a if k not in b],
             "changed": {k: x for k, x in ch.items() if any(not stamp(c) for c in x)}}
        if any(r.values()): out[t] = r
    return out


def facts(d):
    """Every single change as (table, kind, key, columns); time stamps and generated ids are not part of the key."""
    for t, r in d.items():
        for kind in ("added", "removed"):
            for x in r[kind]: yield t, kind, repr({c: v for c, v in x.items() if not (c.endswith("_at") or c == "id")}), x
        for k, x in r["changed"].items(): yield t, "changed", repr((k, sorted(x))), (k, x)


def without_background(diffs):
    """Drop what happened in every run whatever the agent did: the VM refreshes seeded data on a timer. Needs 2+ different tasks."""
    common = set.intersection(*({f[:3] for f in facts(d)} for d in diffs)) if len(diffs) > 1 else set()
    out = []
    for d in diffs:
        new = {}
        for t, kind, key, x in facts(d):
            if (t, kind, key) in common: continue
            r = new.setdefault(t, {"added": [], "removed": [], "changed": {}})
            if kind == "changed": r[kind][x[0]] = x[1]
            else: r[kind].append(x)
        out.append(new)
    return out


def lines(d, n=4, width=400):
    short = lambda r: {c: v for c, v in r.items() if v not in (None, "", 0)}
    for t, r in d.items():
        yield f"{t[0]}.{t[1]}: {len(r['added'])} added, {len(r['removed'])} removed, {len(r['changed'])} changed"
        for x in r["added"][-n:]: yield "   added " + repr(short(x))[:width]
        for x in r["removed"][:n]: yield "   removed " + repr(short(x))[:width]
        for k, x in list(r["changed"].items())[:n]: yield f"   changed {k}: " + repr(x)[:width]


def unpack(base, *layers):
    d = tempfile.mkdtemp()
    for i, tgz in enumerate((base, *layers)):
        with tarfile.open(tgz) as t:
            names = t.getnames()
            # a new write-ahead log belongs with the new main file; never mix old logs in
            for n in names if i else []:
                if n.endswith("-wal"): Path(d, n).unlink(missing_ok=True)
            t.extractall(d, members=[m for m in t if not m.issym()], filter="data")   # aliases of other apps
        for shm in Path(d, "data").glob("*-shm"): shm.unlink()
    return d


if __name__ == "__main__":
    base = rows(unpack(sys.argv[1]))
    runs = [r for r in sys.argv[2:] if Path(r, "changed.tgz").exists()]
    for run, d in zip(runs, without_background([diff(base, rows(unpack(sys.argv[1], Path(r, "changed.tgz")))) for r in runs])):
        print("##", Path(run).name); print(*lines(d), sep="\n")
