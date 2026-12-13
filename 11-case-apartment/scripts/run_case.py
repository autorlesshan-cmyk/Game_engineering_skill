#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""case-monster-apartment —— 一条命令跑完整链路。

    真实图纸 → 白盒空间（Unity） → 8 怪行为树 → 60s 数据 → 四张图 → 机器校验

用法：
    python3 scripts/run_case.py                 # 全链路（默认，输出到 output/ 与 evidence/）
    python3 scripts/run_case.py --reuse-raw     # 复用上次播放器 run-raw.json，只重做 metrics/图/校验
    python3 scripts/run_case.py --skip-build    # 复用已打好的播放器，只重跑 60s
    python3 scripts/run_case.py --work /tmp/xxx # 指定临时 Unity 工程目录

依赖：
    - Unity 2022.3（路径复用白盒包 scripts/unity_env.py 探测，不重写）
    - Python 标准库 + Pillow（四张图）

复用关系（不是复制）：
    - 白盒几何/接口：../plan-to-playable-whitebox-v2/examples/real-rooms-5f/{WbRoomsData.cs,plan.json}
    - 行为树运行时：../behavior-skill-v2/runtime（整个目录链接进 Unity 工程）
    - 技能数据：    ../behavior-skill-v2/skills/skill_a.json

产物：
    output/metrics.json     汇总指标（含验收硬指标）
    output/tracks.json      0.1s 采样轨迹 + 事件（作为轨迹数据）
    output/map-spawn.png    平面图 + 8 怪出生点 + 玩家路线
    output/map-tracks.png   轨迹叠加平面图（按怪物着色）
    output/map-coverage.png 房间访问热力图 + 门洞通过次数
    output/timeline.png     60s 时间轴：施放/命中/卡住/状态
    output/verify-report.json  四张 PNG 回读断言 + 硬指标判定
    evidence/               各步骤原始日志（Unity 编译/播放器/预检/校验）
