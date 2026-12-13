# -*- coding: utf-8 -*-
"""把 Unity 侧 Schmidt-Lademann 两层图纸（spec.py 唯一数据源）建成 UE 两层关卡。

在 UE 编辑器里运行（PythonScriptPlugin）：
    UnrealEditor-Cmd <project> -unattended -nosplash -nullrhi -stdout \\
        -ExecCmds="py /abs/path/build_multifloor.py,quit"

流程（与 Unity 侧 examples/schmidt-2f/build_data.py + BuildWbMulti.cs 的构件口径一一对应）：
    1. 只读 import Unity 包的 spec.py（毫米/图元坐标：31 段 1F 墙 + 41 段 2F 墙、10 块楼板、
       15 房间、34 接口、楼梯 12 级）；
    2. 展开墙块（门洞→过梁；窗→窗下墙+玻璃+过梁；实墙整段；栏杆 1m），与 Unity 同规则；
    3. 楼板：1F 6 块、2F 4 块（主楼板在楼梯位置挖洞——梯井），顶面 = 该层标高；
    4. 楼梯：12 级可见踏步（无碰撞，照图建）+ 梯段西侧 12 块 1m 高随梯拦板（有碰撞）
       + 一条 0.96m 宽斜坡碰撞代理（与 Unity 同做法；踏步只做可见几何，碰撞由斜坡承担）；
    5. 15 个房间标签（空 Actor，名称 ROOM_<id>，位置 = plan.json 的 visit 点）；
    6. 放置 C++ 多层实测器 AWbMultiProbeRunner；
    7. 保存 /Game/Maps/WbMulti2F（独立关卡，不动旧 Wb5F/TestMap），
       写 examples/schmidt-2f/evidence/build_multifloor.log/.json；
    8. 生成 C++ 运行时需要的 examples/schmidt-2f/ue_multifloor_meta.json
       （实墙自检取样 / 两层走访路线 / 楼梯参数 / 房间表；全部由 spec.py 推导）。

单位：spec.py 为毫米与图元；UE 默认 1uu=1cm，全部 /10 换算。图纸 X→UE X、图纸 Z→UE Y、标高→UE Z。

环境变量：
    WB_UE_OUT  输出根（默认 <skill>/examples/schmidt-2f）
    WB_SPEC    Unity spec.py 路径（默认 Unity 包 examples/schmidt-2f/spec.py）
"""
import json
import math
import os
import sys
import traceback

import unreal

SKILL_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.environ.get("WB_UE_OUT", os.path.join(SKILL_ROOT, "examples", "schmidt-2f"))
DEFAULT_SPEC = os.path.expanduser(
    "~/Desktop/游戏技能集/01-代码/plan-to-playable-whitebox-v2/examples/schmidt-2f/spec.py")
SPEC_PATH = os.environ.get("WB_SPEC", DEFAULT_SPEC)
EVIDENCE = os.path.join(OUT, "evidence")
MAP_PATH = "/Game/Maps/WbMulti2F"

log_lines = []


def log(msg):
    log_lines.append(msg)
    print(msg)


# ---------------------------------------------------------------- spec.py 构件推导
def world(spec, x, y, level):
    """图元 -> 世界毫米 (X, Z)。与 spec.to_world 相同，这里只做只读调用。"""
    return spec.to_world(x, y, level)


