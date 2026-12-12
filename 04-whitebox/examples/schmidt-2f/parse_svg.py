#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把多层户型 SVG 解析成可对账的构件表（纯标准库）。

用法：
    python examples/schmidt-2f/parse_svg.py [svg路径]

输出（写在本目录下）：
    parsed.json          构件表：实墙条 / 轻质墙线 / 细线（窗带、门弧、楼梯踏步）/ 文字标签
    parse_report.md      人读摘要（每层墙线条数、窗带候选、门弧候选、楼梯候选）
    parse_overlay.svg    原图重绘叠色：墙=黑，轻质墙=深灰，细线=蓝，门弧=绿，文字=浅灰

设计取舍（对应 SKILL.md §1「从图上建立真值清单」）：
  · 本脚本只做**几何抽取与分类**，不替人做「这是门还是窗」的语义判断；
  · 语义判断（门/窗/开放边/楼梯）与最终墙位冻结在 spec.py，逐条注明取自哪个元素 id；
  · 不读生成出来的场景，只读原始矢量图。
"""
import json
import math
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

HERE = Path(__file__).resolve().parent
NS = "{http://www.w3.org/2000/svg}"


# --------------------------------------------------------------------------- 变换
def _mul(m1, m2):
    a1, b1, c1, d1, e1, f1 = m1
    a2, b2, c2, d2, e2, f2 = m2
    return (a1 * a2 + c1 * b2, b1 * a2 + d1 * b2,
            a1 * c2 + c1 * d2, b1 * c2 + d1 * d2,
            a1 * e2 + c1 * f2 + e1, b1 * e2 + d1 * f2 + f1)


def parse_transform(text):
    matrix = (1, 0, 0, 1, 0, 0)
    if not text:
        return matrix
    for name, args in re.findall(r"(matrix|translate|scale|rotate|skewX|skewY)\s*\(([^)]*)\)", text):
        vals = [float(v) for v in re.split(r"[,\s]+", args.strip()) if v]
        if name == "matrix":
            m = tuple(vals[:6])
        elif name == "translate":
            m = (1, 0, 0, 1, vals[0], vals[1] if len(vals) > 1 else 0)
        elif name == "scale":
            m = (vals[0], 0, 0, vals[1] if len(vals) > 1 else vals[0], 0, 0)
        elif name == "rotate":
            a = math.radians(vals[0])
            m = (math.cos(a), math.sin(a), -math.sin(a), math.cos(a), 0, 0)
        else:
            m = (1, 0, 0, 1, 0, 0)
        matrix = _mul(m, matrix)
    return matrix


def apply(matrix, x, y):
    a, b, c, d, e, f = matrix
    return (a * x + c * y + e, b * x + d * y + f)


# --------------------------------------------------------------------------- 路径
_NUM = re.compile(r"-?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?")


def parse_path(d):
    """SVG path -> 子路径列表；每段是 ('L',p0,p1) / ('C',p0,c1,c2,p3)。只支持本图用到的命令。"""
    tokens = re.findall(r"[MmLlHhVvCcZz]", d)
    raw = re.findall(r"[MmLlHhVvCcZz]|" + _NUM.pattern, d)
    i = 0
    cmd = None
    cur = (0.0, 0.0)
    start = cur
    subpaths = []
    sub = []

    def nums(n):
        nonlocal i
        out = []
        for _ in range(n):
            out.append(float(raw[i]))
            i += 1
        return out

    while i < len(raw):
        tok = raw[i]
        if re.match(r"^[A-Za-z]$", tok):
            cmd = tok
            i += 1
            if cmd in "Zz":
                if sub:
                    subpaths.append(sub)
                    sub = []
                cur = start
                continue
        if cmd in "Mm":
            x, y = nums(2)
            if cmd == "m":
                x, y = cur[0] + x, cur[1] + y
            if sub:
                subpaths.append(sub)
                sub = []
            cur = (x, y)
            start = cur
            cmd = "l" if cmd == "m" else "L"
        elif cmd in "Ll":
            x, y = nums(2)
            if cmd == "l":
                x, y = cur[0] + x, cur[1] + y
            sub.append(("L", cur, (x, y)))
            cur = (x, y)
        elif cmd in "Hh":
            x = nums(1)[0]
            if cmd == "h":
                x = cur[0] + x
            sub.append(("L", cur, (x, cur[1])))
            cur = (x, cur[1])
        elif cmd in "Vv":
            y = nums(1)[0]
            if cmd == "v":
                y = cur[1] + y
            sub.append(("L", cur, (cur[0], y)))
            cur = (cur[0], y)
        elif cmd in "Cc":
            v = nums(6)
            c1, c2, p = (v[0], v[1]), (v[2], v[3]), (v[4], v[5])
            if cmd == "c":
                c1 = (cur[0] + c1[0], cur[1] + c1[1])
                c2 = (cur[0] + c2[0], cur[1] + c2[1])
                p = (cur[0] + p[0], cur[1] + p[1])
            sub.append(("C", cur, c1, c2, p))
            cur = p
        else:
            i += 1
    if sub:
        subpaths.append(sub)
    return subpaths


# --------------------------------------------------------------------------- 元素收集
def collect(root):
    rows = []

    def walk(el, matrix, scale):
        tag = el.tag.replace(NS, "")
        if tag in ("defs", "clipPath", "pattern", "symbol", "marker"):
            return
        tf = el.get("transform")
        if tf:
            tm = parse_transform(tf)
            matrix = _mul(tm, matrix)
            scale *= abs(tm[0] * tm[3] - tm[1] * tm[2]) ** 0.5
        if tag == "path":
            style = {}
            for kv in (el.get("style") or "").split(";"):
                if ":" in kv:
                    k, v = kv.split(":", 1)
                    style[k.strip()] = v.strip()
            fill = style.get("fill", el.get("fill"))
            stroke = style.get("stroke", el.get("stroke"))
            sw = style.get("stroke-width", el.get("stroke-width"))
            sw = float(sw) if sw not in (None, "none") else None
            subs = []
            for sub in parse_path(el.get("d", "")):
                pts = []
                for seg in sub:
                    if seg[0] == "L":
                        pts.append([apply(matrix, *seg[1]), apply(matrix, *seg[2])])
                    else:
                        pts.append([apply(matrix, *seg[1]), apply(matrix, *seg[2]),
                                    apply(matrix, *seg[3]), apply(matrix, *seg[4])])
                subs.append(pts)
            rows.append(dict(id=el.get("id"), fill=fill, stroke=stroke,
                             stroke_eff=round(sw * scale, 3) if sw else None,
                             subs=subs))
        for child in el:
            walk(child, matrix, scale)

    walk(root, (1, 0, 0, 1, 0, 0), 1.0)
    return rows


def bbox_of(rows_item):
    xs, ys = [], []
    mid = 0.0
    for sub in rows_item["subs"]:
        for seg in sub:
            for p in seg:
                xs.append(p[0])
                ys.append(p[1])
    if not xs:
        return None
    return [round(min(xs), 2), round(min(ys), 2), round(max(xs), 2), round(max(ys), 2)]


# --------------------------------------------------------------------------- 分类
def classify(rows_item):
    """返回 wall_bars / light_walls / thin_lines / curves / labels 之一或 None。"""
    b = bbox_of(rows_item)
    if b is None:
        return None
    w, h = b[2] - b[0], b[3] - b[1]
    nseg = sum(len(sub) for sub in rows_item["subs"])
    if rows_item["fill"] == "#000000":
        # 实心黑条 = 砖墙；笔画多的扁长块 = 文字（本图文字已转曲）
        if nseg > 12 and h < 20:
            return "labels"
        return "wall_bars"
    if rows_item["fill"] in ("none", None) and rows_item["stroke"] == "#000000":
        eff = rows_item["stroke_eff"] or 0
        if eff > 2.0:
            return "light_walls"
        return "thin"
    return None


def thin_segments(rows_item):
    """细线段（水平/垂直）；门弧、曲线不含在内。"""
    out = []
    for sub in rows_item["subs"]:
        for seg in sub:
            if len(seg) != 2:
                continue
            (x1, y1), (x2, y2) = seg[0], seg[1]
            if abs(y2 - y1) < 0.6 and abs(x2 - x1) > 0.6:
                out.append(("H", round((y1 + y2) / 2, 2), round(min(x1, x2), 2), round(max(x1, x2), 2)))
            elif abs(x2 - x1) < 0.6 and abs(y2 - y1) > 0.6:
                out.append(("V", round((x1 + x2) / 2, 2), round(min(y1, y2), 2), round(max(y1, y2), 2)))
    return out


def curve_bboxes(rows_item):
    out = []
    for sub in rows_item["subs"]:
        xs, ys = [], []
        for seg in sub:
            if len(seg) == 4:
                for p in seg:
                    xs.append(p[0])
                    ys.append(p[1])
        if xs:
            out.append([round(min(xs), 2), round(min(ys), 2), round(max(xs), 2), round(max(ys), 2)])
    return out


# --------------------------------------------------------------------------- 主流程
def main(argv):
    svg_path = Path(argv[1]) if len(argv) > 1 else (
        HERE / "source" / "schmidt-lademann-house-floor-plan.svg")
    rows = collect(ET.parse(svg_path).getroot())

    bars, lights, thins, curves, labels = [], [], [], [], []
    for r in rows:
        kind = classify(r)
        if kind is None:
            continue
        b = bbox_of(r)
        rec = dict(id=r["id"], bbox=b, w=round(b[2] - b[0], 2), h=round(b[3] - b[1], 2))
        if kind == "wall_bars":
            bars.append(rec)
        elif kind == "light_walls":
            rec["stroke_eff"] = r["stroke_eff"]
            lights.append(rec)
        elif kind == "labels":
            labels.append(rec)
        elif kind == "thin":
            rec["segments"] = thin_segments(r)
            rec["curves"] = curve_bboxes(r)
            rec["_subs"] = r["subs"]
            thins.append(rec)

    thin_lines = [dict(x=r["id"], kind=seg[0], at=seg[1], lo=seg[2], hi=seg[3])
                  for r in thins for seg in r["segments"]]
    thin_curves = [[c, r["id"]] for r in thins for c in r["curves"]]
    # 曲线连通聚类：门弧通常由多条 C 组成，bbox 互相靠近
    clusters = []
    for c, rid in thin_curves:
        merged = False
        for cl in clusters:
            if (c[0] - 4 <= cl["bbox"][2] and cl["bbox"][0] - 4 <= c[2]
                    and c[1] - 4 <= cl["bbox"][3] and cl["bbox"][1] - 4 <= c[3]):
                b = cl["bbox"]
                cl["bbox"] = [min(b[0], c[0]), min(b[1], c[1]), max(b[2], c[2]), max(b[3], c[3])]
                cl["ids"].append(rid)
                merged = True
                break
        if not merged:
            clusters.append(dict(bbox=list(c), ids=[rid]))

    # 按楼层切分（原文把两层上下排布；分界取两图之间的空带 y=345..375）
    SPLIT = 360.0
    def floor_of(b):
        return "FIRST" if (b[1] + b[3]) / 2 < SPLIT else "GROUND"

    out = dict(
        source=svg_path.name,
        viewBox=[0, 0, 805.44, 720],
        floor_split_y=SPLIT,
        counts=dict(elements=len(rows), wall_bars=len(bars), light_walls=len(lights),
                    thin_paths=len(thins), thin_lines=len(thin_lines),
                    curve_clusters=len(clusters), labels=len(labels)),
        wall_bars=[dict(rec, floor=floor_of(rec["bbox"])) for rec in bars],
        light_walls=[dict(rec, floor=floor_of(rec["bbox"])) for rec in lights],
        door_arc_candidates=[dict(bbox=cl["bbox"], floor=floor_of(cl["bbox"]),
                                  size=round(max(cl["bbox"][2] - cl["bbox"][0], cl["bbox"][3] - cl["bbox"][1]), 2),
                                  n_curves=len(cl["ids"])) for cl in clusters
                             if max(cl["bbox"][2] - cl["bbox"][0], cl["bbox"][3] - cl["bbox"][1]) < 70],
        window_line_candidates=[],
        labels=[dict(rec, floor=floor_of(rec["bbox"])) for rec in labels],
        thin_lines=thin_lines,
    )

    # 窗带候选：同一 y（或 x）上 3 条以上平行细线、间距 <=5
    h_by_y = {}
    v_by_x = {}
    for ln in thin_lines:
        if ln["kind"] == "H":
            h_by_y.setdefault(round(ln["at"]), []).append(ln)
        else:
            v_by_x.setdefault(round(ln["at"]), []).append(ln)
    for y in sorted(h_by_y):
        segs = sorted(h_by_y[y], key=lambda s: s["lo"])
        if len(segs) >= 2:
            out["window_line_candidates"].append(dict(floor="FIRST" if y < SPLIT else "GROUND",
                                                      axis="H", at=y,
                                                      spans=[[s["lo"], s["hi"]] for s in segs[:6]],
                                                      lines=len(segs)))
    for x in sorted(v_by_x):
        segs = sorted(v_by_x[x], key=lambda s: s["lo"])
        if len(segs) >= 2:
            out["window_line_candidates"].append(dict(floor="FIRST" if x < SPLIT else "GROUND",
                                                      axis="V", at=x,
                                                      spans=[[s["lo"], s["hi"]] for s in segs[:6]],
                                                      lines=len(segs)))
    out["window_line_candidates"] = out["window_line_candidates"][:120]

    (HERE / "parsed.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")

    # ---- 叠色重绘 SVG（便于目视核对：黑=墙条，灰=轻质墙，蓝=细线，绿=门弧，浅灰=文字） ----
    parts = ['<svg xmlns="http://www.w3.org/2000/svg" width="805.44" height="720" viewBox="0 0 805.44 720">',
             '<rect x="-25" y="0" width="805" height="720" fill="#fffdf5" stroke="#000" stroke-width="2.7"/>']
    for r in thins:
        for sub in r["_subs"]:
            for seg in sub:
                if len(seg) == 2:
                    parts.append(f'<line x1="{seg[0][0]:.2f}" y1="{seg[0][1]:.2f}" '
                                 f'x2="{seg[1][0]:.2f}" y2="{seg[1][1]:.2f}" stroke="#4a7ebb" stroke-width="0.8"/>')
                else:
                    pts = " ".join(f"{p[0]:.2f},{p[1]:.2f}" for p in seg)
                    parts.append(f'<polyline points="{pts}" fill="none" stroke="#2e9e4f" stroke-width="0.8"/>')
    for r in lights:
        parts.append(f'<rect x="{r["bbox"][0]:.2f}" y="{r["bbox"][1]:.2f}" '
                     f'width="{r["w"]:.2f}" height="{r["h"]:.2f}" fill="#555" opacity="0.55"/>')
    for r in bars:
        parts.append(f'<rect x="{r["bbox"][0]:.2f}" y="{r["bbox"][1]:.2f}" '
                     f'width="{r["w"]:.2f}" height="{r["h"]:.2f}" fill="#000"/>')
    for r in labels:
        parts.append(f'<rect x="{r["bbox"][0]:.2f}" y="{r["bbox"][1]:.2f}" '
                     f'width="{r["w"]:.2f}" height="{r["h"]:.2f}" fill="#ccc"/>')
    parts.append("</svg>")
    (HERE / "parse_overlay.svg").write_text("\n".join(parts), encoding="utf-8")

    # ---- 人读摘要 ----
    lines = ["# SVG 解析摘要（parse_svg.py 自动生成）", "",
             f"- 源文件：`source/{svg_path.name}`",
             f"- 元素总数 {out['counts']['elements']}：实墙条 {len(bars)}，轻质墙（粗描边）{len(lights)}，"
             f"细线路径 {len(thins)}，细线段 {len(thin_lines)}，门弧候选 {len(out['door_arc_candidates'])}，"
             f"文字标签 {len(labels)}", "",
             "## 实墙条（黑色填充，分楼层）", "",
             "| 层 | 元素 id | bbox x0,y0,x1,y1 | 宽×高 |", "|---|---|---|---|"]
    for r in sorted(bars, key=lambda r: (floor_of(r["bbox"]), r["bbox"][1], r["bbox"][0])):
        lines.append(f"| {floor_of(r['bbox'])} | {r['id']} | "
                     f"{r['bbox'][0]:.1f},{r['bbox'][1]:.1f},{r['bbox'][2]:.1f},{r['bbox'][3]:.1f} | "
                     f"{r['w']:.1f}×{r['h']:.1f} |")
    lines += ["", "## 轻质墙（粗描边线，等效厚度 = stroke-width × 变换缩放）", "",
              "| 层 | 元素 id | bbox | 等效厚 |", "|---|---|---|---|"]
    for r in sorted(lights, key=lambda r: (floor_of(r["bbox"]), r["bbox"][1], r["bbox"][0])):
        lines.append(f"| {floor_of(r['bbox'])} | {r['id']} | "
                     f"{r['bbox'][0]:.1f},{r['bbox'][1]:.1f},{r['bbox'][2]:.1f},{r['bbox'][3]:.1f} | "
                     f"{r['stroke_eff']:.2f} |")
    lines += ["", "## 门弧候选（曲线簇 bbox，半径≈洞口宽）", "",
              "| 层 | bbox | 尺度 | C 段数 |", "|---|---|---|---|"]
    for c in sorted(out["door_arc_candidates"], key=lambda c: (c["floor"], c["bbox"][1], c["bbox"][0])):
        lines.append(f"| {c['floor']} | {c['bbox'][0]:.1f},{c['bbox'][1]:.1f},"
                     f"{c['bbox'][2]:.1f},{c['bbox'][3]:.1f} | {c['size']:.1f} | {c['n_curves']} |")
    lines += ["", "## 文字标签 bbox（文字已转曲，供读房间名）", "",
              "| 层 | bbox | 宽×高 |", "|---|---|---|"]
    for r in sorted(labels, key=lambda r: (floor_of(r["bbox"]), r["bbox"][1], r["bbox"][0])):
        lines.append(f"| {floor_of(r['bbox'])} | {r['bbox'][0]:.1f},{r['bbox'][1]:.1f},"
                     f"{r['bbox'][2]:.1f},{r['bbox'][3]:.1f} | {r['w']:.1f}×{r['h']:.1f} |")
    (HERE / "parse_report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")

    print(f"源：{svg_path}")
    print(f"元素 {len(rows)} / 实墙条 {len(bars)} / 轻质墙 {len(lights)} / 细线段 {len(thin_lines)} / "
          f"门弧候选 {len(out['door_arc_candidates'])} / 文字 {len(labels)}")
    print(f"写出 {HERE/'parsed.json'}\n写出 {HERE/'parse_report.md'}\n写出 {HERE/'parse_overlay.svg'}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
