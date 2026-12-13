#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把 Archer Animation Pack 的真实骨骼 FBX 导入 UE 工程（v1.9.0）。

素材来源（可用环境变量覆盖）：
    ARCHER_FBX_DIR   含 9CG_Archer.fbx / Combo_Attack_02_All.fbx / Idle.fbx 的目录
                     默认 /tmp/archer-fbx（由 ~/Desktop/游戏技能集/05-素材/Archer Animation Pack 1.0.unitypackage 解包得到）

导入目标：
    /Game/Archer/SK_Archer    ← 9CG_Archer.fbx（骨骼网格 + Skeleton）
    /Game/Archer/AS_Combo_02  ← Combo_Attack_02_All.fbx（AnimSequence，绑定 SK_Archer 的 Skeleton）
    /Game/Archer/AS_Idle      ← Idle.fbx（AnimSequence）
    并在 SK_Archer 上创建骨骼 Socket WeaponSocket（骨骼 hand_r）。

关键工程事实（UE 5.8）：
  * 默认走 Interchange 导入 FBX；动画-only FBX 需要切回 legacy FBX 管线，
    否则报 "提供的源数据中没有要导入的内容"。用 CVar Interchange.FeatureFlags.Import.FBX 控制。
  * legacy 管线里必须显式设置 FbxImportUI.mesh_type_to_import：
    FBXIT_SKELETAL_MESH / FBXIT_ANIMATION（Python 枚举名是 unreal.FBXImportType，不是 FbxImportType）。

运行方式（UnrealEditor-Cmd，项目启用 PythonScriptPlugin）：

    UE="/Users/Shared/Epic Games/UE_5.8/Engine/Binaries/Mac/UnrealEditor-Cmd"
    "$UE" <project>.uproject -ExecutePythonScript="scripts/ue_import_realanim.py <report.json>" \
        -unattended -nosplash -nullrhi -abslog=<evidence.log> -stdout -ScriptErrorsAreFatal

