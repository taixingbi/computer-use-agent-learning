"""What did a run change in the apps? Compares the databases saved by batch.sh with the clean snapshot.
Independent of any model judge. usage: statediff.py BASE.tgz RUNDIR...   (each RUNDIR holds changed.tgz)"""
import sqlite3, sys, tarfile, tempfile
from pathlib import Path

NOISE = ("_seed", "_meta", "sqlite_", "session", "fts")   # bookkeeping tables


def rows(root):
    out = {}
    for db in sorted(Path(root, "data").glob("*.sqlite")):
        con = sqlite3.connect(db)
        for (t,) in con.execute("select name from sqlite_master where type='table'").fetchall():
            if any(n in t for n in NOISE): continue
            try: out[db.stem, t] = set(map(repr, con.execute(f'select * from "{t}"')))
            except sqlite3.Error: pass
        con.close()
    return out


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
    for run in sys.argv[2:]:
        print("##", Path(run).name)
        for k, v in rows(unpack(sys.argv[1], Path(run, "changed.tgz"))).items():
            new, gone = v - base.get(k, set()), base.get(k, set()) - v
            if new or gone: print(f"  {k[0]}.{k[1]}: +{len(new)} -{len(gone)}", *(r[:260] for r in sorted(new)[:3]), sep="\n     ")
