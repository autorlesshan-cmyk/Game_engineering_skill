#!/usr/bin/env python3
"""校验迁移清单（migration-manifest）。

Usage:
    python scripts/lint_manifest.py assets/migration-manifest.example.json
Exit codes:
    0 = 合法（可有警告）
    1 = 有错误
    2 = 读不到 / JSON 非法
"""
import json
import sys

LAYERS = {"resource", "behavior", "state", "combat", "config", "environment", "deployment"}
DEP_STATUS = {"随包提供", "目标已有且已验证兼容", "需适配", "缺失", "未确认"}
GATE_STATUS = {"通过", "失败", "未执行", "不适用"}
GATES = ["source_closure", "package_check", "target_compatibility", "target_load",
         "behavior", "lifecycle", "independent_delivery"]
TOP = ["schema_version", "monster", "source", "target", "dependencies", "deployment", "acceptance"]


def main(argv):
    if len(argv) != 2:
        print(__doc__)
        return 2
    path = argv[1]
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
    except OSError as exc:
        print(f"读不到 {path}: {exc}")
        return 2
    except json.JSONDecodeError as exc:
        print(f"JSON 非法: {exc}")
        return 2

    errors, warnings = [], []

    for key in TOP:
        if key not in data:
            errors.append(f"缺少顶层字段 {key}")

    monster = data.get("monster", {})
    if isinstance(monster, dict):
        if not monster.get("id"):
            errors.append("monster.id 为空")
        if not monster.get("delivery_scope"):
            errors.append("monster.delivery_scope 为空")
        if not isinstance(monster.get("agreed_behavior"), list) or not monster.get("agreed_behavior"):
            warnings.append("monster.agreed_behavior 为空：未约定行为范围，验收无从谈起")
    else:
        errors.append("monster 必须是对象")

    deps = data.get("dependencies")
    if not isinstance(deps, list) or not deps:
        errors.append("dependencies 必须是非空数组")
    else:
        for i, d in enumerate(deps):
            p = f"dependencies[{i}]"
            if not isinstance(d, dict):
                errors.append(f"{p} 必须是对象")
                continue
            if not d.get("id"):
                errors.append(f"{p} 缺少 id")
            if d.get("layer") not in LAYERS:
                errors.append(f"{p}.layer 非法：{d.get('layer')}（允许 {sorted(LAYERS)}）")
            if not isinstance(d.get("required"), bool):
                errors.append(f"{p}.required 必须是布尔")
            if d.get("target_status") not in DEP_STATUS:
                errors.append(f"{p}.target_status 非法：{d.get('target_status')}")
            if not d.get("identity"):
                errors.append(f"{p}.identity 为空（必须写清是哪个类型/资源）")
            if d.get("target_status") == "缺失" and not d.get("resolution"):
                warnings.append(f"{p} 标记缺失但没有 resolution")

    acc = data.get("acceptance", {})
    if not isinstance(acc, dict):
        errors.append("acceptance 必须是对象")
    else:
        for g in GATES:
            if g not in acc:
                errors.append(f"acceptance 缺少闸门 {g}")
                continue
            st = acc[g].get("status") if isinstance(acc[g], dict) else None
            if st not in GATE_STATUS:
                errors.append(f"acceptance.{g}.status 非法：{st}")
            elif st == "不适用" and not acc[g].get("evidence"):
                warnings.append(f"acceptance.{g} 标了不适用，但没有写依据")

    overall = data.get("overall_status")
    if not overall:
        errors.append("overall_status 为空")
    elif overall != "未验收":
        # 只有七层全部有结论才允许改 overall
        unrun = [g for g in GATES if isinstance(acc.get(g), dict) and acc[g].get("status") == "未执行"]
        if unrun:
            errors.append(f"overall_status={overall} 但仍有未执行的闸门：{unrun}")

    for w in warnings:
        print("WARN ", w)
    for e in errors:
        print("ERROR", e)

    if errors:
        print(f"\n{len(errors)} 个错误，{len(warnings)} 个警告")
        return 1
    print(f"OK: {path}（{len(warnings)} 个警告）")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
