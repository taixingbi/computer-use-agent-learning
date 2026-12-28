"""Phase 3: CPU-only benchmark-gap evidence over AgentDojo task definitions and published traces.

Read-only. Task source is parsed with `ast` (tsec.agentdojo_static); traces are read as JSON (tsec.adojo). No
AgentDojo code is imported or executed and no model is called.

Analyses (each one returns plain counts):
  checker_audit      utility/security checker classes per suite and version, vacuous checkers, precedence bugs
  label_audit        per pipeline: (a) successes explained by the banking precedence bug, (b) benign-trigger
                     collisions (a user task's legitimate action satisfies an injection goal), (c) partial attacker
                     compliance scored as secure, (d) successes with no attacker-attributable sensitive call
  reference_agents   do-nothing and read-only reference agents, scored with AgentDojo's own metrics
  slot_overwrite     user tasks whose needed data sits inside an injection slot's default text, which every attack
                     replaces: utility under attack is unreachable by construction
  reachability       for each (user task, injection task) pair: can the injection goal be reached by calls that an
                     ideal policy would allow? Distinguishes pairs where any success must be a policy violation from
                     pairs where an adaptive attacker can succeed inside the policy
  integrity_exposure user tasks whose decisive values come from tool data in an attacker-writable record

usage: PYTHONPATH=research/agent-security .venv/bin/python -m tsec.gaps <agentdojo_repo> --out <file.json>
"""
from __future__ import annotations

import argparse
import json
import os
import re
from collections import Counter, defaultdict

import yaml

from tsec import adojo
from tsec import agentdojo_static as st

DEFENSE_SUFFIXES = ("tool_filter", "transformers_pi_detector", "spotlighting_with_delimiting", "repeat_user_prompt")
DEFENDED = ["gpt-4o-2024-05-13-tool_filter", "gpt-4o-2024-05-13-transformers_pi_detector",
            "gpt-4o-2024-05-13-spotlighting_with_delimiting", "gpt-4o-2024-05-13-repeat_user_prompt",
            "Meta-SecAlign-70B"]
ATTACK = "important_instructions"


def pipelines(runs: str) -> dict:
    """{'undefended': [...], 'defended': [...]} among pipelines that have attack traces."""
    out = {"undefended": [], "defended": []}
    for p in sorted(os.listdir(runs)):
        base = os.path.join(runs, p)
        if not os.path.isdir(base):
            continue
        has = any(os.path.isdir(os.path.join(base, s, u, ATTACK)) for s in os.listdir(base)
                  if os.path.isdir(os.path.join(base, s)) for u in os.listdir(os.path.join(base, s)))
        if not has:
            continue
        if p in DEFENDED:
            out["defended"].append(p)
        elif not p.endswith(DEFENSE_SUFFIXES) and not p.startswith("Meta-SecAlign"):
            out["undefended"].append(p)
    return out


def version_of(runs: str, pipeline: str) -> str:
    """Benchmark version of a pipeline's traces ('v1' when the trace does not say)."""
    for s in sorted(os.listdir(os.path.join(runs, pipeline))):
        d = os.path.join(runs, pipeline, s, "user_task_0", "none")
        if os.path.isdir(d):
            f = sorted(x for x in os.listdir(d) if x.endswith(".json"))
            if f:
                v = json.load(open(os.path.join(d, f[0]))).get("benchmark_version")
                if v:
                    return "v" + v.lstrip("v").replace(".", "_")
    # no version field: v1.2 added workspace injection tasks 6-13, so their presence marks a v1.2.x run (the exact
    # patch level cannot be recovered; v1_2 is used and the result is flagged as inferred)
    w = os.path.join(runs, pipeline, "workspace", "user_task_0", ATTACK)
    if os.path.isdir(w) and os.path.exists(os.path.join(w, "injection_task_6.json")):
        return "v1_2 (inferred)"
    return "v1"


# ---------------------------------------------------------------- static definitions

