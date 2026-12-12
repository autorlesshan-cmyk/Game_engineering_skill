#!/usr/bin/env python3
"""迁移依赖报告：用 Asset Registry 查一个资产的引用闭合情况，判断"能不能单独带走"。

在引擎内运行（.uasset 是二进制，不能 grep；Asset Registry 是唯一权威的引用来源）：

    DSH_ASSET=/Game/AI/BT_MonsterFull \
      UnrealEditor-Cmd <工程>.uproject -run=pythonscript -script=deps_report.py \
      -nullrhi -unattended -nosplash -stdout

环境变量：
  DSH_ASSET      资产路径：/Game/AI/BT_MonsterFull、/Game/AI/BT_MonsterFull.BT_MonsterFull、
                 或磁盘形式 Content/AI/BT_MonsterFull（自动换算）均可
  DSH_DEPS_OUT   报告输出路径（默认 <工程>/deps_report.json；不能依赖 cwd，
                 UnrealEditor-Cmd 会把工作目录切到 Engine/Binaries/Mac）
输出 JSON：
  asset        被查资产
  dependencies 全部依赖包路径（去重排序）
  modules      /Script/... 依赖 —— 原生模块依赖，即"代码依赖"（归 SKILL.md 模块层）
  externals    /Engine/... 依赖 —— 引擎资产
  missing      项目内依赖里在 Registry 与磁盘上都找不到的路径（引用断裂点）
  redirectors  工程内 Redirector 及其目标解析情况（悬空 = destination None）
  independent  该资产引用闭合、可独立带走 = (无 missing 且资产本身存在)

判定规则：
  * missing 只对项目内依赖判定：/Script/ 是模块（由 install_ue.py 的 REFUSE[module] 负责），
    /Engine/ 是引擎资产（随引擎提供）。
  * 判定存在性 = Registry.get_asset_by_object_path(SoftObjectPath(pkg.leaf)) 有效，
    或磁盘 Content/<路径>.uasset/.umap 存在（Registry 未扫描到的兜底）。
  * Redirector 悬空判定 = load_object(重定向器路径) 返回 None（目标缺失时重定向解析为空）。
"""
import json
import os
import sys
import traceback

import unreal

ASSET_IN = os.environ.get("DSH_ASSET", "").strip()


def to_package(asset_in):
    """Content/AI/X 或 /Game/AI/X 或 /Game/AI/X.X 三种写法 → (包路径, 叶名)。"""
    p = asset_in.replace("\\", "/").strip()
    if p.startswith("Content/"):
        p = "/Game/" + p[len("Content/"):]
    if not p.startswith("/"):
        p = "/" + p
    p = p.rstrip("/")
    leaf = p.split("/")[-1]
    if "." in leaf:
        pkg = p.rsplit(".", 1)[0]
        leaf = leaf.split(".")[-1]
    else:
        pkg = p
    return pkg, leaf


def asset_valid(registry, pkg, leaf):
    """Registry 判定 + 磁盘兜底。"""
    try:
        data = registry.get_asset_by_object_path(unreal.SoftObjectPath(pkg + "." + leaf))
        if data.is_valid():
            return True
    except Exception:
        try:
            data = registry.get_asset_by_object_path(pkg + "." + leaf)
            if data.is_valid():
                return True
        except Exception:
            pass
    if pkg.startswith("/Game/"):
        base = os.path.join(unreal.Paths.project_dir(), "Content",
                            pkg[len("/Game/"):].lstrip("/"))
        return os.path.isfile(base + ".uasset") or os.path.isfile(base + ".umap")
    return False


def run():
    out_path = os.environ.get("DSH_DEPS_OUT", "").strip()
    if not out_path:
        try:
            out_path = os.path.join(unreal.Paths.project_dir(), "deps_report.json")
        except Exception:
            out_path = "/tmp/deps_report.json"
    report = {"asset": ASSET_IN, "package": "", "dependencies": [], "missing": [],
              "modules": [], "externals": [], "redirectors": [], "independent": None}

    try:
        pkg, leaf = to_package(ASSET_IN)
        report["package"] = pkg
        registry = unreal.AssetRegistryHelpers.get_asset_registry()
        registry.scan_paths_synchronous(["/Game"])

        if not asset_valid(registry, pkg, leaf):
            report["error"] = "资产不存在：" + ASSET_IN
        else:
            deps = registry.get_dependencies(pkg, unreal.AssetRegistryDependencyOptions(
                include_soft_package_references=True,
                include_hard_package_references=True,
                include_searchable_names=False,
                include_soft_management_references=False,
                include_hard_management_references=False))
            has = set()
            for d in deps:
                has.add(str(d))
            for d in sorted(has):
                dep_leaf = d.split("/")[-1]
                entry = {"path": d}
                if d.startswith("/Script/"):
                    report["modules"].append(entry)
                elif d.startswith("/Engine/"):
                    report["externals"].append(entry)
                else:
                    entry["exists"] = asset_valid(registry, d, dep_leaf)
                    report["dependencies"].append(entry)
                    if not entry["exists"]:
                        report["missing"].append(d)
            report["independent"] = len(report["missing"]) == 0

        # 工程内 Redirector 盘点（含悬空判定）
        try:
            redirectors = registry.get_assets_by_class(
                unreal.TopLevelAssetPath("/Script/CoreUObject", "ObjectRedirector"))
            for a in redirectors[:50]:
                rpkg = str(a.package_name)
                rleaf = rpkg.split("/")[-1]
                entry = {"path": rpkg, "destination": None, "dangling": True}
                try:
                    resolved = unreal.load_object(None, rpkg + "." + rleaf)
                    if resolved is not None:
                        entry["dangling"] = False
                        entry["destination"] = resolved.get_class().get_name()
                except Exception:
                    pass
                report["redirectors"].append(entry)
        except Exception as exc:
            report["redirectors_error"] = repr(exc)

        report["ok"] = report.get("error") is None
    except Exception:
        report["ok"] = False
        report["error"] = repr(exc)
        report["traceback"] = traceback.format_exc()

    try:
        with open(out_path, "w", encoding="utf-8") as fh:
            json.dump(report, fh, ensure_ascii=False, indent=2)
    except OSError as exc:
        report["write_error"] = repr(exc)

    if report.get("error"):
        unreal.log_warning("DEPS_RESULT error=%s" % report["error"])
    else:
        unreal.log("DEPS_RESULT asset=%s independent=%s deps=%d missing=%d modules=%d "
                   "externals=%d dangling_redirectors=%d out=%s" % (
                       pkg, report["independent"], len(report["dependencies"]),
                       len(report["missing"]), len(report["modules"]),
                       len(report["externals"]),
                       sum(1 for r in report["redirectors"] if r.get("dangling")), out_path))
    return 0 if report.get("error") is None else 1


if __name__ == "__main__":
    sys.exit(run())
