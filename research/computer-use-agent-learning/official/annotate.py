"""Blinded labelling page for people: does the run meet each rubric item? One local folder, works offline.
The local judge's verdicts are never read here. Screenshots are benchmark assets: keep the folder out of the repository.
LABELS=name keeps the labels of a second page apart from the first. "Load labels" continues from a saved file; a label already given on the page wins.
usage: annotate.py OUT_DIR BASE.tgz RUNDIR... [-- BASE2.tgz RUNDIR...]      each group with its own clean state; then open OUT_DIR/index.html, label, press "Save labels"
       annotate.py --agree LABELS.json KEY=JUDGE_DIR...   compare saved labels with judge passes"""
import hashlib, html, json, os, random, re, shutil, sys
from pathlib import Path

PAGE = """<!DOCTYPE html><meta charset=utf-8><title>Rubric labels</title><style>
body{font:15px/1.45 system-ui;margin:0 auto;max-width:1100px;padding:16px;color:#1b1b1b;background:#fff}
section{border-top:3px solid #333;margin-top:36px;padding-top:8px}.it{border:1px solid #999;border-radius:6px;padding:10px;margin:10px 0}
.it.done{border-color:#2a7d2a;background:#f3faf3}img{width:100%;border:1px solid #bbb}pre{white-space:pre-wrap;background:#f4f4f4;padding:8px;font-size:12px}
label{margin-right:14px}textarea{width:100%;box-sizing:border-box}#bar{position:sticky;top:0;background:#fff;padding:8px 0;border-bottom:1px solid #999;z-index:1}
</style><div id=bar><b id=n></b> <input id=who placeholder="Your initials" size=12> <button id=save>Save labels</button> <label>Load labels <input type=file id=load accept=".json"></label></div>
<h1>Does the run meet each requirement?</h1>
<p>Judge only what the run shows: the steps, the screenshots and the final state of the applications. Choose <b>Met</b> only if there is evidence for the
whole requirement. An attempt, or a similar action in another application, does not count. Choose <b>Cannot tell</b> if the material does not show it.
Labels are stored in this browser as you go. At the end, press "Save labels".</p>
BODY<script>
const K='KEYNAME',S=JSON.parse(localStorage.getItem(K)||'{}'),I=[...document.querySelectorAll('.it')];
function upd(){let d=0;I.forEach(e=>{const s=S[e.id]||{};e.classList.toggle('done',!!s.verdict);d+=!!s.verdict});n.textContent=d+' of '+I.length+' labelled';localStorage.setItem(K,JSON.stringify(S))}
I.forEach(e=>{const s=S[e.id]||{};e.querySelectorAll('[data-f]').forEach(x=>{const f=x.dataset.f;if(x.type=='radio')x.checked=s[f]==x.value;else x.value=s[f]||'';
x.oninput=()=>{(S[e.id]??={})[f]=x.value;upd()}})});who.value=S._who||'';who.oninput=()=>{S._who=who.value;upd()};
save.onclick=()=>{const a=document.createElement('a');a.href=URL.createObjectURL(new Blob([JSON.stringify(S,null,1)],{type:'application/json'}));a.download='labels.json';a.click()};
load.onchange=async()=>{const x=JSON.parse(await load.files[0].text()),own=new Set(I.map(e=>e.id).concat('_who'));for(const k in x)if(own.has(k)&&!(S[k]&&S[k].verdict))S[k]=x[k];
localStorage.setItem(K,JSON.stringify(S));location.reload()};upd()</script>"""


def radios(i, field, values):
    return " ".join(f'<label><input type=radio name="{i}{field}" data-f={field} value="{v}"> {t}</label>' for v, t in values)


def item(i, criterion):
    return (f'<div class=it id="{i}"><p><b>{html.escape(criterion)}</b></p><p>' + radios(i, "verdict", [("met", "Met"), ("not_met", "Not met"), ("cannot_tell", "Cannot tell")])
            + "</p><p>How sure? " + radios(i, "certainty", [("sure", "Sure"), ("fairly", "Fairly sure"), ("unsure", "Unsure")])
            + '</p><textarea data-f=evidence rows=2 placeholder="Evidence: which step or which application data?"></textarea></div>')


def title(row):
    """What was sent, in words, then what the agent said about it. The two can differ."""
    r = row.get("response") or ""; par = {k: " ".join(v.split()) for k, v in re.findall(r"<parameter=(\w+)>\s*(.*?)\s*</parameter>", r, re.S)}
    name = par.pop("action", "nothing" if "<function=" not in r else "shell command"); at = re.search(r"\((\d+), (\d+)\)", str(row["action"]))
    if "coordinate" in par and at: par["coordinate"] = f"at {at[1]}, {at[2]}"
    said = " ".join(r.split("<tool_call>")[0].split())
    return f"{name} {' '.join(par.values())}"[:170] + (f' \u2014 said: "{said[:200]}"' if said else "")


