#!/usr/bin/env python3
"""check_recipe.py 自测：6 个场景。"""
import json
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPT = HERE / "check_recipe.py"
BASE = json.loads((HERE.parent / "assets" / "recipe.example.json").read_text(encoding="utf-8"))


def mutate(**kw):
    d = json.loads(json.dumps(BASE))
    for k, v in kw.items():
        if v is None:
            d.pop(k, None)
        else:
            d[k] = v
    return d


CASES = [
    ("正常通过", BASE, 0),
    ("缺字段", mutate(quality=None), 1),
    ("support 类型非法", mutate(support={"type": "floating", "point": [0, 0, 0]}), 1),
    ("hit_frame 超出时长", mutate(actions=[{"name": "attack", "duration": 0.5, "loop": False, "hit_frame": 0.9}]), 1),
    ("部件重名", mutate(parts=[{"name": "x"}, {"name": "x"}]), 1),
    ("预算为负", mutate(budget={"triangles": -1, "materials": 2, "texture_max": 1024, "bones": 10}), 1),
]


def main():
    fails = 0
    for name, data, expect in CASES:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "recipe.json"
            path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
            proc = subprocess.run([sys.executable, str(SCRIPT), str(path)], capture_output=True, text=True)
            ok = proc.returncode == expect
            if not ok:
                fails += 1
            print(f"[{'PASS' if ok else 'FAIL'}] {name}  期望 {expect} 实际 {proc.returncode}")
    print("ALL PASS" if fails == 0 else f"{fails} FAILED")
    return 0 if fails == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
