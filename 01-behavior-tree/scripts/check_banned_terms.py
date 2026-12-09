#!/usr/bin/env python3
"""Scan the package for company-internal terminology.

Usage:
    python scripts/check_banned_terms.py [root]

Exit 0 = clean, 1 = findings.
Terms live in BANNED below; add new ones as you discover them.
"""
import os
import sys

BANNED = [
    "M2",                    # internal node system name
    "GameBattle",            # internal combat framework
    "DamagePerceptualAction",
    "TargetActor",
    "HatredActor",
    "SkillDisp",
    "转表",
    "SVN",
    "鬼财人",
    "大梦",
    "永航",
    "炫舞",
    "神秘复苏",
]

SKIP_DIRS = {".git", "node_modules", "__pycache__", "scripts"}
TEXT_EXT = {".md", ".json", ".py", ".cs", ".yml", ".yaml", ".txt"}


def main(argv):
    root = argv[1] if len(argv) > 1 else "."
    findings = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
        for name in filenames:
            if os.path.splitext(name)[1].lower() not in TEXT_EXT:
                continue
            path = os.path.join(dirpath, name)
            try:
                with open(path, encoding="utf-8", errors="replace") as fh:
                    for lineno, line in enumerate(fh, 1):
                        for term in BANNED:
                            if term in line:
                                findings.append((path, lineno, term, line.strip()[:100]))
            except OSError:
                continue

    for path, lineno, term, line in findings:
        print(f"{path}:{lineno}: [{term}] {line}")

    if findings:
        print(f"\n{len(findings)} finding(s). Remove or rewrite before publishing.")
        return 1
    print("OK: no banned terms found.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
