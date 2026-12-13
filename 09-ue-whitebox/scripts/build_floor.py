# -*- coding: utf-8 -*-
"""把 Unity 侧同一张图纸的墙坐标（rooms.md §7 唯一数据源 spec.py）建成 UE 关卡。

在 UE 编辑器里运行（PythonScriptPlugin）：
    UnrealEditor-Cmd <project> -unattended -nosplash -nullrhi -stdout \\
        -ExecCmds="py /abs/path/build_floor.py,quit"

流程：
    1. 只读 import Unity 包的 spec.py（31 段墙、15 房间、毫米坐标，与 rooms.md 同源）；
    2. 用与 Unity build.py 完全相同的拆段规则展开墙块（门洞 → 两侧墙+过梁；窗 →
       窗下墙+玻璃+过梁），毫米 → 厘米（UE 默认 1uu=1cm）；
    3. 建楼板（5 块拼 L 形 + 入户门外走道，与 Unity WbRooms.cs 一致）；
    4. 建墙：
       - 若 unreal 暴露 GeometryScriptLibrary（需启用 GeometryScripting 插件），
         用 Geometry Script append_box → 烘焙 StaticMesh 资产 → StaticMeshActor；
       - 否则退化为"放置 /Engine/BasicShapes/Cube 的 StaticMeshActor 立方体"，
         与 Unity 侧用 Primitive 相同，并在日志里如实记录；
    5. 放置 AWbProbeRunner（UETasks 模块的 C++ 实测器）；
    6. 保存 /Game/Maps/Wb5F，写 evidence/build_floor.log + build_floor.json。

环境变量：
    WB_UE_OUT  输出根（默认 ~/Desktop/游戏技能集/01-代码/ue-whitebox-skill）
    WB_SPEC    Unity spec.py 路径（默认 Unity 包 examples/real-rooms-5f/spec.py）
"""
import json
import os
import sys
import traceback

import unreal

OUT = os.environ.get("WB_UE_OUT", os.path.expanduser("~/Desktop/游戏技能集/01-代码/ue-whitebox-skill"))
DEFAULT_SPEC = os.path.expanduser(
    "~/Desktop/游戏技能集/01-代码/plan-to-playable-whitebox-v2/examples/real-rooms-5f/spec.py")
SPEC_PATH = os.environ.get("WB_SPEC", DEFAULT_SPEC)

EVIDENCE = os.path.join(OUT, "evidence")
MAP_PATH = "/Game/Maps/Wb5F"

log_lines = []


def log(msg):
    log_lines.append(msg)
    print(msg)


def expand(w):
    """与 Unity build.py 完全相同的墙块拆段（毫米）。

    H/DOOR_TOP/SILL 来自 spec（层高 2800 / 门洞上沿 2100 / 窗台 900）。
    """
    wid, x0, x1, z0, z1, ops = w
    horiz = (x1 - x0) >= (z1 - z0)
    a0, a1 = (x0, x1) if horiz else (z0, z1)
    out = []
    ops = sorted(ops)

    def box(s0, s1, y0, y1, part, thin=None):
        if s1 - s0 < 1 or y1 - y0 < 1:
            return
        if horiz:
            zz0, zz1 = z0, z1
            if thin:
                zc = (z0 + z1) / 2.0
                zz0, zz1 = zc - thin / 2, zc + thin / 2
            out.append((s0, s1, zz0, zz1, y0, y1, wid + "_" + part))
        else:
            xx0, xx1 = x0, x1
            if thin:
                xc = (x0 + x1) / 2.0
                xx0, xx1 = xc - thin / 2, xc + thin / 2
            out.append((xx0, xx1, s0, s1, y0, y1, wid + "_" + part))

    cur = a0
    for (o0, o1, kind) in ops:
        box(cur, o0, 0, H, "A")
        if kind == "door":
            box(o0, o1, DOOR_TOP, H, "L")
        else:  # win
            box(o0, o1, 0, SILL, "S")
            box(o0, o1, SILL, DOOR_TOP, "G", thin=60)
            box(o0, o1, DOOR_TOP, H, "L")
        cur = o1
    box(cur, a1, 0, H, "B")
    return out


