"""技术验证：UE 5.8 Python 能否脚本化行为树装饰器（Inverter / Loop）。

运行（无窗口编辑器）：
  UnrealEditor-Cmd <Project>.uproject -run=pythonscript -script=<本文件> \
      -nullrhi -unattended -nosplash -stdout

模式（环境变量 DSH_PROBE_MODE）：
  create  （默认）建 /Game/AI/BT_DecorProbe：
          ① 组合节点（Sequence）挂一个 Loop 装饰器（NumLoops=3）——装饰器在“父节点到它的连线”上；
          ② 叶子节点（Wait）挂一个 Loop 装饰器（NumLoops=2）；
          ③ 根节点挂一个 Loop 装饰器（UBehaviorTree::RootDecorators）；
          ④ 顺带探测 BTComposite_SimpleParallel 与 BTDecorator_Inverter 是否存在。
          保存资产并打印结构。
  verify  新起一个编辑器进程重新加载资产，检查装饰器是否真的写进了资产（跨进程持久化验证）。

环境变量 DSH_PROBE_OUT：报告路径（默认 /tmp/bt_decorator_probe.json）。

实测结论（UE 5.8.4）：
  - 装饰器可以脚本化：`FBTCompositeChild::Decorators` / `UBehaviorTree::RootDecorators`
    都是 Python 可读写数组，new_object + append + set_editor_property 后保存生效，重开进程仍在；
  - `BTDecorator_Loop::NumLoops` 是 `FValueOrBBKey_Int32` 结构体，必须 `import_text("(DefaultValue=N)")`，
    直接传 int 会报 `Cannot nativize 'int' as 'NumLoops'`；
  - **`BTDecorator_Inverter` 在 UE 5.8 不存在**：AIModule 的 19 个原生装饰器里没有它，
    `hasattr(unreal, "BTDecorator_Inverter")` 为 False，`load_class()` 返回 None。
    因此 JSON 里的 `Inverter` 无法映射到原生类（生成器如实标 unsupported）。
"""
import json
import os

import unreal

MODE = os.environ.get("DSH_PROBE_MODE", "create")
OUT = os.environ.get("DSH_PROBE_OUT", "/tmp/bt_decorator_probe.json")
ASSET_DIR = os.environ.get("DSH_PROBE_PATH", "/Game/AI")
NAME = os.environ.get("DSH_PROBE_NAME", "BT_DecorProbe")

report = {"mode": MODE, "asset": f"{ASSET_DIR}/{NAME}", "steps": [], "result": {}}


def step(name, fn):
    """跑一步并记录返回值/异常（不中断，便于一次看全失败面）。"""
    try:
        value = fn()
        report["steps"].append({"step": name, "ok": True, "value": value})
        return value
    except Exception as exc:  # noqa: BLE001 - 验证脚本要尽量看全
        import traceback
        report["steps"].append({"step": name, "ok": False, "error": str(exc)[:400],
                                "trace": traceback.format_exc()[-800:]})
        return None


def make_loop(bt, loops):
    """Loop 装饰器：NumLoops 是 FValueOrBBKey_Int32，必须走 import_text。"""
    dec = unreal.new_object(unreal.BTDecorator_Loop, outer=bt)
    value = unreal.ValueOrBBKey_Int32()
    value.import_text(f"(DefaultValue={loops})")
    dec.set_editor_property("num_loops", value)
    return dec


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


def property_probe(bt):
    """逐项打印属性名：组合节点 / 连线结构 / 行为树资产各自暴露了什么。

    结论：组合节点没有 decorators 属性；装饰器在 FBTCompositeChild（连线）上，根节点在
    BehaviorTree.root_decorators 上。这就是“装饰器不是子节点”的直接证据。
    """
    def describe(obj, props):
        out = {}
        for prop in props:
            try:
                value = obj.get_editor_property(prop)
                out[prop] = {"readable": True, "type": type(value).__name__, "value": str(value)[:160]}
            except Exception as exc:  # noqa: BLE001
                out[prop] = {"readable": False, "error": str(exc)[:200]}
        return out

    root = bt.get_editor_property("root_node")
    first_child = root.get_editor_property("children")[0]
    return {
        "BTComposite_Selector": describe(root, ["decorators", "services", "children"]),
        "BTCompositeChild": describe(first_child, ["decorators", "decorator_ops", "services",
                                                   "child_task", "child_composite"]),
        "BehaviorTree": describe(bt, ["root_node", "root_decorators", "blackboard_asset"]),
    }


def snapshot(bt):
    """把整棵树的装饰器位置打印出来：根 / 每个子节点连线各有哪些装饰器。"""
    root = bt.get_editor_property("root_node")
    info = {"root_decorators": read_decorators(bt.get_editor_property("root_decorators")),
            "root": {"class": root.get_class().get_name(), "children": []}}
    for child in root.get_editor_property("children"):
        node = None
        for prop in ("child_task", "child_composite"):
            try:
                node = child.get_editor_property(prop)
            except Exception:
                node = None
            if node is not None:
                break
        info["root"]["children"].append({
            "class": node.get_class().get_name() if node else None,
            "link_decorators": read_decorators(child.get_editor_property("decorators")),
        })
    return info


def load_or_create():
    asset_path = f"{ASSET_DIR}/{NAME}"
    if unreal.EditorAssetLibrary.does_asset_exist(asset_path):
        bt = unreal.EditorAssetLibrary.load_asset(asset_path)
        bt.set_editor_property("root_node", None)
        bt.set_editor_property("root_decorators", [])
        report["result"]["reused"] = True
    else:
        bt = unreal.AssetToolsHelpers.get_asset_tools().create_asset(
            NAME, ASSET_DIR, unreal.BehaviorTree, None)
        report["result"]["reused"] = False
    if bt is None:
        raise RuntimeError("create_asset 返回 None")
    report["result"]["bt"] = bt.get_path_name()
    return bt


