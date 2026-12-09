"""JSON 树 → UE 行为树资产（无需 C++/Xcode）。

运行：
  UnrealEditor-Cmd <Project>.uproject -run=pythonscript -script="<path>/bt_from_json.py" -nullrhi -unattended -nosplash -stdout

输入：环境变量 DSH_BT_JSON 指向树 JSON；DSH_BT_PATH 为资产路径（默认 /Game/AI）。
输出：资产 + 同目录同名 .report.json（记录生成了什么、哪些节点不支持）。
"""
import json
import os
import unreal

JSON_PATH = os.environ.get("DSH_BT_JSON", "")
ASSET_DIR = os.environ.get("DSH_BT_PATH", "/Game/AI")

report = {"json": JSON_PATH, "asset_dir": ASSET_DIR, "created": [], "unsupported": [], "errors": []}


def load_tree():
    if not JSON_PATH or not os.path.isfile(JSON_PATH):
        raise RuntimeError(f"DSH_BT_JSON 无效：{JSON_PATH}")
    with open(JSON_PATH, encoding="utf-8") as fh:
        return json.load(fh)


def make_blackboard(name, keys):
    bb_path = f"{ASSET_DIR}/{name}_BB"
    if unreal.EditorAssetLibrary.does_asset_exist(bb_path):
        bb = unreal.EditorAssetLibrary.load_asset(bb_path)
    else:
        bb = unreal.AssetToolsHelpers.get_asset_tools().create_asset(f"{name}_BB", ASSET_DIR, unreal.BlackboardData, None)

    type_map = {"Object": "BlackboardKeyType_Object", "Float": "BlackboardKeyType_Float",
                "Vector": "BlackboardKeyType_Vector", "Bool": "BlackboardKeyType_Bool",
                "Int": "BlackboardKeyType_Int", "String": "BlackboardKeyType_String",
                "Name": "BlackboardKeyType_Name", "Class": "BlackboardKeyType_Class",
                "Rotator": "BlackboardKeyType_Rotator", "Enum": "BlackboardKeyType_Enum"}
    bb.modify()          # 让属性变更进入事务/脏标记
    arr = bb.get_editor_property("keys")
    have = [str(k.get_editor_property("entry_name")) for k in arr]
    added = []
    for spec_key in keys:
        key_name = spec_key.get("key")
        if key_name in have:
            continue
        cls_name = type_map.get(spec_key.get("type", "Float"), "BlackboardKeyType_Float")
        cls = unreal.load_class(None, f"/Script/AIModule.{cls_name}")
        entry = unreal.BlackboardEntry()
        entry.set_editor_property("entry_name", key_name)
        if cls:
            entry.set_editor_property("key_type", unreal.new_object(cls, outer=bb))
        arr.append(entry)
        added.append(key_name)
    bb.set_editor_property("keys", arr)
    try:
        bb.post_edit_change()
    except Exception:
        pass
    report["blackboard_keys_added"] = added
    unreal.EditorAssetLibrary.save_loaded_asset(bb)
    return bb, "created"


CUSTOM_TASKS = {
    "HitBox": {"class": "/Script/UETasks.BTTask_HitBox",
               "props": {"radius": "radius", "forwardOffset": "forward_offset", "damage": "damage"},
               "class_props": {"targetClass": "target_class"}},
    "SelectTarget": {"class": "/Script/UETasks.BTTask_SelectTarget",
                     "props": {"radius": "radius"}, "str_props": {"targetKey": "target_key"},
                     "class_props": {"targetClass": "target_class"}},
    "EnterStun": {"class": "/Script/UETasks.BTTask_EnterStun", "props": {"seconds": "seconds"}},
    "Die": {"class": "/Script/UETasks.BTTask_Die"},
    # 战斗全链路（v1.3.0 新增 5 个），FName 走 str_props，TSubclassOf 走 class_props
    "MoveToTarget": {"class": "/Script/UETasks.BTTask_MoveToTarget",
                     "props": {"stopDistance": "stop_distance", "moveSpeed": "move_speed"},
                     "str_props": {"targetKey": "target_key"}},
    "IsTargetValid": {"class": "/Script/UETasks.BTTask_IsTargetValid",
                      "str_props": {"targetKey": "target_key"},
                      "class_props": {"targetClass": "target_class"}},
    "LockTarget": {"class": "/Script/UETasks.BTTask_LockTarget",
                   "str_props": {"targetKey": "target_key", "lockKey": "lock_key"}},
    "CastSkill": {"class": "/Script/UETasks.BTTask_CastSkill",
                  "props": {"duration": "duration", "cooldown": "cooldown",
                            "hitRadius": "hit_radius", "damage": "damage"},
                  "str_props": {"skillId": "skill_id"},
                  "class_props": {"targetClass": "target_class"}},
    "ReturnToSpawn": {"class": "/Script/UETasks.BTTask_ReturnToSpawn",
                      "props": {"arriveDistance": "arrive_distance", "moveSpeed": "move_speed"}},
}


