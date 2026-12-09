#!/usr/bin/env python3
"""Version handshake: refuse to generate when the toolchain and the skill disagree.

The recipe records which skill version produced it. If the installed skill
version differs, the recipe may rely on semantics that no longer exist.

Usage:
    python scripts/version_gate.py assets/recipe.example.json
Exit codes:
    0 = match (or recipe has no skillVersion and --allow-missing is given)
    1 = mismatch / missing
    2 = unreadable
"""
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SKILL_MD = os.path.join(ROOT, "SKILL.md")


def current_version():
    with open(SKILL_MD, encoding="utf-8") as fh:
        text = fh.read()
    match = re.search(r'^\s*version:\s*"?([0-9]+\.[0-9]+\.[0-9]+)"?\s*$', text, re.MULTILINE)
    return match.group(1) if match else None


def main(argv):
    if len(argv) < 2:
        print(__doc__)
        return 2

    path = argv[1]
    allow_missing = "--allow-missing" in argv

    try:
        with open(path, encoding="utf-8") as fh:
            recipe = json.load(fh)
    except OSError as exc:
        print(f"cannot read {path}: {exc}")
        return 2
    except json.JSONDecodeError as exc:
        print(f"invalid JSON: {exc}")
        return 2

    installed = current_version()
    if installed is None:
        print("ERROR: cannot read version from SKILL.md frontmatter")
        return 1

    declared = (recipe.get("meta") or {}).get("skillVersion")
    if not declared:
        if allow_missing:
            print(f"WARN: recipe has no meta.skillVersion; assuming {installed}")
            return 0
        print("ERROR: recipe is missing meta.skillVersion")
        print(f"       add \"skillVersion\": \"{installed}\" to meta, or pass --allow-missing")
        return 1

    if declared != installed:
        print(f"ERROR: version mismatch — recipe {declared} vs installed skill {installed}")
        print("       regenerate the recipe with the current skill, or install the matching version")
        return 1

    print(f"OK: skill {installed} matches recipe")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
