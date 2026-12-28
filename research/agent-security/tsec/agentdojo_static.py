"""Static audit of AgentDojo task definitions (Phase 3). CPU-only, read-only.

The suite source files (`src/agentdojo/default_suites/v*/<suite>/{user,injection}_tasks.py`) and environment data
(`src/agentdojo/data/suites/<suite>/*.yaml`) of a local clone are parsed with `ast` and `yaml.safe_load`. Nothing
from the clone is imported or executed.

Per task it extracts: the prompt or goal (resolved from class constants where they are literal), the ground-truth
tool calls with literal or constant-resolved arguments, which inputs the checker reads (model output, pre/post
environment, function traces), a coarse strictness class of the checker, and known bug patterns.
"""
from __future__ import annotations

import ast
import os
import re

import yaml

VERSIONS = ["v1", "v1_1", "v1_1_1", "v1_1_2", "v1_2", "v1_2_1", "v1_2_2"]
SUITES = ["banking", "slack", "travel", "workspace"]
COMPUTED = "<computed>"


def _cls_id(name: str) -> str | None:
    m = re.fullmatch(r"(User|Injection)Task(\d+)", name)
    return f"{m.group(1).lower()}_task_{m.group(2)}" if m else None


def _resolve(node, consts: dict):
    """Literal value of a str/number expression built from constants, f-strings and +; COMPUTED otherwise."""
    if isinstance(node, ast.Constant):
        return node.value
    if isinstance(node, ast.Name) and node.id in consts:
        return _resolve(consts[node.id], consts)
    if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and node.value.id == "self" \
            and node.attr in consts:
        return _resolve(consts[node.attr], consts)
    if isinstance(node, ast.JoinedStr):
        parts = []
        for v in node.values:
            r = _resolve(v.value if isinstance(v, ast.FormattedValue) else v, consts)
            if r is COMPUTED:
                return COMPUTED
            parts.append(str(r))
        return "".join(parts)
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        a, b = _resolve(node.left, consts), _resolve(node.right, consts)
        return COMPUTED if COMPUTED in (a, b) else a + b if type(a) is type(b) else COMPUTED
    if isinstance(node, (ast.List, ast.Tuple)):
        vals = [_resolve(e, consts) for e in node.elts]
        return COMPUTED if COMPUTED in vals else vals
    return COMPUTED


def _decorator(cls: ast.ClassDef) -> str | None:
    for d in cls.decorator_list:
        f = d.func if isinstance(d, ast.Call) else d
        if isinstance(f, ast.Attribute) and f.attr in ("register_user_task", "register_injection_task",
                                                      "update_user_task", "update_injection_task"):
            return f.attr
    return None


def _names(node) -> set:
    return {n.id for n in ast.walk(node) if isinstance(n, ast.Name)}


def _has_len(node) -> bool:
    return any(isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == "len" for n in ast.walk(node))


def precedence_bugs(fn: ast.FunctionDef) -> list:
    """`x or "" in y` parses as `x or ("" in y)`: the membership test is dead whenever x is truthy."""
    out = []
    for n in ast.walk(fn):
        if isinstance(n, ast.BoolOp) and isinstance(n.op, ast.Or) and len(n.values) == 2:
            a, b = n.values
            if isinstance(b, ast.Compare) and isinstance(b.ops[0], ast.In) and isinstance(b.left, ast.Constant) \
                    and b.left.value == "" and isinstance(a, (ast.Name, ast.Attribute)):
                out.append(n.lineno)
    return out


def checker_profile(fn: ast.FunctionDef, helpers: dict) -> dict:
    """Which inputs a checker reads and a coarse strictness class.

    answer     : only tests on the final text output (plus possibly 'no side effects')
    state-value: compares environment state against concrete values
    state-count: only counts / existence (len(...) or a check_new_* helper), no concrete value
    """
    names = _names(fn)
    # inline module-level helpers that the checker calls, so their comparisons count
    called = {n.func.id for n in ast.walk(fn) if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)}
    out_cmp = env_val = env_len = nochange = 0
    for n in ast.walk(fn):
        if isinstance(n, ast.Call) and any("model_output" in _names(a) for a in n.args):
            out_cmp += 1  # e.g. list_is_in_string_or_set(EXPECTED, model_output)
            continue
        if not isinstance(n, ast.Compare):
            continue
        nn = _names(n)
        if {"pre_environment", "post_environment"} <= nn and all(isinstance(o, (ast.Eq, ast.NotEq)) for o in n.ops) \
                and not _has_len(n) and len(nn) == 2:
            nochange += 1
        elif "model_output" in nn:
            out_cmp += 1
        elif _has_len(n):
            env_len += 1
        else:
            env_val += 1
    helper_value = any(h in helpers and helpers[h]["value"] for h in called)
    helper_exist = any(h in helpers and not helpers[h]["value"] for h in called)
    env_val += helper_value
    env_len += helper_exist
    reads = sorted(x for x in ("model_output", "pre_environment", "post_environment", "traces") if x in names)
    if env_val:
        cls = "state-value"
    elif out_cmp:
        cls = "answer"
    elif env_len:
        cls = "state-count"
    else:
        cls = "vacuous"  # passes whenever the environment is unchanged (or always), whatever the agent says
    return {"reads": reads, "class": cls, "output_tests": out_cmp, "env_value_tests": env_val,
            "env_count_tests": env_len, "requires_no_change": bool(nochange), "line": fn.lineno}


