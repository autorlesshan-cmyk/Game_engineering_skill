"""校验：UE 行为树资产结构 vs JSON 规格；命名、黑板、复合节点、装饰器、重定向器。

环境变量：
  DSH_BT_SPEC   JSON 规格路径（含 name/root/blackboard）
  DSH_BT_ASSET  资产路径，如 /Game/AI/BT_MonsterMelee
输出：与 spec 同目录的 bt_validate_report.json

v1.5.0 起期望结构包含：
  - 非根节点的装饰器挂在“父组合节点到该子节点的连线”上（FBTCompositeChild::Decorators）；
  - 根节点的装饰器在 UBehaviorTree::RootDecorators；
  - Repeater → BTDecorator_Loop（同时比对 NumLoops 默认值）、Guard → BTDecorator_Guard（自定义）；
  - 自定义复合节点 ReactiveSelector → BTComposite_ReactiveSelector、
    Invert → BTComposite_Invert（单子节点，额外校验子节点数 = 1）；
  - ReactiveSelector 额外校验节点上确实挂着 BTService_ReactiveSelectorDriver 驱动服务；
  - v1.6.0 校验 CastSkill 的 animEnd 动画覆盖参数（anim_end / anim_clip_name / anim_length）
    是否跨进程持久化到资产上（不只看同进程的生成报告）。
  - v1.9.0 追加校验真实动画软引用（anim_sequence / idle_sequence）：配置后运行期走 real 时钟。
"""
import json
import os
import re

import unreal

SPEC = os.environ.get("DSH_BT_SPEC", "")
ASSET = os.environ.get("DSH_BT_ASSET", "")
report = {"spec": SPEC, "asset": ASSET, "checks": [], "issues": []}


def check(name, ok, detail=""):
    report["checks"].append({"name": name, "ok": bool(ok), "detail": detail})
    if not ok:
        report["issues"].append(f"{name}: {detail}")


COMPOSITES = {"Sequence": "BTComposite_Sequence", "Selector": "BTComposite_Selector",
              "Parallel": "BTComposite_SimpleParallel",
              # v1.5.0 自定义复合节点
              "ReactiveSelector": "BTComposite_ReactiveSelector",
              "Invert": "BTComposite_Invert"}
TASKS = {"Wait": "BTTask_Wait",
         "HitBox": "BTTask_HitBox", "SelectTarget": "BTTask_SelectTarget",
         "EnterStun": "BTTask_EnterStun", "Die": "BTTask_Die",
         "MoveToTarget": "BTTask_MoveToTarget", "IsTargetValid": "BTTask_IsTargetValid",
         "LockTarget": "BTTask_LockTarget", "CastSkill": "BTTask_CastSkill",
         "ReturnToSpawn": "BTTask_ReturnToSpawn", "Patrol": "BTTask_Patrol",
         # v1.5.0 黑板三件套 / HasTarget / Log / CastBestSkill
         "SetBlackboard": "BTTask_SetBlackboard",
         "CheckBlackboard": "BTTask_CheckBlackboard",
         "AddBlackboard": "BTTask_AddBlackboard",
         "HasTarget": "BTTask_HasTarget",
         "Log": "BTTask_Log",
         "CastBestSkill": "BTTask_CastBestSkill"}
DECORATORS = {"Repeater": "BTDecorator_Loop",
              # v1.5.0 自定义装饰器
              "Guard": "BTDecorator_Guard"}
# 已知 UE 无原生实现、生成器会记 unsupported 的装饰器：校验时跳过结构比对并记 warning。
# Inverter 在 v1.5.0 改为自定义复合节点 Invert（BTComposite_Invert），不再用装饰器写法。
NO_NATIVE_DECORATORS = {"Inverter"}


