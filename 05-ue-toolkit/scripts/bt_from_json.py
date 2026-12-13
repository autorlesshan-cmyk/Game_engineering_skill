"""JSON 树 → UE 行为树资产（无需 C++/Xcode）。

运行：
  UnrealEditor-Cmd <Project>.uproject -run=pythonscript -script="<path>/bt_from_json.py" -nullrhi -unattended -nosplash -stdout

输入：环境变量 DSH_BT_JSON 指向树 JSON；DSH_BT_PATH 为资产路径（默认 /Game/AI）。
输出：资产 + 同目录同名 .report.json（记录生成了什么、哪些节点/装饰器不支持）。

支持的 JSON 扩展（v1.5.0）：
  - 复合节点：原生 Sequence / Selector / Parallel（BTComposite_SimpleParallel，固定 2 子节点），
    以及 UETasks 自定义的 ReactiveSelector（/Script/UETasks.BTComposite_ReactiveSelector，
    每帧重评、可抢占）和 Invert（/Script/UETasks.BTComposite_Invert，反转单子节点返回值）。
  - 节点级装饰器：`"decorators": [{"type": "Repeater", "args": {"NumLoops": 3}}]`，
    以及 v1.5.0 的 Guard（/Script/UETasks.BTDecorator_Guard）。
    UE 的装饰器不是子节点，挂在“父组合节点到该子节点的连线”上（FBTCompositeChild::Decorators）；
    根节点的装饰器写在 UBehaviorTree::RootDecorators。实测可脚本化并持久化。
  - 参数类型分组（v1.5.0）：`props`（float）/`int_props`/`bool_props`/`str_props`（FName）/
    `class_props`（TSubclassOf）/`enum_props`（UENUM）/`array_str_props`（TArray<FString>）/
    `array_float_props`（TArray<float>）。枚举值用 C++/UENUM 里的成员名（如 "Int"、"Both"），
    生成器按 UE Python 的 UPPER_SNAKE 规则转成 unreal.<Enum>.INT。
  - 生成报告 `props_applied` 会对每个写入的参数做 get_editor_property 回读（数组参数也回读），
    避免“参数没写进去但树看起来正常”。
  - v1.6.0 CastSkill 增加 animEnd 动画覆盖参数：`animClipName`（FName）/`animLength`（float）/
    `animEnd`（float，0~1）/`retractDuration`（float，收招时长）。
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


def _keys_via_property(bb):
    """返回 (属性名, 数组)；5.9 上可能全部失败，交由 C++ 工具兜底。"""
    for name in ("keys", "Keys", "blackboard_keys", "BlackboardKeys"):
        try:
            arr = bb.get_editor_property(name)
            if arr is not None:
                return name, arr
        except Exception:
            continue
    return None, None


def make_blackboard(name, keys):
    bb_path = f"{ASSET_DIR}/{name}_BB"
    if unreal.EditorAssetLibrary.does_asset_exist(bb_path):
        bb = unreal.EditorAssetLibrary.load_asset(bb_path)
    else:
        bb = unreal.AssetToolsHelpers.get_asset_tools().create_asset(
            f"{name}_BB", ASSET_DIR, unreal.BlackboardData, None)

    type_map = {"Object": "BlackboardKeyType_Object", "Float": "BlackboardKeyType_Float",
                "Vector": "BlackboardKeyType_Vector", "Bool": "BlackboardKeyType_Bool",
                "Int": "BlackboardKeyType_Int", "String": "BlackboardKeyType_String",
                "Name": "BlackboardKeyType_Name", "Class": "BlackboardKeyType_Class",
                "Rotator": "BlackboardKeyType_Rotator", "Enum": "BlackboardKeyType_Enum"}
    bb.modify()
    prop_name, arr = _keys_via_property(bb)
    added = []

    if arr is not None:
        # 5.4~5.8 路径：直接写反射属性
        have = [str(k.get_editor_property("entry_name")) for k in arr]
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
        bb.set_editor_property(prop_name, arr)
    else:
        # 5.9+ 路径：反射属性拿不到，走 C++ 工具（UETasksEditor 模块）直接写 UBlackboardData::Keys
        tool = getattr(unreal, "UTBtEditorTools", None)
        if tool is None:
            raise RuntimeError(
                "本引擎上拿不到 BlackboardData.keys 属性，且工程里没有 UTBtEditorTools。"
                "请确认 UETasksEditor 模块已编译（含 Source/UETasksEditor/Private/UTBtEditorTools.cpp）。")
        have = [str(n) for n in tool.get_blackboard_key_names(bb)]
        for spec_key in keys:
            key_name = spec_key.get("key")
            if key_name in have:
                continue
            type_name = spec_key.get("type", "Float")
            ok = tool.add_blackboard_key(bb, unreal.Name(key_name), unreal.Name(type_name))
            if ok:
                added.append(key_name)
            else:
                report["unsupported"].append("黑板键 %s (type=%s)" % (key_name, type_name))
        have = [str(n) for n in tool.get_blackboard_key_names(bb)]
        report["blackboard_keys_via_cpp"] = have
        if not have:
            raise RuntimeError("C++ 工具写黑板键失败：%s" % have)

    try:
        bb.post_edit_change()
    except Exception:
        pass
    report["blackboard_keys_added"] = added
    unreal.EditorAssetLibrary.save_loaded_asset(bb)
    return bb, "created"


# ---------------------------------------------------------------------------
# 参数写入（float/int/bool/FName/TSubclassOf/UENUM/TArray），任务和装饰器共用
# ---------------------------------------------------------------------------

def enum_member_name(value):
    """把 UENUM 成员名转成 UE Python 的 UPPER_SNAKE：BlackboardKey -> BLACKBOARD_KEY。

    已经是 UPPER_SNAKE 的原样返回；同时接受 unreal 枚举成员名（如 "BOTH"）。
    """
    text = str(value).strip()
    if not text:
        return text
    if text.isupper():
        return text
    out = []
    for index, ch in enumerate(text):
        if ch.isupper() and index > 0 and (text[index - 1].islower() or text[index - 1].isdigit()):
            out.append("_")
        out.append(ch.upper())
    return "".join(out)


def _warn(warnings, message):
    warnings.append(message)


def apply_enum_prop(obj, prop, enum_type_name, raw_value, warnings, kind):
    """按 UENUM 类型写枚举属性；enum_type_name 是 UE Python 名（如 UTBlackboardValueType）。"""
    enum_type = getattr(unreal, enum_type_name, None)
    if enum_type is None:
        _warn(warnings, f"{kind}.{prop} 枚举类型不存在：unreal.{enum_type_name}")
        return
    member_name = enum_member_name(raw_value)
    member = getattr(enum_type, member_name, None)
    if member is None:
        _warn(warnings, f"{kind}.{prop} 枚举成员不存在：unreal.{enum_type_name}.{member_name}（原始值 {raw_value!r}）")
        return
    try:
        obj.set_editor_property(prop, member)
    except Exception as exc:
        _warn(warnings, f"{kind}.{prop} 写入失败：{exc}")


def apply_array_prop(obj, prop, values, warnings, kind, element):
    """写 TArray 参数。优先直接传 Python list；失败时记录 warning 并尽量回退。"""
    values = list(values or [])
    if element == "str":
        values = [str(v) for v in values]
    elif element == "float":
        try:
            values = [float(v) for v in values]
        except (TypeError, ValueError) as exc:
            _warn(warnings, f"{kind}.{prop} 数组元素不是数字：{exc}")
            return
    try:
        obj.set_editor_property(prop, values)
        return
    except Exception as exc:
        first_error = exc
    # 回退：少数 UE 版本要求 unreal.Array 包装
    try:
        array_factory = getattr(unreal, "Array")
        wrapped = array_factory(values)
        obj.set_editor_property(prop, wrapped)
        return
    except Exception:
        pass
    _warn(warnings, f"{kind}.{prop} 数组写入失败：{first_error}")


def apply_str_prop(obj, prop, value, warnings, kind):
    """FName / FString 属性。FName 要传 unreal.Name；直接传 str 会静默失败/报错。"""
    text = str(value)
    try:
        obj.set_editor_property(prop, unreal.Name(text))
        return
    except Exception:
        pass
    try:
        obj.set_editor_property(prop, text)
        return
    except Exception as exc:
        _warn(warnings, f"{kind}.{prop} 写入失败：{text!r} ({exc})")


def apply_soft_prop(obj, prop, value, warnings, kind):
    """TSoftObjectPtr 属性：接受资产路径字符串（如 /Game/Archer/AS_Combo_02.AS_Combo_02）。"""
    text = str(value or "")
    if not text:
        return
    # TSoftObjectPtr 在 UE Python 里必须传“已加载的 UObject”，传 SoftObjectPath 会报
    # Cannot nativize 'SoftObjectPath' as '<Class>'；软引用语义由 set_editor_property 自动完成。
    candidates = []
    loaded = unreal.load_asset(text)
    if loaded is not None:
        candidates.append(loaded)
    try:
        candidates.append(unreal.SoftObjectPath(text))
    except Exception:
        pass
    for candidate in candidates:
        try:
            obj.set_editor_property(prop, candidate)
            return
        except Exception as exc:
            last_error = exc
    _warn(warnings, f"{kind}.{prop} 软引用写入失败：{text!r} ({locals().get('last_error', '无可用对象')})")


def apply_property_groups(obj, spec, args, kind):
    """按 CUSTOM_TASKS / DECORATORS 规格里的分组把 JSON args 写进 UE 对象，返回 warning 列表。"""
    warnings = []

    for arg_key, prop in spec.get("class_props", {}).items():
        if arg_key not in args:
            continue
        cls_ref = unreal.load_class(None, str(args[arg_key]))
        if cls_ref is None:
            _warn(warnings, f"{kind}.{prop} 类加载失败：{args[arg_key]}")
            continue
        try:
            obj.set_editor_property(prop, cls_ref)
        except Exception as exc:
            _warn(warnings, f"{kind}.{prop} 写入失败：{exc}")

    for arg_key, prop in spec.get("str_props", {}).items():
        if arg_key in args:
            apply_str_prop(obj, prop, args[arg_key], warnings, kind)

    for arg_key, prop in spec.get("int_props", {}).items():
        if arg_key not in args:
            continue
        try:
            obj.set_editor_property(prop, int(args[arg_key]))
        except Exception as exc:
            _warn(warnings, f"{kind}.{prop} 写入失败：{exc}")

    for arg_key, prop in spec.get("bool_props", {}).items():
        if arg_key not in args:
            continue
        try:
            obj.set_editor_property(prop, bool(args[arg_key]))
        except Exception as exc:
            _warn(warnings, f"{kind}.{prop} 写入失败：{exc}")

    for arg_key, prop in spec.get("props", {}).items():
        if arg_key not in args:
            continue
        try:
            obj.set_editor_property(prop, float(args[arg_key]))
        except Exception as exc:
            _warn(warnings, f"{kind}.{prop} 写入失败：{exc}")

    for arg_key, enum_spec in spec.get("enum_props", {}).items():
        if arg_key not in args:
            continue
        prop, enum_type_name = enum_spec
        apply_enum_prop(obj, prop, enum_type_name, args[arg_key], warnings, kind)

    for arg_key, prop in spec.get("soft_props", {}).items():
        if arg_key in args:
            apply_soft_prop(obj, prop, args[arg_key], warnings, kind)

    for arg_key, prop in spec.get("array_str_props", {}).items():
        if arg_key in args:
            apply_array_prop(obj, prop, args[arg_key], warnings, kind, "str")

    for arg_key, prop in spec.get("array_float_props", {}).items():
        if arg_key in args:
            apply_array_prop(obj, prop, args[arg_key], warnings, kind, "float")

    return warnings


def readback_props(obj, spec):
    """回读参数，证明 JSON 参数真的落到节点上（数组/枚举/FName/类引用最容易被吞）。"""
    props = []

    def extend(group):
        props.extend(list(spec.get(group, {}).values()))

    for group in ("class_props", "str_props", "int_props", "bool_props", "props",
                  "soft_props", "array_str_props", "array_float_props"):
        extend(group)
    props.extend(spec.get("enum_props", {}).values())
    props = [item[0] if isinstance(item, tuple) else item for item in props]

    applied = {}
    for prop in props:
        try:
            applied[prop] = str(obj.get_editor_property(prop))
        except Exception:
            applied[prop] = "<读取失败>"
    return applied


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
                            "hitRadius": "hit_radius", "damage": "damage",
                            # v1.6.0：animEnd 动画覆盖（AnimLength<=0 时 C++ 按 Duration/AnimEnd 反推）
                            "animLength": "anim_length", "animEnd": "anim_end",
                            "retractDuration": "retract_duration"},
                  "str_props": {"skillId": "skill_id", "animClipName": "anim_clip_name"},
                  # v1.9.0：真实动画软引用（配置后时钟走 real，AnimLength 取剪辑真实长度）
                  "soft_props": {"animSequence": "anim_sequence", "idleSequence": "idle_sequence"},
                  "class_props": {"targetClass": "target_class"}},
    "ReturnToSpawn": {"class": "/Script/UETasks.BTTask_ReturnToSpawn",
                      "props": {"arriveDistance": "arrive_distance", "moveSpeed": "move_speed"}},
    # v1.4.0：巡逻（C++ 新增）
    "Patrol": {"class": "/Script/UETasks.BTTask_Patrol",
               "int_props": {"PointCount": "point_count"},
               "props": {"Radius": "radius", "ArriveDistance": "arrive_distance",
                         "WaitSeconds": "wait_seconds", "MoveSpeed": "move_speed"}},
    # v1.5.0：黑板三件套 / HasTarget / Log / CastBestSkill
    "SetBlackboard": {"class": "/Script/UETasks.BTTask_SetBlackboard",
                      "str_props": {"key": "key", "objectSourceKey": "object_source_key"},
                      "enum_props": {"valueType": ("value_type", "UTBlackboardValueType")},
                      "props": {"floatValue": "float_value"},
                      "int_props": {"intValue": "int_value"},
                      "bool_props": {"boolValue": "bool_value"}},
    "CheckBlackboard": {"class": "/Script/UETasks.BTTask_CheckBlackboard",
                        "str_props": {"key": "key", "expectedObjectKey": "expected_object_key"},
                        "enum_props": {"valueType": ("value_type", "UTBlackboardValueType"),
                                       "compareOp": ("compare_op", "UTBlackboardCompareOp")},
                        "props": {"expectedFloat": "expected_float", "tolerance": "tolerance"},
                        "int_props": {"expectedInt": "expected_int"},
                        "bool_props": {"expectedBool": "expected_bool"}},
    "AddBlackboard": {"class": "/Script/UETasks.BTTask_AddBlackboard",
                      "str_props": {"key": "key"},
                      "enum_props": {"valueType": ("value_type", "UTBlackboardValueType")},
                      "props": {"delta": "delta"},
                      "int_props": {"intDelta": "int_delta"}},
    "HasTarget": {"class": "/Script/UETasks.BTTask_HasTarget",
                  "str_props": {"targetKey": "target_key"},
                  "class_props": {"targetClass": "target_class"}},
    "Log": {"class": "/Script/UETasks.BTTask_Log",
            "str_props": {"text": "text"},
            "bool_props": {"logWarning": "log_warning"}},
    "CastBestSkill": {"class": "/Script/UETasks.BTTask_CastBestSkill",
                      "array_str_props": {"skills": "skill_ids"},
                      "array_float_props": {"cooldowns": "skill_cooldowns"},
                      "props": {"defaultCooldown": "default_cooldown", "duration": "duration",
                                "hitRadius": "hit_radius", "damage": "damage"},
                      "class_props": {"targetClass": "target_class"}},
}

# 原生复合节点。Parallel 是 BTComposite_SimpleParallel：固定 2 个子节点（主任务 + 背景子树）。
NATIVE_COMPOSITES = {
    "Sequence": unreal.BTComposite_Sequence,
    "Selector": unreal.BTComposite_Selector,
    "Parallel": unreal.BTComposite_SimpleParallel,
}

# v1.5.0 自定义复合节点（用 load_class 取，避免 unreal 模块上直接取属性）。
CUSTOM_COMPOSITES = {
    "ReactiveSelector": {"class": "/Script/UETasks.BTComposite_ReactiveSelector"},
    "Invert": {"class": "/Script/UETasks.BTComposite_Invert"},
}

# 需要作为 Services 子对象挂在复合节点上的驱动（C++ 构造函数通常已经挂好，这里兜底并回读）。
COMPOSITE_SERVICES = {
    "ReactiveSelector": "/Script/UETasks.BTService_ReactiveSelectorDriver",
}

# 装饰器映射：JSON type → UE 类 + 参数映射。
# 注意：UE 装饰器不是子节点，挂在父组合节点的 FBTCompositeChild 上（根节点例外）。
DECORATORS = {
    # Unity 的 Repeater → UE 的 Loop 装饰器。NumLoops 在 5.8 是 FValueOrBBKey_Int32 结构体，
    # 直接传 int 会报 “Cannot nativize 'int' as 'NumLoops'”，必须 import_text。
    "Repeater": {"class": "/Script/AIModule.BTDecorator_Loop",
                 "loops_args": ("NumLoops", "times"),
                 "default_loops": 3},
    # v1.5.0：Guard（等价实现 Unity 的 Guard；条件失效时中断所在分支）
    "Guard": {"class": "/Script/UETasks.BTDecorator_Guard",
              "str_props": {"key": "key", "targetKey": "target_key"},
              "enum_props": {"conditionType": ("condition_type", "UTGuardConditionType"),
                             "valueType": ("value_type", "UTBlackboardValueType"),
                             "compareOp": ("compare_op", "UTBlackboardCompareOp")},
              "props": {"expectedFloat": "expected_float", "tolerance": "tolerance"},
              "int_props": {"expectedInt": "expected_int"},
              "bool_props": {"expectedBool": "expected_bool"},
              "class_props": {"targetClass": "target_class"}},
}

# 引擎里没有原生类的装饰器：如实记录“生成器不支持”，不静默跳过。
# Inverter 在 v1.5.0 起改为自定义复合节点 BTComposite_Invert，不再走这里。
UNSUPPORTED_DECORATORS = {}


def make_task(kind, args, bt):
    if kind in CUSTOM_TASKS:
        spec = CUSTOM_TASKS[kind]
        cls = unreal.load_class(None, spec["class"])
        if cls is None:
            return None, None
        task = unreal.new_object(cls, outer=bt)
        warnings = apply_property_groups(task, spec, args, kind)
        report.setdefault("warnings", []).extend(warnings)
        report.setdefault("props_applied", []).append({"node": kind, "values": readback_props(task, spec)})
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
    if "loops_args" in entry:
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
    else:
        warnings = apply_property_groups(dec, entry, args, f"Decorator:{kind}")
        report.setdefault("warnings", []).extend(warnings)
        info["props"] = readback_props(dec, entry)
    return dec, info


def ensure_composite_services(kind, comp, bt):
    """自定义复合节点需要的 Services 子对象（C++ 构造函数已挂时只回读，不重复添加）。"""
    service_path = COMPOSITE_SERVICES.get(kind)
    if not service_path or comp is None:
        return
    try:
        services = comp.get_editor_property("services")
        driver_cls = unreal.load_class(None, service_path)
        driver_name = service_path.rsplit(".", 1)[-1]
        has_driver = False
        for service in services:
            try:
                if service.get_class().get_name() == driver_name:
                    has_driver = True
                    break
            except Exception:
                continue
        if not has_driver and driver_cls is not None:
            services.append(unreal.new_object(driver_cls, outer=bt))
            comp.set_editor_property("services", services)
            report.setdefault("warnings", []).append(f"{kind} 的 Services 里没有驱动服务，生成器已补挂")
        report.setdefault("composite_services_readback", []).append({
            "node": kind,
            "services": [service.get_class().get_name() for service in comp.get_editor_property("services")],
        })
    except Exception as exc:
        report.setdefault("warnings", []).append(f"{kind} 的 Services 回读失败：{exc}")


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


def create_composite(kind, bt):
    """创建复合节点；原生类直接用 unreal 属性，自定义类用 load_class。返回 (comp, ue_name) 或 (None, None)。"""
    if kind in NATIVE_COMPOSITES:
        cls = NATIVE_COMPOSITES[kind]
        return unreal.new_object(cls, outer=bt), cls.__name__
    spec = CUSTOM_COMPOSITES.get(kind)
    if spec is None:
        return None, None
    cls = unreal.load_class(None, spec["class"])
    if cls is None:
        report["unsupported"].append({"node": kind, "reason": f"类加载失败：{spec['class']}"})
        return None, None
    return unreal.new_object(cls, outer=bt), cls.get_name()


def build(node, bt, parent_node, depth=0):
    kind = node.get("type")
    if kind in NATIVE_COMPOSITES or kind in CUSTOM_COMPOSITES:
        comp, ue_name = create_composite(kind, bt)
        if comp is None:
            return None

        if kind == "Parallel":
            kids = node.get("children", [])
            if len(kids) != 2:
                report.setdefault("warnings", []).append(
                    f"Parallel(BTComposite_SimpleParallel) 需要且只接受 2 个子节点"
                    f"（主任务 + 背景子树），JSON 里是 {len(kids)} 个")
            elif kids[1].get("type") not in NATIVE_COMPOSITES and kids[1].get("type") not in CUSTOM_COMPOSITES:
                report.setdefault("warnings", []).append(
                    "Parallel 的第二个子节点在 UE 里必须是完整子树（组合节点），当前不是")
        elif kind == "Invert":
            kids = node.get("children", [])
            if len(kids) != 1:
                report.setdefault("warnings", []).append(
                    f"Invert(BTComposite_Invert) 需要且只接受 1 个子节点，JSON 里是 {len(kids)} 个")

        ensure_composite_services(kind, comp, bt)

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
        report["created"].append({"depth": depth, "node": kind, "ue": ue_name})
        return comp

    task, ue_name = make_task(kind, node.get("args", {}), bt)
    if task is None:
        report["unsupported"].append({"node": kind,
                                      "reason": "无原生任务/未注册到 CUSTOM_TASKS；需自定义 C++/Blueprint 任务"})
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
        entry = {"depth": depth, "class": node.get_class().get_name(),
                 "name": node.get_name(), "decorators": decorators}
        try:
            services = node.get_editor_property("services")
            if services:
                entry["services"] = [service.get_class().get_name() for service in services]
        except Exception:
            pass
        lines.append(entry)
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


if __name__ == "__main__":
    main()
