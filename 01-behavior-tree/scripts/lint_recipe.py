#!/usr/bin/env python3
"""Validate a recipe JSON before generating anything.

Usage:
    python scripts/lint_recipe.py assets/recipe.example.json
Exit codes:
    0 = no errors (warnings allowed)
    1 = errors found
    2 = file unreadable / invalid JSON
"""
import json
import sys

REQUIRED_TOP = ("version", "monster", "tree", "skills", "expectations")


def err(msgs, path, msg):
    msgs.append(f"{path}: {msg}")


def check_tree(node, path, msgs, depth=0):
    if depth > 32:
        err(msgs, path, "tree too deep (possible cycle)")
        return
    if not isinstance(node, dict):
        err(msgs, path, "node must be an object")
        return
    ntype = node.get("type")
    if not isinstance(ntype, str) or not ntype.strip():
        err(msgs, path, "missing non-empty 'type'")
    children = node.get("children", [])
    if not isinstance(children, list):
        err(msgs, path, "'children' must be a list")
        return
    for i, child in enumerate(children):
        check_tree(child, f"{path}.children[{i}]", msgs, depth + 1)


def check_skill(skill, path, msgs):
    if not isinstance(skill.get("id"), str) or not skill["id"]:
        err(msgs, path, "missing 'id'")
    phases = skill.get("phases")
    if not isinstance(phases, list) or not phases:
        err(msgs, path, "'phases' must be a non-empty list")
        return
    total = 0.0
    for i, ph in enumerate(phases):
        p = f"{path}.phases[{i}]"
        if not isinstance(ph, dict):
            err(msgs, p, "phase must be an object")
            continue
        d = ph.get("duration")
        if not isinstance(d, (int, float)) or d < 0:
            err(msgs, p, "'duration' must be a non-negative number")
        else:
            total += float(d)
        if not isinstance(ph.get("events", []), list):
            err(msgs, p, "'events' must be a list")
    if total <= 0:
        err(msgs, path, "total phase duration is 0")


def main(argv):
    if len(argv) != 2:
        print(__doc__)
        return 2
    path = argv[1]
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
    except OSError as exc:
        print(f"cannot read {path}: {exc}")
        return 2
    except json.JSONDecodeError as exc:
        print(f"invalid JSON in {path}: {exc}")
        return 2

    msgs, warnings = [], []

    for key in REQUIRED_TOP:
        if key not in data:
            err(msgs, "$", f"missing required key '{key}'")

    monster = data.get("monster", {})
    if not isinstance(monster, dict) or not monster.get("id"):
        err(msgs, "$.monster", "missing 'id'")

    tree = data.get("tree")
    if isinstance(tree, dict):
        check_tree(tree.get("root", {}), "$.tree.root", msgs)
    else:
        err(msgs, "$.tree", "must be an object with 'root'")

    skills = data.get("skills", [])
    if not isinstance(skills, list):
        err(msgs, "$.skills", "must be a list")
    else:
        ids = set()
        for i, sk in enumerate(skills):
            check_skill(sk, f"$.skills[{i}]", msgs)
            sid = sk.get("id") if isinstance(sk, dict) else None
            if sid in ids:
                err(msgs, f"$.skills[{i}]", f"duplicate skill id '{sid}'")
            ids.add(sid)

    expectations = data.get("expectations", [])
    if not isinstance(expectations, list) or not expectations:
        err(msgs, "$.expectations", "at least one expectation is required")
    else:
        for i, ex in enumerate(expectations):
            p = f"$.expectations[{i}]"
            for field in ("id", "given", "when", "then"):
                if not isinstance(ex.get(field), str) or not ex.get(field).strip():
                    err(msgs, p, f"missing '{field}'")
            if ex.get("layer") not in ("L1", "L2", "L3", "L4", "L5"):
                warnings.append(f"{p}: 'layer' should be one of L1..L5")

    for w in warnings:
        print(f"WARN  {w}")
    for m in msgs:
        print(f"ERROR {m}")

    if msgs:
        print(f"\n{len(msgs)} error(s), {len(warnings)} warning(s)")
        return 1
    print(f"OK: {path} ({len(warnings)} warning(s))")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
