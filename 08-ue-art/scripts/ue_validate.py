#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""UE 资产校验（引擎内运行）：Data Validation + 静态网格/骨骼结构统计。

运行方式（UnrealEditor-Cmd，项目已启用 PythonScriptPlugin）：

    UE=<UE安装>/Engine/Binaries/Mac/UnrealEditor-Cmd
    "$UE" <project.uproject> -ExecutePythonScript="scripts/ue_validate.py <report.json> --path /Game/AI --ensure-test-cube" \
        -unattended -nosplash -nullrhi -stdout -ScriptErrorsAreFatal

脚本结束后编辑器自动退出（PythonScriptPlugin 的 -ExecutePythonScript 行为）。

功能：
  1. （可选 --ensure-test-cube）用 UArtAssetTools.EnsureTestCube() 保证 /Game/AI/SM_TestCube
     存在并带 Sock_Prop Socket——给 Socket 运行期探针与结构统计提供真实网格样本；
  2. 对 --path 目录下所有资产：
     a. 逐资产跑 UArtAssetValidator.ValidateArtAsset()（命名前缀 / 悬空引用 / 行为树黑板），
        统计「X 通过 / Y 警告 / E 错误」；
     b. 把校验器注册进 EditorValidatorSubsystem 后跑一次引擎官方 Data Validation
        （ValidateAssetsWithSettings），输出 num_checked/valid/invalid/warnings/skipped；
  3. 结构统计：按类计数；对静态网格统计三角面/顶点/材质槽/LOD/Socket 数，
     对骨骼网格统计骨骼数（本工程无骨骼 FBX 时如实输出 0）。

