#!/usr/bin/env python3
"""原图接口清单 与 Unity 实测清单 对账（支持单层平铺与多层嵌套两种格式）。

用法：
    python scripts/check_interfaces.py <原图.json> <实测.json>

两种输入格式都接受：
  · 单层（旧）：`[ {level,id,...}, ... ]`
  · 多层：`{ "floors": [ {"level":"1F","interfaces":[...]}, ... ], ... }`
    对账时按 (level,id) 展平；楼层级字段（rooms/walls/stairs/source/calibration）忽略。

退出码：
    0 = 对账通过
    1 = 有待处理项
    2 = 输入非法

规则：
    · 原图清单必须独立于生成物，生成前冻结；
    · 每个接口正反两个方向都要有结果；
    · 期望为 pass 的接口必须有落脚面（floor=true）；
    · 每条实测都要有证据文件（相对实测 JSON 所在目录）；
    · 待核（unknown）不算通过。
"""
import argparse
import json
import sys
from pathlib import Path

VALID_EXPECT = ("pass", "block", "unknown")


def _flatten_multi(data, path: Path):
    """把 {"floors":[{level, interfaces:[...]}]} 展平成接口行数组。"""
    floors = data.get("floors")
    if not isinstance(floors, list) or not floors:
        raise ValueError(f"{path.name} 的 floors 应为非空数组")
    rows = []
    for floor in floors:
        if not isinstance(floor, dict):
            raise ValueError(f"{path.name} 的 floors 项须为对象")
        level = floor.get("level")
        if not (isinstance(level, str) and level.strip()):
            raise ValueError(f"{path.name} 的 floors 项缺少 level")
        items = floor.get("interfaces")
        if not isinstance(items, list) or not items:
            raise ValueError(f"{path.name} 的 {level} 缺少非空 interfaces")
        for item in items:
            if not isinstance(item, dict):
                raise ValueError(f"{path.name} 的 {level} interfaces 项须为对象")
            row = dict(item)
            row.setdefault("level", level)
            if row.get("level") != level:
                raise ValueError(f"{path.name} 的 {level} 接口 {item.get('id')} level 字段不一致")
            rows.append(row)
    return rows


def load_index(path: Path):
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    if isinstance(data, dict):
        rows = _flatten_multi(data, path)
    elif isinstance(data, list):
        rows = data
    else:
        raise ValueError(f"{path.name} 应为数组或多层对象")
    if not rows:
        raise ValueError(f"{path.name} 没有接口")
    index = {}
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError("每项须为对象")
        level, oid = row.get("level"), row.get("id")
        if not (isinstance(level, str) and level.strip() and isinstance(oid, str) and oid.strip()):
            raise ValueError(f"缺少楼层或编号：{row}")
        key = (level.strip(), oid.strip())
        if key in index:
            raise ValueError(f"楼层+编号重复：{key}")
        index[key] = row
    return index


def audit(plan_path: Path, measured_path: Path):
    expected = load_index(plan_path)
    actual = load_index(measured_path)
    issues = []

    for key in sorted(set(expected) | set(actual)):
        label = f"{key[0]}/{key[1]}"
        if key not in expected:
            issues.append((label, "实测里有、原图清单没有（额外接口）"))
            continue
        if key not in actual:
            issues.append((label, "原图有、实测缺失（漏测）"))
            continue

        e, a = expected[key], actual[key]

        if not e.get("source"):
            raise ValueError(f"{label} 缺少图面依据 source")
        if e.get("expect") not in VALID_EXPECT:
            raise ValueError(f"{label} expect 必须是 {VALID_EXPECT}")

        ev = a.get("evidence")
        if not (isinstance(ev, str) and ev.strip() and (measured_path.parent / ev).is_file()):
            issues.append((label, "没有实测证据文件"))

        if e["expect"] == "unknown":
            issues.append((label, "原图待核，不能算通过"))
            continue

        for direction in ("forward", "reverse"):
            if a.get(direction) != e["expect"]:
                issues.append((label, f"{direction} 与预期 {e['expect']} 不符（实际 {a.get(direction)}）"))

        if e["expect"] == "pass" and a.get("floor") is not True:
            issues.append((label, "通行接口缺落脚面"))

    return issues


def main(argv):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("plan", type=Path, help="原图接口清单 JSON")
    parser.add_argument("measured", type=Path, help="实测清单 JSON")
    parser.add_argument("--json", action="store_true", help="只输出 JSON")
    args = parser.parse_args(argv[1:])

    try:
        issues = audit(args.plan, args.measured)
    except (ValueError, OSError, json.JSONDecodeError) as exc:
        print(f"输入错误：{exc}", file=sys.stderr)
        return 2

    if args.json:
        print(json.dumps({"ok": not issues, "issues": issues}, ensure_ascii=False))
    else:
        if not issues:
            print("对账通过：所有接口双向实测、证据齐全、无漏测与额外接口。")
        else:
            for label, msg in issues:
                print(f"  - {label}: {msg}")
            print(f"\n共 {len(issues)} 项待处理。")
    return 0 if not issues else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