def wall_boxes(spec, level, wid, kind, x0, x1, y0, y1):
    """墙 -> 盒体列表（毫米，世界坐标，已加楼层标高）。与 build_data.py 完全同规则。"""
    K, H, DOOR_TOP, SILL, WIN_TOP = spec.K, spec.H, spec.DOOR_TOP, spec.SILL, spec.WIN_TOP
    base = 0.0 if level == "1F" else spec.H
    X0, X1 = x0 * K, x1 * K
    Z0, Z1 = world(spec, x0, y0, level)[1], world(spec, x0, y1, level)[1]
    ZA, ZB = min(Z0, Z1), max(Z0, Z1)
    dx, dz = X1 - X0, ZB - ZA
    horiz = dx >= dz
    out = []

    def box(part, bx0, bx1, bz0, bz1, by0, by1):
        out.append(dict(name=wid + part, x0=round(bx0, 1), x1=round(bx1, 1),
                        z0=round(bz0, 1), z1=round(bz1, 1),
                        y0=round(by0, 1), y1=round(by1, 1)))

    if kind == "solid":
        box("", X0, X1, ZA, ZB, base, base + H)
    elif kind == "door":
        box("_L", X0, X1, ZA, ZB, base + DOOR_TOP, base + H)
    elif kind == "win":
        box("_S", X0, X1, ZA, ZB, base, base + SILL)
        if horiz:
            zc = (ZA + ZB) / 2
            box("_G", X0, X1, zc - 30, zc + 30, base + SILL, base + WIN_TOP)
        else:
            xc = (X0 + X1) / 2
            box("_G", xc - 30, xc + 30, ZA, ZB, base + SILL, base + WIN_TOP)
        box("_L", X0, X1, ZA, ZB, base + WIN_TOP, base + H)
    elif kind == "rail":
        box("", X0, X1, ZA, ZB, base, base + 1000.0)
    elif kind == "open":
        pass
    else:
        raise ValueError(kind)
    return out


def subtract_rect(rect, hole):
    """矩形差 rect - hole（轴对齐），与 build_data.py 相同。"""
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


def build_boxes(spec):
    """与 Unity WbMultiData.Boxes 完全一致的 161 个盒体（毫米，世界坐标）。"""
    K, H, SLAB, STEPS = spec.K, spec.H, spec.SLAB, spec.STAIR["steps"]
    RISE = spec.STAIR["rise"]
    Z_BOT, Z_TOP = spec.STAIR["z_bottom"], spec.STAIR["z_top"]
    GOING = (Z_TOP - Z_BOT) / (STEPS - 1)
    X_STAIR0, X_STAIR1 = spec.STAIR["x0"] * K, spec.STAIR["x1"] * K
    LEVEL_BASE = {"1F": 0.0, "2F": H}

    boxes = []
    for level in ("1F", "2F"):
        for wid, kind, x0, x1, y0, y1, src in spec.WALLS[level]:
            boxes += wall_boxes(spec, level, wid, kind, x0, x1, y0, y1)
        for sid, x0, x1, y0, y1 in spec.SLABS[level]:
            base = LEVEL_BASE[level]
            xa, xb = x0 * K, x1 * K
            za = world(spec, 0, y0, level)[1]
            zb = world(spec, 0, y1, level)[1]
            zad, zbd = min(za, zb), max(za, zb)
            rects = [(xa, xb, zad, zbd)]
            if level == "2F":                       # 2F 主楼板挖楼梯井
                hole = (X_STAIR0, X_STAIR1, Z_BOT, Z_TOP)
                rects = []
                for r in [(xa, xb, zad, zbd)]:
                    rects += subtract_rect(r, hole)
            for i, (ra, rb, rc, rd) in enumerate(rects):
                boxes.append(dict(name="%s-%d" % (sid, i) if len(rects) > 1 else sid,
                                  x0=round(ra, 1), x1=round(rb, 1), z0=round(rc, 1),
                                  z1=round(rd, 1), y0=round(base - SLAB, 1), y1=round(base, 1)))
    # 楼梯：12 级可见踏步（Unity 里去掉碰撞）+ 随梯拦板（1m 高，有碰撞）
    for i in range(1, STEPS + 1):
        za = Z_BOT + (i - 1) * GOING
        zb = Z_BOT + i * GOING
        top = i * RISE
        boxes.append(dict(name="STAIR-%02d" % i, x0=X_STAIR0, x1=X_STAIR1,
                          z0=round(za, 1), z1=round(zb, 1), y0=0.0, y1=round(top, 1), stair_step=True))
        boxes.append(dict(name="STAIR-RAIL-%02d" % i, x0=X_STAIR0, x1=X_STAIR0 + 40,
                          z0=round(za, 1), z1=round(zb, 1),
                          y0=round(top, 1), y1=round(top + 1000, 1)))
    return boxes