输出：标准输出（供 evidence 采集）+ JSON 报告（argv[1]）。
"""
import json
import sys

try:
    import unreal  # type: ignore  # 只在 UnrealEditor 内存在
except Exception:
    print("此脚本必须在 UnrealEditor-Cmd 里运行（-ExecutePythonScript）。")
    sys.exit(2)


def log(msg):
    """print() 的 stdout 在 UnrealEditor-Cmd 里不稳定，统一走 unreal.log（LogPython）。"""
    try:
        unreal.log("[UE-VALIDATE] " + msg)
    except Exception:
        pass
    sys.stdout.flush()


def pv(obj, name, default=None):
    """防御性读取属性（Python API 属性名可能随版本变化）。"""
    try:
        return obj.get_editor_property(name)
    except Exception:
        return default


def main(argv):
    report_path = None
    scan_path = "/Game/AI"
    ensure_cube = False
    i = 0
    while i < len(argv):
        arg = argv[i]
        if arg.startswith("--path="):
            scan_path = arg.split("=", 1)[1]
        elif arg == "--path" and i + 1 < len(argv):
            scan_path = argv[i + 1]
            i += 1
        elif arg == "--ensure-test-cube":
            ensure_cube = True
        elif not arg.startswith("--"):
            report_path = arg
        i += 1

    engine = None
    try:
        engine = unreal.SystemLibrary.get_engine_version()
    except Exception:
        engine = "unknown"
    log("engine=%s scan_path=%s report=%s ensure_cube=%s"
        % (engine, scan_path, report_path, ensure_cube))

    # ---------------------------------------------------------------- 1. 测试网格
    if ensure_cube:
        try:
            path = unreal.ArtAssetTools.ensure_test_cube()
            log("ensure_test_cube -> %s" % path)
        except Exception as exc:
            log("ensure_test_cube 失败：%s: %s" % (type(exc).__name__, str(exc)[:300]))

    # ---------------------------------------------------------------- 2. 资产列表
    registry = unreal.AssetRegistryHelpers.get_asset_registry()
    for waiter in ("wait_for_completion",):
        if hasattr(registry, waiter):
            try:
                getattr(registry, waiter)()
            except Exception:
                pass
    try:
        registry.scan_paths_synchronous([scan_path], False)
    except Exception as exc:
        log("scan_paths_synchronous 失败：%s" % exc)

    assets = []
    try:
        assets = list(registry.get_assets_by_path(scan_path, True))
    except Exception as exc:
        log("get_assets_by_path 失败：%s: %s" % (type(exc).__name__, str(exc)[:200]))
    log("registry 下 %s 共 %d 个资产" % (scan_path, len(assets)))
    if not assets:
        log("没有资产可校验，退出（先确认目录存在且包含 .uasset）")
        return 2

    # ---------------------------------------------------------------- 3. 逐资产校验（我们自己的验证器）
    per_asset = []
    n_pass = n_warn = n_error = 0
    loaded = []
    for ad in assets:
        obj = None
        try:
            obj = ad.get_asset()
        except Exception:
            pass
        if obj is None:
            continue
        loaded.append(obj)
        try:
            report = unreal.ArtAssetValidator.validate_art_asset(obj)
            # 实测（UE 5.8 Python API）：bool 字段去 b 前缀（bPassed -> passed），
            # 其余字段为 snake_case。
            passed = bool(report.passed)
            errors = int(report.num_errors)
            warnings = int(report.num_warnings)
            messages = str(report.messages)
        except Exception as exc:
            passed, errors, warnings, messages = False, 1, 0, "validator 调用失败: %s" % exc
        if errors:
            n_error += 1
        elif warnings:
            n_warn += 1
        else:
            n_pass += 1
        per_asset.append({
            "name": str(ad.asset_name),
            "class": str(ad.asset_class_path.asset_name),
            "passed": passed,
            "errors": errors,
            "warnings": warnings,
        })
        for line in messages.splitlines():
            log("  %s" % line)

    # ---------------------------------------------------------------- 4. 引擎官方 Data Validation
    dv = {"checked": -1, "valid": -1, "invalid": -1, "warnings": -1, "skipped": -1, "unable": -1}
    try:
        subsystem = unreal.get_editor_subsystem(unreal.EditorValidatorSubsystem)
        validator = unreal.ArtAssetValidator()
        subsystem.add_validator(validator)
        settings = unreal.ValidateAssetsSettings()
        try:
            settings.set_editor_property("b_collect_per_asset_details", True)
        except Exception:
            pass
        # 实测：out 参数作为元组返回值（不是调用参数）
        ret, results = subsystem.validate_assets_with_settings(assets, settings)
        dv = {
            "return": int(ret) if ret is not None else -1,
            "checked": int(pv(results, "num_checked", -1)),
            "valid": int(pv(results, "num_valid", -1)),
            "invalid": int(pv(results, "num_invalid", -1)),
            "warnings": int(pv(results, "num_warnings", -1)),
            "skipped": int(pv(results, "num_skipped", -1)),
            "unable": int(pv(results, "num_unable_to_validate", -1)),
        }
        log("EditorValidatorSubsystem: checked=%s valid=%s invalid=%s warnings=%s skipped=%s unable=%s"
            % (dv["checked"], dv["valid"], dv["invalid"], dv["warnings"], dv["skipped"], dv["unable"]))
    except Exception as exc:
        log("官方 Data Validation 调用失败：%s: %s" % (type(exc).__name__, str(exc)[:300]))

    # ---------------------------------------------------------------- 5. 结构统计
    static_meshes, skeletal_meshes = [], []
    class_counts = {}
    for ad in assets:
        cn = str(ad.asset_class_path.asset_name)
        class_counts[cn] = class_counts.get(cn, 0) + 1
        obj = None
        try:
            obj = ad.get_asset()
        except Exception:
            continue
        if obj is None:
            continue

        if isinstance(obj, unreal.StaticMesh):
            # 三角面/顶点/材质槽/LOD/Socket 由 C++ UArtAssetTools.GetStaticMeshStats 提供
            # （EditorStaticMeshLibrary 没有三角面接口）
            entry = {"name": str(ad.asset_name)}
            try:
                stats = unreal.ArtAssetTools.get_static_mesh_stats(obj)
                entry["triangles"] = int(stats.triangles)
                entry["vertices"] = int(stats.vertices)
                entry["materials"] = int(stats.material_slots)
                # 实测：LODs 在 Python 里转成 lo_ds（camelCase→snake_case）
                entry["lods"] = int(getattr(stats, "lo_ds", getattr(stats, "lods", -1)))
                entry["sockets"] = [str(s) for s in stats.sockets]
            except Exception as exc:
                entry["stats_error"] = str(exc)[:200]
            static_meshes.append(entry)
        elif isinstance(obj, unreal.SkeletalMesh):
            entry = {"name": str(ad.asset_name)}
            bones = None
            for fn in ("get_bone_count", "get_num_bones"):
                try:
                    bones = int(getattr(obj, fn)())
                    break
                except Exception:
                    continue
            entry["bones"] = bones
            skeletal_meshes.append(entry)

    log("结构统计 class_counts=%s" % json.dumps(class_counts, ensure_ascii=False))
    log("结构统计 static_meshes=%d skeletal_meshes=%d"
        % (len(static_meshes), len(skeletal_meshes)))
    for sm in static_meshes:
        log("  静态网格 %s triangles=%s vertices=%s materials=%s lods=%s sockets=%s%s"
            % (sm.get("name"), sm.get("triangles"), sm.get("vertices"),
               sm.get("materials"), sm.get("lods"), sm.get("sockets"),
               " stats_error=%s" % sm["stats_error"] if sm.get("stats_error") else ""))

    # ---------------------------------------------------------------- 6. 汇总
    total = n_pass + n_warn + n_error
    line = "校验 %d 个资产、%d 通过/%d 警告" % (total, n_pass, n_warn)
    if n_error:
        line += "/%d 错误" % n_error
    log("===DATA_VALIDATION=== " + line)

    report = {
        "engine": engine,
        "path": scan_path,
        "assets_total": len(assets),
        "validated": total,
        "passed": n_pass,
        "warned": n_warn,
        "errored": n_error,
        "editor_validator_subsystem": dv,
        "class_counts": class_counts,
        "static_meshes": static_meshes,
        "skeletal_meshes": skeletal_meshes,
        "per_asset": per_asset,
        "summary_line": line,
    }
    if report_path:
        with open(report_path, "w", encoding="utf-8") as fh:
            json.dump(report, fh, ensure_ascii=False, indent=2)
        log("REPORT_WRITTEN %s" % report_path)
    return 0 if n_error == 0 else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