"""
import argparse
import datetime
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
PKG = os.path.dirname(HERE)
sys.path.insert(0, HERE)

import case_model as cm  # noqa: E402
import pybootstrap  # noqa: E402


OUT_DIR = os.path.join(PKG, "output")
EVIDENCE_DIR = os.path.join(PKG, "evidence")
DEFAULT_WORK = os.environ.get("CASE_WORK_DIR", "/tmp/case-apartment-work")


# ---------------------------------------------------------------- 通用工具

def log(msg):
    print(msg, flush=True)


def stamp():
    return datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def ensure_dirs():
    os.makedirs(OUT_DIR, exist_ok=True)
    os.makedirs(EVIDENCE_DIR, exist_ok=True)


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def write_json(path, data):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.write("\n")


def run_cmd(cmd, log_path, timeout, env=None, cwd=None):
    """跑一个子进程，stdout/stderr 合并写日志。返回 (exit_code, wall_seconds)。"""
    log("  $ " + " ".join(cmd))
    t0 = time.time()
    with open(log_path, "w", encoding="utf-8", errors="replace") as f:
        f.write("# cmd: " + " ".join(cmd) + "\n")
        f.write("# started: " + stamp() + "\n\n")
        f.flush()
        try:
            p = subprocess.run(cmd, stdout=f, stderr=subprocess.STDOUT,
                               timeout=timeout, env=env, cwd=cwd)
            code = p.returncode
        except subprocess.TimeoutExpired:
            f.write("\n# TIMEOUT after %ss\n" % timeout)
            code = 124
    wall = time.time() - t0
    log("    exit=%s  wall=%.1fs  log=%s" % (code, wall, os.path.relpath(log_path, PKG)))
    return code, wall


# ---------------------------------------------------------------- 0. 预检

def find_editor():
    """复用白盒包的 Unity 探测脚本，不在本包重写一份。"""
    wb_scripts = os.path.join(cm.UPSTREAM_WHITEBOX or "", "scripts") if cm.UPSTREAM_WHITEBOX else None
    if not wb_scripts or not os.path.isdir(wb_scripts):
        raise RuntimeError("找不到白盒包 scripts/unity_env.py（用于探测 Unity）")
    if wb_scripts not in sys.path:
        sys.path.insert(0, wb_scripts)
    import unity_env  # noqa: E402
    info = unity_env.find_unity()
    if not info:
        raise RuntimeError("没有探测到 Unity 编辑器（可用 UNITY_EDITOR_PATH 指定）")
    return info["editor"]


def simulate_player(space, cfg):
    """Python 侧同口径预检：沿预设路线走一遍（A* + 匀速），返回可复现的预期值。"""
    import math
    route = [tuple(w) for w in cfg["player"]["waypoints"]]
    pos = tuple(cfg["player"]["start"])
    speed = cfg["player"]["speed"] * 1000.0
    dt = 1.0 / 60.0
    t = 0.0
    wi = 1
    cur_path, pi = [], 0
    doors, rooms = [], []
    last_room = space.room_at(*pos)
    total = 0.0
    while wi < len(route) and t < cfg["duration_seconds"] * 4:
        if not cur_path or pi >= len(cur_path):
            cur_path = space.astar(pos, route[wi])
            pi = 0
            if not cur_path:
                return dict(ok=False, reason="unreachable waypoint %d %s" % (wi, route[wi]))
        target = cur_path[pi]
        d = math.hypot(target[0] - pos[0], target[1] - pos[1])
        step = speed * dt
        if d <= 1e-6:
            pi += 1
            if pi >= len(cur_path):
                wi += 1
                cur_path, pi = [], 0
            continue
        if d <= step:
            newpos = target
            total += d
            pi += 1
        else:
            newpos = (pos[0] + (target[0] - pos[0]) / d * step,
                      pos[1] + (target[1] - pos[1]) / d * step)
            total += step
        doors += space.door_crossings(pos[0], pos[1], newpos[0], newpos[1])
        room = space.room_at(*newpos)
        if room != last_room:
            if room:
                rooms.append(room)
            last_room = room
        pos = newpos
        t += dt
        if pi >= len(cur_path):
            wi += 1
            cur_path, pi = [], 0
    completed = wi >= len(route)
    from collections import Counter
    counter = Counter(doors)
    door_kind = [d for d in counter if d.startswith("5F-D") or d == "5F-K03"]
    return dict(
        ok=completed and t <= cfg["duration_seconds"] + 5.0,
        completed=completed,
        sim_seconds=round(t, 2),
        distance_m=round(total / 1000.0, 2),
        doors=dict(sorted(counter.items())),
        distinct_door_kind=len(set(door_kind)),
        door_kind=sorted(set(door_kind)),
        rooms_visited=rooms,
        final_mm=[round(pos[0], 1), round(pos[1], 1)],
    )


def preflight(cfg):
    space = cm.Space(radius_mm=cfg["nav"]["radius_mm"],
                     wall_margin_mm=cfg["nav"]["wall_margin_mm"],
                     cell_mm=cfg["nav"]["cell_mm"])
    problems = []
    points = {}
    start = tuple(cfg["player"]["start"])
    points["player.start"] = start
    for i, w in enumerate(cfg["player"]["waypoints"]):
        points["player.route[%d]" % i] = tuple(w)
    for m in cfg["monsters"]:
        points[m["id"] + ".spawn"] = tuple(m["spawn"])
        for i, p in enumerate(m.get("patrol", [])):
            points[m["id"] + ".patrol[%d]" % i] = tuple(p)
    for name, (x, z) in points.items():
        b = space.circle_blocked(x, z)
        if b is not None:
            problems.append("%s (%.0f,%.0f) 落在墙里：%s" % (name, x, z, b["name"]))
        # 出生点/巡逻点必须在 15 个命名房间内；玩家路线允许经过过道/开放区
        if not name.startswith("player.route") and space.room_at(x, z) is None:
            problems.append("%s (%.0f,%.0f) 不在 15 个已命名房间内" % (name, x, z))
    # 8 个出生点都要能到达玩家起点（证明空间连通）
    for m in cfg["monsters"]:
        p = space.astar(tuple(m["spawn"]), start)
        if not p:
            problems.append("%s 出生点到玩家起点不可达" % m["id"])
    sim = simulate_player(space, cfg)
    if not sim["ok"]:
        problems.append("玩家预设路线无法在时长内走完：%r" % sim)
    if sim["completed"] and sim["distinct_door_kind"] < 10:
        problems.append("玩家路线只穿过 %d 个门洞（<10），无法支撑验收" % sim["distinct_door_kind"])
    result = dict(
        ok=not problems,
        problems=problems,
        upstream=dict(whitebox=cm.UPSTREAM_WHITEBOX, behavior_tree=cm.UPSTREAM_BT),
        geometry=dict(boxes=len(space.boxes), walls=len(space.walls), rooms=len(space.rooms),
                      interfaces=len(space.interfaces), passable=len(space.doors), windows=len(space.windows)),
        nav=dict(cell_mm=space.cell, radius_mm=space.radius, grid=[space.grid()["nx"], space.grid()["nz"]],
                 walkable_cells=int(sum(space.grid()["walk"]))),
        player_route=sim,
        points=[dict(name=name, mm=[x, z], room=space.room_at(x, z)) for name, (x, z) in points.items()],
    )
    write_json(os.path.join(EVIDENCE_DIR, "preflight.json"), result)
    with open(os.path.join(EVIDENCE_DIR, "preflight.log"), "w", encoding="utf-8") as f:
        f.write("case-monster-apartment 预检（Python 网格，与 Unity 端同口径）\n")
        f.write("白盒包: %s\n" % cm.UPSTREAM_WHITEBOX)
        f.write("行为树: %s\n" % cm.UPSTREAM_BT)
        f.write("几何: %d 盒体 / %d 挡人墙 / %d 房间 / %d 接口（passable %d）\n" % (
            len(space.boxes), len(space.walls), len(space.rooms), len(space.interfaces), len(space.doors)))
        f.write("路线预演: %s\n" % json.dumps(sim, ensure_ascii=False))
        if problems:
            f.write("\n问题:\n" + "\n".join("  - " + p for p in problems) + "\n")
        else:
            f.write("\n预检通过。\n")
    return space, result


# ---------------------------------------------------------------- 1. 装配 Unity 工程

def ensure_unity_project(editor, work):
    proj = os.path.join(work, "proj")
    version_file = os.path.join(proj, "ProjectSettings", "ProjectVersion.txt")
    os.makedirs(work, exist_ok=True)
    if os.path.isfile(version_file):
        log("[1/5] 复用 Unity 工程：%s" % proj)
        return proj
    log("[1/5] 新建 Unity 工程：%s" % proj)
    code, _ = run_cmd([editor, "-batchmode", "-nographics", "-quit", "-createProject", proj,
                       "-logFile", os.path.join(work, "create.log")],
                      os.path.join(EVIDENCE_DIR, "unity-create.log"), timeout=900)
    if code != 0:
        raise RuntimeError("Unity -createProject 失败，见 evidence/unity-create.log")
    return proj


def _relink(target, link):
    if os.path.islink(link) or os.path.isfile(link):
        os.remove(link)
    elif os.path.isdir(link):
        shutil.rmtree(link)
    os.makedirs(os.path.dirname(link), exist_ok=True)
    os.symlink(target, link)


def generate_door_data(space):
    doors = space.interfaces
    def arr_str(name, vals):
        return '    public static readonly string[] %s = new string[] {\n        %s\n    };\n' % (
            name, ", ".join('"%s"' % v for v in vals))
    def arr_int(name, vals):
        return '    public static readonly int[] %s = new int[] {\n        %s\n    };\n' % (
            name, ", ".join(str(v) for v in vals))
    def arr_float(name, vals):
        return '    public static readonly float[] %s = new float[] {\n        %s\n    };\n' % (
            name, ", ".join("%.1ff" % v for v in vals))
    out = ["// 由 scripts/run_case.py 从白盒 examples/real-rooms-5f/plan.json 生成，勿手改",
           "// 22 条冻结接口：10 门 + 1 门(洗手区/公卫) + 5 开放边 + 6 窗",
           "public static class CaseDoorData {"]
    out.append("    public const int Count = %d;\n" % len(doors))
    out.append(arr_str("Id", [d["id"] for d in doors]))
    out.append(arr_str("Kind", [d["kind"] for d in doors]))
    out.append(arr_int("Axis", [0 if d["axis"] == "x" else 1 for d in doors]))
    out.append(arr_float("Line", [d["line"] for d in doors]))
    out.append(arr_float("At", [d["at"] for d in doors]))
    out.append(arr_float("Width", [d["width"] for d in doors]))
    out.append(arr_str("Expect", [d["expect"] for d in doors]))
    out.append(arr_str("SpaceA", [(d["spaces"] + ["", ""])[0] for d in doors]))
    out.append(arr_str("SpaceB", [(d["spaces"] + ["", ""])[1] for d in doors]))
    out.append("}")
    return "\n".join(out) + "\n"


def generate_case_config(cfg):
    ai = cfg["ai"]
    def squad(name, xs):
        return '    public static readonly %s = %s;\n' % (name, xs)
    monsters = cfg["monsters"]
    lines = ["// 由 scripts/run_case.py 从 config/case.json 生成，勿手改",
             "public static class CaseConfig {"]
    lines.append('    public const string CaseId = "%s";' % cfg["case"])
    lines.append('    public const string Version = "%s";' % cfg["version"])
    lines.append("    public const float DurationSeconds = %.1ff;" % cfg["duration_seconds"])
    lines.append("    public const int TargetFrameRate = %d;" % cfg["target_frame_rate"])
    lines.append("    public const float MonsterSpeed = %.2ff;" % cfg["monster_speed"])
    lines.append("    public const float PlayerSpeed = %.2ff;" % cfg["player"]["speed"])
    lines.append("    public const float PlayerHp = 100000f;")
    lines.append("    public const float DetectRadius = %.2ff;" % ai["detect_radius"])
    lines.append("    public const float HearingRadius = %.2ff;" % ai["hearing_radius"])
    lines.append("    public const float LoseAfter = %.2ff;" % ai["lose_after"])
    lines.append("    public const float GiveUpAfter = %.2ff;" % ai["give_up_after"])
    lines.append("    public const float ReDetectDelay = %.2ff;" % ai["re_detect_delay"])
    lines.append("    public const float StopDistance = %.2ff;" % ai["stop_distance"])
    lines.append("    public const float HitRadius = %.2ff;" % ai["hit_radius"])
    lines.append("    public const float HitForward = %.2ff;" % ai["hit_forward"])
    lines.append("    public const float NavCellMm = %.1ff;" % cfg["nav"]["cell_mm"])
    lines.append("    public const float NavRadiusMm = %.1ff;" % cfg["nav"]["radius_mm"])
    lines.append("    public const float WallMarginMm = %.1ff;" % cfg["nav"]["wall_margin_mm"])
    lines.append("    public const int MonsterCount = %d;" % len(monsters))
    lines.append('    public const string TreeResource = "%s";' % cfg["tree"])
    lines.append("    public static readonly string[] SkillResources = new string[] { %s };"
                 % ", ".join('"Skills/%s"' % s for s in cfg["skills"]))
    lines.append("    public static readonly float[] PlayerStart = new float[] { %.1ff, %.1ff };"
                 % tuple(cfg["player"]["start"]))

    def mat(rows):
        return "new float[][] {\n        %s\n    }" % (",\n        ".join(
            "new float[] { %s }" % ", ".join("%.1ff" % v for v in r) for r in rows))
    lines.append("    public static readonly float[][] PlayerRoute = %s;" % mat(cfg["player"]["waypoints"]))
    lines.append("    public static class Monsters {")
    lines.append("        public static readonly string[] Id = new string[] { %s };"
                 % ", ".join('"%s"' % m["id"] for m in monsters))
    lines.append("        public static readonly string[] Name = new string[] { %s };"
                 % ", ".join('"%s"' % m["name"] for m in monsters))
    lines.append("        public static readonly string[] Color = new string[] { %s };"
                 % ", ".join('"%s"' % m["color"] for m in monsters))
    lines.append("        public static readonly float[] Speed = new float[] { %s };"
                 % ", ".join("%.2ff" % m.get("speed", cfg["monster_speed"]) for m in monsters))
    lines.append("        public static readonly float[] DetectRadius = new float[] { %s };"
                 % ", ".join("%.2ff" % m.get("ai", {}).get("detect_radius", ai["detect_radius"]) for m in monsters))
    lines.append("        public static readonly float[] GiveUpAfter = new float[] { %s };"
                 % ", ".join("%.2ff" % m.get("ai", {}).get("give_up_after", ai["give_up_after"]) for m in monsters))
    lines.append("        public static readonly float[][] Spawn = new float[][] { %s };"
                 % ", ".join("new float[] { %.1ff, %.1ff }" % tuple(m["spawn"]) for m in monsters))
    lines.append("        public static readonly float[][][] Patrol = new float[][][] {")
    for m in monsters:
        lines.append("            new float[][] { %s }," % ", ".join(
            "new float[] { %.1ff, %.1ff }" % tuple(p) for p in m.get("patrol", [])))
    lines.append("        };")
    lines.append("    }")
    lines.append("}")
    return "\n".join(lines) + "\n"


def sync_sources(proj, space, cfg):
    assets = os.path.join(proj, "Assets")
    case_dir = os.path.join(assets, "Case")
    vendor = os.path.join(assets, "Vendor")
    for d in (case_dir, vendor):
        if os.path.isdir(d):
            shutil.rmtree(d)
        os.makedirs(d, exist_ok=True)

    # 案例自己的脚本与资源
    os.makedirs(os.path.join(case_dir, "Scripts"), exist_ok=True)
    for fn in sorted(os.listdir(os.path.join(PKG, "unity", "case_scripts"))):
        if fn.endswith(".cs"):
            shutil.copy2(os.path.join(PKG, "unity", "case_scripts", fn),
                         os.path.join(case_dir, "Scripts", fn))
    os.makedirs(os.path.join(case_dir, "Editor"), exist_ok=True)
    for fn in sorted(os.listdir(os.path.join(PKG, "unity", "editor"))):
        if fn.endswith(".cs"):
            shutil.copy2(os.path.join(PKG, "unity", "editor", fn),
                         os.path.join(case_dir, "Editor", fn))
    res_trees = os.path.join(case_dir, "Resources", "Trees")
    os.makedirs(res_trees, exist_ok=True)
    shutil.copy2(os.path.join(PKG, "unity", "Resources", "Trees", "apartment_hunt.json"),
                 os.path.join(res_trees, "apartment_hunt.json"))
    res_skills = os.path.join(case_dir, "Resources", "Skills")
    os.makedirs(res_skills, exist_ok=True)
    for skill in cfg["skills"]:
        src = os.path.join(cm.BT_SKILLS, skill + ".json")
        if not os.path.isfile(src):
            raise RuntimeError("上游技能文件不存在：%s" % src)
        _relink(src, os.path.join(res_skills, skill + ".json"))

    # 上游 1：行为树运行时（整目录链接，零依赖 C#，不复制）
    if not cm.BT_RUNTIME or not os.path.isdir(cm.BT_RUNTIME):
        raise RuntimeError("找不到 behavior-skill-v2/runtime：%s" % cm.BT_RUNTIME)
    _relink(cm.BT_RUNTIME, os.path.join(vendor, "BehaviorRuntime"))

    # 上游 2：白盒几何数据（唯一数据源 WbRoomsData.cs，单文件链接）
    wb_dir = os.path.join(vendor, "Whitebox")
    os.makedirs(wb_dir, exist_ok=True)
    _relink(cm.WB_DATA_CS, os.path.join(wb_dir, "WbRoomsData.cs"))

    # 生成文件
    with open(os.path.join(case_dir, "Scripts", "CaseDoorData.cs"), "w", encoding="utf-8") as f:
        f.write(generate_door_data(space))
    with open(os.path.join(case_dir, "Scripts", "CaseConfig.cs"), "w", encoding="utf-8") as f:
        f.write(generate_case_config(cfg))
    with open(os.path.join(vendor, "README.md"), "w", encoding="utf-8") as f:
        f.write("# 上游代码（链接，不复制）\n\n"
                "- BehaviorRuntime → %s（行为树 + 技能运行时，零依赖 C#）\n"
                "- Whitebox/WbRoomsData.cs → %s（15 房间白盒几何唯一数据源）\n"
                "- Case/Resources/Skills/*.json → %s（技能定义）\n\n"
                "案例自己的代码在 Assets/Case/Scripts，由 scripts/run_case.py 从 case-monster-apartment/unity/ 同步。\n"
                % (cm.BT_RUNTIME, cm.WB_DATA_CS, cm.BT_SKILLS))

    manifest = {
        "project": proj,
        "generated_utc": datetime.datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ"),
        "links": {
            "BehaviorRuntime": {"target": cm.BT_RUNTIME},
            "WbRoomsData.cs": {"target": cm.WB_DATA_CS},
            "Skills": [{"target": os.path.join(cm.BT_SKILLS, s + ".json")} for s in cfg["skills"]],
        },
        "case_sources": {},
    }
    for base in (os.path.join(PKG, "unity", "case_scripts"), os.path.join(PKG, "unity", "editor")):
        for fn in sorted(os.listdir(base)):
            if fn.endswith(".cs"):
                manifest["case_sources"][fn] = sha256(os.path.join(base, fn))
    write_json(os.path.join(EVIDENCE_DIR, "project-manifest.json"), manifest)


# ---------------------------------------------------------------- 2/3. 编译 + 跑

def build_player(editor, proj, work):
    env = dict(os.environ)
    env["CASE_WORK_DIR"] = work
    log_path = os.path.join(EVIDENCE_DIR, "unity-build.log")
    console_path = os.path.join(EVIDENCE_DIR, "unity-build-console.log")
    editor_log = os.path.join(work, "build.log")
    code, wall = run_cmd([editor, "-batchmode", "-nographics", "-quit", "-projectPath", proj,
                          "-executeMethod", "ApartmentBuild.Run",
                          "-logFile", editor_log],
                         console_path, timeout=1800, env=env)
    # Unity 的 -logFile 把完整编辑器日志写到 editor_log；复制成正式证据再解析
    if os.path.isfile(editor_log):
        shutil.copy2(editor_log, log_path)
    text = open(log_path, encoding="utf-8", errors="replace").read() if os.path.isfile(log_path) else ""
    errors = [ln for ln in text.splitlines() if "error CS" in ln or "error(" in ln.lower()]
    result = None
    for ln in text.splitlines():
        if "BUILD RESULT:" in ln:
            result = ln.strip()
    ok = code == 0 and "Succeeded" in (result or "") and not errors
    app = os.path.join(work, "CaseApartment.app")
    binary = os.path.join(app, "Contents", "MacOS", "case-apartment")
    ok = ok and os.path.isfile(binary)
    report = dict(ok=ok, exit=code, wall_seconds=round(wall, 1), build_result=result,
                  compile_errors=errors[:20], compile_error_count=len(errors),
                  binary=binary, log=os.path.relpath(log_path, PKG))
    write_json(os.path.join(EVIDENCE_DIR, "unity-build-report.json"), report)
    if not ok:
        raise RuntimeError("Unity 编译/打包失败：%s" % result)
    return binary, report


def run_nav_probe(editor, proj, work):
    """编辑器里跑一次几何/导航探针，把 [NAV] 行写进 evidence/nav-probe.log。"""
    log_path = os.path.join(EVIDENCE_DIR, "nav-probe.log")
    editor_log = os.path.join(work, "nav-probe.log")
    code, wall = run_cmd([editor, "-batchmode", "-nographics", "-quit", "-projectPath", proj,
                          "-executeMethod", "ApartmentNavProbe.Run", "-logFile", editor_log],
                         os.path.join(EVIDENCE_DIR, "nav-probe-console.log"), timeout=600)
    if os.path.isfile(editor_log):
        shutil.copy2(editor_log, log_path)
    nav_lines = []
    if os.path.isfile(log_path):
        nav_lines = [ln for ln in open(log_path, encoding="utf-8", errors="replace") if "[NAV]" in ln]
    report = {"exit": code, "nav_lines": len(nav_lines),
              "has_exact_clear": any("exact-sampled clear" in ln for ln in nav_lines)}
    write_json(os.path.join(EVIDENCE_DIR, "nav-probe-report.json"), report)
    return report


def run_simulation(binary, work):
    out_run = os.path.join(OUT_DIR, "run")
    if os.path.isdir(out_run):
        shutil.rmtree(out_run)
    os.makedirs(out_run, exist_ok=True)
    env = dict(os.environ)
    log_path = os.path.join(EVIDENCE_DIR, "player-run.log")
    console_path = os.path.join(EVIDENCE_DIR, "player-run-console.log")
    player_log = os.path.join(work, "player.log")
    code, wall = run_cmd([binary, "-batchmode", "-nographics",
                          "-logFile", player_log,
                          "-caseout", out_run],
                         console_path, timeout=600, env=env)
    if os.path.isfile(player_log):
        shutil.copy2(player_log, log_path)
    raw_path = os.path.join(out_run, "run-raw.json")
    ok = os.path.isfile(raw_path)
    report = dict(ok=ok, exit=code, wall_seconds=round(wall, 1), raw=raw_path,
                  player_log=player_log,
                  log=os.path.relpath(log_path, PKG))
    write_json(os.path.join(EVIDENCE_DIR, "player-run-report.json"), report)
    if not ok:
        raise RuntimeError("播放器没有写出 run-raw.json（exit=%s），见 evidence/player-run.log" % code)
    return raw_path, report


# ---------------------------------------------------------------- 4. 汇总/出图/校验

def postprocess(cfg, raw_path, build_report, run_report):
    import plot_case
    import verify

    raw = json.load(open(raw_path, encoding="utf-8"))
    metrics = plot_case.build_metrics(raw, cfg)
    checks = verify.evaluate(metrics, cfg, OUT_DIR)
    metrics["checks"] = checks["checks"]
    metrics["verification"] = {
        "report": "output/verify-report.json",
        "all_pass": checks["all_pass"],
        "failures": checks["failures"],
    }
    write_json(os.path.join(OUT_DIR, "metrics.json"), metrics)

    tracks = plot_case.build_tracks(raw, cfg)
    write_json(os.path.join(OUT_DIR, "tracks.json"), tracks)

    images = plot_case.render_all(raw, cfg, OUT_DIR)
    png_checks = verify.verify_pngs(images, metrics, cfg)
    checks["png"] = png_checks
    checks["all_pass"] = checks["all_pass"] and png_checks["ok"]
    write_json(os.path.join(OUT_DIR, "verify-report.json"), checks)
    verify.write_log(checks, os.path.join(EVIDENCE_DIR, "verify.log"))

    # 证据留档
    shutil.copy2(raw_path, os.path.join(EVIDENCE_DIR, "run-raw.json"))
    if os.path.isfile(run_report.get("player_log", "")):
        shutil.copy2(run_report["player_log"], os.path.join(EVIDENCE_DIR, "unity-player.log"))
    meta = dict(
        generated=stamp(),
        case=cfg["case"], version=cfg["version"],
        unity=raw.get("unity"), platform=raw.get("platform"),
        sim_seconds=raw.get("sim_seconds"), frames=raw.get("frames"),
        build=build_report,
        run=run_report,
        source_hashes={k: v for k, v in (
            ("WbRoomsData.cs", sha256(cm.WB_DATA_CS) if cm.WB_DATA_CS else ""),
            ("plan.json", sha256(cm.PLAN_JSON) if cm.PLAN_JSON else ""),
        )},
    )
    write_json(os.path.join(EVIDENCE_DIR, "run-metadata.json"), meta)
    return metrics, checks


# ---------------------------------------------------------------- main

def main(argv=None):
    pybootstrap.ensure_pillow()
    ap = argparse.ArgumentParser(description="case-monster-apartment 一键链路")
    ap.add_argument("--work", default=DEFAULT_WORK, help="临时 Unity 工程目录")
    ap.add_argument("--reuse-raw", action="store_true", help="复用 output/run/run-raw.json")
    ap.add_argument("--skip-build", action="store_true", help="复用已打好的播放器")
    ap.add_argument("--skip-preflight", action="store_true", help="跳过 Python 预检")
    args = ap.parse_args(argv)

    ensure_dirs()
    t_all = time.time()
    log("== case-monster-apartment 一键链路 ==")
    log("包：%s" % PKG)
    log("上游白盒：%s" % cm.UPSTREAM_WHITEBOX)
    log("上游行为树：%s" % cm.UPSTREAM_BT)

    cfg = cm.load_config()

    toolchain = {}
    try:
        editor = find_editor()
        log("[0/5] Unity: %s" % editor)
        toolchain["unity_editor"] = editor
    except Exception as e:
        editor = None
        if not args.reuse_raw:
            log("[0/5] 找不到 Unity：%s" % e)
            return 2

    if args.reuse_raw:
        raw_path = os.path.join(OUT_DIR, "run", "run-raw.json")
        if not os.path.isfile(raw_path):
            log("没有可复用的 run-raw.json：%s" % raw_path)
            return 2
        log("[0/5] --reuse-raw：跳过 Unity 编译与运行")
        build_report = json.load(open(os.path.join(EVIDENCE_DIR, "unity-build-report.json"), encoding="utf-8")) \
            if os.path.isfile(os.path.join(EVIDENCE_DIR, "unity-build-report.json")) else {}
        run_report = json.load(open(os.path.join(EVIDENCE_DIR, "player-run-report.json"), encoding="utf-8")) \
            if os.path.isfile(os.path.join(EVIDENCE_DIR, "player-run-report.json")) else {}
        space = cm.Space(radius_mm=cfg["nav"]["radius_mm"], wall_margin_mm=cfg["nav"]["wall_margin_mm"],
                         cell_mm=cfg["nav"]["cell_mm"])
    else:
        log("[0/5] 预检（Python 网格与 Unity 端同口径）")
        space, pre = preflight(cfg)
        toolchain["preflight_ok"] = pre["ok"]
        if not pre["ok"]:
            log("  预检失败：")
            for p in pre["problems"]:
                log("   - " + p)
            return 2
        log("  预检通过：%d 房间 / %d 接口 / 玩家路线 %.1fs / 门洞 %d" % (
            pre["geometry"]["rooms"], pre["geometry"]["interfaces"],
            pre["player_route"]["sim_seconds"], pre["player_route"]["distinct_door_kind"]))
        work = os.path.abspath(args.work)
        proj = ensure_unity_project(editor, work)
        log("[1/5] 同步工程源码（链接上游包 + 生成接口/配置 C#）")
        sync_sources(proj, space, cfg)
        if not args.skip_build:
            log("[2/5] Unity batchmode 编译 + 打 headless 播放器")
            binary, build_report = build_player(editor, proj, work)
            log("[2/5] 编辑器几何/导航探针（真实 Unity 里抽查门洞与路径）")
            try:
                nav = run_nav_probe(editor, proj, work)
                log("  探针：%d 条 [NAV] 记录，路径解析采样通过=%s" % (nav["nav_lines"], nav["has_exact_clear"]))
            except Exception as e:  # noqa: BLE001
                log("  探针失败（不影响主链路）：%s" % e)
        else:
            binary = os.path.join(work, "CaseApartment.app", "Contents", "MacOS", "case-apartment")
            build_report = json.load(open(os.path.join(EVIDENCE_DIR, "unity-build-report.json"), encoding="utf-8"))
            log("[2/5] --skip-build：复用 %s" % binary)
        log("[3/5] 无头播放器跑 %.0fs（8 怪 + 1 目标，逐帧校验，0.1s 采样）" % cfg["duration_seconds"])
        raw_path, run_report = run_simulation(binary, work)

    log("[4/5] 汇总 metrics / tracks，画 4 张图")
    metrics, checks = postprocess(cfg, raw_path, build_report, run_report)

    # 证据
    write_json(os.path.join(EVIDENCE_DIR, "toolchain.json"), toolchain)
    total_wall = time.time() - t_all

    g = metrics.get("global", {})
    ds = metrics.get("door_summary", {})
    log("")
    log("== 结果 ==")
    log("仿真 %.2fs / %d 帧 / fps %.1f / 最大帧 %.1fms" % (
        metrics["run"]["sim_seconds"], metrics["run"]["frames"],
        metrics["run"]["fps_avg"], metrics["run"]["max_frame_ms"]))
    log("穿墙帧数 %d / 物理重叠帧 %d / 最大穿透 %.3fm / 窗洞穿越 %d" % (
        g.get("wall_penetration_frames"), g.get("physics_overlap_frames"),
        g.get("max_penetration_m"), g.get("window_crossings")))
    log("卡住事件 %d / 卡住时长 %.1fs" % (metrics["stuck"]["events"], metrics["stuck"]["seconds"]))
    log("怪物穿门洞 %d 次（%d 个不同门洞）；玩家穿门洞 %d 次；合计不同门洞 %d" % (
        ds.get("monster_crossings"), ds.get("distinct_by_monsters"),
        ds.get("player_crossings"), ds.get("distinct_including_player")))
    log("施放 %d 次 / 命中 %d 次" % (metrics["casts_hits"]["casts"], metrics["casts_hits"]["hits"]))
    log("四张图：output/map-spawn.png / map-tracks.png / map-coverage.png / timeline.png")
    log("校验：%s" % ("全部通过" if checks["all_pass"] else "未通过 → " + "; ".join(checks["failures"])))
    log("总耗时 %.1fs（含 Unity 编译）" % total_wall)
    return 0 if checks["all_pass"] else 1


if __name__ == "__main__":
    sys.exit(main())
