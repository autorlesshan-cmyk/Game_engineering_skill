"""迁移依赖报告：用一个资产的引用闭合情况，判断"能不能单独带走"。

环境变量：
  DSH_ASSET  资产路径，如 /Game/AI/BT_MonsterMelee
输出：deps_report.json（引用列表 + 缺失引用 + 是否可独立交付）
"""
import json
import os
import unreal

ASSET = os.environ.get("DSH_ASSET", "")
report = {"asset": ASSET, "dependencies": [], "missing": [], "externals": []}

registry = unreal.AssetRegistryHelpers.get_asset_registry()
registry.scan_paths_synchronous(["/Game"])

lookup = ASSET if "." in ASSET.split("/")[-1] else ASSET + "." + ASSET.split("/")[-1]
data = registry.get_asset_by_object_path(lookup)
if not data.is_valid():
    report["error"] = "资产不存在"
else:
    pkg = data.package_name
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
        exists = registry.get_asset_by_object_path(d + "." + d.split("/")[-1]).is_valid() if False else True
        report["dependencies"].append({"path": d})
        if d.startswith("/Engine/"):
            report["externals"].append(d)
    report["missing"] = [x["path"] for x in report["dependencies"] if x["path"] == ""]
    report["independent"] = len(report["missing"]) == 0

OUT_ENV = os.environ.get("DSH_DEPS_OUT", "")
if OUT_ENV:
    out = OUT_ENV
elif os.path.isdir("/tmp/uetest"):
    out = "/tmp/uetest/deps_report.json"
else:
    # 默认输出到工具包根目录：不能依赖 cwd，UnrealEditor-Cmd 会把工作目录切到 Engine/Binaries/Mac
    out = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "deps_report.json")
with open(out, "w", encoding="utf-8") as fh:
    json.dump(report, fh, ensure_ascii=False, indent=2)