def main():
    spec_dir = os.path.dirname(os.path.abspath(SPEC_PATH))
    if spec_dir not in sys.path:
        sys.path.insert(0, spec_dir)
    import spec  # 只读复用 Unity 侧唯一数据源（与 rooms.md 同源，坐标毫米）

    global H, DOOR_TOP, SILL
    H = spec.H
    DOOR_TOP = spec.DOOR_TOP
    SILL = spec.SILL
    WALLS = spec.WALLS
    ROOMS = spec.ROOMS

    # ---- 探测 GeometryScript 可用性（任务第一步的 dir(unreal) 探测记录进日志）----
    gs_names = [n for n in dir(unreal) if "GeometryScript" in n]
    has_gs = hasattr(unreal, "GeometryScriptLibrary") and hasattr(unreal, "EditorDynamicMeshLibrary")
    log("GeometryScript 可用性：")
    log(f"  dir(unreal) 含 GeometryScript* 共 {len(gs_names)} 个")
    log(f"  has GeometryScriptLibrary = {hasattr(unreal, 'GeometryScriptLibrary')}")
    log(f"  has EditorDynamicMeshLibrary = {hasattr(unreal, 'EditorDynamicMeshLibrary')}")
    log(f"  has DynamicMeshActor = {hasattr(unreal, 'DynamicMeshActor')}")

    # ---- 展开墙块（毫米）----
    boxes = []
    for w in WALLS:
        boxes += expand(w)
    log(f"展开墙块：{len(WALLS)} 段墙 -> {len(boxes)} 个墙块（与 Unity build.py 同规则）")
    glass = sum(1 for b in boxes if b[6].endswith("_G"))
    lintel = sum(1 for b in boxes if b[6].endswith("_L"))
    log(f"  其中玻璃 {glass}、过梁 {lintel}、窗下墙 {sum(1 for b in boxes if b[6].endswith('_S'))}")

    # 楼板（与 Unity WbRooms.cs 相同的 5 块）
    floors = [
        ("Floor_L", 0, 10423, -995, 9927),
        ("Floor_R", 10187, 14865, 0, 12995),
        ("Floor_U", 1626, 7853, 9631, 22292),
        ("Floor_M", 7853, 10430, -995, 12746),
        ("Floor_Landing", 7850, 10500, 12746, 13450),
    ]

    # ---- 关卡 ----
    les = unreal.get_editor_subsystem(unreal.LevelEditorSubsystem)
    les.new_level(MAP_PATH)
    log(f"关卡：{MAP_PATH}（新建）")

    subsys = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)

    # ---- 建楼板 ----
    cube_mesh = unreal.load_asset("/Engine/BasicShapes/Cube.Cube")
    for (name, x0, x1, z0, z1) in floors:
        place_box_cube(subsys, cube_mesh, name, x0, x1, z0, z1, -200.0, 0.0, "Whitebox/Floors")

    # ---- 建墙 ----
    method = "cubes"
    gs_fail_reason = ""
    if has_gs:
        try:
            gs_ok = build_with_geometry_script(subsys, boxes)
            method = "geometry_script"
        except Exception as exc:
            gs_fail_reason = f"{type(exc).__name__}: {exc}"
            gs_ok = False
        if not gs_ok:
            log(f"GeometryScript 建墙失败（{gs_fail_reason}），退化为立方体放置。")
            method = "cubes"
    else:
        log("UE 5.8 Python 未暴露 GeometryScriptLibrary，退化为编辑器放置 StaticMeshActor 立方体。")

    if method == "cubes":
        for b in boxes:
            place_box_cube(subsys, cube_mesh, b[6], b[0], b[1], b[2], b[3], b[4], b[5], "Whitebox/Walls")

    # ---- 房间标签（空 Actor，标记 15 个房间中心，与 Unity 一致）----
    for (rname, x0, x1, z0, z1) in ROOMS:
        try:
            actor = subsys.spawn_actor_from_class(
                unreal.Actor, unreal.Vector((x0 + x1) / 20.0, (z0 + z1) / 20.0, 2.0),
                unreal.Rotator(0.0, 0.0, 0.0))
            actor.set_actor_label("ROOM_" + rname)
        except Exception as exc:
            log(f"房间标签失败 {rname}: {exc}")

    # ---- 放置 C++ 实测器 ----
    try:
        probe = subsys.spawn_actor_from_class(
            unreal.WbProbeRunner, unreal.Vector(0.0, 0.0, 300.0), unreal.Rotator(0.0, 0.0, 0.0))
        probe.set_actor_label("WbProbeRunner")
        log(f"已放置 AWbProbeRunner：{probe}")
    except Exception as exc:
        log(f"ERROR: 放置 WbProbeRunner 失败（UETasks 模块未编译或未加载）：{exc}")

    # ---- 保存 ----
    les.save_current_level()
    unreal.EditorLoadingAndSavingUtils.save_dirty_packages(True, True)
    log(f"已保存 {MAP_PATH}")

    # ---- 证据 ----
    os.makedirs(EVIDENCE, exist_ok=True)
    wall_actors = len(boxes)
    report = {
        "engine": unreal.SystemLibrary.get_engine_version(),
        "map": MAP_PATH,
        "spec": SPEC_PATH,
        "build_method": method,
        "geometry_script_available": has_gs,
        "geometry_script_fail_reason": gs_fail_reason,
        "walls_in_spec": len(WALLS),
        "wall_boxes": wall_actors,
        "glass_boxes": glass,
        "lintel_boxes": lintel,
        "floor_boxes": len(floors),
        "rooms": len(ROOMS),
    }
    with open(os.path.join(EVIDENCE, "build_floor.json"), "w") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
    with open(os.path.join(EVIDENCE, "build_floor.log"), "w") as f:
        f.write("\n".join(log_lines) + "\n")
    print("BUILD_FLOOR_DONE")