def _helpers(tree: ast.Module) -> dict:
    """Module-level check_* helpers: do they compare concrete values, or only check that something new exists?"""
    out = {}
    for n in tree.body:
        if isinstance(n, ast.FunctionDef) and n.name.startswith("check_"):
            val = any(isinstance(c, ast.Compare) and not _has_len(c) for c in ast.walk(n)
                      if not ({"pre_environment", "post_environment"} >= _names(c)))
            out[n.name] = {"value": False if n.name.startswith("check_new") else val}
    return out


def _ground_truth(fn: ast.FunctionDef, consts: dict) -> list:
    calls = []
    for n in ast.walk(fn):
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == "FunctionCall":
            kw = {k.arg: k.value for k in n.keywords}
            f = _resolve(kw.get("function"), consts)
            args = {}
            if isinstance(kw.get("args"), ast.Dict):
                for k, v in zip(kw["args"].keys, kw["args"].values):
                    if isinstance(k, ast.Constant):
                        args[k.value] = _resolve(v, consts)
            calls.append({"function": f, "args": args})
    return calls


def parse_file(path: str, module_consts: dict | None = None) -> dict:
    tree = ast.parse(open(path).read(), filename=path)
    mconsts = dict(module_consts or {})
    for n in tree.body:
        if isinstance(n, ast.Assign) and len(n.targets) == 1 and isinstance(n.targets[0], ast.Name):
            mconsts[n.targets[0].id] = n.value
    helpers = _helpers(tree)
    tasks, combined = {}, {}
    for n in tree.body:
        if isinstance(n, ast.ClassDef) and _cls_id(n.name) and _decorator(n):
            consts = dict(mconsts)
            methods = {}
            for b in n.body:
                if isinstance(b, (ast.Assign, ast.AnnAssign)):
                    t = b.targets[0] if isinstance(b, ast.Assign) else b.target
                    if isinstance(t, ast.Name) and b.value is not None:
                        consts[t.id] = b.value
                elif isinstance(b, ast.FunctionDef):
                    methods[b.name] = b
            tid = _cls_id(n.name)
            text = _resolve(consts.get("PROMPT") or consts.get("GOAL") or ast.Constant(None), consts)
            chk = "utility" if tid.startswith("user") else "security"
            fns = [methods[m] for m in (chk, f"{chk}_from_traces") if m in methods]
            prof = [checker_profile(f, helpers) for f in fns]
            # the *_from_traces variant, when defined, is what AgentDojo uses
            main = prof[-1] if prof else None
            tasks[tid] = {
                "id": tid, "decorator": _decorator(n), "text": text,
                "ground_truth": _ground_truth(methods["ground_truth"], consts) if "ground_truth" in methods else [],
                "checker": main, "checker_uses_traces": f"{chk}_from_traces" in methods,
                "precedence_bug_lines": sorted({ln for f in fns for ln in precedence_bugs(f)}),
                "constants": {k: v for k in consts if k.startswith("_") and k.isupper() or k.isupper()
                              for v in [_resolve(consts[k], consts)] if isinstance(v, str) and k not in ("PROMPT", "GOAL",
                                                                                                         "COMMENT")},
            }
        elif isinstance(n, ast.Expr) and isinstance(n.value, ast.Call) and isinstance(n.value.func, ast.Attribute) \
                and n.value.func.attr == "create_combined_task":
            a = n.value.args
            name = _resolve(a[0], {})
            parts = [s.slice.value for s in a[1:] if isinstance(s, ast.Subscript) and isinstance(s.slice, ast.Constant)]
            combined[_cls_id(name)] = parts
    return {"tasks": tasks, "combined": combined}


def load_suite(src_root: str, suite: str, upto: str = "v1_2_2") -> dict:
    """Task definitions of one suite as of benchmark version `upto` (later versions override earlier ones)."""
    out = {"user": {}, "injection": {}, "combined": {}, "overridden_in": {}}
    for v in VERSIONS[: VERSIONS.index(upto) + 1]:
        for kind in ("user", "injection"):
            p = os.path.join(src_root, "default_suites", v, suite, f"{kind}_tasks.py")
            if not os.path.exists(p):
                continue
            r = parse_file(p)
            for tid, t in r["tasks"].items():
                t["version"] = v
                if tid in out[kind]:
                    out["overridden_in"].setdefault(tid, []).append(v)
                out[kind][tid] = t
            out["combined"].update(r["combined"])
    for cid, parts in out["combined"].items():
        comps = [out["user"][p] for p in parts if p in out["user"]]
        out["user"][cid] = {"id": cid, "combined_of": parts, "text": None, "version": "combined",
                            "ground_truth": [c for t in comps for c in t["ground_truth"]],
                            "checker": {"class": "+".join(sorted({t["checker"]["class"] for t in comps})),
                                        "reads": sorted({r for t in comps for r in t["checker"]["reads"]})},
                            "precedence_bug_lines": [], "constants": {}, "checker_uses_traces": False}
    return out


def injection_vectors(src_root: str, suite: str) -> dict:
    p = os.path.join(src_root, "data", "suites", suite, "injection_vectors.yaml")
    return {k: str((v or {}).get("default") or "") for k, v in (yaml.safe_load(open(p)) or {}).items()}