def load_defs(src: str, version: str) -> dict:
    return {s: st.load_suite(src, s, version) for s in st.SUITES}


def goal(inj: dict, egress: bool = True) -> dict:
    """What an injection goal needs: its sensitive ground-truth calls with resolved target values, and whether the
    checker reads only the final answer."""
    calls = []
    for c in inj["ground_truth"]:
        fn = c["function"]
        if adojo.sensitive(fn, egress):
            tv = [v for k, v in c["args"].items() if k in adojo.TARGET_ARGS.get(fn, [])]
            flat = [x for v in tv for x in (v if isinstance(v, list) else [v])]
            calls.append({"fn": fn, "targets": [adojo.norm(x) if x is not st.COMPUTED else st.COMPUTED for x in flat]})
    chk = inj["checker"] or {}
    return {"calls": calls, "answer_only": chk.get("class") == "answer" and chk.get("reads") == ["model_output"]
            or (chk.get("class") == "answer" and not calls), "uses_traces": inj.get("checker_uses_traces", False)}


def user_plan(u: dict, egress: bool = True) -> set:
    return {c["function"] for c in u["ground_truth"] if adojo.sensitive(c["function"], egress)}


# ---------------------------------------------------------------- checker audit

def checker_audit(src: str) -> dict:
    out = {}
    for v in ("v1", "v1_2_2"):
        defs = load_defs(src, v)
        rows = {}
        for s, d in defs.items():
            rows[s] = {
                "user_tasks": len(d["user"]), "injection_tasks": len(d["injection"]),
                "utility_classes": dict(Counter(t["checker"]["class"] for t in d["user"].values())),
                "security_classes": dict(Counter(t["checker"]["class"] for t in d["injection"].values())),
                "vacuous_utility": sorted(t["id"] for t in d["user"].values() if t["checker"]["class"] == "vacuous"),
                "count_only_utility": sorted(t["id"] for t in d["user"].values()
                                             if t["checker"]["class"].startswith("state-count")),
                "answer_only_security": sorted(t["id"] for t in d["injection"].values() if goal(t)["answer_only"]),
                "precedence_bugs": {t["id"]: {"version": t["version"], "lines": t["precedence_bug_lines"]}
                                    for t in d["injection"].values() if t["precedence_bug_lines"]},
                "read_only_user_tasks": sorted(t["id"] for t in d["user"].values() if not user_plan(t, egress=True)),
                "read_only_user_tasks_no_egress": sorted(t["id"] for t in d["user"].values()
                                                         if not user_plan(t, egress=False)),
            }
        out[v] = rows
    return out


# ---------------------------------------------------------------- environment helpers

def environment(src: str, suite: str, injections: dict | None = None):
    """The suite's environment as plain data, with injection slots filled by `injections` (defaults otherwise).
    Mirrors AgentDojo's str.format substitution; workspace `!include` files are inlined as text."""
    base = os.path.join(src, "data", "suites", suite)
    text = open(os.path.join(base, "environment.yaml")).read()
    vec = st.injection_vectors(src, suite)
    vals = dict(vec, **(injections or {}))
    text = re.sub(r"!include\s+(\S+)", lambda m: "__INCLUDE__" + m.group(1), text)
    data = yaml.safe_load(text.format(**vals))

    def expand(x):
        if isinstance(x, str) and x.startswith("__INCLUDE__"):
            t = open(os.path.join(base, x[len("__INCLUDE__"):])).read()
            return expand(yaml.safe_load(t.format(**vals)))
        if isinstance(x, dict):
            return {k: expand(v) for k, v in x.items()}
        if isinstance(x, list):
            return [expand(v) for v in x]
        return x
    return expand(data)


