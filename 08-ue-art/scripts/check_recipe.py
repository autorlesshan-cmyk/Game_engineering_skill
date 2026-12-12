#!/usr/bin/env python3
"""制作单校验。只依赖标准库。

用法：
    python scripts/check_recipe.py assets/recipe.example.json

退出码：0 = 通过（可有警告）；1 = 有错误；2 = 读不到/JSON 非法
"""
import json
import sys

REQUIRED = ("identity", "parts", "attachments", "support", "actions", "budget", "quality")
SUPPORT_TYPES = ("feet", "seat", "table", "none")


def main(argv):
    if len(argv) != 2:
        print(__doc__)
        return 2
    try:
        data = json.load(open(argv[1], encoding="utf-8"))
    except OSError as exc:
        print(f"读不到：{exc}")
        return 2
    except json.JSONDecodeError as exc:
        print(f"JSON 非法：{exc}")
        return 2

    errors, warnings = [], []

    for key in REQUIRED:
        if key not in data:
            errors.append(f"缺少字段 {key}")

    ident = data.get("identity") or {}
    if not ident.get("name"):
        errors.append("identity.name 为空")
    if not ident.get("must_keep"):
        warnings.append("identity.must_keep 为空：没有必须保留的视觉特征，验收没有基准")

    parts = data.get("parts") or []
    if not parts:
        errors.append("parts 为空")
    else:
        names = [p.get("name") for p in parts]
        if any(not n for n in names):
            errors.append("parts 里有部件缺 name")
        if len(set(names)) != len(names):
            errors.append("parts 里有重名部件")

    attach = data.get("attachments") or []
    if not attach:
        warnings.append("attachments 为空：没有挂点，武器/背包类资产需要它")
    for a in attach:
        if not a.get("name"):
            errors.append("attachment 缺 name")
        if not a.get("parent"):
            errors.append(f"attachment {a.get('name')} 缺 parent 骨骼")

    support = data.get("support") or {}
    st = support.get("type")
    if st not in SUPPORT_TYPES:
        errors.append(f"support.type 非法：{st}（允许 {SUPPORT_TYPES}）")
    if st != "none" and not isinstance(support.get("point"), list):
        errors.append("support.point 必须是 [x,y,z]")

    actions = data.get("actions") or []
    if not actions:
        errors.append("actions 为空：至少要有 idle")
    for act in actions:
        n = act.get("name")
        if not n:
            errors.append("action 缺 name")
            continue
        d = act.get("duration")
        if not isinstance(d, (int, float)) or d <= 0:
            errors.append(f"action {n} 的 duration 必须 > 0")
        hf = act.get("hit_frame")
        if hf is not None:
            if not isinstance(hf, (int, float)):
                errors.append(f"action {n} 的 hit_frame 必须是数字或 null")
            elif isinstance(d, (int, float)) and not (0 <= hf <= d):
                errors.append(f"action {n} 的 hit_frame={hf} 超出时长 {d}")

    budget = data.get("budget") or {}
    for key in ("triangles", "materials", "texture_max", "bones"):
        if key not in budget:
            errors.append(f"budget.{key} 缺失")
        elif not isinstance(budget[key], (int, float)) or budget[key] <= 0:
            errors.append(f"budget.{key} 必须 > 0")

    for w in warnings:
        print("WARN ", w)
    for e in errors:
        print("ERROR", e)
    if errors:
        print(f"\n{len(errors)} 个错误，{len(warnings)} 个警告")
        return 1
    print(f"OK: {argv[1]}（{len(warnings)} 个警告）")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
