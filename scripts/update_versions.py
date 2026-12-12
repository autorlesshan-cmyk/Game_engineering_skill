#!/usr/bin/env python3
"""用各包 SKILL.md 的版本号更新仓库根 README 的目录表。"""
import re
import sys
import pathlib

def main(root: pathlib.Path) -> int:
    readme = root / "README.md"
    if not readme.exists():
        return 0
    lines = readme.read_text(encoding="utf-8").splitlines()
    changed = []
    for i, line in enumerate(lines):
        for folder in ("01-behavior-tree", "02-game-art", "03-migration",
                       "04-whitebox", "05-ue-toolkit", "06-env-isolation",
                       "07-ue-migration", "08-ue-art", "09-ue-whitebox"):
            if "[" + folder + "](" not in line:
                continue
            ver = None
            for cand in ("SKILL.md", "skill.json", "CHANGELOG.md"):
                f = root / folder / cand
                if not f.exists():
                    continue
                txt = f.read_text(encoding="utf-8")
                if cand == "CHANGELOG.md":
                    m = re.search(r"^##\s*(\d+\.\d+\.\d+)", txt, re.M)
                else:
                    m = re.search(r'"?version"?\s*[:=]\s*"([^"]+)"', txt)
                if m:
                    ver = "v" + m.group(1)
                    break
            if not ver:
                continue
            new_line, n = re.subn(r"\|\s*v[\d.]+\s*\|\s*$", "| " + ver + " |", line)
            if n and new_line != line:
                lines[i] = new_line
                changed.append(folder + " -> " + ver)
    if changed:
        readme.write_text("\n".join(lines) + "\n", encoding="utf-8")
        print("更新版本号：" + ", ".join(changed))
    return 0

if __name__ == "__main__":
    sys.exit(main(pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else ".")))