输出：JSON 报告（参数 1）+ 日志里的 [UE-IMPORT] 行（证据采集用）。
"""
import json
import os
import sys

try:
    import unreal  # type: ignore  # 只在 UnrealEditor 内存在
except Exception:
    print("此脚本必须在 UnrealEditor-Cmd 里运行（-ExecutePythonScript）。")
    sys.exit(2)


DEST_PATH = "/Game/Archer"
FBX_DIR = os.environ.get("ARCHER_FBX_DIR", "/tmp/archer-fbx")
MESH_FBX = os.path.join(FBX_DIR, "9CG_Archer.fbx")
COMBO_FBX = os.path.join(FBX_DIR, "Combo_Attack_02_All.fbx")
IDLE_FBX = os.path.join(FBX_DIR, "Idle.fbx")
SOCKET_NAME = "WeaponSocket"
SOCKET_BONE = "hand_r"

REPORT = {"schema": "ue_realanim_import/1", "fbx_dir": FBX_DIR, "dest_path": DEST_PATH,
          "imports": [], "errors": [], "warnings": [], "checks": {}}


def _emit(text):
    try:
        sys.stdout.write(text + "\n")
        sys.stdout.flush()
    except Exception:
        pass


def log(msg):
    """stdout 在 UnrealEditor-Cmd 里不稳定，统一走 unreal.log（LogPython）。"""
    try:
        unreal.log("[UE-IMPORT] " + str(msg))
    except Exception:
        pass
    _emit("[UE-IMPORT] " + str(msg))


def warn(msg):
    REPORT["warnings"].append(str(msg))
    log("WARNING " + str(msg))


def err(msg):
    REPORT["errors"].append(str(msg))
    log("ERROR " + str(msg))


def pv(obj, name, default=None):
    try:
        return obj.get_editor_property(name)
    except Exception:
        return default


def set_prop(obj, names, value):
    if isinstance(names, str):
        names = [names]
    for name in names:
        try:
            obj.set_editor_property(name, value)
            return name
        except Exception:
            continue
    return None


def import_types():
    enum = getattr(unreal, "FBXImportType", None)
    if enum is None:
        err("unreal 模块没有 FBXImportType 枚举")
        return None, None
    return getattr(enum, "FBXIT_SKELETAL_MESH", None), getattr(enum, "FBXIT_ANIMATION", None)


def set_interchange_fbx(enabled):
    """开关 Interchange 的 FBX 导入（动画-only FBX 需要 legacy 管线）。"""
    name = "Interchange.FeatureFlags.Import.FBX"
    world = None
    try:
        world = unreal.EditorLevelLibrary.get_editor_world()
    except Exception:
        try:
            world = unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem).get_editor_world()
        except Exception:
            pass
    before = after = None
    try:
        before = bool(unreal.SystemLibrary.get_console_variable_bool_value(name))
    except Exception:
        pass
    try:
        unreal.SystemLibrary.execute_console_command(world, "%s %d" % (name, 1 if enabled else 0))
    except Exception as exc:
        err("设置 %s 失败：%s" % (name, exc))
        return
    try:
        after = bool(unreal.SystemLibrary.get_console_variable_bool_value(name))
    except Exception:
        pass
    log("cvar %s before=%s after=%s" % (name, before, after))
    REPORT.setdefault("cvars", {})[name] = {"before": before, "after": after}
    if after is True:
        err("Interchange FBX 未关闭，动画导入会失败")


def clean_dir():
    """逐个删除资产，再删目录（delete_directory 有时只能删资产，删不掉目录）。"""
    deleted = []
    try:
        reg = unreal.AssetRegistryHelpers.get_asset_registry()
        for ad in reg.get_assets_by_path(DEST_PATH, recursive=True):
            path = str(ad.object_path) if hasattr(ad, "object_path") else str(ad.package_name)
            try:
                unreal.EditorAssetLibrary.delete_asset(path)
                deleted.append(path)
            except Exception as exc:
                warn("删除资产失败 %s：%s" % (path, exc))
    except Exception as exc:
        warn("枚举 %s 资产失败：%s" % (DEST_PATH, exc))
    try:
        if unreal.EditorAssetLibrary.does_directory_exist(DEST_PATH):
            unreal.EditorAssetLibrary.delete_directory(DEST_PATH)
    except Exception as exc:
        warn("删除目录失败（忽略）：%s" % exc)
    still_dir = unreal.EditorAssetLibrary.does_directory_exist(DEST_PATH)
    log("cleaned %s deleted_assets=%d dir_exists=%s" % (DEST_PATH, len(deleted), still_dir))
    if still_dir:
        err("清理后目录仍存在：%s" % DEST_PATH)


def import_one(fbx, dest_name, ui, dest_path=DEST_PATH):
    task = unreal.AssetImportTask()
    task.set_editor_property("filename", fbx)
    task.set_editor_property("destination_path", dest_path)
    task.set_editor_property("destination_name", dest_name)
    task.set_editor_property("automated", True)
    task.set_editor_property("replace_existing", True)
    task.set_editor_property("save", True)
    task.set_editor_property("options", ui)
    unreal.AssetToolsHelpers.get_asset_tools().import_asset_tasks([task])
    try:
        return [str(p) for p in task.get_editor_property("imported_object_paths")]
    except Exception as exc:
        warn("imported_object_paths 读取失败：%s" % exc)
        return []


def build_ui(mesh_type, import_mesh, import_animations, skeleton=None):
    ui = unreal.FbxImportUI()
    applied = {}
    for key, value in (("import_mesh", import_mesh),
                       ("import_as_skeletal", True),
                       ("import_animations", import_animations),
                       ("import_materials", False),
                       ("import_textures", False),
                       ("automated_import_should_detect_type", False)):
        applied[key] = set_prop(ui, key, value)
    set_prop(ui, ["create_physics_asset", "b_create_physics_asset"], False)
    set_prop(ui, ["import_rigid_mesh", "b_import_rigid_mesh"], False)
    if mesh_type is not None:
        applied["mesh_type_to_import"] = set_prop(ui, ["mesh_type_to_import"], mesh_type)
    if skeleton is not None:
        applied["skeleton"] = set_prop(ui, ["skeleton"], skeleton)
    return ui, applied


def load_asset(path):
    try:
        return unreal.load_asset(path)
    except Exception:
        return None


def mesh_stats(mesh):
    stats = unreal.ArtAssetTools.get_skeletal_mesh_stats(mesh)
    return {
        "bones": int(stats.bones),
        "sockets": int(stats.sockets),
        "skeleton_path": str(stats.skeleton_path),
        "socket_details": [str(s) for s in stats.socket_details],
        "bone_names": [str(b) for b in stats.bone_names],
    }


def anim_stats(anim):
    stats = unreal.ArtAssetTools.get_anim_sequence_stats(anim)
    return {
        "length": float(stats.length),
        "frames": int(stats.frames),
        "frame_rate": float(stats.frame_rate),
        "track_bones": int(stats.track_bones),
        "skeleton_path": str(stats.skeleton_path),
    }


def count_named_sockets(mesh, socket_name):
    try:
        return sum(1 for s in mesh_stats(mesh)["socket_details"] if s.split("|")[0] == socket_name)
    except Exception:
        return -1


def clear_named_sockets(mesh, socket_name):
    """导入可能复用了旧资产里的同名 Socket：先清空，保证随后恰好创建一份。"""
    count = count_named_sockets(mesh, socket_name)
    if count <= 0:
        return
    log("clear existing sockets %s count=%d" % (socket_name, count))
    for _ in range(count + 2):
        try:
            ok = unreal.SkeletalMeshEditorSubsystem.remove_socket(mesh, unreal.Name(socket_name))
        except Exception as exc:
            warn("remove_socket 失败：%s" % exc)
            break
        if not ok:
            break
    log("after clear count=%d" % count_named_sockets(mesh, socket_name))


def save_dir():
    try:
        unreal.EditorAssetLibrary.save_directory(DEST_PATH, only_if_is_dirty=False, recursive=True)
        log("saved directory %s" % DEST_PATH)
    except Exception as exc:
        warn("save_directory 失败：%s" % exc)


def save_asset(obj, tag):
    if obj is None:
        return
    try:
        path = unreal.EditorAssetLibrary.get_path_name_for_loaded_asset(obj)
        unreal.EditorAssetLibrary.save_asset(path, only_if_is_dirty=False)
        log("saved %s %s" % (tag, path))
    except Exception as exc:
        warn("save_asset %s 失败：%s" % (tag, exc))


def find_skeleton_asset():
    try:
        reg = unreal.AssetRegistryHelpers.get_asset_registry()
        for ad in reg.get_assets_by_path(DEST_PATH, recursive=True):
            if ad.asset_class_path.asset_name == "Skeleton":
                path = str(ad.object_path) if hasattr(ad, "object_path") else str(ad.package_name)
                obj = load_asset(path)
                if isinstance(obj, unreal.Skeleton):
                    return obj
    except Exception:
        pass
    return None


def main(argv):
    report_path = argv[0] if argv else None
    REPORT["report_path"] = report_path

    engine = "unknown"
    try:
        engine = str(unreal.SystemLibrary.get_engine_version())
    except Exception:
        pass
    REPORT["engine"] = engine
    log("engine=%s fbx_dir=%s dest=%s" % (engine, FBX_DIR, DEST_PATH))

    for path in (MESH_FBX, COMBO_FBX, IDLE_FBX):
        if not os.path.isfile(path):
            err("FBX 不存在：%s" % path)
    if REPORT["errors"]:
        _write(report_path)
        return 1

    mesh_type, anim_type = import_types()
    if mesh_type is None or anim_type is None:
        _write(report_path)
        return 1

    # legacy FBX 管线（动画-only FBX 必需），并清理旧资产
    set_interchange_fbx(False)
    clean_dir()

    # ---------------------------------------------------------------- 1. 骨骼网格
    mesh_ui, mesh_applied = build_ui(mesh_type, import_mesh=True, import_animations=False)
    paths = import_one(MESH_FBX, "SK_Archer", mesh_ui)
    log("mesh import paths=%s" % paths)
    entry = {"kind": "skeletal_mesh", "source": MESH_FBX, "imported_paths": paths,
             "ui": {k: str(v) for k, v in mesh_applied.items()}}

    meshes = []
    for path in paths:
        obj = load_asset(path)
        if isinstance(obj, unreal.SkeletalMesh):
            meshes.append((path, obj))
    if not meshes:
        err("导入结果里没有 SkeletalMesh：%s" % paths)
        REPORT["imports"].append(entry)
        _write(report_path)
        return 1

    # 多网格 FBX：保留第一个（本素材单网格）；其余删除并如实记录
    mesh_path, mesh = meshes[0]
    for other_path, other in meshes[1:]:
        warn("额外骨骼网格将被删除：%s" % other_path)
        try:
            unreal.EditorAssetLibrary.delete_asset(other_path)
        except Exception as exc:
            warn("删除额外网格失败：%s" % exc)

    # 统一命名为 /Game/Archer/SK_Archer
    target_mesh = "%s/SK_Archer" % DEST_PATH
    loaded_name = str(unreal.EditorAssetLibrary.get_path_name_for_loaded_asset(mesh))
    if loaded_name.split(".")[0] != target_mesh:
        try:
            if unreal.EditorAssetLibrary.does_asset_exist(target_mesh):
                unreal.EditorAssetLibrary.delete_asset(target_mesh)
            unreal.EditorAssetLibrary.rename_asset(loaded_name, target_mesh)
            log("mesh renamed %s -> %s" % (loaded_name, target_mesh))
            mesh_path = target_mesh
        except Exception as exc:
            warn("网格重命名失败：%s" % exc)
    mesh = load_asset(mesh_path)
    clear_named_sockets(mesh, SOCKET_NAME)

    entry["path"] = mesh_path
    entry["stats"] = mesh_stats(mesh)
    REPORT["imports"].append(entry)
    log("mesh %s bones=%d sockets=%d skeleton=%s" % (
        mesh_path, entry["stats"]["bones"], entry["stats"]["sockets"], entry["stats"]["skeleton_path"]))

    skeleton = pv(mesh, "skeleton") or find_skeleton_asset()
    if skeleton is None:
        err("拿不到 SK_Archer 的 Skeleton，动画无法绑定")
        _write(report_path)
        return 1
    entry["skeleton"] = skeleton.get_path_name()
    log("skeleton=%s" % entry["skeleton"])

    # ---------------------------------------------------------------- 2. 骨骼 Socket（WeaponSocket@hand_r）
    ensure_result = unreal.ArtAssetTools.ensure_socket_on_skeletal_mesh(
        mesh, SOCKET_NAME, SOCKET_BONE, unreal.Vector(0.0, 0.0, 0.0), unreal.Rotator(0.0, 0.0, 0.0))
    save_asset(mesh, "mesh")
    save_asset(skeleton, "skeleton")
    mesh = load_asset(mesh_path)
    stats_after = mesh_stats(mesh)
    socket_ok = any(s.split("|")[0] == SOCKET_NAME for s in stats_after["socket_details"])
    socket_bone = None
    for s in stats_after["socket_details"]:
        parts = s.split("|")
        if parts[0] == SOCKET_NAME:
            socket_bone = parts[1]
    entry["socket"] = {
        "name": SOCKET_NAME, "bone": SOCKET_BONE, "ensure_result": str(ensure_result),
        "present": socket_ok, "readback_bone": socket_bone,
        "socket_count": sum(1 for s in stats_after["socket_details"] if s.split("|")[0] == SOCKET_NAME),
        "details": [s for s in stats_after["socket_details"] if s.split("|")[0] == SOCKET_NAME],
    }
    entry["stats_after_socket"] = stats_after
    log("socket ensured=%s present=%d bone=%s count=%d" % (
        ensure_result, 1 if socket_ok else 0, socket_bone,
        entry["socket"]["socket_count"]))
    if not socket_ok:
        err("骨骼 Socket 创建失败：%s@%s" % (SOCKET_NAME, SOCKET_BONE))
    if entry["socket"]["socket_count"] != 1:
        err("骨骼 Socket 数量异常：%d（期望 1）" % entry["socket"]["socket_count"])

    # ---------------------------------------------------------------- 3. 动画
    for kind, fbx, asset_name in (("combo", COMBO_FBX, "AS_Combo_02"),
                                  ("idle", IDLE_FBX, "AS_Idle")):
        anim_ui, anim_applied = build_ui(anim_type, import_mesh=False, import_animations=True, skeleton=skeleton)
        anim_paths = import_one(fbx, asset_name, anim_ui)
        log("%s import paths=%s" % (kind, anim_paths))
        anim_entry = {"kind": kind, "source": fbx, "target": "%s/%s" % (DEST_PATH, asset_name),
                      "imported_paths": anim_paths, "ui": {k: str(v) for k, v in anim_applied.items()}}

        anim_path = None
        for path in anim_paths:
            obj = load_asset(path)
            if isinstance(obj, unreal.AnimSequence):
                anim_path = path
                break
        if anim_path is None:
            err("%s 导入没有产出 AnimSequence：%s" % (kind, anim_paths))
            REPORT["imports"].append(anim_entry)
            continue

        target = "%s/%s" % (DEST_PATH, asset_name)
        loaded_name = str(unreal.EditorAssetLibrary.get_path_name_for_loaded_asset(load_asset(anim_path)))
        if loaded_name.split(".")[0] != target:
            try:
                if unreal.EditorAssetLibrary.does_asset_exist(target):
                    unreal.EditorAssetLibrary.delete_asset(target)
                unreal.EditorAssetLibrary.rename_asset(loaded_name, target)
                log("%s renamed %s -> %s" % (kind, loaded_name, target))
                anim_path = target
            except Exception as exc:
                warn("%s 重命名失败（保留原名）：%s" % (kind, exc))

        anim = load_asset(anim_path)
        save_asset(anim, kind)
        anim_entry["path"] = anim_path
        anim_entry["stats"] = anim_stats(anim)
        anim_entry["skeleton_matches_mesh"] = anim_entry["stats"]["skeleton_path"] == entry["skeleton"]
        log("%s %s len=%.4fs frames=%d fps=%.3f skeleton_match=%d" % (
            kind, anim_path, anim_entry["stats"]["length"], anim_entry["stats"]["frames"],
            anim_entry["stats"]["frame_rate"], 1 if anim_entry["skeleton_matches_mesh"] else 0))
        if not anim_entry["skeleton_matches_mesh"]:
            err("%s 的 Skeleton 与 SK_Archer 不一致，无法直接播放" % kind)
        REPORT["imports"].append(anim_entry)

    # ---------------------------------------------------------------- 4. 与五段采样数据对照
    combo = next((e for e in REPORT["imports"] if e.get("kind") == "combo" and e.get("stats")), None)
    if combo:
        frames = combo["stats"]["frames"]
        fps = combo["stats"]["frame_rate"]
        expected = frames / fps if fps > 0 else -1.0
        REPORT["checks"]["combo_length_matches_frames_over_fps"] = abs(combo["stats"]["length"] - expected) < 0.02
        REPORT["checks"]["combo_expected_length"] = round(expected, 4)
        REPORT["checks"]["five_segment_duration_s"] = 4.25  # ~/Desktop/游戏技能集/01-代码/ue-art-skill/evidence/five_segment_Combo_Attack_02_All.json
        REPORT["checks"]["combo_matches_five_segment"] = abs(combo["stats"]["length"] - 4.25) < 0.05
        REPORT["checks"]["bones_near_94"] = 90 <= entry["stats"]["bones"] <= 100
        log("checks combo_len=%.4f expected=%.4f five_segment=4.25 bones=%d" % (
            combo["stats"]["length"], expected, entry["stats"]["bones"]))

    save_dir()
    try:
        reg = unreal.AssetRegistryHelpers.get_asset_registry()
        REPORT["assets_on_disk"] = [
            {"name": str(ad.asset_name), "class": str(ad.asset_class_path.asset_name)}
            for ad in reg.get_assets_by_path(DEST_PATH, recursive=True)
        ]
        log("assets %s" % REPORT["assets_on_disk"])
    except Exception as exc:
        warn("资产列表读取失败：%s" % exc)

    REPORT["ok"] = not REPORT["errors"]
    _write(report_path)
    log("DONE ok=%d errors=%d warnings=%d report=%s" % (
        1 if REPORT["ok"] else 0, len(REPORT["errors"]), len(REPORT["warnings"]), report_path))
    return 0 if REPORT["ok"] else 1


def _write(path):
    if not path:
        return
    try:
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(REPORT, fh, ensure_ascii=False, indent=2)
        log("REPORT_WRITTEN %s" % path)
    except Exception as exc:
        log("REPORT_WRITE_FAILED %s: %s" % (path, exc))


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except Exception:
        import traceback
        err(traceback.format_exc()[-2000:])
        _write(REPORT.get("report_path"))
        raise
