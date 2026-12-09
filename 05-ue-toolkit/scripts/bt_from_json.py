"""JSON 树 → UE 行为树资产（无需 C++/Xcode）。

运行：
  UnrealEditor-Cmd <Project>.uproject -run=pythonscript -script="<path>/bt_from_json.py" -nullrhi -unattended -nosplash -stdout

输入：环境变量 DSH_BT_JSON 指向树 JSON；DSH_BT_PATH 为资产路径（默认 /Game/AI）。
输出：资产 + 同目录同名 .report.json（记录生成了什么、哪些节点/装饰器不支持）。

支持的 JSON 扩展（v1.4.0）：
  - 复合节点 `Parallel` → BTComposite_SimpleParallel（SimpleParallel 必须是 2 个子节点：
    主任务 + 背景子树，顺序固定）。
  - 节点级装饰器：`"decorators": [{"type": "Repeater", "args": {"NumLoops": 3}}]`。
    UE 的装饰器不是子节点，挂在“父组合节点到该子节点的连线”上（FBTCompositeChild::Decorators）；
    根节点的装饰器写在 UBehaviorTree::RootDecorators。实测可脚本化并持久化。
  - `Inverter` 在 UE 5.8 没有对应类（无 UBTDecorator_Inverter），生成器如实记入 unsupported。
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
    # v1.4.0：巡逻（C++ 新增）
    "Patrol": {"class": "/Script/UETasks.BTTask_Patrol",
               "int_props": {"PointCount": "point_count"},
               "props": {"Radius": "radius", "ArriveDistance": "arrive_distance",
                         "WaitSeconds": "wait_seconds", "MoveSpeed": "move_speed"}},
}

# 原生复合节点。Parallel 是 BTComposite_SimpleParallel：固定 2 个子节点（主任务 + 背景子树）。
NATIVE_COMPOSITES = {
    "Sequence": unreal.BTComposite_Sequence,
    "Selector": unreal.BTComposite_Selector,
    "Parallel": unreal.BTComposite_SimpleParallel,
}

# 装饰器映射：JSON type → UE 类 + 参数映射。
# 注意：UE 装饰器不是子节点，挂在父组合节点的 FBTCompositeChild 上（根节点例外）。
DECORATORS = {
    # Unity 的 Repeater → UE 的 Loop 装饰器。NumLoops 在 5.8 是 FValueOrBBKey_Int32 结构体，
    # 直接传 int 会报 “Cannot nativize 'int' as 'NumLoops'”，必须 import_text。
    "Repeater": {"class": "/Script/AIModule.BTDecorator_Loop",
                 "loops_args": ("NumLoops", "times"),
                 "default_loops": 3},
}

# 引擎里没有原生类的装饰器：如实记录“生成器不支持”，不静默跳过。
UNSUPPORTED_DECORATORS = {
    "Inverter": ("UE 5.8 没有 UBTDecorator_Inverter：AIModule 的 19 个原生装饰器里没有它，"
                 "Python 绑定与 load_class('/Script/AIModule.BTDecorator_Inverter') 都拿不到；"
                 "UE 的装饰器是“进入节点前的条件闸门”，不反转子节点返回值，"
                 "唯一的 NOT 是装饰器逻辑运算 FBTDecoratorLogic::Not（Python 里 Operation/Number "
                 "是 protected 写不了，且只反转条件）。因此生成器不支持 Inverter；"
                 "要等价语义只能自定义 C++/Blueprint 任务。"),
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
        for arg_key, prop in spec.get("int_props", {}).items():
            if arg_key in args:
                try:
                    task.set_editor_property(prop, int(args[arg_key]))
                except Exception as exc:
                    report.setdefault("warnings", []).append(f"{kind}.{prop} 写入失败：{exc}")
        for arg_key, prop in spec.get("props", {}).items():
            if arg_key in args:
                try:
                    task.set_editor_property(prop, float(args[arg_key]))
                except Exception:
                    pass
        # 回读参数，证明 JSON 参数真的落到节点上（FName/类引用/整数最容易被吞）
        applied = {}
        readback_props = (list(spec.get("class_props", {}).values()) + list(spec.get("str_props", {}).values())
                          + list(spec.get("int_props", {}).values()) + list(spec.get("props", {}).values()))
        for prop in readback_props:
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


def make_decorator(spec, bt):
    """按 JSON 规格创建一个装饰器对象；不支持的类型返回 (None, None) 并写报告。"""
    kind = spec.get("type")
    if kind in UNSUPPORTED_DECORATORS:
        report["unsupported"].append({"node": kind, "kind": "decorator",
                                      "reason": UNSUPPORTED_DECORATORS[kind]})
        return None, None
    entry = DECORATORS.get(kind)
    if entry is None:
        report["unsupported"].append({"node": kind, "kind": "decorator", "reason": "无装饰器映射"})
        return None, None
    cls = unreal.load_class(None, entry["class"])
    if cls is None:
        report["unsupported"].append({"node": kind, "kind": "decorator",
                                      "reason": f"类加载失败：{entry['class']}"})
        return None, None

    dec = unreal.new_object(cls, outer=bt)
    args = spec.get("args", {})
    info = {"type": kind, "ue": cls.get_name(), "props": {}}

    # Repeater → Loop：NumLoops 是 FValueOrBBKey_Int32
    loops = None
    for arg_name in entry.get("loops_args", ()):
        if arg_name in args:
            loops = int(args[arg_name])
            break
    if loops is None:
        loops = entry.get("default_loops", 3)
    try:
        value = unreal.ValueOrBBKey_Int32()
        value.import_text(f"(DefaultValue={loops})")
        dec.set_editor_property("num_loops", value)
        info["props"]["num_loops"] = dec.get_editor_property("num_loops").export_text()
    except Exception as exc:
        info["props"]["num_loops"] = f"<写入失败：{exc}>"
        report.setdefault("warnings", []).append(f"Repeater.NumLoops 写入失败：{exc}")
    return dec, info


def apply_decorators(node, bt, child_struct=None, is_root=False):
    """把 JSON 里的 decorators 挂到节点上。

    非根节点：挂在父组合节点的 FBTCompositeChild::Decorators 上（UE 没有“装饰器子节点”这种东西）；
    根节点：写在 UBehaviorTree::RootDecorators 上。
    """
    specs = node.get("decorators") or []
    if not specs:
        return []
    applied = []
    if is_root:
        arr = bt.get_editor_property("root_decorators")
    else:
        arr = child_struct.get_editor_property("decorators")
    for spec in specs:
        dec, info = make_decorator(spec, bt)
        if dec is not None:
            arr.append(dec)
            applied.append(info)
    if is_root:
        bt.set_editor_property("root_decorators", arr)
    else:
        child_struct.set_editor_property("decorators", arr)
    report.setdefault("decorators_applied", []).append(
        {"node": node.get("type"), "is_root": is_root, "applied": applied})
    return applied


def attach_child(parent_node, child_struct):
    arr = parent_node.get_editor_property("children")
    arr.append(child_struct)
    parent_node.set_editor_property("children", arr)


def build(node, bt, parent_node, depth=0):
    kind = node.get("type")
    if kind in NATIVE_COMPOSITES:
        cls = NATIVE_COMPOSITES[kind]
        comp = unreal.new_object(cls, outer=bt)

        if kind == "Parallel":
            kids = node.get("children", [])
            if len(kids) != 2:
                report.setdefault("warnings", []).append(
                    f"Parallel(BTComposite_SimpleParallel) 需要且只接受 2 个子节点"
                    f"（主任务 + 背景子树），JSON 里是 {len(kids)} 个")
            elif kids[1].get("type") not in NATIVE_COMPOSITES:
                report.setdefault("warnings", []).append(
                    "Parallel 的第二个子节点在 UE 里必须是完整子树（组合节点），当前不是")

        # 装饰器要先写到“父节点的子节点连线”上，再挂到父节点
        if depth == 0:
            bt.set_editor_property("root_node", comp)
            apply_decorators(node, bt, is_root=True)
        else:
            child = unreal.BTCompositeChild()
            child.set_editor_property("child_composite", comp)
            apply_decorators(node, bt, child_struct=child, is_root=False)
            if parent_node is not None:
                attach_child(parent_node, child)

        for sub in node.get("children", []):
            build(sub, bt, comp, depth + 1)
        report["created"].append({"depth": depth, "node": kind, "ue": cls.__name__})
        return comp

    task, ue_name = make_task(kind, node.get("args", {}), bt)
    if task is None:
        report["unsupported"].append({"node": kind, "reason": "无原生任务；需自定义 Blueprint 任务"})
        return None
    if parent_node is not None:
        child = unreal.BTCompositeChild()
        child.set_editor_property("child_task", task)
        apply_decorators(node, bt, child_struct=child, is_root=False)
        attach_child(parent_node, child)
    report["created"].append({"depth": depth, "node": kind, "ue": ue_name})
    return task


def read_decorators(arr):
    out = []
    for dec in arr:
        entry = {"class": dec.get_class().get_name()}
        try:
            entry["num_loops"] = dec.get_editor_property("num_loops").export_text()
        except Exception:
            pass
        out.append(entry)
    return out


def dump_tree(bt, limit=400):
    root = bt.get_editor_property("root_node")
    if root is None:
        return {"error": "root_node 为空"}
    try:
        root_decorators = read_decorators(bt.get_editor_property("root_decorators"))
    except Exception:
        root_decorators = []

    lines = []

    def walk(node, decorators, depth):
        if node is None or len(lines) > limit:
            return
        lines.append({"depth": depth, "class": node.get_class().get_name(),
                      "name": node.get_name(), "decorators": decorators})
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
            try:
                dec = read_decorators(child.get_editor_property("decorators"))
            except Exception:
                dec = []
            walk(sub, dec, depth + 1)

    walk(root, root_decorators, 0)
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
            bt.set_editor_property("root_decorators", [])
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
