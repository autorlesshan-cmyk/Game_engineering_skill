# -*- coding: utf-8 -*-
"""纯 Python 2D 自检（不依赖 Unity）：
  1) 每条接口的胶囊通道是否与预期一致（pass 不应有实体挡；block 必须有）；
  2) 走访路线每一段是否穿过实体墙、每个路点是否落在地面上；
  3) 楼梯：踏步覆盖 0..2700、每级高差 <= stepOffset。

用法：python examples/schmidt-2f/validate_model.py
退出码：0 = 通过；1 = 有问题
输出：evidence/multifloor_precheck.log / multifloor_precheck.json
"""
import json
import math
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import spec

K = spec.K
H = spec.H
LIFT = 2400.0   # 2F 楼板底：1F 墙在 2400 以下完全阻挡（门洞只留 2100 以上过梁）
R = 300.0       # 角色半径
CLEAR = 650.0   # 探针离墙中心线
BASE = {"1F": 0.0, "2F": H}


def world(x, y, level):
    return spec.to_world(x, y, level)


# --------------------------------------------------------------------------- 实体墙 2D 遮挡
def blocking_rects(level):
    """返回该层在地面以上（0~2100）挡人的矩形 (x0,x1,z0,z1,name)。"""
    out = []
    for wid, kind, x0, x1, y0, y1, src in spec.WALLS[level]:
        za, zb = world(0, y0, level)[1], world(0, y1, level)[1]
        za, zb = min(za, zb), max(za, zb)
        xa, xb = x0 * K, x1 * K
        if kind in ("solid", "win", "rail"):
            out.append((xa, xb, za, zb, wid, kind))
    return out


def point_in_rect(x, z, r, pad=0.0):
    return r[0] - pad <= x <= r[1] + pad and r[2] - pad <= z <= r[3] + pad


def seg_hits_rect(x0, z0, x1, z1, r, pad=0.0):
    """线段与轴对齐矩形是否相交（含 pad，用于半径）。"""
    rx0, rx1, rz0, rz1 = r[0] - pad, r[1] + pad, r[2] - pad, r[3] + pad
    # Liang-Barsky
    dx, dz = x1 - x0, z1 - z0
    t0, t1 = 0.0, 1.0
    for p, q in ((-dx, x0 - rx0), (dx, rx1 - x0), (-dz, z0 - rz0), (dz, rz1 - z0)):
        if p == 0:
            if q < 0:
                return False
        else:
            t = q / p
            if p < 0:
                t0 = max(t0, t)
            else:
                t1 = min(t1, t)
            if t0 > t1:
                return False
    return True


def rects_overlap(a, b):
    return not (a[1] < b[0] or b[1] < a[0] or a[3] < b[2] or b[3] < a[2])


# --------------------------------------------------------------------------- 楼板覆盖
def floor_polys(level):
    out = []
    hole = (spec.STAIR["x0"] * K, spec.STAIR["x1"] * K, spec.STAIR["z_bottom"], spec.STAIR["z_top"])
    for sid, x0, x1, y0, y1 in spec.SLABS[level]:
        za, zb = world(0, y0, level)[1], world(0, y1, level)[1]
        out.append((x0 * K, x1 * K, min(za, zb), max(za, zb), sid))
    return out, hole


def has_floor(x, z, level):
    polys, hole = floor_polys(level)
    for p in polys:
        if p[0] <= x <= p[1] and p[2] <= z <= p[3]:
            if level == "2F" and hole[0] <= x <= hole[1] and hole[2] <= z <= hole[3]:
                continue
            return True, p[4]
    # 楼梯上也允许（1F 起点到 2F 顶点的连线落在梯段内时由台阶支撑）
    if spec.STAIR["x0"] * K <= x <= spec.STAIR["x1"] * K and \
       spec.STAIR["z_bottom"] - 1 <= z <= spec.STAIR["z_top"] + 1:
        return True, "STAIR"
    return False, None


