# -*- coding: utf-8 -*-
"""用 spec.py 生成：plan.json（多层结构）/ WbMultiData.cs（Unity 数据）/ model_plan.svg / rooms.md。

用法：python examples/schmidt-2f/build_data.py
全部工件都从 spec.py 一处推导；plan.json 里的接口是"图纸声称的事实"，与场景无关。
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
SLAB = spec.SLAB
DOOR_TOP = spec.DOOR_TOP
SILL = spec.SILL
WIN_TOP = spec.WIN_TOP
STEPS = spec.STAIR["steps"]
RISE = spec.STAIR["rise"]
Z_BOT = spec.STAIR["z_bottom"]
Z_TOP = spec.STAIR["z_top"]
GOING = (Z_TOP - Z_BOT) / (STEPS - 1)
X_STAIR0, X_STAIR1 = spec.STAIR["x0"] * K, spec.STAIR["x1"] * K
LEVEL_BASE = {"1F": 0.0, "2F": H}


# --------------------------------------------------------------------------- 几何
def world(x, y, level):
    return spec.to_world(x, y, level)


def wall_boxes(level, wid, kind, x0, x1, y0, y1, src):
    """墙 -> 立方体列表（毫米，世界坐标，已加楼层标高）。"""
    base = LEVEL_BASE[level]
    X0, X1 = x0 * K, x1 * K
    Z0, Z1 = world(x0, y0, level)[1], world(x0, y1, level)[1]
    ZA, ZB = min(Z0, Z1), max(Z0, Z1)
    dx, dz = X1 - X0, ZB - ZA
    horiz = dx >= dz
    out = []

    def box(name, bx0, bx1, bz0, bz1, by0, by1):
        out.append(dict(name=name, x0=round(bx0, 1), x1=round(bx1, 1),
                        z0=round(bz0, 1), z1=round(bz1, 1),
                        y0=round(by0, 1), y1=round(by1, 1)))

    if kind == "solid":
        box(wid, X0, X1, ZA, ZB, base, base + H)
    elif kind == "door":
        box(wid + "_L", X0, X1, ZA, ZB, base + DOOR_TOP, base + H)
    elif kind == "win":
        box(wid + "_S", X0, X1, ZA, ZB, base, base + SILL)
        if horiz:
            zc = (ZA + ZB) / 2
            box(wid + "_G", X0, X1, zc - 30, zc + 30, base + SILL, base + WIN_TOP)
        else:
            xc = (X0 + X1) / 2
            box(wid + "_G", xc - 30, xc + 30, ZA, ZB, base + SILL, base + WIN_TOP)
        box(wid + "_L", X0, X1, ZA, ZB, base + WIN_TOP, base + H)
    elif kind == "rail":
        box(wid, X0, X1, ZA, ZB, base, base + 1000.0)
    elif kind == "open":
        pass
    else:
        raise ValueError(kind)
    return out


def subtract_rect(rect, hole):
    """矩形差：返回 rect - hole 的矩形列表（轴对齐）。rect/hole = (x0,x1,z0,z1)。"""
    x0, x1, z0, z1 = rect
    hx0, hx1, hz0, hz1 = hole
    if hx1 <= x0 or hx0 >= x1 or hz1 <= z0 or hz0 >= z1:
        return [rect]
    out = []
    if hx0 > x0:
        out.append((x0, hx0, z0, z1))
    if hx1 < x1:
        out.append((hx1, x1, z0, z1))
    if hz0 > z0:
        out.append((max(x0, hx0), min(x1, hx1), z0, hz0))
    if hz1 < z1:
        out.append((max(x0, hx0), min(x1, hx1), hz1, z1))
    return [r for r in out if r[1] - r[0] > 1 and r[3] - r[2] > 1]


def stair_boxes():
    """台阶（可见，Unity 里去掉碰撞）+ 楼梯西侧拦板（1m 高，随踏步升高）+ 斜坡碰撞代理。"""
    out = []
    for i in range(1, STEPS + 1):
        za = Z_BOT + (i - 1) * GOING
        zb = Z_BOT + i * GOING
        top = i * RISE
        out.append(dict(name=f"STAIR-{i:02d}", x0=X_STAIR0, x1=X_STAIR1,
                        z0=round(za, 1), z1=round(zb, 1), y0=0.0, y1=round(top, 1)))
        out.append(dict(name=f"STAIR-RAIL-{i:02d}", x0=X_STAIR0, x1=X_STAIR0 + 40,
                        z0=round(za, 1), z1=round(zb, 1),
                        y0=round(top, 1), y1=round(top + 1000, 1)))
    return out


def stair_ramp():
    """楼梯碰撞代理：一层 0.96m 宽、0.2m 厚的斜坡板，顶面与踏步面一致。
    原因：CharacterController 下楼梯时胶囊半径 0.3m > 踏步高 0.225m，会同时搭在上下两级
    踏面边缘上卡住；白盒用斜坡代理承载碰撞、踏步只做可见几何（与常见游戏做法一致，见 rooms.md §5）。"""
    x0, x1 = X_STAIR0, X_STAIR1
    z0, z1 = Z_BOT, Z_TOP
    return dict(name="STAIR-RAMP", x0=x0, x1=x1, z0=z0, z1=z1, y0=0.0, y1=H, thickness=200.0)


def build_boxes():
    boxes = []
    for level in ("1F", "2F"):
        for wid, kind, x0, x1, y0, y1, src in spec.WALLS[level]:
            boxes += wall_boxes(level, wid, kind, x0, x1, y0, y1, src)
        for sid, x0, x1, y0, y1 in spec.SLABS[level]:
            base = LEVEL_BASE[level]
            xa, xb = x0 * K, x1 * K
            za = world(0, y0, level)[1]
            zb = world(0, y1, level)[1]
            zad, zbd = min(za, zb), max(za, zb)
            rects = [(xa, xb, zad, zbd)]
            if level == "2F":
                hole = (X_STAIR0, X_STAIR1, Z_BOT, Z_TOP)
                rects = []
                for r in [(xa, xb, zad, zbd)]:
                    rects += subtract_rect(r, hole)
            for i, (ra, rb, rc, rd) in enumerate(rects):
                boxes.append(dict(name=f"{sid}-{i}" if len(rects) > 1 else sid,
                                  x0=round(ra, 1), x1=round(rb, 1), z0=round(rc, 1),
                                  z1=round(rd, 1), y0=round(base - SLAB, 1), y1=round(base, 1)))
    boxes += stair_boxes()
    return boxes


# --------------------------------------------------------------------------- 接口
def probe_of(level, it):
    """图元接口 -> 世界 mm 探针：(cx, cz, dx, dz, base)。"""
    base = LEVEL_BASE[level]
    if it["axis"] == "x":      # 墙沿 X，探测沿 Z
        cx, cz = it["at"] * K, world(0, it["line"], level)[1]
        return round(cx, 1), round(cz, 1), 0.0, 1.0, base
    cx, cz = it["line"] * K, world(0, it["at"], level)[1]
    return round(cx, 1), round(cz, 1), 1.0, 0.0, base


def build_plan(boxes):
    floors = []
    for level in ("1F", "2F"):
        rooms = []
        for rid, name, x0, x1, y0, y1 in spec.ROOMS[level]:
            z0, z1 = world(0, y1, level)[1], world(0, y0, level)[1]  # 注意 y 向下
            rooms.append(dict(id=rid, name=name, level=level,
                              x0=round(x0 * K, 1), x1=round(x1 * K, 1),
                              z0=round(min(z0, z1), 1), z1=round(max(z0, z1), 1),
                              visit=[round((x0 + x1) / 2 * K, 1),
                                     round((min(z0, z1) + max(z0, z1)) / 2, 1)]))
        walls = []
        for wid, kind, x0, x1, y0, y1, src in spec.WALLS[level]:
            za, zb = world(0, y0, level)[1], world(0, y1, level)[1]
            walls.append(dict(id=wid, kind=kind,
                              x0=round(x0 * K, 1), x1=round(x1 * K, 1),
                              z0=round(min(za, zb), 1), z1=round(max(za, zb), 1),
                              source=src))
        interfaces = []
        for it in spec.INTERFACES[level]:
            cx, cz, dx, dz, base = probe_of(level, it)
            interfaces.append(dict(
                level=level, id=it["id"], kind=it["kind"], expect=it["expect"],
                spaces=[it["a"], it["b"]], source=it["src"],
                probe=dict(axis=it["axis"],
                           cx=cx, cz=cz, dx=dx, dz=dz,
                           width=round(it["width"] * K, 1), height=900, radius=300,
                           clearance=650, base=base)))
        floors.append(dict(level=level, elevation=LEVEL_BASE[level],
                           name=next(l["name"] for l in spec.LEVELS if l["level"] == level),
                           rooms=rooms, walls=walls, interfaces=interfaces))
    stairs = dict(
        levels=["1F", "2F"],
        x0=round(X_STAIR0, 1), x1=round(X_STAIR1, 1),
        zBottom=round(Z_BOT, 1), zTop=round(Z_TOP, 1),
        steps=STEPS, rise=RISE, going=round(GOING, 2),
        base0=0.0, base1=H,
        source=spec.STAIR["source"],
        note="直跑楼梯，12 级 × 225 = 2700；跑长 2520；梯宽 960；上/下行均用 CharacterController 实走"
    )
    return dict(
        name="Schmidt-Lademann House 1958 — 两层白盒",
        units="mm",
        axes=dict(x="东", z="北", note="X 由西向东，Z 由南向北；1F 地面标高 0"),
        source=dict(
            title="Schmidt-Lademann house floor plan",
            author="Frank-Peter Schmidt-Lademann",
            license="CC BY-SA 4.0",
            url="https://commons.wikimedia.org/wiki/File:Schmidt-Lademann_house_floor_plan.svg",
            sha256="82497a13ca3b69a9026a53a1b6fc5dd76e03672f722e075f95d70ec5ee28ffeb",
            downloaded="2026-12-13",
            note="1958 年 Iwan Iwanoff 设计的住宅（Floreat, WA）；矢量 SVG，含首层/二层两张平面，楼梯在两张图上以 UP/D 箭头标出。",
        ),
        calibration=dict(
            mm_per_unit=K, source_has_dimensions=False,
            basis="图纸无尺寸标注；用 6 类标准件交叉标定：外墙厚 6.4~6.6u→192~198mm、内墙厚 3.36u→101mm、"
                  "内门弧 r=28.2~29.3u→846~879mm、外门弧 r=34.7~38.4u→1041~1152mm、"
                  "楼梯踏步 8.14u→244mm、坐便/浴缸 22.08/54.4u→662/1632mm；取 K=30mm/u，不确定性 ±1.5。",
            floor_to_floor=H, slab=SLAB, door_top=DOOR_TOP, sill=SILL, window_top=WIN_TOP,
            levels_note="层高图上未标，取 2700mm（与图面梯段 2520mm/11 踏步 ×229 相容）",
        ),
        simplifications=[
            "西侧凉棚/烧烤台、壁炉石材只做体块与地坪，不做家具与材质",
            "厨房与餐厅之间的 PASSTHRU 按开放边建模（图上为柜台线而非墙）",
            "南向大面积玻璃推拉门按窗（阻挡）建模，未做可开启扇",
            "卧室衣柜内部隔板、洁具、橱柜不建；只保留墙/门洞/窗/楼梯/楼板",
            "楼梯按图面梯段位置与长度建直跑梯（12 级）；图上 UP/D 两段是同一梯的剖切画法",
        ],
        floors=floors,
        stair=stairs,
    )


# --------------------------------------------------------------------------- Unity C#
def fmt(v):
    return ("%.3f" % v).rstrip("0").rstrip(".") + "f"


def build_cs(boxes, plan):
    L = []
    L.append("// 由 examples/schmidt-2f/build_data.py 自动生成，勿手改 —— 唯一数据源 spec.py")
    L.append("public static class WbMultiData {")
    L.append("    public const float H = 2.7f;")
    L.append("    public const float SLAB = 0.2f;")
    L.append("    public const float DOOR_TOP = 2.1f;")
    L.append("    public static readonly float[] LevelBases = new float[] { 0f, 2.7f };")
    L.append("    // 每个 box: x0,x1,z0,z1,y0,y1（米，世界坐标，已含楼层标高）")
    L.append("    public static readonly float[] Boxes = new float[] {")
    for b in boxes:
        L.append("        %s,%s,%s,%s,%s,%s," % (fmt(b["x0"] / 1000), fmt(b["x1"] / 1000),
                                                fmt(b["z0"] / 1000), fmt(b["z1"] / 1000),
                                                fmt(b["y0"] / 1000), fmt(b["y1"] / 1000)))
    L.append("    };")
    L.append("    public static readonly string[] BoxNames = new string[] {")
    L.append("        " + ",".join('"%s"' % b["name"] for b in boxes))
    L.append("    };")

    probes = []
    for fl in plan["floors"]:
        for it in fl["interfaces"]:
            if it["kind"] == "stair":
                continue
            p = it["probe"]
            probes.append((it["id"], p["cx"], p["cz"], p["dx"], p["dz"], p["base"],
                           1 if it["expect"] == "pass" else 0,
                           0 if it["kind"] in ("door", "open") else 1))
    L.append("    // 探针: cx,cz,dx,dz,base(米),expect(1=pass),win(1=窗需阻挡)")
    L.append("    public static readonly float[] Probes = new float[] {")
    for pid, cx, cz, dx, dz, base, exp, win in probes:
        L.append("        %s,%s,%s,%s,%s,%d,%d," % (fmt(cx / 1000), fmt(cz / 1000), fmt(dx), fmt(dz),
                                                    fmt(base / 1000), exp, win))
    L.append("    };")
    L.append("    public static readonly string[] ProbeIds = new string[] {")
    L.append("        " + ",".join('"%s"' % p[0] for p in probes))
    L.append("    };")

    # 楼梯接口单独测
    L.append("    public static readonly float[] StairIface = new float[] { %s,%s,%s,%s }; // cx,cz,baseY,width"
             % (fmt((X_STAIR0 + X_STAIR1) / 2000), fmt((Z_BOT + Z_TOP) / 2000), fmt(0.0), fmt((X_STAIR1 - X_STAIR0) / 1000)))
    L.append("    public const string StairId = \"1F-S01\";")

    solids = []
    for name, axis, line, at in spec.SOLID_SAMPLES:
        level = "1F" if line < 370 and name.startswith("1F") else ("2F" if name.startswith("2F") else "1F")
        cx, cz = (at * K, world(0, line, level)[1]) if axis == 0 else (line * K, world(0, at, level)[1])
        solids.append((name, cx, cz, 0.0 if axis == 0 else 1.0, 1.0 if axis == 0 else 0.0, LEVEL_BASE[level]))
    L.append("    // 实墙自检: cx,cz,dx,dz,base")
    L.append("    public static readonly float[] Solids = new float[] {")
    for name, cx, cz, dx, dz, base in solids:
        L.append("        %s,%s,%s,%s,%s," % (fmt(cx / 1000), fmt(cz / 1000), fmt(dx), fmt(dz), fmt(base / 1000)))
    L.append("    };")
    L.append("    public static readonly string[] SolidNames = new string[] {")
    L.append("        " + ",".join('"%s"' % s[0] for s in solids))
    L.append("    };")

    # 房间代表点
    rp = []
    for fl in plan["floors"]:
        for r in fl["rooms"]:
            rp.append((r["id"], r["visit"][0], r["visit"][1], fl["elevation"]))
    L.append("    // 房间: x,z,base")
    L.append("    public static readonly float[] RoomPts = new float[] {")
    for rid, x, z, base in rp:
        L.append("        %s,%s,%s," % (fmt(x / 1000), fmt(z / 1000), fmt(base / 1000)))
    L.append("    };")
    L.append("    public static readonly string[] RoomNames = new string[] {")
    L.append("        " + ",".join('"%s"' % r[0] for r in rp))
    L.append("    };")

    # 走访路线（门洞已展开为 approach -> 门洞 -> approach）
    route = []
    for kind, name, wx, wz, level in spec.expand_route():
        route.append((name, wx, wz, LEVEL_BASE[level], kind))
    L.append("    // 路线: x,z,base,kind(0=路径点 1=门洞中心 2=房间代表点 3=楼梯口)")
    L.append("    public static readonly float[] Route = new float[] {")
    for name, x, z, base, kind in route:
        L.append("        %s,%s,%s,%d," % (fmt(x / 1000), fmt(z / 1000), fmt(base / 1000), kind))
    L.append("    };")
    L.append("    public static readonly string[] RouteNames = new string[] {")
    L.append("        " + ",".join('"%s"' % r[0] for r in route))
    L.append("    };")
    ramp = stair_ramp()
    L.append("    // 楼梯碰撞代理斜坡: x0,x1,z0,z1,y0,y1,thickness(米)")
    L.append("    public static readonly float[] StairRamp = new float[] { %s,%s,%s,%s,%s,%s,%s };"
             % (fmt(ramp["x0"] / 1000), fmt(ramp["x1"] / 1000), fmt(ramp["z0"] / 1000),
                fmt(ramp["z1"] / 1000), fmt(ramp["y0"] / 1000), fmt(ramp["y1"] / 1000),
                fmt(ramp["thickness"] / 1000)))
    L.append("    public static readonly float[] StairInfo = new float[] { %s,%s,%s,%s,%s,%s }; // x0,x1,zBottom,zTop,rise,going"
             % (fmt(X_STAIR0 / 1000), fmt(X_STAIR1 / 1000), fmt(Z_BOT / 1000), fmt(Z_TOP / 1000),
                fmt(RISE / 1000), fmt(GOING / 1000)))
    L.append("    public static readonly float[] PlayerStart = new float[] { %s,%s,%s }; // x,z,base"
             % (fmt(498.35 * K / 1000), fmt(spec.to_world(498.35, 700, "1F")[1] / 1000), fmt(0.0)))
    L.append("}")
    return "\n".join(L) + "\n"


# --------------------------------------------------------------------------- 模型平面对照 SVG
def build_model_svg(plan):
    parts = ['<svg xmlns="http://www.w3.org/2000/svg" width="805.44" height="720" viewBox="0 0 805.44 720">',
             '<rect x="-25" y="0" width="805" height="720" fill="#fffdf5" stroke="#000" stroke-width="2.7"/>']
    parts.append('<g id="1F" opacity="0.95">')
    for wid, kind, x0, x1, y0, y1, src in spec.WALLS["1F"]:
        if kind == "open":
            continue
        color = {"solid": "#000", "win": "#2f6fce", "door": "#e07b00", "rail": "#7a7a7a"}[kind]
        parts.append(f'<rect x="{x0:.2f}" y="{y0:.2f}" width="{x1 - x0:.2f}" height="{y1 - y0:.2f}" fill="{color}"/>')
    parts.append("</g>")
    parts.append('<g id="2F" opacity="0.95">')
    for wid, kind, x0, x1, y0, y1, src in spec.WALLS["2F"]:
        if kind == "open":
            continue
        color = {"solid": "#000", "win": "#2f6fce", "door": "#e07b00", "rail": "#7a7a7a"}[kind]
        parts.append(f'<rect x="{x0:.2f}" y="{y0:.2f}" width="{x1 - x0:.2f}" height="{y1 - y0:.2f}" fill="{color}" opacity="0.9"/>')
    parts.append("</g>")
    # 房间名 + 代表点
    for level, color in (("1F", "#0a7a3a"), ("2F", "#8a2f8a")):
        for rid, name, x0, x1, y0, y1 in spec.ROOMS[level]:
            cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
            parts.append(f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="2.2" fill="{color}"/>')
            parts.append(f'<text x="{cx + 2.6:.1f}" y="{cy + 1.4:.1f}" font-size="5.2" fill="{color}" '
                         f'font-family="Arial">{name}</text>')
    # 楼梯
    z0, z1 = Z_BOT, Z_TOP
    for i in range(STEPS):
        za = z0 + i * GOING
        zb = za + GOING
        pa = spec.Z0_G - za / K
        pb = spec.Z0_G - zb / K
        parts.append(f'<rect x="{X_STAIR0 / K:.2f}" y="{min(pa, pb):.2f}" width="{(X_STAIR1 - X_STAIR0) / K:.2f}" '
                     f'height="{abs(pb - pa):.2f}" fill="none" stroke="#c00" stroke-width="0.45"/>')
    # 走访路线
    pts = []
    for kind, name, x, y, level in spec.TOUR:
        pts.append((x, y))
    parts.append('<polyline points="' + " ".join(f"{x:.2f},{y:.2f}" for x, y in pts) +
                 '" fill="none" stroke="#d02020" stroke-width="0.9" opacity="0.85"/>')
    for kind, name, x, y, level in spec.TOUR:
        if kind == 2:
            parts.append(f'<circle cx="{x:.2f}" cy="{y:.2f}" r="1.6" fill="#d02020"/>')
    parts.append("</svg>")
    return "\n".join(parts)


# --------------------------------------------------------------------------- rooms.md
def build_rooms_md(plan, boxes):
    L = []
    L.append("# Schmidt-Lademann House 1958 —— 两层白盒房间/墙体/楼梯说明\n")
    L.append("> 由 `build_data.py` 从 `spec.py` 生成；数字与 `plan.json` 一致。\n")
    L.append("## 1. 来源与许可\n")
    s = plan["source"]
    L.append(f"- 图：**{s['title']}**（{s['author']}）")
    L.append(f"- 来源：{s['url']}")
    L.append(f"- 许可：**{s['license']}**（可公开使用，需署名并以相同方式共享衍生数据）")
    L.append(f"- 下载：{s['downloaded']}，sha256 `{s['sha256']}`")
    L.append(f"- 说明：{s['note']}\n")
    L.append("## 2. 标定\n")
    c = plan["calibration"]
    L.append(f"- **{c['mm_per_unit']} mm / 图元**（图纸无尺寸标注；{c['basis']}）")
    L.append(f"- 层高 {c['floor_to_floor']} mm、楼板 {c['slab']} mm、门洞上沿 {c['door_top']} mm、"
             f"窗台 {c['sill']} / 窗顶 {c['window_top']} mm；{c['levels_note']}\n")
    L.append("## 3. 楼层与房间\n")
    for fl in plan["floors"]:
        L.append(f"### {fl['level']} · {fl['name']}（标高 {fl['elevation'] / 1000:.2f} m，{len(fl['rooms'])} 个空间）\n")
        L.append("| id | 名称 | X 范围 (mm) | Z 范围 (mm) | 面积 (㎡) |")
        L.append("|---|---|---|---|---|")
        for r in fl["rooms"]:
            area = (r["x1"] - r["x0"]) * (r["z1"] - r["z0"]) / 1e6
            L.append(f"| {r['id']} | {r['name']} | {r['x0']:.0f}~{r['x1']:.0f} | "
                     f"{r['z0']:.0f}~{r['z1']:.0f} | {area:.2f} |")
        L.append("")
    L.append("## 4. 墙体\n")
    L.append("| 层 | 实墙 | 窗洞（墙段） | 门洞（墙段） | 栏杆 |")
    L.append("|---|---|---|---|---|")
    for fl in plan["floors"]:
        cnt = {"solid": 0, "win": 0, "door": 0, "rail": 0, "open": 0}
        for w in fl["walls"]:
            cnt[w["kind"]] += 1
        L.append(f"| {fl['level']} | {cnt['solid']} | {cnt['win']} | {cnt['door']} | {cnt['rail']} |")
    L.append("")
    L.append("墙块合计：**%d** 个碰撞体（含楼板、台阶、拦板、窗下墙/玻璃/过梁拆分）。\n" % len(boxes))
    L.append("## 5. 楼梯\n")
    st = plan["stair"]
    L.append(f"- 位置：X {st['x0']:.0f}~{st['x1']:.0f} mm（宽 {st['x1'] - st['x0']:.0f} mm），"
             f"Z {st['zBottom']:.0f} → {st['zTop']:.0f} mm（跑长 {st['zTop'] - st['zBottom']:.0f} mm）")
    L.append(f"- 12 级 × 225 mm 升 = {st['steps'] * st['rise']:.0f} mm；踏步进深 {st['going']} mm；"
             f"梯段西侧设 1 m 高随梯拦板")
    L.append(f"- 图面依据：{st['source']}")
    L.append(f"- {st['note']}\n")
    L.append("## 6. 接口清单（冻结，见 plan.json）\n")
    L.append("| 层 | id | 类型 | 连接 | 期望 | 图面依据（节选） |")
    L.append("|---|---|---|---|---|---|")
    for fl in plan["floors"]:
        for it in fl["interfaces"]:
            L.append(f"| {fl['level']} | {it['id']} | {it['kind']} | {it['spaces'][0]} ↔ {it['spaces'][1]} | "
                     f"{it['expect']} | {it['source'][:70]} |")
    L.append("")
    n = sum(len(fl["interfaces"]) for fl in plan["floors"])
    kinds = {}
    for fl in plan["floors"]:
        for it in fl["interfaces"]:
            kinds[it["kind"]] = kinds.get(it["kind"], 0) + 1
    L.append(f"合计 **{n}** 条：被门 {kinds.get('door', 0)}、被窗 {kinds.get('win', 0)}、"
             f"开放边 {kinds.get('open', 0)}、楼梯 {kinds.get('stair', 0)}。\n")
    L.append("## 7. 简化项（如实标注）\n")
    for x in plan["simplifications"]:
        L.append(f"- {x}")
    L.append("\n## 8. 复现\n")
    L.append("```bash")
    L.append("python examples/schmidt-2f/parse_svg.py        # 解析原图 -> parsed.json / parse_overlay.svg")
    L.append("python examples/schmidt-2f/build_data.py       # spec.py -> plan.json / WbMultiData.cs / model_plan.svg")
    L.append("python scripts/check_interfaces.py examples/schmidt-2f/plan.json examples/schmidt-2f/measured.json")
    L.append("```\n")
    return "\n".join(L) + "\n"


def main():
    boxes = build_boxes()
    plan = build_plan(boxes)
    (HERE / "plan.json").write_text(json.dumps(plan, ensure_ascii=False, indent=1), encoding="utf-8")
    (HERE / "WbMultiData.cs").write_text(build_cs(boxes, plan), encoding="utf-8")
    (HERE / "model_plan.svg").write_text(build_model_svg(plan), encoding="utf-8")
    (HERE / "rooms.md").write_text(build_rooms_md(plan, boxes), encoding="utf-8")
    print(f"boxes={len(boxes)}  interfaces="
          f"{sum(len(fl['interfaces']) for fl in plan['floors'])}  "
          f"rooms={sum(len(fl['rooms']) for fl in plan['floors'])}")
    print("写出 plan.json / WbMultiData.cs / model_plan.svg / rooms.md")
    return 0


if __name__ == "__main__":
    sys.exit(main())