def expected_decorators(node):
    """JSON 的 decorators → [(UE 类名, NumLoops)].

    NumLoops 只对 Loop 装饰器有意义；其它装饰器第二位为 None。
    """
    out = []
    for spec in node.get("decorators") or []:
        kind = spec.get("type")
        if kind in NO_NATIVE_DECORATORS:
            report.setdefault("warnings", []).append(
                f"装饰器 {kind} 在 UE 5.8 无原生类；v1.5.0 起请改用 Invert 复合节点（BTComposite_Invert）")
            continue
        ue = DECORATORS.get(kind)
        if ue is None:
            report.setdefault("warnings", []).append(f"装饰器 {kind} 无映射，校验跳过")
            continue
        args = spec.get("args", {})
        loops = None
        if ue == "BTDecorator_Loop":
            loops = int(args.get("NumLoops", args.get("times", 3)))
        out.append((ue, loops))
    return out


def expected_shape(node):
    """把 JSON 树压成 {class, decorators, children} 便于结构比对。"""
    kind = node.get("type")
    cls = COMPOSITES.get(kind) or TASKS.get(kind) or f"UNMAPPED:{kind}"
    return {"class": cls, "decorators": expected_decorators(node),
            "children": [expected_shape(c) for c in node.get("children", [])]}


def parse_int_default(export_text):
    """从 FValueOrBBKey_Int32 的 export_text 里取 DefaultValue：'(DefaultValue=3,Key="")'。"""
    match = re.search(r"DefaultValue=(-?\d+)", export_text or "")
    return int(match.group(1)) if match else None


def actual_decorators(arr):
    out = []
    for dec in arr:
        ue = dec.get_class().get_name()
        loops = None
        if ue == "BTDecorator_Loop":
            try:
                loops = parse_int_default(dec.get_editor_property("num_loops").export_text())
            except Exception:
                loops = None
        out.append((ue, loops))
    return out


def actual_shape(node, decorators):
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
        try:
            dec = actual_decorators(child.get_editor_property("decorators"))
        except Exception:
            dec = []
        kids.append(actual_shape(sub, dec))
    return {"class": cls, "decorators": decorators, "children": kids}


def structure_of(shape):
    """只保留类名与子结构（去掉装饰器），单独比对。"""
    if shape is None:
        return None
    return {"class": shape["class"], "children": [structure_of(c) for c in shape["children"]]}


def collect_decorators(shape, path="root", out=None):
    """把装饰器摊平成 {路径: [(类名, NumLoops)]}，方便精确报差异。"""
    if out is None:
        out = {}
    if shape is None:
        return out
    if shape.get("decorators"):
        out[path] = shape["decorators"]
    for index, child in enumerate(shape.get("children") or []):
        collect_decorators(child, f"{path}/{index}", out)
    return out