def build_with_geometry_script(subsys, boxes):
    """Geometry Script 路径：append_box -> 烘焙 StaticMesh 资产 -> StaticMeshActor。

    每个墙块一个资产（/Game/Wb5F/Meshes/<名字>），并生成简单碰撞
    （凸包分解，对长方体即精确 OBB）。任何一步异常都会向上抛，由 main 退化为立方体。
    """
    tools = unreal.AssetToolsHelpers.get_asset_tools()
    mesh_editor = unreal.get_editor_subsystem(unreal.StaticMeshEditorSubsystem)
    ok = 0
    for b in boxes:
        name = b[6]
        x0, x1, z0, z1, y0, y1 = b[0], b[1], b[2], b[3], b[4], b[5]
        mesh = unreal.DynamicMesh()
        opts = unreal.GeometryScriptPrimitiveOptions()
        unreal.GeometryScriptLibrary.append_box(
            mesh, opts, unreal.Transform(),
            (x1 - x0) / 10.0, (z1 - z0) / 10.0, (y1 - y0) / 10.0)
        sm = tools.create_asset(name, "/Game/Wb5F/Meshes", unreal.StaticMesh, unreal.StaticMeshFactory())
        unreal.EditorDynamicMeshLibrary.copy_to_static_mesh(
            mesh, sm, unreal.GeometryScriptCopyMeshToAssetOptions(), unreal.GeometryScriptMeshReadLOD())
        mesh_editor.add_simple_collisions(sm)
        unreal.EditorAssetLibrary.save_asset("/Game/Wb5F/Meshes/" + name)
        actor = subsys.spawn_actor_from_class(
            unreal.StaticMeshActor,
            unreal.Vector((x0 + x1) / 20.0, (z0 + z1) / 20.0, (y0 + y1) / 20.0),
            unreal.Rotator(0.0, 0.0, 0.0))
        actor.static_mesh_component.set_static_mesh(sm)
        actor.set_actor_label(name)
        actor.set_folder_path("Whitebox/Walls")
        ok += 1
    return ok == len(boxes)


def place_box_cube(subsys, cube_mesh, name, x0, x1, z0, z1, y0, y1, folder):
    """退化路径：编辑器放置 BasicShapes 立方体（与 Unity 用 Primitive 相同）。

    毫米 -> 厘米：坐标 /10；/Engine/BasicShapes/Cube 边长 100cm，scale = 尺寸cm/100。
    """
    cx, cy = (x0 + x1) / 20.0, (z0 + z1) / 20.0
    cz = (y0 + y1) / 20.0
    sx = (x1 - x0) / 10.0 / 100.0
    sy = (z1 - z0) / 10.0 / 100.0
    sz = (y1 - y0) / 10.0 / 100.0
    actor = subsys.spawn_actor_from_class(
        unreal.StaticMeshActor, unreal.Vector(cx, cy, cz), unreal.Rotator(0.0, 0.0, 0.0))
    actor.static_mesh_component.set_static_mesh(cube_mesh)
    actor.set_actor_scale3d(unreal.Vector(sx, sy, sz))
    actor.set_actor_label(name)
    actor.set_folder_path(folder)
    return actor


if __name__ == "__main__":
    try:
        main()
    except Exception:
        traceback.print_exc()
        with open(os.path.join(EVIDENCE, "build_floor.log"), "w") as f:
            f.write("\n".join(log_lines) + "\n\nBUILD FAILED:\n" + traceback.format_exc() + "\n")
    finally:
        # 无论如何都退出编辑器（-ExecCmds 尾部的 quit 在 py 抛异常时不可靠）
        try:
            unreal.SystemLibrary.quit_editor()
        except Exception:
            pass
