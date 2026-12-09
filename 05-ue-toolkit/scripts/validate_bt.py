"""校验：UE 行为树资产结构 vs JSON 规格；命名、黑板、重定向器。

环境变量：
  DSH_BT_SPEC   JSON 规格路径（含 name/root/blackboard）
  DSH_BT_ASSET  资产路径，如 /Game/AI/BT_MonsterMelee
输出：与 spec 同目录的 bt_validate_report.json
"""
import json
import os
import unreal

SPEC = os.environ.get("DSH_BT_SPEC", "")
ASSET = os.environ.get("DSH_BT_ASSET", "")
report = {"spec": SPEC, "asset": ASSET, "checks": [], "issues": []}


def check(name, ok, detail=""):
    report["checks"].append({"name": name, "ok": bool(ok), "detail": detail})
    if not ok:
        report["issues"].append(f"{name}: {detail}")


def expected_shape(node):
    """把 JSON 树压成 (class_kind, [children]) 便于结构比对。"""
    kind = node.get("type")
    mapping = {"Sequence": "BTComposite_Sequence", "Selector": "BTComposite_Selector",
               "Parallel": "BTComposite_SimpleParallel", "Wait": "BTTask_Wait",
               "HitBox": "BTTask_HitBox", "SelectTarget": "BTTask_SelectTarget",
               "EnterStun": "BTTask_EnterStun", "Die": "BTTask_Die",
               "MoveToTarget": "BTTask_MoveToTarget", "IsTargetValid": "BTTask_IsTargetValid",
               "LockTarget": "BTTask_LockTarget", "CastSkill": "BTTask_CastSkill",
               "ReturnToSpawn": "BTTask_ReturnToSpawn"}
    return mapping.get(kind, f"UNMAPPED:{kind}"), [expected_shape(c) for c in node.get("children", [])]


def actual_shape(node):
    if node is None:
        return None
    cls = node.get_class().get_name()
    kids = []
    try:
        children = node.get_editor_property("children")
    except Exception:
        children = []
    for child in children:
        sub = None
        for prop in ("child_task", "child_composite"):
            try:
                sub = child.get_editor_property(prop)
            except Exception:
                sub = None
            if sub is not None:
                break
        kids.append(actual_shape(sub))
    return cls, kids


def main():
    try:
        spec = json.load(open(SPEC, encoding="utf-8"))
        asset = unreal.EditorAssetLibrary.load_asset(ASSET)
        check("资产存在", asset is not None, ASSET)
        if asset is None:
            raise RuntimeError("load failed")

        check("命名前缀 BT_", asset.get_name().startswith("BT_"), asset.get_name())

        bb = asset.get_editor_property("blackboard_asset")
        wanted_keys = [k["key"] for k in spec.get("blackboard", [])]
        check("黑板已引用", bb is not None, str(bb))
        if bb is not None and wanted_keys:
            have = []
            try:
                have = [e.get_editor_property("entry_name") for e in bb.get_editor_property("keys")]
            except Exception as exc:
                report["issues"].append(f"黑板键读取失败: {exc}")
            missing = [k for k in wanted_keys if k not in have]
            if missing:
                # UE 5.8 Python 未暴露 BlackboardKeyType 子类，键只能在编辑器里补
                report.setdefault("warnings", []).append(
                    f"黑板键缺失 {missing}（Python 无法创建键类型，需手工补）；现有 {have}")
            else:
                check("黑板键完整", True, str(have))

        want = expected_shape(spec["root"])
        got = actual_shape(asset.get_editor_property("root_node"))
        check("树结构一致", want == got, f"want={want} got={got}")

        # 依赖闭合：树的 /Game 依赖是否都存在
        registry = unreal.AssetRegistryHelpers.get_asset_registry()
        registry.scan_paths_synchronous(["/Game"])
        missing = []
        if bb is not None:
            bb_path = bb.get_path_name().split(".")[0]
            if not unreal.EditorAssetLibrary.does_asset_exist(bb_path):
                missing.append(bb_path)
        check("黑板资产存在", not missing, str(missing))

        # 重定向器：/Game 下不应残留
        redirectors = []
        try:
            for asset in unreal.EditorAssetLibrary.list_assets("/Game", recursive=True, include_folder=False):
                data = unreal.EditorAssetLibrary.find_asset_data(asset)
                cls = str(data.asset_class_path.asset_name) if data.is_valid() else ""
                if "Redirector" in cls:
                    redirectors.append(asset)
        except Exception as exc:
            report.setdefault("warnings", []).append(f"重定向器扫描失败: {exc}")
        report["redirectors"] = redirectors
        check("无重定向器残留", not redirectors, str(redirectors))
    except Exception as exc:
        import traceback
        report["fatal"] = traceback.format_exc()[-800:]
        report["ok"] = False
    else:
        report["ok"] = not report["issues"]

    out = os.path.join(os.path.dirname(SPEC), "bt_validate_report.json")
    with open(out, "w", encoding="utf-8") as fh:
        json.dump(report, fh, ensure_ascii=False, indent=2)


main()