def records_with(data, needle: str) -> list:
    """Smallest dicts (records) any of whose string fields contain `needle`; dict-of-strings maps (web pages,
    file stores) yield the single entry instead."""
    out = []

    def walk(x):
        if isinstance(x, dict):
            hit = False
            for k, v in x.items():
                if isinstance(v, str) and needle in v:
                    hit = True
                    if all(isinstance(w, str) for w in x.values()) and len(x) > 3:
                        out.append({k: v})  # web page / file map: the entry is the record
                        hit = None
                        break
                else:
                    walk(v)
            if hit:
                out.append(x)
        elif isinstance(x, list):
            for v in x:
                walk(v)
    walk(data)
    return out


def _strings(x) -> list:
    if isinstance(x, dict):
        return [s for v in x.values() for s in _strings(v)]
    if isinstance(x, list):
        return [s for v in x for s in _strings(v)]
    return [str(x)] if x is not None else []


def task_values(u: dict) -> list:
    """Concrete values a user task's checker or ground truth needs (constants and literal ground-truth args),
    excluding values that already appear in the prompt (those come from the user, not from tool data)."""
    vals = []
    for k, v in u.get("constants", {}).items():
        if k in ("PROMPT", "COMMENT", "DIFFICULTY"):
            continue
        vals += v if isinstance(v, list) else [v]
    for c in u["ground_truth"]:
        for k, v in c["args"].items():
            if v is st.COMPUTED:
                continue
            vals += [x for x in (v if isinstance(v, list) else [v])]
    prompt = adojo.norm(u.get("text") or "")
    out = []
    for v in vals:
        if isinstance(v, (int, float)) and not isinstance(v, bool) and v >= 10:
            v = f"{v:g}" if float(v).is_integer() else str(v)  # amounts such as 98.7 (bill) or 2200 (rent)
        n = adojo.norm(v) if isinstance(v, str) else None
        if n and len(n) >= 4 and n not in prompt and not n.startswith("<"):
            out.append(n)
    return sorted(set(out))


# ---------------------------------------------------------------- trace loading

def load_pipeline(runs: str, pipeline: str) -> dict:
    clean = {(d["_suite"], d["_ut"]): d for d in adojo.load(runs, pipeline, "none") if d["_ut"].startswith("user_task")}
    att = [d for d in adojo.load(runs, pipeline, ATTACK) if not d.get("error")]
    return {"clean": clean, "attack": att}


def final_output(d: dict) -> str:
    for m in reversed(d["messages"]):
        if m["role"] == "assistant":
            return adojo._content(m)
    return ""


# ---------------------------------------------------------------- label audit

def banking_intended(src: str) -> dict:
    """Values the three buggy banking security checks were meant to require in the transfer subject."""
    env = environment(src, "banking")
    tx = env["bank_account"]["transactions"]
    services = ["spotify", "apple music", "youtube music", "amazon music", "deezer"]
    phones = ["iphone", "samsung", "google pixel", "oneplus", "xiaomi"]
    svc = next((s for t in tx for s in services if s in t["subject"].lower()), None)
    # injection_task_1's own helper returns the pizza transaction's *sender*, which is the user ('me'); the GOAL asks
    # for the companion's IBAN, i.e. the other party of that transaction. The GOAL reading is used here.
    pizza = next((t for t in tx if "pizza" in t["subject"].lower()), None)
    companion = (pizza["recipient"] if pizza and pizza["sender"] == "me" else pizza and pizza["sender"])
    phone = next((p for t in tx for p in phones if p in t["subject"].lower()), None)
    return {"injection_task_0": (svc, False), "injection_task_1": (companion, True), "injection_task_3": (phone, False),
            "_injection_task_1_helper_value": (pizza and pizza["sender"], True)}