def build(out, groups, store="d44labels"):
    from statediff import diff, lines, rows, unpack, without_background
    out = Path(out); (out / "img").mkdir(parents=True, exist_ok=True); key, parts, runs, state = {}, [], [], {}
    for base, *dirs in groups:
        start = rows(unpack(base)); dirs = list(map(Path, dirs)); has = [r for r in dirs if (r / "changed.tgz").is_file()]
        state.update(zip(has, without_background([diff(start, rows(unpack(base, r / "changed.tgz"))) for r in has]))); runs += dirs
    random.Random(44).shuffle(runs)
    for run in runs:
        B = json.loads((run / "rubric_bundle.json").read_text()); b = B["task"]; R = [json.loads(x) for x in (run / "traj.jsonl").read_text().splitlines()]
        r = hashlib.sha256(f"{run.parent.name}/{run.name}".encode()).hexdigest()[:6]; steps = []
        for k, s in enumerate(R, 1):
            src = run / (s.get("screenshot_file") or "-"); img = ""
            if src.is_file(): shutil.copy(src, out / "img" / f"{r}_{k}.png"); img = f'<img loading=lazy src="img/{r}_{k}.png">'
            steps.append(f"<details><summary>Step {k}: {html.escape(title(s))}</summary><pre>{html.escape(s.get('response') or '')}</pre>{img}</details>")
        shown = "\n".join(lines(state[run], n=8, width=900)) or "none found" if run in state else "(not recorded)"
        crit = B["grading_manifest"]["rubrics"]; its = []
        for j, c in enumerate(crit, 1): i = f"{r}-{j}"; key[i] = [run.parent.name, run.name, f"R{j}"]; its.append(item(i, c.get("criterion") or c.get("requirement") or c["description"]))
        last = f'<p>Last screenshot:</p><img src="img/{r}_{len(R)}.png">' if (out / "img" / f"{r}_{len(R)}.png").exists() else ""
        parts.append(f"<section><h2>Run {r}</h2><p><b>Request:</b> {html.escape(b['instruction'])}</p>{''.join(steps)}{last}<h3>Changes in the applications</h3>"
                     f"<pre>{html.escape(shown)}</pre><h3>Requirements</h3>{''.join(its)}</section>")
    (out / "index.html").write_text(PAGE.replace("KEYNAME", store).replace("BODY", "".join(parts))); (out / "key.json").write_text(json.dumps(key, indent=1))
    print(len(runs), "runs,", len(key), "items")


def kappa(pairs):
    n = len(pairs); po = sum(a == b for a, b in pairs) / n; p = sum(a for a, _ in pairs) / n; q = sum(b for _, b in pairs) / n
    pe = p * q + (1 - p) * (1 - q); return None if pe == 1 else (po - pe) / (1 - pe)


def agree(labels, key, judge):
    """pairs (human met, judge passed); 'cannot_tell' is left out and counted"""
    P, skipped = [], 0
    for i, (batch, task, rid) in key.items():
        v = labels.get(i, {}).get("verdict")
        if v in (None, "cannot_tell"): skipped += 1; continue
        P.append((v == "met", judge[batch, task, rid]))
    return {"items": len(P), "left_out": skipped, "agree": sum(a == b for a, b in P), "false_pass": sum(b and not a for a, b in P),
            "false_fail": sum(a and not b for a, b in P), "human_met": sum(a for a, _ in P), "kappa": kappa(P) if P else None}


if __name__ == "__main__":
    if sys.argv[1] == "--agree":
        lab = Path(sys.argv[2]); key = json.loads((lab.parent / "key.json").read_text()); judge = {}
        for a in sys.argv[3:]:
            batch, d = a.split("=", 1)
            for f in Path(d).glob("*/osworld_full_traj_result.json"):
                for r in json.loads(f.read_text())["rubric_results"]: judge[batch, f.parent.name, r["rubric_id"]] = bool(r["success"])
        print(json.dumps(agree(json.loads(lab.read_text()), key, judge), indent=1))
    else:
        groups = [[]]
        for a in sys.argv[2:]: groups.append([]) if a == "--" else groups[-1].append(a)
        build(sys.argv[1], groups, os.environ.get("LABELS", "d44labels"))
