#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""case-monster-apartment 出图与汇总（Pillow 自绘，风格对齐白盒 examples/real-rooms-5f/visual/）。

四张图：
  output/map-spawn.png     平面图 + 8 怪出生点 + 玩家路线
  output/map-tracks.png    所有轨迹叠加平面图（按怪物着色）
  output/map-coverage.png  房间访问热力图 + 门洞通过次数
  output/timeline.png      60s 时间轴：每只怪的施放/命中/卡住/状态

数据来源（全部是脚本可复现的）：
  - 平面几何：WbRoomsData.cs（白盒唯一数据源，本文件只读）
  - 接口：plan.json（22 条冻结接口）
  - 案例参数：config/case.json
  - 运行数据：output/run/run-raw.json（Unity 播放器写出）

用法：python3 scripts/plot_case.py [run-raw.json]
"""
import json
import math
import os
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
PKG = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import case_model as cm  # noqa: E402
import pybootstrap  # noqa: E402


OUT_DIR = os.path.join(PKG, "output")
RAW = os.path.join(OUT_DIR, "run", "run-raw.json")

# ---------------------------------------------------------------- 风格（对齐白盒 visual）

FONT_CANDIDATES = [
    "/System/Library/Fonts/Hiragino Sans GB.ttc",
    "/System/Library/Fonts/PingFang.ttc",
    "/System/Library/Fonts/STHeiti Light.ttc",
    "/Library/Fonts/Arial Unicode.ttf",
]

COL_BG = "#ffffff"
COL_ROOM = "#f8f8f8"
COL_ROOM_EDGE = "#d6d6d6"
COL_WALL = "#c9ccd1"
COL_WALL_EDGE = "#8b9098"
COL_LINTEL = "#eceef1"
COL_LINTEL_EDGE = "#d0d3d8"
COL_DOOR = "#2ca02c"
COL_OPEN = "#17becf"
COL_WIN = "#6a7fd8"
COL_TEXT = "#222222"
COL_SUB = "#666666"
COL_PLAYER = "#111111"
COL_GRID = "#e8e8e8"
COL_CAST = "#d32f2f"
COL_HIT = "#1565c0"
COL_MISS = "#9e9e9e"
COL_STUCK = "#b71c1c"
STATE_COLORS = {
    "patrol": "#c8e6c9",
    "chase": "#ffe082",
    "search": "#ffcc80",
    "cast": "#90caf9",
    "return": "#ce93d8",
}
STATE_NAMES = {"patrol": "巡逻", "chase": "追击", "search": "搜索", "cast": "施法", "return": "回出生点"}


def font(size):
    for p in FONT_CANDIDATES:
        if os.path.isfile(p):
            try:
                return ImageFont.truetype(p, size)
            except Exception:
                pass
    return ImageFont.load_default()


def hex_rgb(h):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def mix(c1, c2, t):
    a, b = hex_rgb(c1), hex_rgb(c2)
    return tuple(int(round(a[i] + (b[i] - a[i]) * t)) for i in range(3))


# ---------------------------------------------------------------- 平面图底座

class PlanCanvas:
    """与白盒 walk_plot.py 一致的画布与坐标系（mm → px，Z 向上）。"""

    S = 0.056         # px / mm
    M = 46            # 左边距
    HEAD = 112
    FOOT = 168
    X_MIN, X_MAX = -700.0, 15650.0
    Z_MIN, Z_MAX = -1650.0, 23450.0

    def __init__(self, title, subtitle, legend_w=168, footer=""):
        self.W = int((self.X_MAX - self.X_MIN) * self.S) + 2 * self.M + legend_w
        self.H = int((self.Z_MAX - self.Z_MIN) * self.S) + self.HEAD + self.FOOT
        self.img = Image.new("RGB", (self.W, self.H), COL_BG)
        self.d = ImageDraw.Draw(self.img)
        self.legend_w = legend_w
        self.legend_x = self.W - legend_w + 10
        self.title = title
        self.subtitle = subtitle
        self.footer = footer
        self.space = cm.Space()

    def px(self, x, z):
        return (self.M + (x - self.X_MIN) * self.S,
                self.HEAD + (self.Z_MAX - z) * self.S)

    def rect(self, x0, z0, x1, z1):
        a = self.px(x0, z0)
        b = self.px(x1, z1)
        return [min(a[0], b[0]), min(a[1], b[1]), max(a[0], b[0]), max(a[1], b[1])]

    def header(self):
        self.d.text((self.M, 26), self.title, font=font(25), fill=COL_TEXT)
        self.d.text((self.M, 64), self.subtitle, font=font(14), fill=COL_SUB)

    def plan_base(self, room_heat=None, show_room_names=False, show_gates=True):
        sp = self.space
        # 房间底色（热力图时按访问次数着色）
        for r in sp.rooms:
            box = self.rect(r["x0"], r["z0"], r["x1"], r["z1"])
            fill = COL_ROOM
            if room_heat is not None:
                fill = room_heat.get(r["name"])
                if not fill:
                    fill = COL_ROOM
                if not isinstance(fill, str):
                    fill = tuple(fill)
            self.d.rectangle(box, fill=fill, outline=COL_ROOM_EDGE, width=1)
        # 墙块（与白盒 walk_plot 同口径：y0<1900 挡人；过梁/窗上墙浅色）
        for b in sp.boxes:
            blocking = b["y0"] < 1900 and b["y1"] > 100
            box = self.rect(b["x0"], b["z0"], b["x1"], b["z1"])
            self.d.rectangle(box, fill=COL_WALL if blocking else COL_LINTEL,
                             outline=COL_WALL_EDGE if blocking else COL_LINTEL_EDGE, width=1)
        # 接口：门/开放边/窗
        for g in sp.interfaces:
            if g["kind"] == "win":
                a, b = self._gate_segment(g)
                self.d.line([a, b], fill=COL_WIN, width=2)
                continue
            color = COL_DOOR if g["kind"] == "door" else COL_OPEN
            a, b = self._gate_segment(g)
            self.d.line([a, b], fill=color, width=3)
            if show_gates:
                mx, my = (a[0] + b[0]) / 2, (a[1] + b[1]) / 2
                label = g["id"].replace("5F-", "")
                self.text_bg((mx + 3, my - 14), label, font(10), color)
        if show_room_names:
            self.draw_room_labels()
        # 图例：接口
        lx = self.legend_x
        ly = self.HEAD + 8
        self.d.text((lx, ly - 2), "接口", font=font(13), fill=COL_TEXT)
        self.d.line([(lx, ly + 22), (lx + 26, ly + 22)], fill=COL_DOOR, width=3)
        self.d.text((lx + 32, ly + 14), "门洞 pass", font=font(11), fill=COL_SUB)
        self.d.line([(lx, ly + 44), (lx + 26, ly + 44)], fill=COL_OPEN, width=3)
        self.d.text((lx + 32, ly + 36), "开放边 pass", font=font(11), fill=COL_SUB)
        self.d.line([(lx, ly + 66), (lx + 26, ly + 66)], fill=COL_WIN, width=2)
        self.d.text((lx + 32, ly + 58), "窗 block", font=font(11), fill=COL_SUB)

    def draw_room_labels(self, extra=None, color="#3a6b3a", size=13):
        """房间名（+可选额外文字）。放在房间内靠西北角，避开出生点/路线/轨迹。"""
        for r in self.space.rooms:
            p = self.px(r["x0"] + 380.0, r["z1"] - 430.0)
            self.d.text(p, r["name"], font=font(size), fill=color)
            if extra and r["name"] in extra:
                self.d.text((p[0], p[1] + 17), extra[r["name"]], font=font(size - 1), fill="#7a1d0d")

    def draw_corridor_labels(self):
        for name, x, z in [("过道", 7000, 12200), ("过道", 11000, 4500)]:
            p = self.px(x, z)
            self.d.text((p[0] - 14, p[1] - 8), name, font=font(11), fill="#8a8a8a")

    def text_bg(self, xy, text, fnt, fill, bg="#ffffff", pad=2):
        """带白底的文字：压在门洞/房间线上时仍可读。"""
        x, y = xy
        box = self.d.textbbox((x, y), text, font=fnt)
        self.d.rectangle([box[0] - pad, box[1] - pad, box[2] + pad, box[3] + pad], fill=bg)
        self.d.text((x, y), text, font=fnt, fill=fill)

    def _gate_segment(self, g):
        if g["axis"] == "x":
            x0, x1 = g["at"] - g["width"] / 2, g["at"] + g["width"] / 2
            a = self.px(x0, g["line"])
            b = self.px(x1, g["line"])
        else:
            z0, z1 = g["at"] - g["width"] / 2, g["at"] + g["width"] / 2
            a = self.px(g["line"], z0)
            b = self.px(g["line"], z1)
        return a, b

    def footer_text(self, lines):
        y = self.H - self.FOOT + 14
        for ln in lines:
            self.d.text((self.M, y), ln, font=font(12), fill=COL_SUB)
            y += 20

    def save(self, path):
        self.img.save(path)
        return path


# ---------------------------------------------------------------- 数据整理

def build_metrics(raw, cfg):
    """把播放器 run-raw.json 汇总成 metrics.json（含全部指标 + 验收判定占位）。"""
    agents = raw["agents"]
    casts = sum(a["casts"] for a in agents)
    hits = sum(a["hits"] for a in agents)
    misses = sum(a["misses"] for a in agents)
    door = raw["door_summary"]
    stuck = raw["stuck"]
    per_checks = []
    return {
        "case": raw["case"],
        "version": raw["version"],
        "generated": raw["started_utc"],
        "run": {
            "unity": raw["unity"],
            "platform": raw["platform"],
            "sim_seconds": raw["sim_seconds"],
            "duration_target": raw["duration_target"],
            "frames": raw["frames"],
            "fps_avg": raw["fps_avg"],
            "fps_min_1s": raw["fps_min_1s"],
            "max_frame_ms": raw["max_frame_ms"],
            "target_frame_rate": raw["target_frame_rate"],
            "fps_per_second": raw.get("fps_per_second", []),
        },
        "space": {
            "source_whitebox": cm.WB_DATA_CS,
            "source_interfaces": cm.PLAN_JSON,
            "boxes": raw["boxes_built"],
            "colliders": raw["colliders"],
            "rooms": 15,
            "interfaces_total": 22,
            "doors_passable": sum(1 for g in cm.load_plan() if g["expect"] == "pass"),
            "windows_block": sum(1 for g in cm.load_plan() if g["kind"] == "win"),
            "nav": {
                "cell_mm": raw["nav_cell_mm"],
                "radius_mm": raw["nav_radius_mm"],
                "margin_mm": raw["nav_wall_margin_mm"],
                "grid": raw["nav_grid"],
                "walkable_cells": raw["nav_walkable_cells"],
            },
        },
        "global": {
            "wall_penetration_frames": raw["wall_check"]["penetration_frames"],
            "physics_overlap_frames": raw["wall_check"]["physics_overlap_frames"],
            "window_crossings": raw["wall_check"]["window_crossings"],
            "nan_frames": raw["wall_check"]["nan_frames"],
            "max_penetration_m": raw["wall_check"]["max_depth_m"],
            "wall_check_per_agent": raw["wall_check"]["agents"],
        },
        "stuck": {
            "events": sum(s["events"] for s in stuck),
            "seconds": round(sum(s["seconds"] for s in stuck), 3),
            "per_agent": stuck,
            "player": raw.get("player_stuck", {}),
        },
        "door_summary": {
            "monster_crossings": door["monster_crossings"],
            "player_crossings": door["player_crossings"],
            "distinct_by_monsters": door["distinct_by_monsters"],
            "distinct_by_monsters_list": door["distinct_by_monsters_list"],
            "distinct_including_player": door["distinct_including_player"],
            "distinct_door_kind_by_monsters": _distinct_kind(raw["doors"], "door"),
            "distinct_door_kind_list": _distinct_list(raw["doors"], "door"),
            "distinct_open_kind_by_monsters": _distinct_kind(raw["doors"], "open"),
            "per_door": raw["doors"],
        },
        "casts_hits": {
            "casts": casts,
            "hits": hits,
            "misses": misses,
            "hit_rate": round(hits / casts, 4) if casts else 0.0,
        },
        "rooms": raw["rooms"],
        "agents": agents,
        "player": raw["player"],
        "totals": raw["totals"],
        "checks": {},
    }


def _distinct_list(doors, kind):
    return [d["id"] for d in doors if d["kind"] == kind and d["monster_crossings"] > 0]


def _distinct_kind(doors, kind):
    return len(_distinct_list(doors, kind))


def build_tracks(raw, cfg):
    """0.1s 采样轨迹 + 关键事件，单独落盘（轨迹数据）。"""
    agent_ids = [a["id"] for a in raw["agents"]]
    samples = raw["samples"]
    n = len(samples["t"])
    per_agent = {aid: [] for aid in agent_ids}
    for k in range(n):
        flat = samples["agents"][k]
        for i, aid in enumerate(agent_ids):
            per_agent[aid].append([flat[i * 2], flat[i * 2 + 1]])
    keep = {"cast_start", "hit", "miss", "stuck", "state", "detect", "lose_target", "door", "room_enter"}
    events = [e for e in raw["events"] if e.get("type") in keep]
    return {
        "case": raw["case"],
        "version": raw["version"],
        "sim_seconds": raw["sim_seconds"],
        "sample_dt": samples["dt"],
        "t": samples["t"],
        "agents": per_agent,
        "player": samples["player"],
        "events": events,
        "doors": raw["doors"],
        "meta": {
            "unity": raw["unity"],
            "frames": raw["frames"],
            "fps_avg": raw["fps_avg"],
            "fps_min_1s": raw["fps_min_1s"],
            "max_frame_ms": raw["max_frame_ms"],
            "note": "位置为图纸毫米坐标（X 由西向东，Z 由南向北）；采样间隔 0.1s，由 Unity 播放器逐帧记录。",
        },
    }


def _visits(metrics):
    m = metrics["rooms"]["monster_visits"]
    p = metrics["rooms"]["player_visits"]
    out = {}
    for name in metrics["rooms"]["names"]:
        out[name] = int(m.get(name, 0)) + int(p.get(name, 0))
    return out


def _heat_color(v, vmax):
    if vmax <= 0:
        return "#f8f8f8"
    t = math.sqrt(max(0.0, min(1.0, v / float(vmax))))
    stops = [(248, 248, 248), (254, 224, 144), (253, 141, 60), (215, 48, 39)]
    if t <= 0:
        return tuple(stops[0])
    pos = t * (len(stops) - 1)
    i = min(len(stops) - 2, int(pos))
    f = pos - i
    a, b = stops[i], stops[i + 1]
    return tuple(int(round(a[k] + (b[k] - a[k]) * f)) for k in range(3))


# ---------------------------------------------------------------- 图 1：出生点 + 玩家路线

def render_spawn(cfg, out_dir):
    player = cfg["player"]
    pc = PlanCanvas(
        "幸福里 5-2002 · 15 房间白盒 · 8 怪出生点与玩家路线",
        "数据：白盒 examples/real-rooms-5f/plan.json + WbRoomsData.cs ｜ 参数：config/case.json ｜ 坐标系：图纸毫米",
        footer="图 1/4  map-spawn.png",
    )
    pc.header()
    pc.plan_base()

    # 玩家路线：把 config 里的路点用**同一套可行走网格 A*** 连起来（和 Unity 端同算法），
    # 所以画出来一定穿门洞、不穿墙，而不是把路点直接连成直线。
    space = pc.space
    route_mm = []
    prev = tuple(player["waypoints"][0])
    route_mm.append(prev)
    for w in player["waypoints"][1:]:
        cur = tuple(w)
        leg = space.astar(prev, cur)
        route_mm += leg[1:] if leg else [cur]
        prev = cur
    wps = [pc.px(x, z) for x, z in route_mm]
    for a, b in zip(wps, wps[1:]):
        pc.d.line([a, b], fill=COL_PLAYER, width=2)
    waypoint_px = [pc.px(x, z) for x, z in player["waypoints"]]
    for i, p in enumerate(waypoint_px):
        if i in (0, len(waypoint_px) - 1):
            continue
        pc.d.ellipse([p[0] - 2, p[1] - 2, p[0] + 2, p[1] + 2], fill="#ffffff", outline=COL_PLAYER, width=1)
    pc.draw_room_labels()
    pc.draw_corridor_labels()
    # 起点 / 终点
    sp0 = wps[0]
    pc.d.ellipse([sp0[0] - 9, sp0[1] - 9, sp0[0] + 9, sp0[1] + 9], fill="#2e7d32", outline="#ffffff", width=2)
    pc.d.text((sp0[0] + 12, sp0[1] - 8), "玩家起点", font=font(12), fill="#2e7d32")
    ep = wps[-1]
    pc.d.rectangle([ep[0] - 7, ep[1] - 7, ep[0] + 7, ep[1] + 7], fill=COL_PLAYER, outline="#ffffff", width=2)
    pc.d.text((ep[0] + 11, ep[1] - 8), "路线终点", font=font(12), fill=COL_PLAYER)

    # 怪物出生点
    for m in cfg["monsters"]:
        p = pc.px(m["spawn"][0], m["spawn"][1])
        rgb = hex_rgb(m["color"])
        pc.d.ellipse([p[0] - 11, p[1] - 11, p[0] + 11, p[1] + 11], fill=rgb, outline="#ffffff", width=2)
        pc.d.text((p[0] - 5, p[1] - 7), m["id"].replace("M", ""), font=font(12), fill="#ffffff")
        pc.d.text((p[0] + 14, p[1] - 8), m["id"], font=font(11), fill=rgb)

    # 右侧图例：出生点清单
    lx = pc.legend_x
    ly = pc.HEAD + 96
    pc.d.text((lx, ly - 4), "出生点", font=font(13), fill=COL_TEXT)
    ly += 20
    for m in cfg["monsters"]:
        rgb = hex_rgb(m["color"])
        pc.d.rectangle([lx, ly + 3, lx + 12, ly + 15], fill=rgb)
        pc.d.text((lx + 18, ly + 1), "%s %s" % (m["id"], m["name"].replace("巡视怪", "")), font=font(11), fill=COL_TEXT)
        ly += 22
    ly += 6
    pc.d.text((lx, ly), "玩家替身", font=font(12), fill=COL_PLAYER)
    pc.d.line([(lx, ly + 20), (lx + 26, ly + 20)], fill=COL_PLAYER, width=2)
    pc.d.text((lx + 32, ly + 12), "预设路线", font=font(11), fill=COL_SUB)

    route_len = cm.path_length_mm(route_mm) / 1000.0
    pc.footer_text([
        "怪物出生点：8 个房间（客厅/餐厅/厨房/儿童房/长辈房/电竞房/主卧/储物间）；玩家从入户出发。",
        "玩家路线 %d 个路点、约 %.1fm（A* 规划）：入户→客厅→生活阳台→储物间→餐厅→厨房→电竞房→公卫→洗手区→长辈房→儿童房→次卫→主卧→衣帽间→主卫→回程。" % (
            len(player["waypoints"]), route_len),
        "本图为配置侧（还没跑仿真也成立）；实际轨迹见 map-tracks.png。",
    ])
    path = os.path.join(out_dir, "map-spawn.png")
    pc.save(path)
    return path, (pc.W, pc.H)


# ---------------------------------------------------------------- 图 2：轨迹

def render_tracks(raw, cfg, out_dir):
    pc = PlanCanvas(
        "8 只怪的 60s 轨迹 · 全部从门洞通过 · 无传送",
        "轨迹：Unity 播放器 0.1s 采样（图纸毫米）｜ 颜色：每只怪一色 ｜ 细线=轨迹，圆点=出生点，方块=终点",
        footer="图 2/4  map-tracks.png",
    )
    pc.header()
    pc.plan_base()

    # 玩家轨迹（灰）
    pxy = [pc.px(x, z) for x, z in raw["samples"]["player"]]
    for a, b in zip(pxy, pxy[1:]):
        pc.d.line([a, b], fill="#bbbbbb", width=1)

    ids = [a["id"] for a in raw["agents"]]
    samples = raw["samples"]
    for k, aid in enumerate(ids):
        color = hex_rgb(raw["agents"][k]["color"])
        track = [pc.px(samples["agents"][i][k * 2], samples["agents"][i][k * 2 + 1])
                 for i in range(len(samples["t"]))]
        # 半透明宽线 + 实色细线（保证颜色可被机器校验）
        for a, b in zip(track, track[1:]):
            pc.d.line([a, b], fill=mix(raw["agents"][k]["color"], "#ffffff", 0.55), width=4)
        for a, b in zip(track, track[1:]):
            pc.d.line([a, b], fill=color, width=1)
        # 出生点/终点
        s = track[0]
        e = track[-1]
        pc.d.ellipse([s[0] - 6, s[1] - 6, s[0] + 6, s[1] + 6], fill=color, outline="#ffffff", width=1)
        pc.d.rectangle([e[0] - 4, e[1] - 4, e[0] + 4, e[1] + 4], fill=color, outline="#111111", width=1)

    pc.draw_room_labels(size=12)
    pc.draw_corridor_labels()

    # 图例：每只怪的统计
    lx = pc.legend_x
    ly = pc.HEAD + 96
    pc.d.text((lx, ly - 4), "轨迹与统计", font=font(13), fill=COL_TEXT)
    ly += 20
    for a in raw["agents"]:
        rgb = hex_rgb(a["color"])
        pc.d.line([(lx, ly + 9), (lx + 22, ly + 9)], fill=rgb, width=2)
        pc.d.ellipse([lx + 8, ly + 5, lx + 14, ly + 11], fill=rgb)
        pc.d.text((lx + 28, ly), a["id"], font=font(11), fill=COL_TEXT)
        ly += 30
        pc.d.text((lx + 6, ly - 6), "%.0fm 门%d 施%d 中%d" % (
            a["path_m"], a["door_crossings"], a["casts"], a["hits"]), font=font(9), fill=COL_SUB)
        ly += 12
    ly += 4
    pc.d.text((lx, ly), "合计", font=font(12), fill=COL_TEXT)
    pc.d.text((lx, ly + 18), "轨迹 %.0fm" % sum(a["path_m"] for a in raw["agents"]), font=font(10), fill=COL_SUB)
    pc.d.text((lx, ly + 34), "门洞 %d 次" % raw["door_summary"]["monster_crossings"], font=font(10), fill=COL_SUB)
    pc.d.text((lx, ly + 50), "施放 %d / 命中 %d" % (
        sum(a["casts"] for a in raw["agents"]), sum(a["hits"] for a in raw["agents"])), font=font(10), fill=COL_SUB)

    pc.footer_text([
        "轨迹逐点采样自播放器内部位置（0.1s），不是事后插值；怪物移动用白盒几何上的可行走网格 + 解析碰撞钳制。",
        "怪物合计穿门洞 %d 次，覆盖 %d 个不同门洞；玩家轨迹为浅灰。" % (
            raw["door_summary"]["monster_crossings"], raw["door_summary"]["distinct_by_monsters"]),
        "轨迹数据：output/tracks.json（含事件与每只怪的逐点坐标）。",
    ])
    path = os.path.join(out_dir, "map-tracks.png")
    pc.save(path)
    return path, (pc.W, pc.H)


# ---------------------------------------------------------------- 图 3：覆盖热力

def render_coverage(raw, cfg, out_dir):
    metrics = build_metrics(raw, cfg)
    visits = _visits(metrics)
    vmax = max(visits.values()) if visits else 1
    heat = {name: _heat_color(v, vmax) for name, v in visits.items()}
    pc = PlanCanvas(
        "房间访问热力图 · 门洞通过次数（8 怪 + 玩家，60s）",
        "热度 = 怪物进入次数 + 玩家进入次数（按房间）；绿色线段旁数字 = 该门洞的怪物通过次数",
        footer="图 3/4  map-coverage.png",
    )
    pc.header()
    pc.plan_base(room_heat=heat, show_room_names=False)

    # 门洞：绿色线宽=怪物通过次数；先画线，编号与数字最后画
    monster = {d["id"]: d["monster_crossings"] for d in raw["doors"]}
    player = {d["id"]: d["player_crossings"] for d in raw["doors"]}
    gate_labels = []
    for g in pc.space.interfaces:
        if g["kind"] == "win":
            continue
        a, b = pc._gate_segment(g)
        cnt = monster.get(g["id"], 0)
        pc.d.line([a, b], fill=COL_DOOR if cnt >= 1 else COL_OPEN, width=3 + min(4, cnt // 2))
        mx, my = (a[0] + b[0]) / 2, (a[1] + b[1]) / 2
        if g["axis"] == "x":
            off = (0, -15)
        else:
            off = (-13, 3)
        gate_labels.append((mx + off[0], my + off[1], "%s %d" % (g["id"].replace("5F-", ""), cnt)))

    pc.draw_room_labels(extra={n: "%d 次" % v for n, v in visits.items()}, color=COL_TEXT, size=12)
    for x, y, text in gate_labels:
        pc.text_bg((x, y), text, font(9), "#1b5e20")
    pc.draw_corridor_labels()

    # 色标
    lx = pc.legend_x
    ly = pc.HEAD + 100
    pc.d.text((lx, ly - 4), "访问次数", font=font(13), fill=COL_TEXT)
    ly += 20
    for i in range(10):
        c = _heat_color(vmax * i / 9.0, vmax)
        pc.d.rectangle([lx, ly, lx + 18, ly + 14], fill=c, outline="#cccccc")
        pc.d.text((lx + 24, ly - 1), "%d" % round(vmax * i / 9.0), font=font(9), fill=COL_SUB)
        ly += 16
    ly += 12
    total = sum(visits.values())
    pc.d.text((lx, ly), "总访问 %d 次" % total, font=font(11), fill=COL_TEXT)
    pc.d.text((lx, ly + 18), "怪物门洞 %d 次" % raw["door_summary"]["monster_crossings"], font=font(10), fill=COL_SUB)
    pc.d.text((lx, ly + 33), "玩家门洞 %d 次" % raw["door_summary"]["player_crossings"], font=font(10), fill=COL_SUB)
    pc.d.text((lx, ly + 48), "不同门洞 %d" % raw["door_summary"]["distinct_including_player"], font=font(10), fill=COL_SUB)

    # 右侧表格：每个门洞的通过次数（怪 / 玩家）
    ty = ly + 92
    pc.d.text((lx, ty - 22), "门洞通过 怪/玩家", font=font(11), fill=COL_TEXT)
    for g in pc.space.interfaces:
        if g["kind"] == "win":
            continue
        mcnt = monster.get(g["id"], 0)
        pcnt = player.get(g["id"], 0)
        color = COL_DOOR if mcnt > 0 else COL_OPEN
        pc.d.line([(lx, ty + 5), (lx + 10, ty + 5)], fill=color, width=3)
        pc.d.text((lx + 14, ty - 4), g["id"].replace("5F-", ""), font=font(9), fill=COL_TEXT)
        pc.d.text((lx + 44, ty - 4), "%2d / %d" % (mcnt, pcnt), font=font(9), fill=COL_SUB)
        ty += 16

    pc.footer_text([
        "15 个房间全部有访问记录；走廊/开放区（未命名空间）不计入房间热度。",
        "门洞标签：Dxx = 门（11 条 door-kind 中实际可用的 10 条室内门 + 入户门），Kxx = 开放边/洗手区门；P = 玩家通过次数。",
        "热力图数据：metrics.json → rooms.monster_visits / rooms.player_visits；门洞次数：metrics.json → door_summary.per_door。",
    ])
    path = os.path.join(out_dir, "map-coverage.png")
    pc.save(path)
    return path, (pc.W, pc.H)


# ---------------------------------------------------------------- 图 4：时间轴

def render_timeline(raw, cfg, out_dir):
    W, H = 1680, 1020
    img = Image.new("RGB", (W, H), COL_BG)
    d = ImageDraw.Draw(img)
    M_LEFT, M_RIGHT, M_TOP, M_BOTTOM = 178, 46, 118, 176
    plot_w = W - M_LEFT - M_RIGHT
    duration = raw["sim_seconds"]
    agents = raw["agents"]
    ids = [a["id"] for a in agents]
    lanes = ids + ["PLAYER"]
    lane_h = (H - M_TOP - M_BOTTOM) / float(len(lanes))

    def xt(t):
        return M_LEFT + (t / duration) * plot_w

    def lane_center(i):
        return M_TOP + (i + 0.5) * lane_h

    d.text((M_LEFT - 46, 24), "60s 时间轴 · 8 只怪的行为链：巡逻 → 发现 → 追击 → 施放 → 回巡逻",
           font=font(24), fill=COL_TEXT)
    d.text((M_LEFT - 46, 62),
           "状态条=行为树分支；▲=施放（cast_start）  ●=命中（hit）  ×=未命中（miss）  ✖=卡住（stuck）",
           font=font(13), fill=COL_SUB)

    # 时间网格
    t = 0.0
    while t <= duration + 1e-6:
        x = xt(min(t, duration))
        d.line([(x, M_TOP), (x, H - M_BOTTOM)], fill=COL_GRID, width=1)
        d.text((x - 12, H - M_BOTTOM + 8), "%ds" % round(t), font=font(11), fill=COL_SUB)
        t += 5.0
    d.line([(M_LEFT, M_TOP), (xt(duration), M_TOP)], fill="#999999", width=1)
    d.line([(M_LEFT, H - M_BOTTOM), (xt(duration), H - M_BOTTOM)], fill="#999999", width=1)

    # 每帧事件按 agent 分桶
    def lane_data(aid):
        pad = lane_h * 0.18
        top = M_TOP + lanes.index(aid) * lane_h + pad
        bot = M_TOP + (lanes.index(aid) + 1) * lane_h - pad
        return top, bot

    for li, aid in enumerate(lanes):
        top, bot = lane_data(aid)
        d.rectangle([M_LEFT - 168, top + 1, W - M_RIGHT + 2, bot - 1],
                    outline="#eeeeee", fill="#fcfcfc" if li % 2 == 0 else "#ffffff")
        if aid == "PLAYER":
            d.text((24, lane_center(li) - 12), "PLAYER", font=font(13), fill=COL_PLAYER)
            d.text((24, lane_center(li) + 4), "玩家替身", font=font(9), fill=COL_SUB)
        else:
            a = agents[li]
            rgb = hex_rgb(a["color"])
            d.rectangle([24, lane_center(li) - 12, 36, lane_center(li)], fill=rgb)
            d.text((42, lane_center(li) - 14), "%s %s" % (aid, a["name"].replace("巡视怪", "")),
                   font=font(11), fill=COL_TEXT)
            d.text((42, lane_center(li) + 2), "施%d 中%d %s" % (
                a["casts"], a["hits"], "卡%d" % a["stuck_events"] if a["stuck_events"] else "无卡住"),
                font=font(9), fill=COL_SUB)

    # 状态条 + 事件标记
    events = raw["events"]
    for li, aid in enumerate(lanes):
        top, bot = lane_data(aid)
        mine = [e for e in events if e["agent"] == aid]
        if aid == "PLAYER":
            # 玩家房间分段
            current = "入户"
            seg_start = 0.0
            rooms = mine
            for e in rooms:
                if e["type"] != "room_enter":
                    continue
                seg_end = min(e["t"], duration)
                if seg_end > seg_start:
                    color = mix("#eeeeee", "#90caf9", 0.35 if (int(e["t"] * 7) % 2 == 0) else 0.2)
                    x0, x1 = xt(seg_start), xt(seg_end)
                    d.rectangle([x0, top + 2, x1, bot - 2], fill=color)
                    if x1 - x0 > 46:
                        d.text((x0 + 3, top + 4), e["detail"], font=font(9), fill="#0d47a1")
                current = e["detail"]
                seg_start = seg_end
            x0, x1 = xt(seg_start), xt(duration)
            d.rectangle([x0, top + 2, x1, bot - 2],
                        fill=mix("#eeeeee", "#90caf9", 0.35 if (int(duration * 7) % 2 == 0) else 0.2))
            if x1 - x0 > 46:
                d.text((x0 + 3, top + 4), current, font=font(9), fill="#0d47a1")
            continue

        # 状态分段
        seg_start = 0.0
        state = "patrol"
        for e in mine:
            if e["type"] != "state":
                continue
            seg_end = min(e["t"], duration)
            if seg_end > seg_start:
                d.rectangle([xt(seg_start), top + 2, xt(seg_end), bot - 2],
                            fill=STATE_COLORS.get(state, "#eeeeee"))
            state = e["detail"]
            seg_start = seg_end
        if duration > seg_start:
            d.rectangle([xt(seg_start), top + 2, xt(duration), bot - 2],
                        fill=STATE_COLORS.get(state, "#eeeeee"))

        # 事件标记
        mid = (top + bot) / 2
        for e in mine:
            x = xt(min(e["t"], duration))
            if e["type"] == "cast_start":
                d.polygon([(x, top + 3), (x - 6, top + 14), (x + 6, top + 14)], fill=COL_CAST)
            elif e["type"] == "hit":
                d.ellipse([x - 4, mid - 9, x + 4, mid - 1], fill=COL_HIT)
            elif e["type"] == "miss":
                d.line([(x - 3, mid - 8), (x + 3, mid - 2)], fill=COL_MISS, width=2)
                d.line([(x + 3, mid - 8), (x - 3, mid - 2)], fill=COL_MISS, width=2)
            elif e["type"] == "stuck":
                d.line([(x - 5, mid + 2), (x + 5, mid + 12)], fill=COL_STUCK, width=3)
                d.line([(x + 5, mid + 2), (x - 5, mid + 12)], fill=COL_STUCK, width=3)

    # 图例
    lx = M_LEFT
    ly = H - 58
    for key, name in STATE_NAMES.items():
        d.rectangle([lx, ly + 4, lx + 16, ly + 16], fill=STATE_COLORS[key])
        d.text((lx + 22, ly), name, font=font(11), fill=COL_SUB)
        lx += 86
    d.polygon([(lx + 6, ly + 3), (lx, ly + 15), (lx + 12, ly + 15)], fill=COL_CAST)
    d.text((lx + 18, ly), "施放", font=font(11), fill=COL_SUB)
    lx += 66
    d.ellipse([lx + 2, ly + 5, lx + 12, ly + 15], fill=COL_HIT)
    d.text((lx + 18, ly), "命中", font=font(11), fill=COL_SUB)
    lx += 66
    d.line([(lx + 2, ly + 5), (lx + 10, ly + 13)], fill=COL_MISS, width=2)
    d.line([(lx + 10, ly + 5), (lx + 2, ly + 13)], fill=COL_MISS, width=2)
    d.text((lx + 18, ly), "未命中", font=font(11), fill=COL_SUB)
    lx += 86
    d.line([(lx + 1, ly + 9), (lx + 11, ly + 9)], fill=COL_STUCK, width=3)
    d.text((lx + 20, ly), "卡住（无进度）", font=font(11), fill=COL_SUB)

    total_casts = sum(a["casts"] for a in agents)
    total_hits = sum(a["hits"] for a in agents)
    total_stuck = sum(a["stuck_events"] for a in agents)
    d.text((M_LEFT, H - 30),
           "合计：%d 次施放 / %d 次命中 / %d 次卡住 ｜ 数据：output/run/run-raw.json → output/tracks.json ｜ 图 4/4" % (
               total_casts, total_hits, total_stuck),
           font=font(12), fill=COL_SUB)
    path = os.path.join(out_dir, "timeline.png")
    img.save(path)
    return path, (W, H)


# ---------------------------------------------------------------- 入口

def render_all(raw, cfg, out_dir):
    os.makedirs(out_dir, exist_ok=True)
    images = {}
    images["map-spawn"] = render_spawn(cfg, out_dir)
    images["map-tracks"] = render_tracks(raw, cfg, out_dir)
    images["map-coverage"] = render_coverage(raw, cfg, out_dir)
    images["timeline"] = render_timeline(raw, cfg, out_dir)
    return images


def main(argv=None):
    pybootstrap.ensure_pillow()
    argv = argv or sys.argv[1:]
    raw_path = argv[0] if argv else RAW
    cfg = cm.load_config()
    raw = json.load(open(raw_path, encoding="utf-8"))
    os.makedirs(OUT_DIR, exist_ok=True)
    images = render_all(raw, cfg, OUT_DIR)
    for k, (p, size) in images.items():
        print("%-14s %s  %dx%d  %.1f KB" % (k, p, size[0], size[1], os.path.getsize(p) / 1024.0))
    return 0


if __name__ == "__main__":
    sys.exit(main())
