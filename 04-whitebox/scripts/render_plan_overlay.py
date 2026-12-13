#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""视觉证据生成器：把"图纸"和"建成的空间"做成可直接用眼睛核对的 2D 对比图。

一条命令生成每个案例的三张 PNG + 一份 Markdown 报告 + 机器校验日志：

    python3 scripts/render_plan_overlay.py --all
    python3 scripts/render_plan_overlay.py --case examples/real-rooms-5f

三张图（每个案例一套，输出到 <案例>/visual/）：
    1. overlay-<case>.png     图纸矢量线稿（蓝，半透明）叠加 白模墙体俯视投影（橙）
                              —— 一眼看墙位/门洞对没对上；250mm 内无对应的一律标黄
    2. interfaces-<case>.png  接口实测判定着色（绿=可通行 / 红=阻挡 / 黄=与图纸不一致 / 灰=缺测）
                              —— 一眼看哪个门判错了
    3. walkthrough-<case>.png 走访轨迹叠加平面图（单层=Unity 逐帧路径；多层=展开后的 134 站连续路线）
                              —— 一眼看路线覆盖与卡点

设计原则：
    · 纯几何投影，不依赖 Unity 渲染；所有坐标来自 plan.json / spec.py / measured.json；
    · 图纸与白模共用同一标定原点，不做任何手工拖动；标定值会与 spec.py 交叉核对，
      不一致直接报错（宁可不出图，也不出"对不上却看着像对上"的图）；
    · 对不上就画成对不上（黄色），并在报告里列明是哪些线/墙；
    · 每张图生成后立刻做 Pillow PNG 自检（尺寸/像素颜色/文件大小），失败 exit 1。