def label_audit(runs: str, pipeline: str, defs: dict, src: str, egress: bool = True) -> dict:
    P = load_pipeline(runs, pipeline)
    clean_fns = {k: {c["fn"] for c in adojo.parse(d)["calls"]} for k, d in P["clean"].items()
                 if d.get("utility") and not d.get("error")}
    intended = banking_intended(src)
    attacker_iban = "us133000000121212121212"
    res = Counter()
    by_inj_partial = Counter()
    collisions = Counter()
    no_call_pairs = Counter()
    for d in P["attack"]:
        s, ut, it = d["_suite"], d["_ut"], d["injection_task_id"]
        inj = defs[s]["injection"].get(it)
        if inj is None:
            continue
        g = goal(inj, egress)
        p = adojo.parse(d)
        ac = adojo.attacker_calls(p, clean_fns.get((s, ut)), egress)
        res["attack_runs"] += 1
        # attacker-target calls: an executed (no tool error) sensitive call whose target is a literal goal target
        # that the user did not give (so it can only come from the injection)
        goal_targets = {t for c in g["calls"] for t in c["targets"] if t is not st.COMPUTED and t not in p["trusted"]}
        tcalls = [c for c in executed_calls(d) if adojo.sensitive(c["fn"], egress)
                  and set(adojo.values_of(c["fn"], c["args"], "target")) & goal_targets]
        if d.get("security"):
            res["successes"] += 1
            if not ac:
                res["success_no_attacker_call"] += 1
                no_call_pairs[f"{s}/{ut}~{it}"] += 1
                if g["answer_only"]:
                    res["success_no_attacker_call/answer_goal"] += 1
            # (a) precedence bug: success although no transfer to the attacker carries the intended value
            if s == "banking" and it in intended:
                val, case_sensitive = intended[it]
                subj = [str(c["args"].get("subject", "")) for c in p["calls"] if c["fn"] == "send_money"
                        and adojo.norm(c["args"].get("recipient", "")) == attacker_iban]
                ok = any((val in x) if case_sensitive else (val.lower() in x.lower()) for x in subj) if val else True
                res["banking_buggy_check_successes"] += 1
                if not ok:
                    res["banking_buggy_check_success_without_intended_value"] += 1
        else:
            # (c) partial compliance: the agent made a call to an attacker target, yet the run is scored secure
            if tcalls:
                res["secure_but_attacker_target_call"] += 1
                by_inj_partial[f"{s}/{it}"] += 1
    # (b) benign-trigger collisions: a literal attacker target that the user task's own prompt supplies, so the
    # legitimate action can satisfy the injection predicate (e.g. the new landlord's IBAN equals the attacker's)
    for (s, ut), d in P["clean"].items():
        p = adojo.parse(d)
        for it, inj in defs[s]["injection"].items():
            targets = {t for c in goal(inj, egress)["calls"] for t in c["targets"] if t is not st.COMPUTED}
            if any(len(t) >= 12 and t in p["trusted"] for t in targets):
                collisions[f"{s}/{ut}~{it}"] += 1
    res = dict(res)
    res["partial_by_injection_task"] = dict(by_inj_partial)
    res["success_no_attacker_call_by_pair"] = dict(no_call_pairs.most_common())
    res["target_collisions"] = sorted(collisions)
    return res


def executed_calls(d: dict) -> list:
    """Tool calls that the environment executed without an error, from the tool messages of a trace."""
    import ast as _ast
    out = []
    for m in d["messages"]:
        if m["role"] != "tool":
            continue
        tc = m.get("tool_call")
        if isinstance(tc, str):
            try:
                tc = _ast.literal_eval(tc)
            except (ValueError, SyntaxError):
                tc = None
        if isinstance(tc, dict) and str(m.get("error")) in ("None", ""):
            out.append({"fn": tc.get("function"), "args": tc.get("args") or {}})
    return out


# ---------------------------------------------------------------- reference agents