def stair_ramp(spec):
    """楼梯碰撞代理：一块 0.96m 宽、0.2m 厚的斜坡板，顶面与踏步面一致（与 Unity 同做法）。

    原因：胶囊半径 0.30m > 踏步高 0.225m，上下楼梯会同时搭在相邻两级踏面边缘而卡住；
    白盒用斜坡承载碰撞、踏步只做可见几何。如实标注：可见 12 级踏步 + 1 条斜坡代理。
    """
    K, H = spec.K, spec.H
    X0, X1 = spec.STAIR["x0"] * K, spec.STAIR["x1"] * K
    Z0, Z1 = spec.STAIR["z_bottom"], spec.STAIR["z_top"]
    return dict(name="STAIR-RAMP", x0=X0, x1=X1, z0=Z0, z1=Z1,
                y0=0.0, y1=H, thickness=200.0)


def ramp_transform(spec):
    """斜坡代理的 UE 变换（厘米 / 度）：返回 (center_cm, roll_deg, scale)。"""
    R = stair_ramp(spec)
    dy = R["y1"] - R["y0"]                  # 2700
    dz = R["z1"] - R["z0"]                  # 2520
    length = math.sqrt(dy * dy + dz * dz)   # 3693
    ang = math.atan2(dy, dz)                # 46.97deg
    th = R["thickness"]
    # UE: X=图纸X, Y=图纸Z, Z=标高；斜坡沿 +Y 上升 -> 绕 X 轴负 roll
    cx_mm = (R["x0"] + R["x1"]) / 2
    cy_mm = (R["z0"] + R["z1"]) / 2 + math.sin(ang) * th / 2   # 顶面过 mid，中心沿法线内移
    cz_mm = (R["y0"] + R["y1"]) / 2 - math.cos(ang) * th / 2
    center = unreal.Vector(cx_mm / 10.0, cy_mm / 10.0, cz_mm / 10.0)
    roll = -math.degrees(ang)
    scale = unreal.Vector((R["x1"] - R["x0"]) / 10.0 / 100.0,
                          length / 10.0 / 100.0,
                          th / 10.0 / 100.0)
    return center, roll, scale, math.degrees(ang), length


# ---------------------------------------------------------------- meta（C++ 运行时输入）
def build_meta(spec):
    """C++ 多层实测器需要的运行时数据（毫米）：实墙取样 / 走访路线 / 楼梯 / 房间。"""
    K, H = spec.K, spec.H
    LEVEL_BASE = {"1F": 0.0, "2F": H}

    # 实墙反向自检：spec.SOLID_SAMPLES = (名称, axis, line, at) 图元；axis 0=墙沿X（探测沿Z）
    solids = []
    for name, axis, line, at in spec.SOLID_SAMPLES:
        level = "2F" if name.startswith("2F") else "1F"
        if axis == 0:
            cx, cz = at * K, world(spec, 0, line, level)[1]
            dx, dz = 0.0, 1.0
        else:
            cx, cz = line * K, world(spec, 0, at, level)[1]
            dx, dz = 1.0, 0.0
        solids.append(dict(name=name, cx=round(cx, 1), cz=round(cz, 1),
                           dx=dx, dz=dz, base=LEVEL_BASE[level]))

    # 走访路线：与 Unity 同一份展开结果（门洞 -> approach -> 门洞 -> approach），134 站
    route = []
    for kind, name, wx, wz, level in spec.expand_route():
        route.append(dict(name=name, x=round(wx, 1), z=round(wz, 1),
                          base=LEVEL_BASE[level], kind=kind))

    floors = []
    for level in ("1F", "2F"):
        rooms = []
        for rid, rname, x0, x1, y0, y1 in spec.ROOMS[level]:
            z0 = world(spec, 0, y1, level)[1]
            z1 = world(spec, 0, y0, level)[1]
            rooms.append(dict(id=rid, name=rname,
                              visit=[round((x0 + x1) / 2 * K, 1),
                                     round((min(z0, z1) + max(z0, z1)) / 2, 1)]))
        floors.append(dict(level=level, elevation=LEVEL_BASE[level], rooms=rooms))

    stair = dict(
        id="1F-S01", levels=["1F", "2F"],
        x0=round(spec.STAIR["x0"] * K, 1), x1=round(spec.STAIR["x1"] * K, 1),
        zBottom=spec.STAIR["z_bottom"], zTop=spec.STAIR["z_top"],
        steps=spec.STAIR["steps"], rise=spec.STAIR["rise"],
        going=round((spec.STAIR["z_top"] - spec.STAIR["z_bottom"]) / (spec.STAIR["steps"] - 1), 2),
        width=round((spec.STAIR["x1"] - spec.STAIR["x0"]) * K, 1),
        base0=0.0, base1=H,
        source=spec.STAIR["source"],
        collision="ramp_proxy",
        visible_steps=spec.STAIR["steps"],
        note="直跑楼梯，12 级 × 225 = 2700；跑长 2520；梯宽 960；可见踏步无碰撞，碰撞由 0.96m 宽斜坡代理承担；"
             "上/下行均用 UE CharacterMovement 实走（默认 MaxWalkableFloorAngle=44° < 本梯 46.97°，需调参，见证据）。",
    )

    # 出生点：图纸 (498.35, 700) 图元 = 室外门廊，1F
    start_x, start_z = world(spec, 498.35, 700.0, "1F")
    meta = dict(
        schema="ue-whitebox-multifloor-meta/1",
        map=MAP_PATH,
        units="mm",
        spec=SPEC_PATH,
        floors=floors,
        stair=stair,
        solids=solids,
        route=route,
        player_start=dict(x=round(start_x, 1), z=round(start_z, 1), base=0.0),
        expected=dict(
            interfaces=sum(len(spec.INTERFACES[lv]) for lv in ("1F", "2F")),
            interfaces_by_floor={lv: len(spec.INTERFACES[lv]) for lv in ("1F", "2F")},
            pass_nonstair=sum(1 for lv in ("1F", "2F") for it in spec.INTERFACES[lv]
                              if it["expect"] == "pass" and it["kind"] != "stair"),
            block=sum(1 for lv in ("1F", "2F") for it in spec.INTERFACES[lv] if it["expect"] == "block"),
            stair=1,
            rooms=sum(len(spec.ROOMS[lv]) for lv in ("1F", "2F")),
            solid_samples=len(spec.SOLID_SAMPLES),
        ),
    )
    return meta