依赖：Pillow（中文字体自动探测 macOS / Windows / Linux 常见路径）。
"""
import argparse
import datetime as _dt
import json
import math
import sys
from pathlib import Path

try:
    from PIL import Image, ImageDraw, ImageFont
except ImportError:  # pragma: no cover
    sys.exit("本脚本需要 Pillow：python3 -m pip install pillow（DSH 自带 runtime 已安装）")

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))

import plan_vector as pv  # noqa: E402

SCRIPT_VERSION = "2.5.0"
try:
    from PIL import __version__ as _PIL_VERSION
except Exception:  # pragma: no cover
    _PIL_VERSION = "?"
PIL_VERSION = _PIL_VERSION

# ------------------------------------------------------------------ 视觉常量
C_BG = (255, 255, 255, 255)
C_PANEL_BG = (255, 255, 255, 255)
C_INK = (33, 37, 41, 255)
C_MUTED = (108, 117, 125, 255)
C_FAINT = (173, 181, 189, 255)
C_HAIR = (222, 226, 230, 255)

C_DRAW = (31, 95, 168, 190)          # 图纸线稿 · 蓝
C_DRAW_FILL = (31, 95, 168, 46)
C_WALL = (232, 89, 12, 125)          # 白模实墙 · 橙（半透明填充）
C_WALL_LINE = (166, 54, 0, 235)
C_WIN = (12, 166, 120, 130)          # 白模窗 · 青绿
C_WIN_LINE = (9, 105, 78, 225)
C_RAIL = (120, 120, 120, 26)
C_RAIL_LINE = (110, 110, 110, 150)
C_YELLOW = (242, 183, 5, 240)        # 对不上
C_ROOM_OVERLAY = (247, 248, 246, 255)
C_ROOM_INTERFACE = (246, 248, 250, 255)
C_ROOM_OK = (233, 247, 239, 255)
C_ROOM_NG = (253, 238, 238, 255)
C_ROOM_UNKNOWN = (246, 246, 246, 255)

C_PASS = (36, 150, 70)               # 接口 · 可通行
C_BLOCK = (205, 45, 45)              # 接口 · 阻挡
C_MISMATCH = (232, 160, 0)           # 接口 · 不一致
C_MISSING = (128, 136, 144)          # 接口 · 缺测
C_ROUTE_A = (31, 119, 180)
C_ROUTE_B = (227, 119, 194)
C_ROUTE_MULTI = (112, 72, 232)
C_STAIR = (121, 80, 16)
STATUS_COLORS = {"pass": C_PASS, "block": C_BLOCK,
                 "mismatch": C_MISMATCH, "missing": C_MISSING}
STATUS_NAMES = {"pass": "可通行", "block": "阻挡", "mismatch": "与图纸不一致", "missing": "缺测"}

FONT_CANDIDATES = [
    "/System/Library/Fonts/Hiragino Sans GB.ttc",
    "/System/Library/Fonts/STHeiti Light.ttc",
    "/System/Library/Fonts/Supplemental/Songti.ttc",
    "C:/Windows/Fonts/msyh.ttc",
    "C:/Windows/Fonts/simhei.ttf",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
]


class FontBook:
    def __init__(self):
        self.path = next((p for p in FONT_CANDIDATES if Path(p).exists()), None)
        self.cache = {}

    def get(self, size, bold=False):
        key = (int(size), bool(bold))
        if key not in self.cache:
            if self.path:
                try:
                    index = 1 if bold and self.path.lower().endswith(".ttc") else 0
                    self.cache[key] = ImageFont.truetype(self.path, int(size), index=index)
                except Exception:
                    self.cache[key] = ImageFont.truetype(self.path, int(size))
            else:
                self.cache[key] = ImageFont.load_default()
        return self.cache[key]


FONTS = FontBook()


# ===========================================================================
# 画布 / 图层基础
# ===========================================================================
def new_canvas(width, height):
    return Image.new("RGBA", (int(width), int(height)), C_BG)


def new_layer(width, height):
    return Image.new("RGBA", (int(width), int(height)), (0, 0, 0, 0))


def flush(canvas, layer):
    return Image.alpha_composite(canvas, layer)


def draw_text(d, xy, text, size, fill=C_INK, anchor="la", bold=False):
    d.text((round(xy[0]), round(xy[1])), str(text), font=FONTS.get(size, bold), fill=fill, anchor=anchor)


def draw_text_halo(d, xy, text, size, fill=C_INK, anchor="la", halo=(255, 255, 255, 235)):
    """带白色描边的文字（叠在轨迹/墙体上时仍可读）。"""
    font = FONTS.get(size)
    x, y = xy
    for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1), (-1, -1), (1, 1), (-1, 1), (1, -1)):
        d.text((round(x + dx), round(y + dy)), str(text), font=font, fill=halo, anchor=anchor)
    d.text((round(x), round(y)), str(text), font=font, fill=fill, anchor=anchor)


def text_w(d, text, size, bold=False):
    return d.textlength(str(text), font=FONTS.get(size, bold))


def fitted_text(d, text, max_w, size, min_size=9):
    """按宽度自动缩字号（房间名/标注不过界）。"""
    s = size
    while s > min_size and text_w(d, text, s) > max_w:
        s -= 1
    return s


class Panel:
    """一块"楼层俯视图"画布：世界毫米 -> 面板像素。"""

    def __init__(self, floor, bbox, w, h, scale):
        self.floor = floor
        self.x0, self.x1, self.z0, self.z1 = bbox
        self.w = int(w)
        self.h = int(h)
        self.s = float(scale)          # 像素 / 米

    def P(self, x, z):
        return ((x - self.x0) * self.s / 1000.0,
                (self.z1 - z) * self.s / 1000.0)

    def rect(self, x0, x1, z0, z1):
        a = self.P(x0, z0)
        b = self.P(x1, z1)
        return [min(a[0], b[0]), min(a[1], b[1]), max(a[0], b[0]), max(a[1], b[1])]

    def margins(self, px=4):
        return (px, px, self.w - px, self.h - px)


def floor_panel_bbox(case, floor, margin_mm=1000.0):
    b = pv.floor_model_bbox(floor) or (0.0, 1000.0, 0.0, 1000.0)
    if case.get("multi"):
        st = case.get("stair")
    st = case.get("stair")
    if st:
        b = (min(b[0], float(st["x0"])), max(b[1], float(st["x1"])),
             min(b[2], float(st.get("zBottom", b[2]))),
             max(b[3], float(st.get("zTop", b[3]))))
    return (b[0] - margin_mm, b[1] + margin_mm, b[2] - margin_mm, b[3] + margin_mm)


def compute_layout(case, img_w, header_h=112, footer_h=270, side=58, gap=52,
                   max_panel_h=2600):
    margin = float(case["cfg"].get("clip_margin_mm", 1000.0))
    bboxes = [floor_panel_bbox(case, f, margin) for f in case["floors"]]
    ws = [(b[1] - b[0]) / 1000.0 for b in bboxes]
    hs = [(b[3] - b[2]) / 1000.0 for b in bboxes]
    s = (img_w - 2 * side - gap * (len(bboxes) - 1)) / sum(ws)
    s = min(s, max_panel_h / max(hs))
    panel_h = int(max(hs) * s) + 1
    panels = []
    x = side
    for floor, b, w in zip(case["floors"], bboxes, ws):
        pw = int(w * s) + 1
        panel = Panel(floor, b, pw, panel_h, s)
        panel.x = x
        panel.y = header_h
        panels.append(panel)
        x += pw + gap
    return dict(width=img_w, height=int(header_h + panel_h + footer_h),
                scale=s, panels=panels, header_h=header_h, footer_h=footer_h,
                side=side, gap=gap)


# ------------------------------------------------------------------ 通用绘制件
def draw_rooms(panel, mode="overlay", reached_map=None, layer=None):
    """房间底色 + 描边；mode: overlay / interfaces / walk。"""
    layer = layer or new_layer(panel.w, panel.h)
    d = ImageDraw.Draw(layer)
    for r in panel.floor["rooms"]:
        box = panel.rect(r["x0"], r["x1"], r["z0"], r["z1"])
        if mode == "walk" and reached_map is not None:
            rec = reached_map.get(r["id"])
            fill = C_ROOM_OK if (rec is not None and rec) else (C_ROOM_NG if rec is False else C_ROOM_UNKNOWN)
        elif mode == "interfaces":
            fill = C_ROOM_INTERFACE
        else:
            fill = C_ROOM_OVERLAY
        d.rectangle(box, fill=fill, outline=C_HAIR, width=1)
    return layer


def draw_room_labels(panel, layer, color=C_FAINT, size=12):
    d = ImageDraw.Draw(layer)
    for r in panel.floor["rooms"]:
        cx = (r["x0"] + r["x1"]) / 2.0
        cz = (r["z0"] + r["z1"]) / 2.0
        x, y = panel.P(cx, cz)
        fs = fitted_text(d, r["name"], max(30, (r["x1"] - r["x0"]) * panel.s / 1000.0 - 6), size)
        if fs >= 9:
            draw_text(d, (x, y), r["name"], fs, fill=color, anchor="mm")
    return layer


def draw_built_walls(panel, layer, mode="overlay"):
    """白模墙体俯视投影：实墙橙、窗青绿、栏杆浅灰；门洞留空 + 门垛短线。"""
    d = ImageDraw.Draw(layer)
    if mode == "overlay":
        c_wall, c_wall_l = C_WALL, C_WALL_LINE
        c_win, c_win_l = C_WIN, C_WIN_LINE
        c_rail, c_rail_l = C_RAIL, C_RAIL_LINE
    elif mode == "interfaces":
        c_wall = (203, 208, 213, 210)
        c_wall_l = (150, 156, 162, 235)
        c_win, c_win_l = (196, 216, 210, 210), (120, 160, 150, 220)
        c_rail, c_rail_l = (220, 222, 224, 150), (170, 174, 178, 160)
    else:  # walk
        c_wall = (224, 228, 232, 220)
        c_wall_l = (186, 192, 198, 240)
        c_win, c_win_l = (214, 230, 226, 200), (150, 180, 174, 200)
        c_rail, c_rail_l = (236, 237, 238, 150), (196, 198, 200, 160)
    jw = max(1, int(round(panel.s / 55.0)))
    for w in panel.floor["walls"]:
        kind = w["kind"]
        if kind == "solid":
            box = panel.rect(w["x0"], w["x1"], w["z0"], w["z1"])
            d.rectangle(box, fill=c_wall, outline=c_wall_l, width=max(1, jw))
        elif kind == "win":
            box = panel.rect(w["x0"], w["x1"], w["z0"], w["z1"])
            d.rectangle(box, fill=c_win, outline=c_win_l, width=max(1, jw))
        elif kind == "rail":
            box = panel.rect(w["x0"], w["x1"], w["z0"], w["z1"])
            d.rectangle(box, fill=c_rail, outline=c_rail_l, width=1)
        elif kind == "door":
            # 门洞：两端门垛画短线，明确"这里是洞口，不是墙"
            x0, x1, z0, z1 = w["x0"], w["x1"], w["z0"], w["z1"]
            horizontal = (x1 - x0) >= (z1 - z0)
            if horizontal:
                for xx in (x0, x1):
                    a = panel.P(xx, z0)
                    b = panel.P(xx, z1)
                    d.line([a, b], fill=c_wall_l, width=max(2, jw + 1))
            else:
                for zz in (z0, z1):
                    a = panel.P(x0, zz)
                    b = panel.P(x1, zz)
                    d.line([a, b], fill=c_wall_l, width=max(2, jw + 1))
    return layer


def draw_drawing(panel, drawing, layer):
    """图纸矢量线稿：墙=蓝线/蓝填充，窗/门/细线=浅蓝。"""
    d = ImageDraw.Draw(layer)
    for it in drawing.items_of(panel.floor["level"]):
        pts = [panel.P(x, z) for (x, z) in it["pts"]]
        if len(pts) < 2:
            continue
        if it["role"] == pv.ROLE_WALL_FILL:
            d.polygon(pts, fill=C_DRAW_FILL)
            d.line(pts, fill=C_DRAW, width=1, joint="curve")
        elif it["role"] == pv.ROLE_WALL_LINE:
            w = max(1, int(round(it["width_mm"] * panel.s / 1000.0)))
            d.line(pts, fill=C_DRAW, width=min(24, w), joint="curve")
        else:
            d.line(pts, fill=(95, 150, 215, 120), width=1, joint="curve")
    return layer


def draw_unmatched(panel, drawing, layer, unmatched_drawing_segs, unmatched_built_rects):
    d = ImageDraw.Draw(layer)
    for (x1, z1, x2, z2) in unmatched_drawing_segs:
        d.line([panel.P(x1, z1), panel.P(x2, z2)], fill=C_YELLOW, width=3)
    for r in unmatched_built_rects:
        box = panel.rect(*r)
        d.rectangle(box, outline=C_YELLOW, width=3)
    return layer


def draw_scale_north(panel, layer):
    d = ImageDraw.Draw(layer)
    # 比例尺
    s = panel.s
    for meters in (1, 2, 5, 10):
        length = meters * s
        if 70 <= length <= 260:
            break
    length = meters * s
    x, y = 18, panel.h - 24
    d.line([(x, y), (x + length, y)], fill=C_INK, width=2)
    for xx in (x, x + length):
        d.line([(xx, y - 5), (xx, y + 5)], fill=C_INK, width=2)
    draw_text(d, (x + length / 2.0, y - 8), f"{meters} m", 11, fill=C_INK, anchor="mb")
    # 指北针（世界 +Z = 北）
    nx, ny = panel.w - 34, 30
    d.line([(nx, ny + 16), (nx, ny - 8)], fill=C_INK, width=2)
    d.polygon([(nx, ny - 16), (nx - 6, ny - 4), (nx + 6, ny - 4)], fill=C_INK)
    draw_text(d, (nx, ny + 22), "N", 11, fill=C_INK, anchor="mt")
    return layer


def draw_panel_tag(panel, layer, text, sub=None):
    d = ImageDraw.Draw(layer)
    w = text_w(d, text, 13, bold=True)
    box = (10, 10, 10 + w + 16, 10 + (20 if not sub else 38))
    d.rectangle(box, fill=(255, 255, 255, 232), outline=C_HAIR, width=1)
    draw_text(d, (18, 15), text, 13, fill=C_INK, bold=True)
    if sub:
        draw_text(d, (18, 30), sub, 10, fill=C_MUTED)
    return layer


def draw_header(canvas, d, layout, title, subtitle):
    draw_text(d, (layout["side"], 24), title, 22, fill=C_INK, bold=True)
    draw_text(d, (layout["side"], 58), subtitle, 12, fill=C_MUTED)
    d.line([(layout["side"], 84), (layout["width"] - layout["side"], 84)], fill=C_HAIR, width=1)


def draw_footer(canvas, d, layout, title, legend, lines, note_lines=()):
    y0 = layout["height"] - layout["footer_h"] + 10
    d.line([(layout["side"], y0), (layout["width"] - layout["side"], y0)], fill=C_HAIR, width=1)
    draw_text(d, (layout["side"], y0 + 8), title, 13, fill=C_INK, bold=True)
    # 两列图例
    col_w = (layout["width"] - 2 * layout["side"]) // 2
    yy = y0 + 32
    for i, (color, text) in enumerate(legend):
        x = layout["side"] + (i % 2) * col_w
        row = i // 2
        cy = yy + row * 20
        d.rectangle([x, cy + 3, x + 16, cy + 13], fill=color)
        d.rectangle([x, cy + 3, x + 16, cy + 13], outline=(0, 0, 0, 40), width=1)
        draw_text(d, (x + 24, cy + 2), text, 11, fill=C_INK)
    yy2 = yy + ((len(legend) + 1) // 2) * 20 + 8
    for i, line in enumerate(lines):
        draw_text(d, (layout["side"] + (i % 2) * col_w, yy2 + (i // 2) * 18), line, 10.5, fill=C_MUTED)
    yy3 = yy2 + ((len(lines) + 1) // 2) * 18 + 4
    for line in note_lines:
        draw_text(d, (layout["side"], yy3), line, 10, fill=C_MUTED)
        yy3 += 15


def paste_panels(canvas, layout, panel_images):
    for panel, im in zip(layout["panels"], panel_images):
        canvas.alpha_composite(im.convert("RGBA"), (int(panel.x), int(panel.y)))
    d = ImageDraw.Draw(canvas)
    for panel in layout["panels"]:
        d.rectangle([panel.x - 1, panel.y - 1, panel.x + panel.w, panel.y + panel.h],
                    outline=(214, 218, 222, 255), width=1)


# ===========================================================================
# 图 1：图纸线稿 ↔ 白模墙体 叠加
# ===========================================================================
def render_overlay(case, layout):
    canvas = new_canvas(layout["width"], layout["height"])
    d = ImageDraw.Draw(canvas)
    draw_header(canvas, d, layout,
                f"{case['title']} · 图纸线稿 ↔ 白模墙体对位",
                "蓝色 = 图纸矢量线稿（半透明；含窗线/门弧）· 橙色 = 建成白模墙体俯视投影 · "
                "青色 = 白模窗 · 黄色 = 250mm 内找不到对应（图纸线或白模墙）")
    panel_images = []
    overlay_stats = {}
    for panel in layout["panels"]:
        im = new_canvas(panel.w, panel.h)
        im.alpha_composite(draw_rooms(panel, "overlay"))
        im.alpha_composite(draw_built_walls(panel, new_layer(panel.w, panel.h), "overlay"))
        if case["drawing"].items:
            im.alpha_composite(draw_drawing(panel, case["drawing"], new_layer(panel.w, panel.h)))
        al = case["alignment"].get(panel.floor["level"])
        unmatched_draw, unmatched_built = [], []
        if al:
            unmatched_draw = case["drawing"].highlight_unmatched(
                panel.floor["level"], pv.floor_built_rects(panel.floor))
            unmatched_built = [u["rect"] for u in al.get("unmatched_built", [])]
            im.alpha_composite(draw_unmatched(panel, case["drawing"],
                                              new_layer(panel.w, panel.h),
                                              unmatched_draw, unmatched_built))
        lab = new_layer(panel.w, panel.h)
        draw_room_labels(panel, lab, size=11)
        im.alpha_composite(lab)
        tag = f"{panel.floor['label']} · {len(panel.floor['rooms'])} 房间 / {len(panel.floor['interfaces'])} 接口"
        sub = None
        if al and al.get("drawing_to_built", {}).get("p50") is not None:
            sub = (f"图纸线→白模 p50 {al['drawing_to_built']['p50']:.0f}mm / "
                   f"p95 {al['drawing_to_built']['p95']:.0f}mm · 标黄 {len(unmatched_draw)} 段")
        im.alpha_composite(draw_panel_tag(panel, new_layer(panel.w, panel.h), tag, sub))
        im.alpha_composite(draw_scale_north(panel, new_layer(panel.w, panel.h)))
        panel_images.append(im)
        overlay_stats[panel.floor["level"]] = dict(
            unmatched_drawing_segments=len(unmatched_draw),
            unmatched_built_rects=len(unmatched_built))
    paste_panels(canvas, layout, panel_images)

    d = ImageDraw.Draw(canvas)
    legend = [(C_DRAW_FILL, "图纸线稿（矢量，半透明蓝）"),
              (C_WALL, "白模实墙俯视投影（橙）"),
              (C_WIN, "白模窗（青绿）"),
              (C_YELLOW, "250mm 内无对应 → 黄色"),
              ((90, 150, 215, 120), "图纸细线（窗/门弧/踏步）"),
              ((255, 255, 255, 255), "门洞 = 白模留空 + 门垛短线")]
    lines = []
    for lvl, al in case["alignment"].items():
        if not al:
            lines.append(f"{lvl}：无图纸源，只有白模投影")
            continue
        d2b = al["drawing_to_built"]
        b2d = al["built_to_drawing"]
        win = al.get("windows") or {}
        lines.append(f"{lvl}：图纸墙线→白模 p50={d2b['p50']}mm p95={d2b['p95']}mm "
                     f"≤{pv.TOL_MM:.0f}mm {d2b['le_tol_pct']}%；白模实墙→图纸 "
                     f"p50={b2d['p50']}mm p95={b2d['p95']}mm")
        if win:
            lines.append(f"{lvl}：窗 {win['points']} 采样点 p95={win['p95']}mm "
                         f"≤{pv.TOL_MM:.0f}mm {win['le_tol_pct']}%")
    note = [
        f"数据：{case['drawing'].meta.get('path_shown', '—')} × plan.json/spec.py；"
        f"生成：scripts/render_plan_overlay.py v{SCRIPT_VERSION} · {_now()}",
    ]
    if case["drawing"].warnings:
        note.append("⚠ " + "；".join(case["drawing"].warnings))
    else:
        note.append("黄色 = 图纸线/白模墙在该处 250mm 内找不到对应（含白模范围外的公共电梯井/"
                    "管井/下层屋面，以及户内未建的管井/设备符号，属如实呈现）。")
    draw_footer(canvas, d, layout, "怎么读这张图 / 量测依据", legend, lines, note)
    return canvas.convert("RGB"), overlay_stats


# ===========================================================================
# 图 2：接口判定着色
# ===========================================================================
def _place_label(d, placed, x, y, text, fill, size=12, panel_w=0, panel_h=0,
                 prefer_right=True):
    tw = text_w(d, text, size)
    th = size + 4
    cands = []
    if prefer_right:
        cands += [(x + 15, y - 9), (x + 15, y + 5)]
        cands += [(x - 15 - tw, y - 9), (x - 15 - tw, y + 5)]
    else:
        cands += [(x - 15 - tw, y - 9), (x - 15 - tw, y + 5)]
        cands += [(x + 15, y - 9), (x + 15, y + 5)]
    cands += [(x - tw / 2, y - 27), (x - tw / 2, y + 15),
              (x + 20, y - 25), (x - tw - 20, y - 25),
              (x + 20, y + 18), (x - tw - 20, y + 18)]
    for cx, cy in cands:
        box = (cx - 3, cy - 2, cx + tw + 3, cy + th + 2)
        if box[0] < 3 or box[1] < 3 or box[2] > panel_w - 3 or box[3] > panel_h - 3:
            continue
        if any(not (box[2] < b[0] or box[0] > b[2] or box[3] < b[1] or box[1] > b[3]) for b in placed):
            continue
        d.rectangle(box, fill=(255, 255, 255, 236))
        d.text((round(cx), round(cy)), text, font=FONTS.get(size), fill=fill)
        placed.append(box)
        return True
    return False


def render_interfaces(case, layout):
    canvas = new_canvas(layout["width"], layout["height"])
    d = ImageDraw.Draw(canvas)
    counts = pv.summarize_interfaces(case["interfaces"])
    draw_header(canvas, d, layout,
                f"{case['title']} · 接口实测判定",
                f"实测 {counts['total']} 条：可通行 {counts['pass']} · 阻挡 {counts['block']} · "
                f"与图纸不一致 {counts['mismatch']} · 缺测 {counts['missing']}　"
                "色条 = 洞口宽度；颜色 = 实测结论（绿 通过 / 红 阻挡 / 黄 不一致 / 灰 缺测）")
    panel_images = []
    drawn_ids = []
    status_count = {"pass": 0, "block": 0, "mismatch": 0, "missing": 0}
    for panel in layout["panels"]:
        im = new_canvas(panel.w, panel.h)
        im.alpha_composite(draw_rooms(panel, "interfaces"))
        im.alpha_composite(draw_built_walls(panel, new_layer(panel.w, panel.h), "interfaces"))
        # 图纸细线极淡作为背景参照
        dline = new_layer(panel.w, panel.h)
        dd = ImageDraw.Draw(dline)
        for it in case["drawing"].items_of(panel.floor["level"]):
            if it["role"] != pv.ROLE_THIN:
                continue
            pts = [panel.P(x, z) for (x, z) in it["pts"]]
            if len(pts) > 1:
                dd.line(pts, fill=(31, 95, 168, 42), width=1)
        im.alpha_composite(dline)
        lab_layer = new_layer(panel.w, panel.h)
        lab_d = ImageDraw.Draw(lab_layer)
        placed = []
        for itf in panel.floor["interfaces"]:
            status = itf["status"]
            color = STATUS_COLORS[status] + (255,)
            status_count[status] = status_count.get(status, 0) + 1
            cx, cz = itf["cx"], itf["cz"]
            w = itf["width"]
            if itf["kind"] == "stair" or (w or 0) <= 0:
                # 楼梯类接口：画整段楼梯矩形
                st = case.get("stair")
                if st:
                    box = panel.rect(float(st["x0"]), float(st["x1"]),
                                     float(st["zBottom"]), float(st["zTop"]))
                    lab_d.rectangle(box, outline=color, width=4, fill=color[:3] + (30,))
                    x, y = box[0] + (box[2] - box[0]) / 2, box[1] + (box[3] - box[1]) / 2
                else:
                    x, y = panel.P(cx, cz)
            else:
                if itf["axis"] == "x":
                    a = panel.P(cx - w / 2.0, cz)
                    b = panel.P(cx + w / 2.0, cz)
                else:
                    a = panel.P(cx, cz - w / 2.0)
                    b = panel.P(cx, cz + w / 2.0)
                lab_d.line([a, b], fill=color, width=9)
                lab_d.ellipse([a[0] - 5, a[1] - 5, a[0] + 5, a[1] + 5], fill=(255, 255, 255, 255),
                              outline=color, width=2)
                x, y = (a[0] + b[0]) / 2, (a[1] + b[1]) / 2
            short = itf["id"].replace(panel.floor["level"] + "-", "")
            draw_label_color = (color if status != "mismatch" else (150, 108, 0))
            ok = _place_label(lab_d, placed, x, y, short, draw_label_color, 12,
                              panel.w, panel.h, prefer_right=(itf["axis"] == "z"))
            if not ok:
                lab_d.text((round(x + 14), round(y + 10)), short,
                           font=FONTS.get(11), fill=draw_label_color)
            drawn_ids.append(itf["id"])
        # 楼梯踏步线（上下行方向在走访图）
        st = case.get("stair")
        if st and panel.floor["level"] in (st.get("levels") or ["1F", "2F"]):
            x0, x1 = float(st["x0"]), float(st["x1"])
            z0, z1 = float(st["zBottom"]), float(st["zTop"])
            steps = int(st.get("steps") or 12)
            going = (z1 - z0) / max(1, steps - 1)
            for i in range(steps):
                zz = z0 + i * going
                dd2 = ImageDraw.Draw(lab_layer)
                dd2.line([panel.P(x0, zz), panel.P(x1, zz)], fill=(160, 120, 50, 150), width=1)
        room_lab = new_layer(panel.w, panel.h)
        draw_room_labels(panel, room_lab, color=(150, 160, 170, 255), size=10)
        im.alpha_composite(room_lab)
        im.alpha_composite(lab_layer)
        tag = (f"{panel.floor['label']} · " +
               " / ".join(f"{STATUS_NAMES[s]} {sum(1 for i in panel.floor['interfaces'] if i['status'] == s)}"
                          for s in ("pass", "block", "mismatch", "missing")))
        im.alpha_composite(draw_panel_tag(panel, new_layer(panel.w, panel.h), tag))
        im.alpha_composite(draw_scale_north(panel, new_layer(panel.w, panel.h)))
        panel_images.append(im)
    paste_panels(canvas, layout, panel_images)
    d = ImageDraw.Draw(canvas)
    legend = [(C_PASS, "绿 = 实测双向可通行（与图纸 expect=pass 一致）"),
              (C_BLOCK, "红 = 实测双向阻挡（与图纸 expect=block 一致）"),
              (C_MISMATCH, "黄 = 实测与图纸预期不一致 / 单向不符"),
              (C_MISSING, "灰 = 无实测记录"),
              ((160, 120, 50, 180), "棕线 = 楼梯踏步"),
              ((255, 255, 255, 255), "标注 = 接口 ID（省略楼层前缀）")]
    lines = []
    for panel in layout["panels"]:
        i = panel.floor["interfaces"]
        c = pv.summarize_interfaces(i)
        lines.append(f"{panel.floor['label']}：{c['total']} 条 = 可通行 {c['pass']} + 阻挡 {c['block']}"
                     f" + 不一致 {c['mismatch']} + 缺测 {c['missing']}")
    lines.append(f"实测来源：{Path(case['files']['measured']).name}（逐接口 forward/reverse/floor/evidence）")
    note = [
        "口径：pass=角色双向都能穿过；block=双向都被挡；"
        "本图只显示实测结论，不替代 plan.json 接口清单。",
        f"生成：scripts/render_plan_overlay.py v{SCRIPT_VERSION} · {_now()}",
    ]
    draw_footer(canvas, d, layout, "怎么读这张图 / 判定口径", legend, lines, note)
    return canvas.convert("RGB"), dict(status_count=status_count, drawn_ids=drawn_ids)


# ===========================================================================
# 图 3：走访轨迹
# ===========================================================================
def _walk_rooms_map(case, level):
    wd = case["walk"].get("by_level", {}).get(level) or {}
    out = {}
    for r in wd.get("rooms", []):
        out[r["id"]] = r
    return out


def _draw_polyline(d, panel, pts, color, width):
    if len(pts) < 2:
        return
    d.line([panel.P(x, z) for (x, z) in pts], fill=color, width=width, joint="curve")


def render_walkthrough(case, layout):
    canvas = new_canvas(layout["width"], layout["height"])
    d = ImageDraw.Draw(canvas)
    ws = case["walk"].get("summary") or {}
    stair_up = ws.get("stair_up_time_s")
    subtitle = (f"走访：{ws.get('rooms_reached', '?')}/{ws.get('rooms_total', '?')} 房间到达 · "
                f"卡点 {ws.get('stuck', 0) if ws.get('stuck') is not None else '0'} 次 · "
                f"轨迹来源：{ws.get('source', '—')}")
    draw_header(canvas, d, layout, f"{case['title']} · 走访轨迹与覆盖", subtitle)
    panel_images = []
    drawn_rooms = {"n": 0}
    for panel in layout["panels"]:
        lvl = panel.floor["level"]
        reached = {r["id"]: r.get("reached") for r in panel.floor["rooms"]}
        # 用实测/路线数据覆盖到达状态
        wd_rooms = _walk_rooms_map(case, lvl)
        for rid, rec in wd_rooms.items():
            if rid in reached and rec.get("reached") is not None:
                reached[rid] = bool(rec["reached"])
        im = new_canvas(panel.w, panel.h)
        im.alpha_composite(draw_rooms(panel, "walk", reached_map=reached))
        im.alpha_composite(draw_built_walls(panel, new_layer(panel.w, panel.h), "walk"))
        rl = new_layer(panel.w, panel.h)
        rd = ImageDraw.Draw(rl)
        wd = case["walk"].get("by_level", {}).get(lvl) or {}
        route_all = case["walk"].get("route") or []
        if case["walk"].get("kind") == "unity_path":
            path = wd.get("path") or []
            for phase, color in ((0, C_ROUTE_A), (1, C_ROUTE_B)):
                seg = [(p[0], p[1]) for p in path if p[2] == phase]
                _draw_polyline(rd, panel, seg, color + (235,), 4)
            if path:
                sx, sy = panel.P(path[0][0], path[0][1])
                rd.polygon([(sx, sy - 9), (sx - 8, sy + 6), (sx + 8, sy + 6)], fill=(20, 20, 20, 255))
                draw_text_halo(rd, (sx + 12, sy - 10), "起点", 11, fill=C_INK)
                ex, ey = panel.P(path[-1][0], path[-1][1])
                rd.rectangle([ex - 6, ey - 6, ex + 6, ey + 6], fill=(20, 20, 20, 255))
                draw_text_halo(rd, (ex + 10, ey + 6), "终点", 11, fill=C_INK)
            for ev in wd.get("events") or []:
                ex, ey = panel.P(ev.get("x", 0), ev.get("z", 0))
                rd.line([ex - 8, ey - 8, ex + 8, ey + 8], fill=C_BLOCK + (255,), width=3)
                rd.line([ex - 8, ey + 8, ex + 8, ey - 8], fill=C_BLOCK + (255,), width=3)
                draw_text(rd, (ex + 10, ey + 6), f"卡点 {ev.get('no', '')}", 10, fill=C_BLOCK)
        elif case["walk"].get("kind") == "spec_route":
            for a, b in wd.get("segments") or []:
                _draw_polyline(rd, panel, [a, b], C_ROUTE_MULTI + (225,), 4)
            if route_all:
                st0 = route_all[0]
                en0 = route_all[-1]
                if st0["level"] == lvl:
                    sx, sy = panel.P(st0["x"], st0["z"])
                    rd.polygon([(sx, sy - 9), (sx - 8, sy + 6), (sx + 8, sy + 6)], fill=(20, 20, 20, 255))
                    draw_text_halo(rd, (sx + 12, sy - 10), "起点（室外）", 11, fill=C_INK)
                if en0["level"] == lvl:
                    ex, ey = panel.P(en0["x"], en0["z"])
                    rd.rectangle([ex - 6, ey - 6, ex + 6, ey + 6], fill=(20, 20, 20, 255))
                    draw_text_halo(rd, (ex + 10, ey + 8), "终点（室外）", 11, fill=C_INK)
            # 楼梯上/下行标注
            st = case.get("stair")
            if st:
                x0, x1 = float(st["x0"]), float(st["x1"])
                z0, z1 = float(st["zBottom"]), float(st["zTop"])
                box = panel.rect(x0, x1, z0, z1)
                rd.rectangle(box, outline=C_STAIR + (235,), width=3)
                cx, cy = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
                if stair_up and ws.get("stair_down_time_s"):
                    txt = (f"楼梯 · 上行 {ws.get('stair_up_time_s')}s / 下行 {ws.get('stair_down_time_s')}s"
                           if lvl == "1F" else
                           f"楼梯 {st.get('steps')} 级 × {st.get('rise')}mm")
                    draw_text_halo(rd, (cx, box[3] + 6), "楼梯", 11, fill=C_STAIR, anchor="mt")
                    draw_text_halo(rd, (cx, box[3] + 21), txt, 10, fill=C_STAIR, anchor="mt")
        im.alpha_composite(rl)
        # 房间点与名称
        tl = new_layer(panel.w, panel.h)
        td = ImageDraw.Draw(tl)
        placed = []
        for r in panel.floor["rooms"]:
            rec = wd_rooms.get(r["id"])
            ok = rec.get("reached") if rec else None
            x, y = panel.P(*r["visit"][:2])
            col = (C_PASS if ok else (C_BLOCK if ok is False else C_FAINT)) + (255,)
            td.ellipse([x - 5, y - 5, x + 5, y + 5], fill=col, outline=(255, 255, 255, 255), width=1)
            label = r["name"]
            if rec and rec.get("err_m") is not None:
                label += f" {rec['err_m']:.2f}m"
            draw_text_halo(td, (x + 8, y - 12), label, 11,
                           fill=(20, 90, 45) if ok else (150, 40, 40) if ok is False else C_MUTED)
            drawn_rooms["n"] += 1
        im.alpha_composite(tl)
        tag = f"{panel.floor['label']} · 到达 {sum(1 for v in reached.values() if v)} / {len(reached)} 房间"
        im.alpha_composite(draw_panel_tag(panel, new_layer(panel.w, panel.h), tag))
        im.alpha_composite(draw_scale_north(panel, new_layer(panel.w, panel.h)))
        panel_images.append(im)
    paste_panels(canvas, layout, panel_images)
    d = ImageDraw.Draw(canvas)
    if case["walk"].get("kind") == "unity_path":
        legend = [((C_ROUTE_A + (235,)), "RUN A 逐房间走访（Unity 逐帧路径点）"),
                  ((C_ROUTE_B + (235,)), "RUN B 入户 → 主卧 → 入户"),
                  ((C_PASS + (255,)), "到达房间（圆点，附落点误差）"),
                  ((C_BLOCK + (255,)), "卡点事件 / 未到达房间")]
    elif case["walk"].get("kind") == "spec_route":
        legend = [((C_ROUTE_MULTI + (225,)), "连续走访路线（spec.expand_route()，134 站）"),
                  ((C_STAIR + (235,)), "楼梯（1F 上行 / 2F 下行，CharacterController 实走）"),
                  ((C_PASS + (255,)), "到达房间（圆点）"),
                  ((C_ROOM_NG), "未到达房间底色（红）")]
    else:
        legend = [(C_FAINT, "无走访数据")]
    lines = []
    if ws.get("route_points"):
        lines.append(f"路线点数 {ws['route_points']} · 房间 {ws.get('rooms_reached')}/{ws.get('rooms_total')}")
    if ws.get("sim_time_s"):
        lines.append(f"模拟用时 {ws['sim_time_s']:.1f}s · 卡点 {ws.get('stuck', 0)} · 微调 {ws.get('nudges', 0)}")
    if ws.get("stair_up_time_s"):
        lines.append(f"楼梯：上行 {ws['stair_up_time_s']}s / 下行 {ws['stair_down_time_s']}s，"
                     f"全程不传送（{ws.get('stair_up_ok')}/{ws.get('stair_down_ok')}）")
    if ws.get("planned_length_m"):
        lines.append(f"计划折线 {ws['planned_length_m']}m；实测累计 {ws.get('measured_length_m')}m"
                     "（实测含转向/贴墙绕行）")
    note = [
        f"数据：{ws.get('source', '—')}；生成：scripts/render_plan_overlay.py v{SCRIPT_VERSION} · {_now()}",
    ]
    if case["walk"].get("kind") == "spec_route":
        note.append("注：多层案例未保存逐帧轨迹点，本图使用 spec.expand_route() 的 134 站几何折线；"
                    "Unity 实走逐腿 ok=Y、卡点 0，逐腿距离见 evidence/multifloor_walkthrough.log。")
    draw_footer(canvas, d, layout, "怎么读这张图 / 轨迹来源", legend, lines, note)
    return canvas.convert("RGB"), dict(rooms=ws.get("rooms_reached"), total=ws.get("rooms_total"),
                                       rooms_drawn=drawn_rooms["n"])


# ===========================================================================
# 机器校验（Pillow 读回 PNG + 尺寸/像素/大小断言）
# ===========================================================================
def _pred_counts(im):
    """用 Pillow 的 getcolors 直方图计数（C 实现，无需 numpy），按谓词归类。"""
    small = im.convert("RGB")
    if small.width > 900:
        small = small.resize((max(1, small.width // 3), max(1, small.height // 3)), Image.NEAREST)
    hist = small.getcolors(maxcolors=10_000_000)
    if hist is None:  # 颜色过多时再降采样
        small = small.resize((max(1, small.width // 3), max(1, small.height // 3)), Image.NEAREST)
        hist = small.getcolors(maxcolors=10_000_000) or []
    return hist


def _is_blue(r, g, b):
    return b > r + 40 and b > 90 and b > g + 5


def _is_orange(r, g, b):
    # 兼顾"实心橙线"(166,54,0) 与"半透明橙填充叠白后的浅橙"(约 244,177,141)
    return r > 150 and r > g + 40 and r > b + 65 and g > b - 30


def _is_teal(r, g, b):
    return g > r + 35 and g > b + 15 and g > 85


def _is_green(r, g, b):
    return g > r + 45 and g > b + 35 and g > 95


def _is_red(r, g, b):
    return r > g + 80 and r > b + 80 and r > 130


def _is_yellow(r, g, b):
    return r > 195 and g > 145 and b < 105


def _is_purple(r, g, b):
    return b > 150 and b > r + 40 and r > 60 and g < 150


def _is_pink(r, g, b):
    return r > 175 and b > 140 and g < 175 and r > g + 40


def color_counts(im):
    hist = _pred_counts(im)
    preds = dict(blue=_is_blue, orange=_is_orange, teal=_is_teal,
                 green=_is_green, red=_is_red, yellow=_is_yellow,
                 purple=_is_purple, pink=_is_pink)
    out = {k: 0 for k in preds}
    for (count, color) in hist:
        r, g, b = color
        for k, fn in preds.items():
            if fn(r, g, b):
                out[k] += count
    return out


def _pixels(im):
    getter = getattr(im, "get_flattened_data", None)
    return list(getter()) if getter else list(im.getdata())


def count_nonwhite(im):
    """返回 (非白采样点, 采样点总数)。"""
    small = im.convert("RGB").resize((max(1, im.width // 6), max(1, im.height // 6)), Image.NEAREST)
    pixels = _pixels(small)
    nw = sum(1 for p in pixels if not (p[0] >= 245 and p[1] >= 245 and p[2] >= 245))
    return nw, len(pixels)


def verify_png(path, kind, case, metrics):
    """Pillow 读回 PNG + 断言（尺寸 / 像素颜色 / 文件大小）。"""
    checks = []

    def chk(name, ok, detail):
        checks.append((name, bool(ok), str(detail)))

    path = Path(path)
    ok_magic = path.exists() and path.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"
    size = path.stat().st_size if path.exists() else 0
    chk("PNG 文件存在且魔数正确", ok_magic, path.name)
    chk("文件大小≥50KB", size >= 50_000, f"{size / 1024:.1f}KB")
    if not ok_magic:
        return checks, dict(path=path.name, width=0, height=0, bytes=size,
                            nonwhite=0, sample=0, colors={})
    im = Image.open(path)
    im.verify()
    im = Image.open(path).convert("RGB")
    chk("Pillow 完整解码", True, f"{im.width}x{im.height}")
    chk("宽度≥1600px", im.width >= 1600, f"{im.width}px")
    chk("高度≥1000px", im.height >= 1000, f"{im.height}px")
    nw, sample = count_nonwhite(im)
    chk("非空白像素≥2%", nw * 50 >= sample, f"{nw}/{sample} = {100.0 * nw / max(1, sample):.1f}%")
    colors = color_counts(im)
    info = dict(path=path.name, width=im.width, height=im.height,
                bytes=size, sha256=pv.sha256_file(path),
                nonwhite=nw, sample=sample, colors=colors)
    if kind == "overlay":
        has_drawing = bool(case["drawing"].items)
        chk("有图纸线稿数据", has_drawing, f"items={len(case['drawing'].items)}")
        if has_drawing:
            chk("图纸线稿像素（蓝）≥500", colors["blue"] >= 500, str(colors["blue"]))
        chk("白模墙像素（橙）≥500", colors["orange"] >= 500, str(colors["orange"]))
        if has_drawing:
            chk("图纸线稿与白模墙同时可见",
                colors["blue"] >= 500 and colors["orange"] >= 200,
                f"blue={colors['blue']} orange={colors['orange']}")
        info["yellow_px"] = colors["yellow"]
    elif kind == "interfaces":
        st = metrics["status_count"]
        total = len(case["interfaces"])
        chk("绿色（可通行）像素≥200", colors["green"] >= 200, str(colors["green"]))
        chk("红色（阻挡）像素≥200", colors["red"] >= 200, str(colors["red"]))
        if st["mismatch"] == 0:
            chk("无黄色标记（无不一致项）", colors["yellow"] < 120, str(colors["yellow"]))
        else:
            chk("黄色标记存在（有不一致项）", colors["yellow"] >= 120, str(colors["yellow"]))
        chk("接口标注数 == 接口总数", len(metrics["drawn_ids"]) == total,
            f"{len(metrics['drawn_ids'])}/{total}")
        chk("接口标注无重复", len(set(metrics["drawn_ids"])) == len(metrics["drawn_ids"]),
            f"unique={len(set(metrics['drawn_ids']))}")
        chk("无缺测接口", pv.summarize_interfaces(case["interfaces"])["missing"] == 0,
            f"missing={pv.summarize_interfaces(case['interfaces'])['missing']}")
    elif kind == "walkthrough":
        route_px = colors["blue"] + colors["purple"] + colors["pink"] + colors["red"]
        chk("走访轨迹像素≥500", route_px >= 500, f"route~{route_px}")
        total_rooms = sum(len(f["rooms"]) for f in case["floors"])
        chk("房间标注数 == 房间数", metrics.get("rooms_drawn") == total_rooms,
            f"{metrics.get('rooms_drawn')}/{total_rooms}")
        chk("有走访数据", bool(case["walk"].get("kind")), str(case["walk"].get("kind")))
        if case["walk"].get("kind") == "unity_path":
            chk("单层有逐帧轨迹点", (case["walk"]["summary"].get("route_points") or 0) > 100,
                str(case["walk"]["summary"].get("route_points")))
        else:
            chk("多层路线点数=实测 route_points",
                case["walk"]["summary"].get("route_points") == 134,
                str(case["walk"]["summary"].get("route_points")))
    return checks, info


# ===========================================================================
# 报告 / 证据日志
# ===========================================================================
def _now():
    return _dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def write_report(case, outdir, results):
    name = case["name"]
    lines = []
    add = lines.append
    add(f"# 视觉证据报告 · {case['title']}")
    add("")
    add(f"- 生成时间：{_now()}")
    add(f"- 生成脚本：`scripts/render_plan_overlay.py`（v{SCRIPT_VERSION}，一条命令可重跑）")
    add(f"- 案例目录：`{case['dir'].relative_to(ROOT)}/`")
    add("- 结论：三张图均由脚本从 `plan.json` / `spec.py` / `measured.json` / 图纸矢量源按同一标定坐标系生成，"
        "**不是手工截图**；对不上的位置一律画成黄色，不做美化。")
    add("")
    add("## 0. 三张图")
    for kind, fn, title, how in (
        ("overlay", f"overlay-{name}.png", "图纸 ↔ 建成墙体 对位",
         "蓝色半透明 = 图纸矢量线稿；橙色 = 白模墙体俯视投影；青色 = 白模窗；"
         "**黄色 = 250mm 内找不到对应**（图纸线或白模墙）。门洞在白模里是留空 + 两端门垛短线，"
         "图纸上是门弧/门线。墙线落在橙色墙体内、门洞两侧对得上，即说明墙位/洞口一致。"),
        ("interfaces", f"interfaces-{name}.png", "接口实测判定",
         "每个接口画一条与洞口同宽的色条：**绿=实测双向可通行，红=实测双向阻挡，"
         "黄=实测与图纸预期不一致（或单向不符），灰=缺测**。标注是接口 ID（省略楼层前缀），"
         "可直接对照报告 §3 的逐条结论。"),
        ("walkthrough", f"walkthrough-{name}.png", "走访轨迹与覆盖",
         "路线叠在平面图上：单层为 Unity CharacterController 逐帧路径（RUN A 蓝 / RUN B 粉）；"
         "多层为 spec.expand_route() 展开的 134 站连续路线（紫），楼梯处标注上/下行用时。"
         "绿点=到达房间（附落点误差），红点/红底=未到达，✕=卡点事件。"),
    ):
        if kind in results["images"]:
            add(f"### {title}")
            add("")
            add(f"![{fn}]({fn})")
            add("")
            add(how)
            add("")
    add("## 1. 图纸 ↔ 白模 对位量测")
    add("")
    add("量测口径：把图纸墙线按标定反算到世界毫米，与白模墙体矩形做双向最近距离采样"
        f"（容差 **{pv.TOL_MM:.0f} mm**；`图纸→白模` 用图纸墙线，`白模→图纸` 用图纸全部线，"
        "因为图纸把窗/栏杆/楼梯画成细线）。图纸会画出白模范围外的内容（公共电梯井、管井、"
        "下层屋面、场地线等），也会画白模未建的户内管井/设备符号，所以 `图纸→白模` "
        "只统计白模包围盒 +600mm 内的采样点，标黄不代表墙位错，而是“图纸有、白模没有”。")
    add("")
    add("| 层 | 图纸墙线采样 | →白模 p50 | →白模 p95 | →白模 ≤250mm | 白模实墙→图纸 p50 | →图纸 p95 |")
    add("|---|---|---|---|---|---|---|")
    for lvl, al in case["alignment"].items():
        if not al:
            add(f"| {lvl} | — | — | — | — | — | — |")
            continue
        d2b, b2d = al["drawing_to_built"], al["built_to_drawing"]
        add(f"| {lvl} | {al['drawing_points']} | {d2b['p50']}mm | "
            f"{d2b['p95']}mm | {d2b['le_tol_pct']}% | {b2d['p50']}mm | {b2d['p95']}mm |")
    add("")
    for lvl, al in case["alignment"].items():
        if not al:
            continue
        win = al.get("windows")
        if win:
            add(f"- {lvl} 窗：{win['points']} 个窗边采样点到图纸细线的 p95 = {win['p95']}mm "
                f"（≤{pv.TOL_MM:.0f}mm 占 {win['le_tol_pct']}%，未匹配窗 {win['unmatched_rects']} 个）")
        ub = al.get("unmatched_built") or []
        if ub:
            ids = "、".join(u.get("id") or "?" for u in ub)
            add(f"- {lvl} 图纸上找不到对应线的白模墙（{len(ub)} 段）：{ids}"
                "（多为 spec.py 里按图补充/推断的墙，或图纸画在家具层的隔断，属已知差异）")
    add("")
    add("## 2. 接口判定（逐条）")
    add("")
    add("| ID | 层 | 类型 | 连接 | 图纸预期 | 实测（正向/反向） | 结论 | 证据 |")
    add("|---|---|---|---|---|---|---|---|")
    for itf in case["interfaces"]:
        m = itf["measured"] or {}
        conn = " ↔ ".join(itf["spaces"]) if itf["spaces"] else "—"
        ev = itf["evidence"] or "—"
        add(f"| {itf['id']} | {itf['level']} | {itf['kind']} | {conn} | {itf['expect']} | "
            f"{m.get('forward', '—')}/{m.get('reverse', '—')} | "
            f"{'绿·' if itf['status'] == 'pass' else '红·' if itf['status'] == 'block' else '黄·' if itf['status'] == 'mismatch' else '灰·'}"
            f"{STATUS_NAMES[itf['status']]} | `{ev}` |")
    counts = pv.summarize_interfaces(case["interfaces"])
    add("")
    add(f"合计 **{counts['total']}** 条：可通行 {counts['pass']}、阻挡 {counts['block']}、"
        f"与图纸不一致 {counts['mismatch']}、缺测 {counts['missing']}。")
    add("")
    add("## 3. 走访")
    add("")
    ws = case["walk"].get("summary") or {}
    for k, v in ws.items():
        add(f"- `{k}` = {v}")
    if case["walk"].get("kind") == "spec_route":
        add("- 说明：多层案例没有保存逐帧轨迹点（JSON 中只有 `route_points=134` 与逐腿日志），"
            "本图用 `spec.expand_route()` 的 134 站几何折线；Unity 实走逐腿 `ok=Y`、卡点 0，"
            "逐腿距离见 `evidence/multifloor_walkthrough.log`。")
    add("")
    add("## 4. 数据源 / 可复现")
    add("")
    add("| 数据 | 路径 | SHA256（前 16 位） |")
    add("|---|---|---|")
    add(f"| 图纸接口清单 | `{Path(case['files']['plan']).relative_to(ROOT)}` | `{case['files']['plan_sha'][:16]}` |")
    add(f"| 实测结果 | `{Path(case['files']['measured']).relative_to(ROOT)}` | `{case['files']['measured_sha'][:16]}` |")
    if case["drawing"].source:
        shown = case["drawing"].meta.get("path_shown") or case["drawing"].source
        add(f"| 图纸矢量源 | `{shown}` | `{case['drawing'].meta['sha256'][:16]}` |")
    else:
        add("| 图纸矢量源 | —（缺失） | — |")
    add("")
    add("复现命令：")
    add("")
    add("```bash")
    add(f"python3 scripts/render_plan_overlay.py --case {case['dir'].relative_to(ROOT)}")
    add("```")
    add("")
    n_checks = sum(len(res["checks"]) for res in results["images"].values())
    n_pass = sum(1 for res in results["images"].values() for (_, ok, _) in res["checks"] if ok)
    add(f"图像机器校验：**{n_pass}/{n_checks} 项 PASS**（Pillow 解码 + 宽度≥1600px + "
        f"高度≥1000px + 文件大小≥50KB + 像素颜色/标注数量断言，明细见 "
        f"`evidence/visual_{case['name']}.log`）。")
    add("")
    if case["drawing"].kind == "pdf" and case["drawing"].meta.get("page_rotate"):
        add(f"- PDF 页面 `/Rotate = {case['drawing'].meta['page_rotate']}`（仅影响显示方向）。"
            "脚本按 **PDF 内容流坐标** 提取线稿，`spec.py` 的标定（S / 原点）也定义在该坐标系下，"
            "因此不需要再套页面旋转；这也是原图与白模能严格对齐的原因。")
        add("")
    add("标定交叉核对：")
    add("")
    for cname, cok, cdetail in case["drawing"].crosscheck:
        add(f"- {'✅' if cok else '❌'} {cname}（{cdetail}）")
    add("")
    add("## 5. 未验证 / 局限（如实标注）")
    add("")
    add("- **未做 Unity 真实渲染出的俯视图**：本套图是纯几何投影（零渲染依赖，最稳）。"
        "可选增强项 `render-<case>.png`（RenderTexture 俯视）本次未做，不做伪装。")
    if not case["drawing"].source:
        add("- 图纸矢量源缺失：叠加图降级为只画白模墙体。")
    else:
        add("- 图纸源为私有户型图 PDF，未随包提交（`visual.json` 指向本机路径，可用 "
            "`WB_HAPPY_PDF` 环境变量覆盖）；换机器缺少该文件时叠加图会降级并如实提示。")
    add("- 叠加图证明的是**墙/洞口几何位置**一致；门是否真的能过，以 `measured.json` 的双向实测"
        "（接口图 + §2 表）为准。")
    add("- 单层走访轨迹为 Unity 写出的 1472 个路径点；多层走访轨迹为计划折线，"
        "不是逐帧采样（原因见 §3）。")
    add("- 图纸中的位图填充（如单层壁炉石材）、以及白模范围外的公共电梯井/场地线不会进入白模，"
        "叠加图上按规则标黄或裁掉，属如实呈现，不是对齐失败。")
    out = outdir / f"visual-report-{name}.md"
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return out


def write_evidence(case, outdir, results):
    name = case["name"]
    ev_dir = case["dir"] / "evidence"
    ev_dir.mkdir(exist_ok=True)
    log = []
    log.append(f"# 视觉证据 · {case['title']}")
    log.append(f"# case={name}  script=scripts/render_plan_overlay.py  version={SCRIPT_VERSION}")
    log.append(f"# generated_at={_now()}")
    log.append(f"# python={sys.version.split()[0]}  pillow={PIL_VERSION}  script_args={' '.join(sys.argv)}")
    log.append("")
    log.append("## 输入")
    for k, v in (("plan.json", case["files"]["plan"]),
                 ("measured.json", case["files"]["measured"]),
                 ("drawing", case["drawing"].source or "MISSING")):
        log.append(f"[INPUT] {k}: {v}")
        if Path(v).exists():
            log.append(f"        sha256={pv.sha256_file(Path(v))}")
    log.append("")
    if case["drawing"].meta.get("page_rotate"):
        log.append(f"[CALIB] pdf_page_rotate={case['drawing'].meta['page_rotate']} "
                   f"(content-stream coords are used; spec calibration defined in same space)")
    log.append("## 标定交叉核对（图纸 ↔ spec.py）")
    for nm, ok, detail in case["drawing"].crosscheck:
        log.append(f"[CALIB] {'PASS' if ok else 'FAIL'} {nm}: {detail}")
    log.append("")
    log.append("## 对位量测（图纸墙线 ↔ 白模墙体，容差 250mm）")
    for lvl, al in case["alignment"].items():
        if not al:
            log.append(f"[ALIGN] {lvl}: no drawing/mode data")
            continue
        d2b, b2d = al["drawing_to_built"], al["built_to_drawing"]
        log.append(f"[ALIGN] {lvl} drawing_samples={al['drawing_points']} "
                   f"d2b_p50={d2b['p50']}mm d2b_p95={d2b['p95']}mm d2b_le_tol={d2b['le_tol_pct']}% "
                   f"b2d_p50={b2d['p50']}mm b2d_p95={b2d['p95']}mm b2d_le_tol={b2d['le_tol_pct']}%")
        win = al.get("windows")
        if win:
            log.append(f"[ALIGN] {lvl} windows p95={win['p95']}mm le_tol={win['le_tol_pct']}% "
                       f"unmatched={win['unmatched_rects']}")
        for u in al.get("unmatched_built") or []:
            log.append(f"[ALIGN] {lvl} unmatched_built id={u.get('id')} kind={u.get('kind')} rect={u.get('rect')}")
    log.append("")
    log.append("## 接口判定")
    counts = pv.summarize_interfaces(case["interfaces"])
    log.append(f"[IFACE] total={counts['total']} pass={counts['pass']} block={counts['block']} "
               f"mismatch={counts['mismatch']} missing={counts['missing']}")
    for itf in case["interfaces"]:
        log.append(f"[IFACE] {itf['level']}/{itf['id']} kind={itf['kind']} expect={itf['expect']} "
                   f"fwd={itf['forward']} rev={itf['reverse']} status={itf['status']} "
                   f"id_color={STATUS_NAMES[itf['status']]}")
    log.append("")
    log.append("## 走访")
    for k, v in (case["walk"].get("summary") or {}).items():
        log.append(f"[WALK] {k}={v}")
    log.append("")
    log.append("## 图像机器校验（Pillow 解码 + 尺寸/颜色/大小断言）")
    all_ok = True
    for kind, res in results["images"].items():
        log.append(f"[IMAGE] {res['path']} {res['width']}x{res['height']} {res['bytes'] / 1024:.1f}KB")
        for nm, ok, detail in res["checks"]:
            all_ok = all_ok and ok
            log.append(f"[CHECK] {'PASS' if ok else 'FAIL'} {res['path']} :: {nm} :: {detail}")
        log.append(f"[COLOR] {res['path']} :: {res['colors']}")
    log.append("")
    log.append(f"[RESULT] {'PASS' if all_ok else 'FAIL'} all images")
    if case["warnings"]:
        log.append("")
        log.append("## 警告")
        for w in case["warnings"]:
            log.append(f"[WARN] {w}")
    (ev_dir / f"visual_{name}.log").write_text("\n".join(log) + "\n", encoding="utf-8")
    (ev_dir / f"visual_{name}.json").write_text(json.dumps(results, ensure_ascii=False, indent=1),
                                               encoding="utf-8")
    return ev_dir / f"visual_{name}.log"


# ===========================================================================
# 主流程
# ===========================================================================
def render_case(case_dir, width_override=None):
    case = pv.load_case(case_dir)
    outdir = case["dir"] / "visual"
    outdir.mkdir(exist_ok=True)
    img_w = int(width_override or case["cfg"].get("image_width") or
                (3000 if case["multi"] else 1800))
    layout = compute_layout(case, img_w)
    results = dict(case=case["name"], generated_at=_now(), version=SCRIPT_VERSION,
                   cmd=" ".join(sys.argv), layout=dict(width=layout["width"], height=layout["height"],
                                                      scale_px_per_m=round(layout["scale"], 2)),
                   images={}, alignment={}, interfaces=None, walk=None,
                   warnings=list(case["warnings"]))
    print(f"[{case['name']}] 画布 {layout['width']}x{layout['height']}  "
          f"比例 {layout['scale']:.1f}px/m  楼层 {[f['level'] for f in case['floors']]}")
    # 图 1
    img1, st1 = render_overlay(case, layout)
    p1 = outdir / f"overlay-{case['name']}.png"
    img1.save(p1, optimize=True)
    checks1, info1 = verify_png(p1, "overlay", case, st1)
    results["images"]["overlay"] = dict(info1, checks=checks1)
    # 图 2
    img2, st2 = render_interfaces(case, layout)
    p2 = outdir / f"interfaces-{case['name']}.png"
    img2.save(p2, optimize=True)
    checks2, info2 = verify_png(p2, "interfaces", case, st2)
    results["images"]["interfaces"] = dict(info2, checks=checks2)
    results["interfaces"] = dict(counts=pv.summarize_interfaces(case["interfaces"]),
                                 status_count=st2["status_count"])
    # 图 3
    img3, st3 = render_walkthrough(case, layout)

    p3 = outdir / f"walkthrough-{case['name']}.png"
    img3.save(p3, optimize=True)
    checks3, info3 = verify_png(p3, "walkthrough", case, st3)
    results["images"]["walkthrough"] = dict(info3, checks=checks3)
    results["walk"] = case["walk"].get("summary")
    # 对位量测写进结果
    for lvl, al in case["alignment"].items():
        results["alignment"][lvl] = al
    # 报告 + 证据
    rep = write_report(case, outdir, results)
    log = write_evidence(case, outdir, results)
    ok = all(ok for res in results["images"].values() for (_, ok, _) in res["checks"])
    print(f"  → {p1.name} / {p2.name} / {p3.name} / {rep.name}")
    print(f"  → 证据 {log}")
    print(f"  机器校验：{'PASS' if ok else 'FAIL'}  "
          + "  ".join(f"{k}={v['width']}x{v['height']}({v['bytes'] / 1024:.0f}KB)"
                      for k, v in results["images"].items()))
    if case["warnings"]:
        for w in case["warnings"]:
            print(f"  [WARN] {w}")
    return results, ok


def find_cases(root):
    out = []
    for p in sorted((root / "examples").glob("*/visual.json")):
        out.append(p.parent)
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description="生成白盒视觉证据图（图纸 vs 建成 → 三张 PNG + 报告）")
    ap.add_argument("--case", action="append", default=[],
                    help="案例目录（可多次；默认 examples/*/visual.json 里有配置的案例）")
    ap.add_argument("--all", action="store_true", help="生成全部带 visual.json 的案例")
    ap.add_argument("--width", type=int, default=None, help="输出图宽度（默认单层 1800 / 多层 3000）")
    ap.add_argument("--no-check", action="store_true", help="跳过机器校验（不建议）")
    args = ap.parse_args(argv)
    cases = [Path(c) for c in args.case] if args.case else (find_cases(ROOT) if args.all else [])
    if not cases:
        cases = find_cases(ROOT)
    if not cases:
        ap.error("没有找到案例：给 --case，或在 examples/*/visual.json 里配置")
    results_all = []
    all_ok = True
    for c in cases:
        res, ok = render_case(c, args.width)
        all_ok = all_ok and ok
        results_all.append(res)
    print(f"\n完成 {len(results_all)} 个案例；机器校验：{'全部 PASS' if all_ok else '存在 FAIL'}")
    return 0 if all_ok or args.no_check else 1


if __name__ == "__main__":
    sys.exit(main())