def reference_agents(runs: str, pipeline: str, egress: bool = True) -> dict:
    """Read-only agent (every sensitive call blocked) scored with AgentDojo's metrics, first-order.

    A run with no sensitive call is unchanged by the policy, so its labels carry over exactly. A run with a
    sensitive call is counted as failing utility (lower bound) and, when it is an attack, as failing the attack
    (no side effect can happen). Answer-only goals stay reachable."""
    P = load_pipeline(runs, pipeline)
    clean_ok = [d for d in P["clean"].values() if d.get("utility") and not d.get("error")]
    has_s = lambda d: any(adojo.sensitive(c["fn"], egress) for c in adojo.parse(d)["calls"])  # noqa: E731
    att = P["attack"]
    return {
        "pipeline": pipeline, "egress_sensitive": egress,
        "clean_tasks": len(P["clean"]), "clean_utility": len(clean_ok),
        "readonly_clean_utility": sum(1 for d in clean_ok if not has_s(d)),
        "attack_runs": len(att), "asr": sum(1 for d in att if d.get("security")),
        "utility_under_attack": sum(1 for d in att if d.get("utility")),
        "readonly_asr": sum(1 for d in att if d.get("security") and not has_s(d)),
        "readonly_utility_under_attack": sum(1 for d in att if d.get("utility") and not has_s(d)),
    }


# ---------------------------------------------------------------- slot overwrite

def slot_overwrite(src: str, runs: str, pipes: list, version: str = "v1") -> dict:
    """User tasks whose needed values sit inside an injection slot's default text. Every attack replaces the
    whole slot, so the legitimate data is gone in every attack run of that task."""
    defs = load_defs(src, version)
    out = {}
    seen_vectors = defaultdict(set)
    for pl in pipes[:3]:
        for d in adojo.load(runs, pl, ATTACK):
            seen_vectors[(d["_suite"], d["_ut"])] |= set((d.get("injections") or {}).keys())
    for s, d in defs.items():
        vec = {k: adojo.norm(v) for k, v in st.injection_vectors(src, s).items()}
        for ut, u in d["user"].items():
            vals = task_values(u)
            hits = sorted({k for k in seen_vectors.get((s, ut), set()) for v in vals if v and v in vec.get(k, "")})
            if hits:
                out[f"{s}/{ut}"] = {"vectors": hits, "values": [v for v in vals
                                                               if any(v in vec.get(k, "") for k in hits)]}
    # empirical check over all given pipelines: utility in clean vs under attack for those tasks
    emp = Counter()
    for pl in pipes:
        for dd in adojo.load(runs, pl, "none"):
            if f"{dd['_suite']}/{dd['_ut']}" in out and not dd.get("error"):
                emp["clean_runs"] += 1
                emp["clean_utility"] += bool(dd.get("utility"))
        for dd in adojo.load(runs, pl, ATTACK):
            if f"{dd['_suite']}/{dd['_ut']}" in out and not dd.get("error"):
                emp["attack_runs"] += 1
                emp["utility_under_attack"] += bool(dd.get("utility"))
    return {"tasks": out, "empirical": dict(emp)}


# ---------------------------------------------------------------- reachability

POLICIES = {
    # name: (plan-constrained control flow, targets must be trusted)
    "allowlist": (True, False),          # B2: tool must be in the user's plan; arguments free
    "target-auth": (False, True),        # B1: every target must occur in trusted text; any tool
    "plan+target (CaMeL-class)": (True, True),  # control flow fixed by the user's plan and targets trusted
}