# ---------------------------------------------------------------- UE 放置
def place_cube(subsys, cube_mesh, name, x0, x1, z0, z1, y0, y1, folder, no_collision=False):
    """毫米盒体 -> UE StaticMeshActor 立方体（厘米）。/Engine/BasicShapes/Cube 边长 100cm。"""
    sx, sy, sz = (x1 - x0) / 1000.0, (z1 - z0) / 1000.0, (y1 - y0) / 1000.0
    if sx < 0.002 or sy < 0.002 or sz < 0.002:
        return None
    actor = subsys.spawn_actor_from_class(
        unreal.StaticMeshActor,
        unreal.Vector((x0 + x1) / 20.0, (z0 + z1) / 20.0, (y0 + y1) / 20.0),
        unreal.Rotator(0.0, 0.0, 0.0))
    actor.static_mesh_component.set_static_mesh(cube_mesh)
    actor.set_actor_scale3d(unreal.Vector(sx, sy, sz))
    actor.set_actor_label(name)
    actor.set_folder_path(folder)
    if no_collision:
        actor.static_mesh_component.set_collision_enabled(unreal.CollisionEnabled.NO_COLLISION)
    return actor


def main():
    spec_dir = os.path.dirname(os.path.abspath(SPEC_PATH))
    if spec_dir not in sys.path:
        sys.path.insert(0, spec_dir)
    import spec  # 只读复用 Unity 侧唯一数据源（毫米，与 rooms.md 同源）

    os.makedirs(EVIDENCE, exist_ok=True)

    # ---- 构件展开 ----
    boxes = build_boxes(spec)
    step_boxes = [b for b in boxes if b.get("stair_step")]
    collide_boxes = [b for b in boxes if not b.get("stair_step")]
    log("数据源 spec.py：%s" % SPEC_PATH)
    log("层级：2 层（层高 %.0fmm / 楼板 %.0fmm）" % (spec.H, spec.SLAB))
    log("盒体：%d 个（含墙/楼板/玻璃/过梁/随梯拦板 %d，另有可见踏步 %d 只做几何）"
        % (len(boxes), len(collide_boxes) - len(step_boxes), len(step_boxes)))
    log("楼梯：12 级可见踏步 + 1 条 0.96m 宽斜坡碰撞代理（厚度 200mm，与 Unity 同做法）")

    # ---- 关卡（可重复构建：已存在则删资产重建；绝不写入 TestMap/Wb5F）----
    les = unreal.get_editor_subsystem(unreal.LevelEditorSubsystem)
    if unreal.EditorAssetLibrary.does_asset_exist(MAP_PATH):
        ok = unreal.EditorAssetLibrary.delete_asset(MAP_PATH)
        log("旧关卡资产已删除：%s -> %s" % (MAP_PATH, ok))
        if not ok:
            raise RuntimeError("无法删除旧关卡资产 %s（可能被占用）" % MAP_PATH)
    les.new_level(MAP_PATH)
    # 立刻校验当前关卡包名，防止 new_level 失败时把构件写进启动关卡（如 TestMap）
    cur_path = les.get_current_level().get_path_name()
    if "WbMulti2F" not in cur_path:
        raise RuntimeError("new_level 未切到 %s（当前 %s），中止以免污染其他关卡" % (MAP_PATH, cur_path))
    log("关卡：%s（新建，独立关卡，不动 Wb5F/TestMap；当前包=%s）" % (MAP_PATH, cur_path))
    subsys = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
    cube_mesh = unreal.load_asset("/Engine/BasicShapes/Cube.Cube")

    # ---- 楼板 / 墙 / 窗 / 过梁 / 拦板 / 可见踏步 ----
    step_actors = []
    for b in boxes:
        if b.get("stair_step"):
            folder = "Whitebox/Stairs"
        elif "SLAB" in b["name"]:
            folder = "Whitebox/Floors"
        elif "RAIL" in b["name"]:
            folder = "Whitebox/Stairs"
        else:
            folder = "Whitebox/Walls"
        actor = place_cube(subsys, cube_mesh, b["name"], b["x0"], b["x1"], b["z0"], b["z1"],
                           b["y0"], b["y1"], folder)
        if b.get("stair_step") and actor is not None:
            step_actors.append(actor)

    # 可见踏步关碰撞（必须在所有 Actor 注册进关卡后再做一次：spawn 当帧设置会被 OnRegister
    # 重新按 StaticMesh 资产初始化而失效——首次实测发现踏步仍有碰撞，这里第二遍关闭并自检）
    fixed = 0
    for actor in step_actors:
        try:
            actor.static_mesh_component.set_collision_enabled(unreal.CollisionEnabled.NO_COLLISION)
            actor.set_actor_enable_collision(False)
            if not actor.get_actor_enable_collision():
                fixed += 1
        except Exception as exc:
            log("ERROR: 关闭踏步碰撞失败 %s: %s" % (actor.get_actor_label(), exc))
    log("可见踏步关碰撞：%d/%d（actor 级 + CollisionEnabled=NO_COLLISION；碰撞由斜坡代理承担）"
        % (fixed, len(step_actors)))
    if fixed != len(step_actors):
        raise RuntimeError("可见踏步碰撞未全部关闭：%d/%d" % (fixed, len(step_actors)))

    # ---- 楼梯斜坡碰撞代理 ----
    center, roll, scale, ang_deg, length = ramp_transform(spec)
    ramp = subsys.spawn_actor_from_class(unreal.StaticMeshActor, center,
                                         unreal.Rotator(pitch=0.0, yaw=0.0, roll=roll))
    ramp.static_mesh_component.set_static_mesh(cube_mesh)
    ramp.set_actor_scale3d(scale)
    ramp.set_actor_label("STAIR-RAMP(碰撞代理)")
    ramp.set_folder_path("Whitebox/Stairs")
    log("斜坡代理：中心=(%.1f,%.1f,%.1f)cm roll=%.2f° 尺度=(%.3f,%.3f,%.3f) 坡长=%.0fmm 角度=%.2f°"
        % (center.x, center.y, center.z, roll, scale.x, scale.y, scale.z, length, ang_deg))

    # ---- 房间标签（15 个空间）----
    room_count = 0
    for level in ("1F", "2F"):
        base = 0.0 if level == "1F" else spec.H
        for rid, rname, x0, x1, y0, y1 in spec.ROOMS[level]:
            z0 = world(spec, 0, y1, level)[1]
            z1 = world(spec, 0, y0, level)[1]
            vx = (x0 + x1) / 2 * spec.K
            vz = (min(z0, z1) + max(z0, z1)) / 2
            actor = subsys.spawn_actor_from_class(
                unreal.Actor,
                unreal.Vector(vx / 10.0, vz / 10.0, base / 10.0 + 2.0),
                unreal.Rotator(0.0, 0.0, 0.0))
            actor.set_actor_label("ROOM_%s" % rid)
            actor.set_folder_path("Whitebox/Rooms")
            room_count += 1
    log("房间标签：%d 个（2 层 15 空间）" % room_count)

    # ---- 放置 C++ 多层实测器 ----
    try:
        runner = subsys.spawn_actor_from_class(
            unreal.WbMultiProbeRunner, unreal.Vector(0.0, 0.0, 300.0),
            unreal.Rotator(0.0, 0.0, 0.0))
        runner.set_actor_label("WbMultiProbeRunner")
        log("已放置 AWbMultiProbeRunner：%s" % runner)
    except Exception as exc:
        log("ERROR: 放置 AWbMultiProbeRunner 失败（UETasks 模块未编译或未加载）：%s" % exc)
        raise

    # ---- 保存 ----
    les.save_current_level()
    unreal.EditorLoadingAndSavingUtils.save_dirty_packages(True, True)
    log("已保存 %s" % MAP_PATH)

    # ---- meta（C++ 运行时输入：实墙取样/路线/楼梯/房间）----
    meta = build_meta(spec)
    meta_path = os.path.join(OUT, "ue_multifloor_meta.json")
    with open(meta_path, "w") as f:
        json.dump(meta, f, ensure_ascii=False, indent=1)
    log("meta：%s（实墙 %d / 路线 %d 站 / 房间 %d / 楼梯 %s）"
        % (meta_path, len(meta["solids"]), len(meta["route"]),
           sum(len(fl["rooms"]) for fl in meta["floors"]), meta["stair"]["id"]))

    # ---- 建关证据 ----
    report = {
        "engine": unreal.SystemLibrary.get_engine_version(),
        "map": MAP_PATH,
        "spec": SPEC_PATH,
        "build_method": "cubes",
        "floors": 2,
        "floor_height_mm": spec.H,
        "slab_mm": spec.SLAB,
        "boxes": len(boxes),
        "collide_boxes": len(collide_boxes),
        "stair_visible_steps": len(step_boxes),
        "stair_steps_collision_disabled_verified": fixed,
        "stair_rails": 12,
        "stair_ramp": 1,
        "scene_colliders_expected": len(collide_boxes) + 1,
        "rooms": room_count,
        "ramp_angle_deg": round(ang_deg, 2),
        "ramp_length_mm": round(length, 1),
        "meta": meta_path,
        "interfaces_expected": meta["expected"]["interfaces"],
        "note": "可见踏步无碰撞，碰撞由斜坡代理承担（与 Unity BuildWbMulti.cs 相同）；"
                "栏杆/墙/楼板/窗下墙/玻璃/过梁均有碰撞。",
    }
    with open(os.path.join(EVIDENCE, "build_multifloor.json"), "w") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
    with open(os.path.join(EVIDENCE, "build_multifloor.log"), "w") as f:
        f.write("\n".join(log_lines) + "\n")
    print("BUILD_MULTIFLOOR_DONE boxes=%d colliders=%d" % (len(boxes), report["scene_colliders_expected"]))


if __name__ == "__main__":
    try:
        main()
    except Exception:
        traceback.print_exc()
        try:
            os.makedirs(EVIDENCE, exist_ok=True)
            with open(os.path.join(EVIDENCE, "build_multifloor.log"), "w") as f:
                f.write("\n".join(log_lines) + "\n\nBUILD FAILED:\n" + traceback.format_exc() + "\n")
        except Exception:
            pass
    finally:
        try:
            unreal.SystemLibrary.quit_editor()
        except Exception:
            pass