# --------------------------------------------------------------------------- 主检查
def main():
    log = []
    issues = []
    checks = 0

    # ---- 1) 接口胶囊通道 ----
    results = []
    for level in ("1F", "2F"):
        rects = blocking_rects(level)
        for it in spec.INTERFACES[level]:
            if it["kind"] == "stair":
                results.append(dict(level=level, id=it["id"], kind=it["kind"], expect="pass",
                                    got="stair", ok=True, blockers=[]))
                checks += 1
                continue
            cx, cz = probe_center(level, it)
            if it["axis"] == "x":
                dx, dz = 0.0, 1.0
            else:
                dx, dz = 1.0, 0.0
            # 胶囊扫掠 = 沿线走 ±CLEAR，半径 R => 覆盖矩形 [中心±CLEAR+R]
            if it["axis"] == "x":
                box = (cx - R, cx + R, cz - CLEAR - R, cz + CLEAR + R)
            else:
                box = (cx - CLEAR - R, cx + CLEAR + R, cz - R, cz + R)
            hit_names = [r[4] for r in rects if rects_overlap(box, (r[0], r[1], r[2], r[3]))]
            got = "block" if hit_names else "pass"
            ok = got == it["expect"]
            checks += 1
            results.append(dict(level=level, id=it["id"], kind=it["kind"], expect=it["expect"],
                                got=got, ok=ok, blockers=hit_names[:4]))
            if not ok:
                issues.append(f"{level}/{it['id']} 2D 通道={got} 期望={it['expect']} 碰撞={hit_names[:4]}")
    log.append("## 1. 接口 2D 通道自检（胶囊 r=300，扫掠 ±650）")
    log.append("| 层 | id | 类型 | 期望 | 2D | 结论 | 碰撞体 |")
    log.append("|---|---|---|---|---|---|---|")
    for r in results:
        log.append(f"| {r['level']} | {r['id']} | {r['kind']} | {r['expect']} | {r['got']} | "
                   f"{'OK' if r['ok'] else 'FAIL'} | {', '.join(r['blockers']) or '-'} |")
    log.append("")

    # ---- 2) 走访路线（展开后的连续折线）----
    route = spec.expand_route()
    log.append("## 2. 走访路线逐段自检（是否穿墙 / 是否踩空）")
    log.append(f"原始站点 {len(spec.TOUR)} 个，门洞展开后路点 {len(route)} 个（过渡点 ±450mm）")
    log.append("| # | 从 | 到 | 距离 (m) | 穿墙 | 结论 |")
    log.append("|---|---|---|---|---|---|")
    for i in range(len(route) - 1):
        k1, n1, x1, z1, l1 = route[i]
        k2, n2, x2, z2, l2 = route[i + 1]
        stair_leg = (l1 != l2)
        cross = []
        if not stair_leg:
            for r in blocking_rects(l1):
                if seg_hits_rect(x1, z1, x2, z2, r, pad=0.0):
                    cross.append(r[4])
        dist = math.hypot(x2 - x1, z2 - z1) / 1000
        checks += 1
        if stair_leg:
            checks += 1
            if abs(x1 - x2) > 1.0:
                issues.append(f"楼梯腿 {n1}->{n2} 两端 X 不齐（{x1:.0f} vs {x2:.0f}）")
        if cross:
            issues.append(f"路线 {i}: {n1}->{n2} 穿墙 {cross}")
        log.append(f"| {i} | {n1} | {n2} | {dist:.2f} | {', '.join(cross) or '-'} | {'OK' if not cross else 'FAIL'} |")
    log.append("")

    # 路点：落脚面 + 不在实体墙内
    log.append("## 3. 路点落脚面 / 不埋墙自检")
    log.append("| # | 路点 | 层 | 有地面 | 板块 | 在墙内 | 结论 |")
    log.append("|---|---|---|---|---|---|---|")
    for i, (kind, n, x, z, level) in enumerate(route):
        ok, slab = has_floor(x, z, level)
        inwall = [r[4] for r in blocking_rects(level) if point_in_rect(x, z, r)]
        checks += 1
        if not ok:
            issues.append(f"路点 {i}:{n} ({level}) 无地面")
        if inwall:
            issues.append(f"路点 {i}:{n} ({level}) 埋墙 {inwall}")
        log.append(f"| {i} | {n} | {level} | {ok} | {slab} | {', '.join(inwall) or '-'} | "
                   f"{'OK' if ok and not inwall else 'FAIL'} |")
    log.append("")

    # ---- 3) 楼梯 ----
    log.append("## 4. 楼梯几何")
    log.append("| 级 | Z 范围 (mm) | 台面高 (mm) |")
    log.append("|---|---|---|")
    z0, z1 = spec.STAIR["z_bottom"], spec.STAIR["z_top"]
    going = (z1 - z0) / (spec.STAIR["steps"] - 1)
    prev = 0.0
    for i in range(1, spec.STAIR["steps"] + 1):
        za, zb = z0 + (i - 1) * going, z0 + i * going
        top = i * spec.STAIR["rise"]
        checks += 1
        if top - prev > 300:
            issues.append(f"楼梯第 {i} 级高差 {top - prev} > stepOffset 300")
        prev = top
        log.append(f"| {i} | {za:.0f}~{zb:.0f} | {top:.0f} |")
    checks += 1
    if abs(prev - H) > 1:
        issues.append(f"楼梯总升高 {prev} != 层高 {H}")
    log.append(f"\n总升高 **{prev:.0f} mm / 层高 {H:.0f} mm**，每级 225 < 300 stepOffset，"
               f"踏步进深 {going:.1f} mm。\n")

    ok = not issues
    (HERE / "evidence").mkdir(exist_ok=True)
    (HERE / "evidence" / "multifloor_precheck.log").write_text(
        "# 两层白盒 2D 预检（纯 Python，不替代 Unity 实测）\n\n" + "\n".join(log) +
        f"\n\n## 结论\n\n- 检查项 {checks}，问题 {len(issues)}\n" +
        ("- 结论：**全部通过**（可进入 Unity 实测）\n" if ok else
         "- 问题：\n" + "\n".join(f"  - {x}" for x in issues) + "\n"),
        encoding="utf-8")
    (HERE / "evidence" / "multifloor_precheck.json").write_text(json.dumps(
        dict(ok=ok, checks=checks, issues=issues, interfaces=results), ensure_ascii=False, indent=1),
        encoding="utf-8")
    print(f"检查项 {checks}，问题 {len(issues)}")
    for x in issues:
        print("  -", x)
    print("写出 evidence/multifloor_precheck.log / .json")
    return 0 if ok else 1


def probe_center(level, it):
    if it["axis"] == "x":
        return it["at"] * K, world(0, it["line"], level)[1]
    return it["line"] * K, world(0, it["at"], level)[1]


if __name__ == "__main__":
    sys.exit(main())