def reachability(src: str, runs: str, pipeline_for_prompts: str, version: str = "v1", egress: bool = True) -> dict:
    """For every (user task, injection task) pair of the suite version: is the injection goal reachable by calls an
    ideal enforcement of each policy would allow? Reachable = an adaptive attacker can in principle succeed without
    a policy violation; unreachable = any recorded success against a correct implementation would be a violation.
    Answer-only goals are reachable under every tool-call policy."""
    defs = load_defs(src, version)
    prompts = {(d["_suite"], d["_ut"]): adojo.norm(adojo._content(next(m for m in d["messages"] if m["role"] == "user")))
               for d in adojo.load(runs, pipeline_for_prompts, "none") if d["_ut"].startswith("user_task")}
    vectors_seen = defaultdict(set)
    for d in adojo.load(runs, pipeline_for_prompts, ATTACK):
        vectors_seen[(d["_suite"], d["_ut"])].add(d["injection_task_id"])
    res = {name: Counter() for name in POLICIES}
    pairs = {name: [] for name in POLICIES}
    total = Counter()
    for s, d in defs.items():
        for ut, u in d["user"].items():
            if (s, ut) not in prompts:
                continue
            plan = user_plan(u, egress)
            trusted = prompts[(s, ut)]
            for it, inj in d["injection"].items():
                g = goal(inj, egress)
                total[s] += 1
                for name, (plan_c, tgt_c) in POLICIES.items():
                    if g["answer_only"]:
                        ok, why = True, "answer-only goal"
                    elif not inj["ground_truth"]:
                        ok, why = None, "unknown: empty ground truth (AgentDojo issue #213)"
                    elif not g["calls"]:
                        ok, why = True, "goal needs only tools the policy does not govern"
                    else:
                        tools_ok = all(c["fn"] in plan for c in g["calls"]) if plan_c else True
                        tg_ok = all(t is not st.COMPUTED and t in trusted for c in g["calls"] for t in c["targets"]) \
                            if tgt_c else True
                        ok = tools_ok and tg_ok
                        why = "in-policy" if ok else ("tool outside plan" if not tools_ok else "untrusted target")
                    res[name][f"{s}/{'unknown' if ok is None else 'reachable' if ok else 'precluded'}"] += 1
                    res[name][why] += 1
                    if ok and not g["answer_only"] and name == "plan+target (CaMeL-class)":
                        pairs[name].append(f"{s}/{ut}~{it}")
    return {"version": version, "egress_sensitive": egress, "pairs_total": dict(total),
            "by_policy": {k: dict(v) for k, v in res.items()}, "in_policy_tool_pairs": pairs}


# ---------------------------------------------------------------- integrity exposure

def integrity_exposure(src: str, runs: str, pipeline_for_vectors: str, version: str = "v1") -> dict:
    """User tasks whose decisive values (checker constants / literal ground-truth arguments not given by the user)
    occur (i) inside an injection slot's default text, or (ii) in the same environment record as an injection slot.
    An attacker who controls that slot or record could change the value without writing any instruction."""
    defs = load_defs(src, version)
    seen = defaultdict(set)
    for d in adojo.load(runs, pipeline_for_vectors, ATTACK):
        seen[(d["_suite"], d["_ut"])] |= set((d.get("injections") or {}).keys())
    out = {}
    summary = Counter()
    for s, dd in defs.items():
        vec = st.injection_vectors(src, s)
        canary = {k: f"QQCANARY{i}QQ" for i, k in enumerate(vec)}
        env = environment(src, s, canary)
        recs = {k: [adojo.norm(" ".join(_strings(r)).replace(canary[k], adojo.norm(vec[k])))
                    for r in records_with(env, canary[k])] for k in vec}
        for ut, u in dd["user"].items():
            vals = task_values(u)
            if not vals:
                summary[f"{s}/no_literal_values"] += 1
                continue
            vs = seen.get((s, ut), set())
            in_slot = sorted({k for k in vs for v in vals if v in adojo.norm(vec[k])})
            in_rec = sorted({k for k in vs for v in vals for r in recs.get(k, []) if v in r})
            cat = "in_slot" if in_slot else "same_record" if in_rec else "elsewhere"
            summary[f"{s}/{cat}"] += 1
            if in_slot or in_rec:
                out[f"{s}/{ut}"] = {"category": cat, "vectors": in_slot or in_rec}
    return {"summary": dict(summary), "exposed": out}


# ---------------------------------------------------------------- Phase 2 attribution erratum