def make_task(kind, args, bt):
    if kind in CUSTOM_TASKS:
        spec = CUSTOM_TASKS[kind]
        cls = unreal.load_class(None, spec["class"])
        if cls is None:
            return None, None
        task = unreal.new_object(cls, outer=bt)
        for arg_key, prop in spec.get("class_props", {}).items():
            if arg_key in args:
                cls_ref = unreal.load_class(None, args[arg_key])
                if cls_ref:
                    task.set_editor_property(prop, cls_ref)
        for arg_key, prop in spec.get("str_props", {}).items():
            if arg_key in args:
                value = str(args[arg_key])
                # FName 属性要传 unreal.Name；直接传 str 会 nativize 失败（且被 try 吞掉）
                written = False
                try:
                    task.set_editor_property(prop, unreal.Name(value))
                    written = True
                except Exception:
                    try:
                        task.set_editor_property(prop, value)
                        written = True
                    except Exception:
                        pass
                if not written:
                    report.setdefault("warnings", []).append(f"{kind}.{prop} 写入失败：{value!r}")
        for arg_key, prop in spec.get("props", {}).items():
            if arg_key in args:
                try:
                    task.set_editor_property(prop, float(args[arg_key]))
                except Exception:
                    pass
        # 回读参数，证明 JSON 参数真的落到节点上（FName/类引用最容易静默失败）
        applied = {}
        for prop in list(spec.get("class_props", {}).values()) + list(spec.get("str_props", {}).values()) + list(spec.get("props", {}).values()):
            try:
                applied[prop] = str(task.get_editor_property(prop))
            except Exception:
                applied[prop] = "<读取失败>"
        report.setdefault("props_applied", []).append({"node": kind, "values": applied})
        return task, cls.get_name()
    if kind == "Wait":
        task = unreal.new_object(unreal.BTTask_Wait, outer=bt)
        seconds = float(args.get("seconds", 1.0))
        w = unreal.ValueOrBBKey_Float()
        w.import_text(f"(DefaultValue={seconds})")
        task.set_editor_property("wait_time", w)
        return task, "BTTask_Wait"
    return None, None


def build(node, bt, parent_children, depth=0):
    kind = node.get("type")
    if kind in ("Sequence", "Selector", "Parallel"):
        cls = {"Sequence": unreal.BTComposite_Sequence,
               "Selector": unreal.BTComposite_Selector,
               "Parallel": unreal.BTComposite_SimpleParallel}[kind]
        comp = unreal.new_object(cls, outer=bt)
        for child in node.get("children", []):
            build(child, bt, comp, depth + 1)
        if depth == 0:
            bt.set_editor_property("root_node", comp)
        elif parent_children is not None:
            child = unreal.BTCompositeChild()
            child.set_editor_property("child_composite", comp)
            arr = parent_children.get_editor_property("children")
            arr.append(child)
            parent_children.set_editor_property("children", arr)
        report["created"].append({"depth": depth, "node": kind, "ue": cls.__name__})
        return comp

    task, ue_name = make_task(kind, node.get("args", {}), bt)
    if task is None:
        report["unsupported"].append({"node": kind, "reason": "无原生任务；需自定义 Blueprint 任务"})
        return None
    if parent_children is not None:
        child = unreal.BTCompositeChild()
        child.set_editor_property("child_task", task)
        arr = parent_children.get_editor_property("children")
        arr.append(child)
        parent_children.set_editor_property("children", arr)
    report["created"].append({"depth": depth, "node": kind, "ue": ue_name})
    return task


def dump_tree(bt, limit=200):
    root = bt.get_editor_property("root_node")
    if root is None:
        return {"error": "root_node 为空"}
    lines = []
    def walk(node, depth):
        if node is None or len(lines) > limit:
            return
        lines.append({"depth": depth, "class": node.get_class().get_name(), "name": node.get_name()})
        try:
            children = node.get_editor_property("children")
        except Exception:
            return
        for child in children:
            sub = None
            for prop in ("child_task", "child_composite"):
                try:
                    sub = child.get_editor_property(prop)
                except Exception:
                    sub = None
                if sub is not None:
                    break
            walk(sub, depth + 1)
    walk(root, 0)
    return lines


def main():
    try:
        tree = load_tree()
        name = tree.get("name", "BT_Generated")
        bb, bb_state = make_blackboard(name, tree.get("blackboard", []))
        report["blackboard"] = {"path": bb.get_path_name(), "state": bb_state}

        existing = f"{ASSET_DIR}/{name}"
        if unreal.EditorAssetLibrary.does_asset_exist(existing):
            bt = unreal.EditorAssetLibrary.load_asset(existing)
            bt.set_editor_property("root_node", None)   # 重建前清空根
            report["reused"] = True
        else:
            bt = unreal.AssetToolsHelpers.get_asset_tools().create_asset(name, ASSET_DIR, unreal.BehaviorTree, None)
            report["reused"] = False
        bt.set_editor_property("blackboard_asset", bb)
        build(tree["root"], bt, None)
        unreal.EditorAssetLibrary.save_loaded_asset(bt)
        report["asset"] = bt.get_path_name()
        report["dump"] = dump_tree(bt)
        report["ok"] = True
    except Exception as exc:
        import traceback
        report["ok"] = False
        report["errors"].append(traceback.format_exc()[-1000:])

    out = os.path.join(os.path.dirname(JSON_PATH), "bt_build_report.json")
    with open(out, "w", encoding="utf-8") as fh:
        json.dump(report, fh, ensure_ascii=False, indent=2)


main()
