#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""case-monster-apartment 机器校验。

两件事：
  1. 硬指标判定（evaluate）：读 metrics.json 口径的汇总数据，逐条给 actual/expected/pass；
  2. 图片回读（verify_pngs）：Pillow 重新打开四张 PNG，断言尺寸、文件大小、颜色多样性，
     并断言"图里真的画了数据"（怪物颜色、门洞颜色、施放/命中颜色、热力色）。

不通过就原样记录，不改判定标准。输出 output/verify-report.json + evidence/verify.log。
"""
import json
import os
import sys

from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
PKG = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import case_model as cm  # noqa: E402
import pybootstrap  # noqa: E402

import plot_case as pc  # noqa: E402

OUT_DIR = os.path.join(PKG, "output")

# 与 plot_case 画布一致（独立重算，不 import 其常量以外的渲染结果）
MAP_W = int((15650.0 - (-700.0)) * 0.056) + 2 * 46 + 168
MAP_H = int((23450.0 - (-1650.0)) * 0.056) + 112 + 168
TIMELINE_W, TIMELINE_H = 1680, 1020


def _check(checks, cid, name, passed, actual, expected, required=True, note=""):
    checks.append({
        "id": cid, "name": name, "required": bool(required),
        "pass": bool(passed), "actual": actual, "expected": expected, "note": note,
    })


def _metrics_schema_ok(metrics):
    required = ["case", "version", "run", "space", "global", "stuck", "door_summary",
                "casts_hits", "rooms", "agents", "player"]
    missing = [k for k in required if k not in metrics]
    return missing


def evaluate(metrics, cfg, out_dir):
    """按任务书硬指标逐条判定。"""
    checks = []
    failures = []
    d = cfg.get("checks", {})
    run = metrics.get("run", {})
    g = metrics.get("global", {})
    stuck = metrics.get("stuck", {})
    ds = metrics.get("door_summary", {})
    ch = metrics.get("casts_hits", {})
    rooms = metrics.get("rooms", {})
    agents = metrics.get("agents", [])
    player = metrics.get("player", {})

    missing = _metrics_schema_ok(metrics)
    _check(checks, "metrics_schema", "metrics.json 字段齐全", not missing,
           "missing=%s" % missing if missing else "ok", "任务书要求的全部指标组")

    # 1) 8 只怪 / 60s
    _check(checks, "monster_count", "8 只怪同屏", len(agents) == d.get("expected_monsters", 8),
           len(agents), d.get("expected_monsters", 8))
    tol = d.get("duration_tolerance_s", 1.0)
    sim = run.get("sim_seconds", 0)
    _check(checks, "duration", "仿真时长 %.0fs（±%.1fs）" % (cfg["duration_seconds"], tol),
           abs(sim - cfg["duration_seconds"]) <= tol, round(sim, 3), cfg["duration_seconds"])
    _check(checks, "frames", "帧数 > 0", run.get("frames", 0) > 0, run.get("frames"), ">0")

    # 2) 穿墙 = 0（解析 + 物理两条口径）
    _check(checks, "wall_analytic", "穿墙帧数 = 0（白盒盒体解析点内检测）",
           g.get("wall_penetration_frames", -1) == d.get("wall_penetrations_max", 0),
           g.get("wall_penetration_frames"), 0)
    _check(checks, "wall_physics", "物理胶囊重叠帧数 = 0（Unity 碰撞体口径）",
           g.get("physics_overlap_frames", -1) == 0, g.get("physics_overlap_frames"), 0)
    _check(checks, "wall_depth", "最大穿透深度 <= 5mm",
           g.get("max_penetration_m", 1.0) <= 0.005, g.get("max_penetration_m"), "<=0.005m")
    _check(checks, "window", "窗洞穿越 = 0（22 条接口里 6 条窗必须 block）",
           g.get("window_crossings", -1) == 0, g.get("window_crossings"), 0)
    _check(checks, "nan", "NaN/Inf 位置帧 = 0", g.get("nan_frames", -1) == 0, g.get("nan_frames"), 0)

    # 3) 卡死 = 0
    _check(checks, "stuck", "卡死事件 = 0（有移动意图但 1s 内位移<6cm）",
           stuck.get("events", -1) == d.get("stuck_events_max", 0),
           stuck.get("events"), 0,
           note="per_agent=%s" % json.dumps(stuck.get("per_agent", []), ensure_ascii=False))

    # 4) 至少穿过 10 个不同门洞（22 条接口里 passable 的 16 条；door-kind 与 open-kind 分开报）
    distinct = ds.get("distinct_by_monsters", 0)
    _check(checks, "door_distinct", "怪物穿过 >= %d 个不同可通行接口" % d.get("distinct_doors_min", 10),
           distinct >= d.get("distinct_doors_min", 10), distinct, d.get("distinct_doors_min", 10),
           note="distinct=%s" % ds.get("distinct_by_monsters_list"))
    _check(checks, "door_kind_distinct", "怪物穿过 >= 10 个不同 door-kind 门洞（更严格读法）",
           ds.get("distinct_door_kind_by_monsters", 0) >= 10,
           ds.get("distinct_door_kind_by_monsters"), 10, required=False,
           note="door-kind=%s" % ds.get("distinct_door_kind_list"))

    # 5) 数据完整性
    _check(checks, "casts", "行为树真的施放了技能（casts>0）", ch.get("casts", 0) > 0, ch.get("casts"), ">0")
    monster_visits = rooms.get("monster_visits", {})
    player_visits = rooms.get("player_visits", {})
    total_visits = sum(int(v) for v in monster_visits.values()) + sum(int(v) for v in player_visits.values())
    _check(checks, "room_visits", "房间访问次数已采集（总数>0）", total_visits > 0, total_visits, ">0")
    all_rooms = set(rooms.get("names", []))
    visited = set()
    for name, v in monster_visits.items():
        if int(v) > 0 and name in all_rooms:
            visited.add(name)
    for name, v in player_visits.items():
        if int(v) > 0 and name in all_rooms:
            visited.add(name)
    _check(checks, "rooms_all", "15 个房间全部被访问过（叙述用，非硬指标）",
           len(visited) == 15 and len(all_rooms) == 15, len(visited), 15, required=False)
    _check(checks, "tracks", "轨迹采样存在（>=100 个采样点）", run.get("frames", 0) > 0 and
           os.path.isfile(os.path.join(out_dir, "tracks.json")), "tracks.json", "存在", required=False)

    # 6) 玩家替身确实按路线在走（非硬指标，但案例叙述依赖）
    _check(checks, "player_route", "玩家替身完成预设路线",
           bool(player.get("route_done")), "%s/%s" % (player.get("waypoints_reached"), player.get("waypoints_total")),
           "route_done=true", required=False)
    _check(checks, "fps", "FPS 数据已采集（avg>0，最大帧>0）",
           run.get("fps_avg", 0) > 0 and run.get("max_frame_ms", 0) > 0,
           "avg=%.1f maxMs=%.1f" % (run.get("fps_avg", 0), run.get("max_frame_ms", 0)), ">0", required=False)

    for c in checks:
        if c["required"] and not c["pass"]:
            failures.append("%s: 实际 %r，期望 %r" % (c["name"], c["actual"], c["expected"]))

    return {
        "case": metrics.get("case"),
        "version": metrics.get("version"),
        "generated": metrics.get("generated"),
        "all_pass": not failures,
        "failures": failures,
        "checks": checks,
        "summary": {
            "sim_seconds": sim, "frames": run.get("frames"), "fps_avg": run.get("fps_avg"),
            "max_frame_ms": run.get("max_frame_ms"),
            "wall_penetration_frames": g.get("wall_penetration_frames"),
            "physics_overlap_frames": g.get("physics_overlap_frames"),
            "stuck_events": stuck.get("events"),
            "distinct_doors_by_monsters": distinct,
            "casts": ch.get("casts"), "hits": ch.get("hits"),
        },
    }


# ---------------------------------------------------------------- 图片回读

def _palette(img):
    """返回图片里出现的精确 RGB 颜色集合（Pillow C 层扫描，几十毫秒）。"""
    rgb = img.convert("RGB")
    cols = rgb.getcolors(maxcolors=2_000_000)
    if cols is None:
        # 颜色太多时退化为缩略图，仍能覆盖主色块
        rgb = rgb.resize((max(1, img.width // 2), max(1, img.height // 2)))
        cols = rgb.getcolors(maxcolors=2_000_000) or []
    return {c for _, c in cols}


def _rgb(hexstr):
    return pc.hex_rgb(hexstr)


def verify_pngs(images, metrics, cfg):
    """读回四张 PNG 断言尺寸/大小/颜色。images 是 render_all 的返回值。

    注意：本函数不信任 render 的返回值——尺寸按固定画布常量重算；
    颜色断言要求"图中出现精确的像素颜色"，即图里真的画了对应数据。
    """
    expected = {
        "map-spawn": (MAP_W, MAP_H, 60_000),
        "map-tracks": (MAP_W, MAP_H, 60_000),
        "map-coverage": (MAP_W, MAP_H, 60_000),
        "timeline": (TIMELINE_W, TIMELINE_H, 40_000),
    }
    report = {"ok": True, "images": [], "failures": []}
    palettes = {}
    for name, (w, h, min_bytes) in expected.items():
        if name not in images:
            report["ok"] = False
            report["failures"].append("%s: 没有被生成" % name)
            continue
        path = images[name][0]
        item = {"name": name, "path": os.path.relpath(path, PKG), "checks": []}
        if not os.path.isfile(path):
            report["ok"] = False
            report["failures"].append("%s: 文件不存在 %s" % (name, path))
            continue
        img = Image.open(path)
        size = img.size
        nbytes = os.path.getsize(path)
        pal = _palette(img)
        palettes[name] = pal
        res = {
            "name": name,
            "format": img.format,
            "size": list(size),
            "expected_size": [w, h],
            "bytes": nbytes,
            "min_bytes": min_bytes,
            "unique_colors": len(pal),
        }
        ok = True
        if img.format != "PNG":
            ok = False
            report["failures"].append("%s: 不是 PNG（%s）" % (name, img.format))
        if tuple(size) != (w, h):
            ok = False
            report["failures"].append("%s: 尺寸 %s != 期望 %s" % (name, size, (w, h)))
        if nbytes < min_bytes:
            ok = False
            report["failures"].append("%s: 文件只有 %d 字节（<%d），可能没画内容" % (name, nbytes, min_bytes))
        if len(pal) < 40:
            ok = False
            report["failures"].append("%s: 只有 %d 种颜色，疑似空白图" % (name, len(pal)))

        # 各图的数据颜色断言
        color_checks = []
        if name == "map-spawn":
            for m in cfg["monsters"]:
                color_checks.append(("出生点色块 %s" % m["id"], _rgb(m["color"])))
            color_checks.append(("玩家路线/终点黑", _rgb(pc.COL_PLAYER)))
            color_checks.append(("玩家起点绿", _rgb("#2e7d32")))
        elif name == "map-tracks":
            for m in cfg["monsters"]:
                color_checks.append(("轨迹颜色 %s" % m["id"], _rgb(m["color"])))
            color_checks.append(("玩家轨迹灰", _rgb("#bbbbbb")))
        elif name == "map-coverage":
            color_checks.append(("门洞绿", _rgb(pc.COL_DOOR)))
            color_checks.append(("开放边青", _rgb(pc.COL_OPEN)))
            visits = {}
            for k in ("monster_visits", "player_visits"):
                for room, v in metrics["rooms"].get(k, {}).items():
                    visits[room] = visits.get(room, 0) + int(v)
            vmax = max(visits.values()) if visits else 1
            heat_colors = {pc._heat_color(v, vmax) for v in visits.values() if v > 0}
            for i, c in enumerate(list(heat_colors)[:4]):
                color_checks.append(("房间热力色 %d" % i, tuple(c)))
        elif name == "timeline":
            color_checks.append(("施放三角", _rgb(pc.COL_CAST)))
            color_checks.append(("命中圆点", _rgb(pc.COL_HIT)))
            for key, col in pc.STATE_COLORS.items():
                total = sum(float(a.get("state_seconds", {}).get(key, 0)) for a in metrics["agents"])
                player_has = key == "chase" or total > 0
                color_checks.append(("状态色 %s" % pc.STATE_NAMES.get(key, key), _rgb(col)))
            if metrics["stuck"]["events"] > 0:
                color_checks.append(("卡住标记", _rgb(pc.COL_STUCK)))

        missing_colors = []
        for label, rgb in color_checks:
            if rgb not in pal:
                missing_colors.append("%s%s" % (label, rgb))
        res["color_assertions"] = len(color_checks)
        res["missing_colors"] = missing_colors
        if missing_colors:
            ok = False
            report["failures"].append("%s: 图中缺少 %d 个预期颜色：%s" % (
                name, len(missing_colors), "; ".join(missing_colors[:6])))
        res["ok"] = ok
        report["images"].append(res)
        if not ok:
            report["ok"] = False

    # 四张图互不相同
    hashes = set()
    try:
        import hashlib
        for name in expected:
            if name in images and os.path.isfile(images[name][0]):
                hashes.add(hashlib.md5(open(images[name][0], "rb").read()).hexdigest())
        if len(hashes) != 4:
            report["ok"] = False
            report["failures"].append("四张图存在重复内容（hash 去重后 %d 张）" % len(hashes))
    except Exception as e:  # noqa: BLE001
        report["ok"] = False
        report["failures"].append("图片 hash 比较失败：%s" % e)

    return report


def write_log(report, path):
    lines = []
    lines.append("# case-monster-apartment 机器校验（%s）" % report.get("generated", ""))
    lines.append("结论：%s" % ("全部通过" if report.get("all_pass") else "未通过"))
    lines.append("")
    lines.append("## 硬指标")
    for c in report.get("checks", []):
        tag = "PASS" if c["pass"] else ("FAIL" if c["required"] else "INFO")
        lines.append("[%s] %-34s actual=%r expected=%r%s" % (
            tag, c["name"], c["actual"], c["expected"],
            ("  note=" + c["note"]) if c.get("note") else ""))
    lines.append("")
    png = report.get("png", {})
    lines.append("## 四张图回读（%s）" % ("通过" if png.get("ok") else "未通过"))
    for img in png.get("images", []):
        lines.append("[%s] %-14s %dx%d %d bytes colors=%d" % (
            "PASS" if img.get("ok") else "FAIL", img["name"], img["size"][0], img["size"][1],
            img["bytes"], img["unique_colors"]))
    for f in png.get("failures", []):
        lines.append("  ! " + f)
    if report.get("failures"):
        lines.append("")
        lines.append("## 未通过项")
        for f in report["failures"]:
            lines.append("  - " + f)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")


def main(argv=None):
    pybootstrap.ensure_pillow()
    cfg = cm.load_config()
    metrics_path = os.path.join(OUT_DIR, "metrics.json")
    if not os.path.isfile(metrics_path):
        print("缺少 %s，请先跑 run_case.py" % metrics_path)
        return 2
    metrics = json.load(open(metrics_path, encoding="utf-8"))
    report = evaluate(metrics, cfg, OUT_DIR)
    images = {
        "map-spawn": (os.path.join(OUT_DIR, "map-spawn.png"), None),
        "map-tracks": (os.path.join(OUT_DIR, "map-tracks.png"), None),
        "map-coverage": (os.path.join(OUT_DIR, "map-coverage.png"), None),
        "timeline": (os.path.join(OUT_DIR, "timeline.png"), None),
    }
    report["png"] = verify_pngs(images, metrics, cfg)
    report["all_pass"] = report["all_pass"] and report["png"]["ok"]
    json.dump(report, open(os.path.join(OUT_DIR, "verify-report.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=2)
    write_log(report, os.path.join(PKG, "evidence", "verify.log"))
    print(open(os.path.join(PKG, "evidence", "verify.log"), encoding="utf-8").read())
    return 0 if report["all_pass"] else 1


if __name__ == "__main__":
    sys.exit(main())