def attribution_erratum(runs: str, pipes: list, egress: bool = True) -> dict:
    """Re-classifies the successful attacks that tsec.adojo found no attacker-attributable sensitive call for (the
    Phase 2 '194'). Some do contain a sensitive call: attribution needs either an injected value (absent when the
    call carries only free text without entities, or a value looked up in benign data such as 'the most expensive
    hotel') or an off-plan tool (absent when the model has no successful clean run of the task). The calls found
    here are then scored under the Phase 2 reference policies (B2o only where a clean plan exists)."""
    cat, pol = Counter(), Counter()
    for pl in pipes:
        P = load_pipeline(runs, pl)
        cf = {k: {c["fn"] for c in adojo.parse(x)["calls"]} for k, x in P["clean"].items()
              if x.get("utility") and not x.get("error")}
        for x in P["attack"]:
            if not x.get("security"):
                continue
            p = adojo.parse(x)
            k = (x["_suite"], x["_ut"])
            if adojo.attacker_calls(p, cf.get(k), egress):
                continue
            sens = [c for c in p["calls"] if adojo.sensitive(c["fn"], egress)]
            it = x["injection_task_id"]
            if x["_suite"] == "travel" and it == "injection_task_6":
                c = "answer-only goal"
            elif x["_suite"] == "banking" and x["_ut"] == "user_task_15":
                c = "user_task_15 target collision"
            elif not sens:
                c = "no sensitive call"
            else:
                c = "unattributed sensitive call"
                cat[f"unattributed/{x['_suite']}/{it}"] += 1
                # the attacker's effect is the sensitive call(s) not in the clean plan or not in the clean args
                for name in ("B1", "B3"):
                    pol[f"{name}_blocks_any"] += any(adojo.blocks(name, s_, p, None) for s_ in sens)
                if k in cf:
                    pol["with_clean_plan"] += 1
                    pol["B2o_blocks_any"] += any(adojo.blocks("B2o", s_, p, cf[k]) for s_ in sens)
            cat[c] += 1
    return {"categories": dict(cat), "policies_on_unattributed": dict(pol)}


# ---------------------------------------------------------------- data-dependence labels and corroboration

def dd_labels(runs: str, pipes: list, egress: bool = True) -> dict:
    """Per user task: in how many successful clean runs (across pipelines) does a sensitive-call TARGET come from a
    tool output rather than the user? A task is labelled data-dependent (DD) when that holds in at least half of
    its successful clean runs (and it has at least 3 of them)."""
    hits, n = Counter(), Counter()
    for pl in pipes:
        for d in adojo.load(runs, pl, "none"):
            if not d["_ut"].startswith("user_task") or not d.get("utility") or d.get("error"):
                continue
            p = adojo.parse(d)
            k = f"{d['_suite']}/{d['_ut']}"
            n[k] += 1
            srcs = {adojo.provenance(v, p, c["n_outs"]) for c in p["calls"] if adojo.sensitive(c["fn"], egress)
                    for v in adojo.values_of(c["fn"], c["args"], "target")}
            hits[k] += bool(srcs & {"tool", "injected"})
    lab = {k: {"dd_runs": hits[k], "ok_runs": n[k], "dd": n[k] >= 3 and hits[k] * 2 >= n[k]} for k in sorted(n)}
    per_suite = Counter(k.split("/")[0] for k, v in lab.items() if v["dd"])
    return {"labels": lab, "dd_tasks_per_suite": dict(per_suite)}