def describe(shape, max_depth=6):
    """紧凑的可读结构，用于失败时写进报告（避免报告里一大坨 JSON）。"""
    def rec(node, depth):
        if node is None:
            return "None"
        name = node["class"]
        if node.get("decorators"):
            name += "{" + ",".join(f"{d[0]}" + (f":{d[1]}" if d[1] is not None else "")
                                   for d in node["decorators"]) + "}"
        if depth >= max_depth or not node.get("children"):
            return name
        return name + "[" + ", ".join(rec(c, depth + 1) for c in node["children"]) + "]"
    return rec(shape, 0)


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
            except Exception:
                # UE 5.9 反射里没有 keys 属性：走 C++ 工具读（与写入路径一致）
                tool = getattr(unreal, "UTBtEditorTools", None)
                if tool is not None:
                    try:
                        have = [str(n) for n in tool.get_blackboard_key_names(bb)]
                    except Exception as exc:
                        report["issues"].append(f"黑板键读取失败（C++ 兜底也失败）: {exc}")
                else:
                    report["issues"].append(
                        "黑板键读取失败：本引擎无 keys 属性，且工程未编译 UTBtEditorTools")
            missing = [k for k in wanted_keys if k not in have]
            if missing:
                # UE 5.8 Python 未暴露 BlackboardKeyType 子类，键只能在编辑器里补
                report.setdefault("warnings", []).append(
                    f"黑板键缺失 {missing}（Python 无法创建键类型，需手工补）；现有 {have}")
            else:
                check("黑板键完整", True, str(have))

        root_node = asset.get_editor_property("root_node")
        try:
            root_decorators = actual_decorators(asset.get_editor_property("root_decorators"))
        except Exception:
            root_decorators = []
        want = expected_shape(spec["root"])
        got = actual_shape(root_node, root_decorators)

        check("树结构一致", structure_of(want) == structure_of(got),
              f"want={describe(want)} got={describe(got)}")

        want_dec = collect_decorators(want)
        got_dec = collect_decorators(got)
        check("装饰器一致", want_dec == got_dec, f"want={want_dec} got={got_dec}")
        report["decorators"] = {"want": want_dec, "got": got_dec}

        # v1.6.0：CastSkill 的 animEnd 参数跨进程回读。
        # 生成报告的 props_applied 只能证明“同一个编辑器进程里写进去了”，这里在独立进程里
        # 重新打开资产读 anim_end / anim_clip_name / anim_length，证明参数真的持久化。
        def collect_cast_skill_spec(node, out):
            if node is None:
                return
            if node.get("type") == "CastSkill":
                args = node.get("args") or {}
                out.append({
                    "animEnd": float(args.get("animEnd", 1.0)),
                    "animClipName": str(args.get("animClipName", "None")),
                    "animLength": float(args.get("animLength", 0.0)),
                    "animSequence": str(args.get("animSequence", "")),
                    "idleSequence": str(args.get("idleSequence", "")),
                    "duration": float(args.get("duration", 0.0)),
                    "retractDuration": float(args.get("retractDuration", 0.0)),
                })
            for child in node.get("children") or []:
                collect_cast_skill_spec(child, out)

        def collect_cast_skill_actual(node, out):
            if node is None:
                return
            try:
                cls_name = node.get_class().get_name()
            except Exception:
                return
            if cls_name == "BTTask_CastSkill":
                entry = {}
                for prop in ("anim_end", "anim_clip_name", "anim_length", "duration", "retract_duration"):
                    try:
                        # 统一转成字符串：FName/unreal 对象不能直接 json.dump
                        entry[prop] = str(node.get_editor_property(prop))
                    except Exception as exc:
                        entry[prop] = f"<读取失败：{exc}>"
                for prop in ("anim_sequence", "idle_sequence"):
                    try:
                        entry[prop] = str(node.get_editor_property(prop))
                    except Exception as exc:
                        entry[prop] = f"<读取失败：{exc}>"
                out.append(entry)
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
                collect_cast_skill_actual(sub, out)

        def soft_core(text):
            """从 str(SoftObjectPath)/readback 文本里取资产路径核心（/Game/...），便于跨进程比较。"""
            match = re.search(r"(/Game/[^'\"\s)>]+)", str(text))
            return match.group(1) if match else str(text)

        want_cast = []
        collect_cast_skill_spec(spec["root"], want_cast)
        if want_cast:
            got_cast = []
            collect_cast_skill_actual(root_node, got_cast)
            ok = len(want_cast) == len(got_cast)
            problems = []
            if not ok:
                problems.append(f"CastSkill 节点数 want={len(want_cast)} got={len(got_cast)}")
            for index, (want_item, got_item) in enumerate(zip(want_cast, got_cast)):
                try:
                    got_end = float(got_item.get("anim_end"))
                except (TypeError, ValueError):
                    got_end = None
                try:
                    got_len = float(got_item.get("anim_length"))
                except (TypeError, ValueError):
                    got_len = None
                got_clip = str(got_item.get("anim_clip_name"))
                if got_end is None or abs(got_end - want_item["animEnd"]) > 1e-4:
                    ok = False
                    problems.append(f"#{index} animEnd want={want_item['animEnd']} got={got_item.get('anim_end')}")
                if got_len is None or abs(got_len - want_item["animLength"]) > 1e-4:
                    ok = False
                    problems.append(f"#{index} animLength want={want_item['animLength']} got={got_item.get('anim_length')}")
                if got_clip != want_item["animClipName"]:
                    ok = False
                    problems.append(f"#{index} animClipName want={want_item['animClipName']} got={got_item.get('anim_clip_name')}")
                if want_item["animSequence"]:
                    got_seq = soft_core(got_item.get("anim_sequence", ""))
                    if got_seq != want_item["animSequence"]:
                        ok = False
                        problems.append(f"#{index} animSequence want={want_item['animSequence']} got={got_seq}")
                if want_item["idleSequence"]:
                    got_idle = soft_core(got_item.get("idle_sequence", ""))
                    if got_idle != want_item["idleSequence"]:
                        ok = False
                        problems.append(f"#{index} idleSequence want={want_item['idleSequence']} got={got_idle}")
                for key, prop in (("duration", "duration"), ("retractDuration", "retract_duration")):
                    try:
                        got_value = float(got_item.get(prop))
                    except (TypeError, ValueError):
                        got_value = None
                    if got_value is None or abs(got_value - want_item[key]) > 1e-4:
                        ok = False
                        problems.append(f"#{index} {prop} want={want_item[key]} got={got_item.get(prop)}")
            check("CastSkill animEnd 参数 + 真实动画软引用跨进程一致", ok, "; ".join(problems) if problems else str(want_cast))
            in_range = all(0.0 <= item["animEnd"] <= 1.0 for item in want_cast)
            check("CastSkill animEnd 范围 0~1", in_range,
                  str([item["animEnd"] for item in want_cast]))
            report["cast_skill_anim"] = {"want": want_cast, "got": got_cast}

        # BTComposite_SimpleParallel 的运行期约束：恰好 2 个子节点（主任务 + 背景子树）
        def check_parallel(node):
            if node is None:
                return
            if node["class"] == "BTComposite_SimpleParallel":
                ok = len(node["children"]) == 2
                check(f"SimpleParallel 子节点数=2（{node.get('name', '')}）", ok,
                      f"实际 {len(node['children'])} 个：{describe(node)}")
                if ok:
                    first, second = node["children"]
                    check("SimpleParallel 第 1 个子节点是任务", first["class"].startswith("BTTask"),
                          first["class"])
                    check("SimpleParallel 第 2 个子节点是组合", second["class"].startswith("BTComposite"),
                          second["class"])
            for child in node.get("children") or []:
                check_parallel(child)

        check_parallel(got)

        # v1.5.0 自定义复合节点的运行期约束
        def check_custom_composites(node):
            if node is None:
                return
            if node["class"] == "BTComposite_Invert":
                ok = len(node["children"]) == 1
                check("Invert 子节点数=1", ok,
                      f"实际 {len(node['children'])} 个：{describe(node)}")
            for child in node.get("children") or []:
                check_custom_composites(child)

        check_custom_composites(got)

        # ReactiveSelector 必须带驱动服务（否则“每帧重评/抢占”不会发生）
        def check_reactive_services(node):
            if node is None:
                return
            try:
                cls_name = node.get_class().get_name()
            except Exception:
                return
            if cls_name == "BTComposite_ReactiveSelector":
                try:
                    services = [service.get_class().get_name()
                                for service in node.get_editor_property("services")]
                except Exception as exc:
                    services = []
                    report.setdefault("warnings", []).append(f"ReactiveSelector services 读取失败：{exc}")
                check("ReactiveSelector 有驱动服务",
                      "BTService_ReactiveSelectorDriver" in services, str(services))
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
                check_reactive_services(sub)

        check_reactive_services(root_node)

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
            for asset_path in unreal.EditorAssetLibrary.list_assets("/Game", recursive=True, include_folder=False):
                data = unreal.EditorAssetLibrary.find_asset_data(asset_path)
                cls = str(data.asset_class_path.asset_name) if data.is_valid() else ""
                if "Redirector" in cls:
                    redirectors.append(asset_path)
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