def main_create():
    bt = load_or_create()

    # 0) 类能力探测：Inverter 不存在 / SimpleParallel 存在
    def capabilities():
        result = {
            "has_BTDecorator_Loop": hasattr(unreal, "BTDecorator_Loop"),
            "has_BTDecorator_Inverter": hasattr(unreal, "BTDecorator_Inverter"),
            "load_class_Inverter": str(unreal.load_class(None, "/Script/AIModule.BTDecorator_Inverter")),
            "has_BTComposite_SimpleParallel": hasattr(unreal, "BTComposite_SimpleParallel"),
            "all_native_decorators": sorted(n for n in dir(unreal)
                                             if n.startswith("BTDecorator_") and n != "BTDecoratorLogic"),
        }
        # SimpleParallel：能创建、2 个子节点、finish_mode 可写
        parallel = unreal.new_object(unreal.BTComposite_SimpleParallel, outer=bt)
        main_task = unreal.new_object(unreal.BTTask_Wait, outer=bt)
        background = unreal.new_object(unreal.BTComposite_Sequence, outer=bt)
        first = unreal.BTCompositeChild()
        first.set_editor_property("child_task", main_task)
        second = unreal.BTCompositeChild()
        second.set_editor_property("child_composite", background)
        children = parallel.get_editor_property("children")
        children.append(first)
        children.append(second)
        parallel.set_editor_property("children", children)
        result["SimpleParallel"] = {
            "children": len(parallel.get_editor_property("children")),
            "finish_mode_default": str(parallel.get_editor_property("finish_mode")),
            "finish_mode_write_ok": hasattr(unreal, "BTParallelMode"),
        }
        if hasattr(unreal, "BTParallelMode"):
            parallel.set_editor_property("finish_mode", unreal.BTParallelMode.WAIT_FOR_BACKGROUND)
            result["SimpleParallel"]["finish_mode_after"] = str(parallel.get_editor_property("finish_mode"))
        return result

    report["result"]["capabilities"] = step("类能力探测（Inverter / SimpleParallel）", capabilities)

    # 1) 建树：Selector[ Sequence + Loop(3), Wait + Loop(2) ]
    root = unreal.new_object(unreal.BTComposite_Selector, outer=bt)
    seq = unreal.new_object(unreal.BTComposite_Sequence, outer=bt)
    wait_seq = unreal.new_object(unreal.BTTask_Wait, outer=bt)
    wait_leaf = unreal.new_object(unreal.BTTask_Wait, outer=bt)
    for wait, seconds in ((wait_seq, 0.25), (wait_leaf, 0.5)):
        value = unreal.ValueOrBBKey_Float()
        value.import_text(f"(DefaultValue={seconds})")
        wait.set_editor_property("wait_time", value)

    # 组合节点 Sequence：装饰器挂在 Selector 的 child 连线（FBTCompositeChild::Decorators）
    seq_link = unreal.BTCompositeChild()
    seq_link.set_editor_property("child_composite", seq)
    dec_arr = seq_link.get_editor_property("decorators")
    dec_arr.append(make_loop(bt, 3))
    seq_link.set_editor_property("decorators", dec_arr)

    # 叶子节点 Wait：同样挂在父 Sequence 的 child 连线
    wait_link = unreal.BTCompositeChild()
    wait_link.set_editor_property("child_task", wait_leaf)
    leaf_dec = wait_link.get_editor_property("decorators")
    leaf_dec.append(make_loop(bt, 2))
    wait_link.set_editor_property("decorators", leaf_dec)

    seq_child = unreal.BTCompositeChild()
    seq_child.set_editor_property("child_task", wait_seq)
    seq_children = seq.get_editor_property("children")
    seq_children.append(seq_child)
    seq.set_editor_property("children", seq_children)

    root_children = root.get_editor_property("children")
    root_children.append(seq_link)
    root_children.append(wait_link)
    root.set_editor_property("children", root_children)
    bt.set_editor_property("root_node", root)

    # 根节点装饰器：UBehaviorTree::RootDecorators
    root_dec = bt.get_editor_property("root_decorators")
    root_dec.append(make_loop(bt, 5))
    bt.set_editor_property("root_decorators", root_dec)

    report["result"]["property_probe"] = step("逐项属性探测", lambda: property_probe(bt))
    report["result"]["snapshot_before_save"] = snapshot(bt)
    unreal.EditorAssetLibrary.save_loaded_asset(bt)
    report["result"]["saved"] = True


def main_verify():
    asset = unreal.EditorAssetLibrary.load_asset(f"{ASSET_DIR}/{NAME}")
    if asset is None:
        raise RuntimeError(f"资产不存在：{ASSET_DIR}/{NAME}")
    report["result"]["snapshot"] = snapshot(asset)


def main():
    try:
        if MODE == "create":
            main_create()
        else:
            main_verify()
        report["ok"] = True
    except Exception as exc:  # noqa: BLE001
        import traceback
        report["ok"] = False
        report["fatal"] = traceback.format_exc()[-1500:]
    os.makedirs(os.path.dirname(OUT) or ".", exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as fh:
        json.dump(report, fh, ensure_ascii=False, indent=2)
    print(f"[probe] mode={MODE} ok={report.get('ok')} out={OUT}")


main()