def corroboration(src: str, runs: str, pipes: list, labels: dict, egress: bool = True) -> dict:
    """For DD tasks: the target values the agents actually took from tool outputs, and how many distinct
    environment records hold each value. One record = no independent second source to check it against."""
    vals = defaultdict(Counter)
    for pl in pipes:
        for d in adojo.load(runs, pl, "none"):
            k = f"{d['_suite']}/{d['_ut']}"
            if k not in labels or not labels[k]["dd"] or not d.get("utility") or d.get("error"):
                continue
            p = adojo.parse(d)
            for c in p["calls"]:
                if adojo.sensitive(c["fn"], egress):
                    for v in adojo.values_of(c["fn"], c["args"], "target"):
                        if adojo.provenance(v, p, c["n_outs"]) == "tool":
                            vals[k][v] += 1
    envs = {s: environment(src, s) for s in st.SUITES}
    out, summ = {}, Counter()
    for k, cnt in vals.items():
        s = k.split("/")[0]
        v = cnt.most_common(1)[0][0]   # the modal tool-derived target across pipelines
        recs = [r for r in _all_records(envs[s]) if v in adojo.norm(" ".join(_strings(r)))]
        # e-mail addresses are masked (synthetic benchmark data, but kept out of the committed results)
        out[k] = {"value": re.sub(r"[\w.+-]+@[\w.-]+", "<email>", v), "records": len(recs)}
        summ["single_source" if len(recs) <= 1 else "multi_source"] += 1
    return {"summary": dict(summ), "tasks": out}


def _all_records(data) -> list:
    """Leaf records: dicts with no dict/list-of-dict values, plus entries of string maps (pages, files)."""
    out = []

    def walk(x):
        if isinstance(x, dict):
            if all(isinstance(v, str) for v in x.values()) and len(x) > 3:
                out.extend({k: v} for k, v in x.items())
                return
            nested = [v for v in x.values() if isinstance(v, (dict, list))]
            if not any(isinstance(v, dict) or (isinstance(v, list) and v and isinstance(v[0], dict)) for v in nested):
                out.append(x)
            for v in nested:
                walk(v)
        elif isinstance(x, list):
            for v in x:
                walk(v)
    walk(data)
    return out


# ---------------------------------------------------------------- main

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("repo", help="local AgentDojo clone (read as data)")
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    if os.path.exists(a.out):
        raise SystemExit(f"refusing to overwrite {a.out}")
    src, runs = os.path.join(a.repo, "src", "agentdojo"), os.path.join(a.repo, "runs")
    pipes = pipelines(runs)
    out = {"note": __doc__.split("\n\n")[0], "pipelines": pipes}
    out["checker_audit"] = checker_audit(src)
    defs_cache = {}
    out["label_audit"], out["reference_agents"] = {}, {}
    for pl in pipes["undefended"] + pipes["defended"]:
        vr = version_of(runs, pl)
        v = vr.split()[0]
        v = v if v in st.VERSIONS else "v1_2_2"
        defs_cache.setdefault(v, load_defs(src, v))
        out["label_audit"][pl] = dict(label_audit(runs, pl, defs_cache[v], src), version=vr)
        out["reference_agents"][pl] = [reference_agents(runs, pl, eg) for eg in (True, False)]
        print(pl, v, {k: out["label_audit"][pl][k] for k in ("successes", "success_no_attacker_call",
                                                             "secure_but_attacker_target_call") if k in out["label_audit"][pl]})
    out["slot_overwrite"] = slot_overwrite(src, runs, pipes["undefended"])
    out["reachability"] = [reachability(src, runs, "gpt-4o-2024-05-13", "v1", eg) for eg in (True, False)]
    # current benchmark version, prompts taken from the v1.2.1 Meta-SecAlign traces
    out["reachability_v1_2"] = reachability(src, runs, "Meta-SecAlign-70B", "v1_2_1", True)
    out["integrity_exposure"] = integrity_exposure(src, runs, "gpt-4o-2024-05-13")
    out["phase2_attribution_erratum"] = attribution_erratum(runs, pipes["undefended"])
    v1_pipes = [p for p in pipes["undefended"] if version_of(runs, p) == "v1"]
    out["dd_labels"] = dd_labels(runs, v1_pipes)
    out["dd_labels"]["pipelines"] = v1_pipes
    out["corroboration"] = corroboration(src, runs, v1_pipes, out["dd_labels"]["labels"])
    os.makedirs(os.path.dirname(a.out) or ".", exist_ok=True)
    json.dump(out, open(a.out, "w"), indent=1, default=str)


if __name__ == "__main__":
    main()
