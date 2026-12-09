#!/usr/bin/env python3
"""Turn a validated recipe into a reviewable tree spec (transactional, idempotent).

This does NOT write a Behavior Designer asset — that needs Unity. It writes the
human/AI-readable spec that the production step consumes, so the expensive
step (opening Unity, building the tree) only happens after the spec is agreed.

Usage:
    python scripts/apply_recipe.py assets/recipe.example.json --out build/ --mode skip
Modes:
    skip    (default) existing output is left untouched, conflict is reported
    create  fail if output exists
    update  overwrite, keeping a .bak of the previous version
Exit codes:
    0 = written or skipped cleanly
    1 = conflict / validation failure
    2 = bad input
"""
import json
import os
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import lint_recipe  # noqa: E402


def render(recipe):
    monster = recipe["monster"]
    tree = recipe["tree"]
    lines = [
        f"# {monster.get('name', monster['id'])} — 行为树规格",
        "",
        f"- monsterId: `{monster['id']}`",
        f"- tree: `{tree.get('name', 'behavior')}`",
        f"- skills: {', '.join(s['id'] for s in recipe.get('skills', [])) or '—'}",
        "",
        "## 树结构",
        "",
    ]

    def walk(node, depth):
        indent = "  " * depth
        params = node.get("params")
        suffix = f"  `{json.dumps(params, ensure_ascii=False)}`" if params else ""
        name = node.get("name")
        label = f"{node['type']}" + (f"（{name}）" if name else "")
        lines.append(f"{indent}- {label}{suffix}")
        for child in node.get("children", []):
            walk(child, depth + 1)

    walk(tree["root"], 0)
    lines += ["", "## 验收用例", "", "| ID | 层 | Given | When | Then |", "|---|---|---|---|---|"]
    for ex in recipe.get("expectations", []):
        lines.append(f"| {ex['id']} | {ex.get('layer', '—')} | {ex['given']} | {ex['when']} | {ex['then']} |")
    lines += ["", "## 状态", "", f"- validationStatus: {recipe.get('meta', {}).get('validationStatus', '未执行')}",
              "- 本文件是规格，不是可运行资产。", ""]
    return "\n".join(lines)


def main(argv):
    if len(argv) < 2:
        print(__doc__)
        return 2

    recipe_path = argv[1]
    out_dir = "build"
    mode = "skip"
    for i, arg in enumerate(argv):
        if arg == "--out" and i + 1 < len(argv):
            out_dir = argv[i + 1]
        if arg == "--mode" and i + 1 < len(argv):
            mode = argv[i + 1]

    if mode not in ("skip", "create", "update"):
        print(f"ERROR: unknown mode '{mode}'")
        return 2

    # 1) validate first — never write on a bad recipe
    rc = lint_recipe.main(["lint_recipe.py", recipe_path])
    if rc != 0:
        print("ERROR: recipe failed validation; nothing written")
        return 1

    with open(recipe_path, encoding="utf-8") as fh:
        recipe = json.load(fh)

    target_dir = os.path.join(out_dir, recipe["monster"]["id"])
    target_file = os.path.join(target_dir, "tree-spec.md")

    if os.path.exists(target_file):
        if mode == "skip":
            print(f"SKIP: {target_file} exists (mode=skip)")
            return 0
        if mode == "create":
            print(f"ERROR: {target_file} exists (mode=create)")
            return 1
        shutil.copy2(target_file, target_file + ".bak")
        print(f"backup: {target_file}.bak")

    # 2) write to a temp dir on the same filesystem, then move (atomic-ish)
    parent = os.path.dirname(os.path.abspath(target_dir)) or "."
    os.makedirs(parent, exist_ok=True)
    tmp = tempfile.mkdtemp(dir=parent, prefix=".tmp-")
    try:
        with open(os.path.join(tmp, "tree-spec.md"), "w", encoding="utf-8") as fh:
            fh.write(render(recipe))
        os.makedirs(target_dir, exist_ok=True)
        os.replace(os.path.join(tmp, "tree-spec.md"), target_file)
        print(f"written: {target_file}")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
