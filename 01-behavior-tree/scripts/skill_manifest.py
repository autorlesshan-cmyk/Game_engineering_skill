#!/usr/bin/env python3
"""Generate skill.json from the SKILL.md frontmatter (single source of truth).

Usage:
    python scripts/skill_manifest.py            # print to stdout
    python scripts/skill_manifest.py --write    # write skill.json
Exit 1 if the frontmatter is missing or incomplete.
"""
import json
import os
import sys

REQUIRED = ("name", "description", "compatibility")


def parse_frontmatter(text):
    if not text.startswith("---"):
        return None
    end = text.find("\n---", 3)
    if end < 0:
        return None
    block = text[3:end]
    meta, nested = {}, None
    for raw in block.splitlines():
        line = raw.rstrip()
        if not line.strip():
            continue
        if line.startswith("  ") and nested is not None:
            key, _, value = line.strip().partition(":")
            nested[key.strip()] = value.strip().strip('"')
            continue
        key, _, value = line.partition(":")
        key, value = key.strip(), value.strip()
        if value:
            meta[key] = value.strip('"')
            nested = None
        else:
            nested = {}
            meta[key] = nested
    return meta


def main(argv):
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    skill_md = os.path.join(root, "SKILL.md")
    with open(skill_md, encoding="utf-8") as fh:
        meta = parse_frontmatter(fh.read())

    if meta is None:
        print("ERROR: SKILL.md has no frontmatter")
        return 1

    missing = [k for k in REQUIRED if not meta.get(k)]
    if missing:
        print(f"ERROR: frontmatter missing {missing}")
        return 1

    manifest = {
        "name": meta["name"],
        "description": meta["description"],
        "version": meta.get("metadata", {}).get("version", "0.0.0")
        if isinstance(meta.get("metadata"), dict) else "0.0.0",
        "compatibility": meta["compatibility"],
    }

    text = json.dumps(manifest, ensure_ascii=False, indent=2) + "\n"
    if "--write" in argv:
        with open(os.path.join(root, "skill.json"), "w", encoding="utf-8") as fh:
            fh.write(text)
        print("wrote skill.json")
    else:
        print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
