#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""bt_from_json.py 参数写入的纯逻辑单元测试（不启动 UE）。

v1.5.0 给生成器加了：
  - enum_props（UENUM，如 UTBlackboardValueType / UTGuardConditionType）
  - array_str_props / array_float_props（TArray<FString> / TArray<float>，CastBestSkill 技能列表）
  - bool_props
以及 ReactiveSelector / Invert 自定义复合节点、Guard 装饰器的注册；
v1.6.0 再补 CastSkill 的 animEnd 动画覆盖参数（animClipName/animLength/animEnd/retractDuration）。

这里用假的 unreal 模块 import 生成器，直接测参数写入、回读、枚举名转换和整棵树的构建，
不依赖编辑器。运行：
    python3 tests/test_bt_from_json.py
    python3 -m unittest discover -s tests -v
"""
import importlib.util
import sys
import types
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
TOOLKIT = HERE.parent
GENERATOR_PATH = TOOLKIT / "scripts" / "bt_from_json.py"


# ---------------------------------------------------------------------------
# 假的 unreal 模块：只实现生成器用到的 API
# ---------------------------------------------------------------------------

class FakeEnum:
    def __init__(self, members):
        for member in members:
            setattr(self, member, f"{self.__class__.__name__}.{member}")


class UTBlackboardValueType(FakeEnum):
    pass


UTBlackboardValueType.FLOAT = "UTBlackboardValueType.FLOAT"
UTBlackboardValueType.INT = "UTBlackboardValueType.INT"
UTBlackboardValueType.BOOL = "UTBlackboardValueType.BOOL"
UTBlackboardValueType.OBJECT = "UTBlackboardValueType.OBJECT"

UTBlackboardCompareOp = FakeEnum([])
for _name in ("EQUAL", "NOT_EQUAL", "GREATER", "LESS", "GREATER_OR_EQUAL", "LESS_OR_EQUAL"):
    setattr(UTBlackboardCompareOp, _name, f"UTBlackboardCompareOp.{_name}")

UTGuardConditionType = FakeEnum([])
UTGuardConditionType.BLACKBOARD_KEY = "UTGuardConditionType.BLACKBOARD_KEY"
UTGuardConditionType.TARGET_VALID = "UTGuardConditionType.TARGET_VALID"


class FakeClass:
    def __init__(self, name):
        self._name = name

    def get_name(self):
        return self._name

    def __str__(self):
        return self._name


class FakeName:
    def __init__(self, text):
        self.text = str(text)

    def __str__(self):
        return self.text

    def __repr__(self):
        return f"FakeName({self.text!r})"


class FakeValueOrBBKey:
    def __init__(self):
        self._text = ""

    def import_text(self, text):
        self._text = text

    def export_text(self):
        return self._text


class FakeUObject:
    """记录 set/get_editor_property 的假 UObject；children/services/decorators 默认空数组。"""

    _DEFAULTS = {
        "children": list,
        "services": list,
        "decorators": list,
        "root_decorators": list,
        "root_node": lambda: None,
    }

    def __init__(self, cls=None):
        self._cls = cls
        self._props = {}

    def get_class(self):
        return self._cls

    def get_editor_property(self, prop):
        if prop in self._props:
            return self._props[prop]
        factory = self._DEFAULTS.get(prop)
        if factory is not None:
            value = factory()
            self._props[prop] = value
            return value
        return None

    def set_editor_property(self, prop, value):
        self._props[prop] = value


class FakeBTCompositeChild(FakeUObject):
    pass


class FakeUnreal(types.ModuleType):
    def __init__(self):
        super().__init__("unreal")
        self.BTComposite_Sequence = type("BTComposite_Sequence", (), {})
        self.BTComposite_Selector = type("BTComposite_Selector", (), {})
        self.BTComposite_SimpleParallel = type("BTComposite_SimpleParallel", (), {})
        self.BTTask_Wait = type("BTTask_Wait", (), {})
        self.BTCompositeChild = FakeBTCompositeChild
        self.ValueOrBBKey_Int32 = FakeValueOrBBKey
        self.ValueOrBBKey_Float = FakeValueOrBBKey
        self.UTBlackboardValueType = UTBlackboardValueType
        self.UTBlackboardCompareOp = UTBlackboardCompareOp
        self.UTGuardConditionType = UTGuardConditionType
        self._classes = {}

    def Name(self, text):  # noqa: N802 - 模仿 UE Python API 命名
        return FakeName(text)

    def load_class(self, outer, path):
        if path not in self._classes:
            self._classes[path] = FakeClass(path.rsplit(".", 1)[-1])
        return self._classes[path]

    def new_object(self, cls, outer=None):
        if isinstance(cls, FakeClass):
            return FakeUObject(cls)
        name = getattr(cls, "__name__", str(cls))
        return FakeUObject(FakeClass(name))


def load_generator():
    """注入假 unreal 后 import 生成器（生成器有 __main__ 保护，import 不会跑 main）。"""
    fake = FakeUnreal()
    sys.modules["unreal"] = fake
    spec = importlib.util.spec_from_file_location("bt_from_json_under_test", str(GENERATOR_PATH))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    module.unreal = fake
    return module, fake


# ---------------------------------------------------------------------------
# 测试
# ---------------------------------------------------------------------------

class GeneratorParamsTest(unittest.TestCase):
    def setUp(self):
        self.gen, self.fake = load_generator()
        self.gen.report = {"created": [], "unsupported": [], "errors": []}

    def last_props(self, node):
        for entry in reversed(self.gen.report.get("props_applied", [])):
            if entry["node"] == node:
                return entry["values"]
        self.fail(f"props_applied 里没有 {node}")

    def test_enum_member_name(self):
        name = self.gen.enum_member_name
        self.assertEqual(name("BlackboardKey"), "BLACKBOARD_KEY")
        self.assertEqual(name("Int"), "INT")
        self.assertEqual(name("Float"), "FLOAT")
        self.assertEqual(name("Bool"), "BOOL")
        self.assertEqual(name("Object"), "OBJECT")
        self.assertEqual(name("GreaterOrEqual"), "GREATER_OR_EQUAL")
        self.assertEqual(name("TargetValid"), "TARGET_VALID")
        self.assertEqual(name("BOTH"), "BOTH")

    def test_set_blackboard_enum_and_str_and_bool(self):
        task, ue_name = self.gen.make_task("SetBlackboard", {
            "key": "ParityInt",
            "valueType": "Int",
            "intValue": 10,
            "boolValue": True,
        }, FakeUObject())
        self.assertIsNotNone(task)
        self.assertEqual(ue_name, "BTTask_SetBlackboard")
        self.assertEqual(str(task.get_editor_property("key")), "ParityInt")
        self.assertEqual(task.get_editor_property("value_type"), "UTBlackboardValueType.INT")
        self.assertEqual(task.get_editor_property("int_value"), 10)
        self.assertIs(task.get_editor_property("bool_value"), True)
        props = self.last_props("SetBlackboard")
        self.assertEqual(props["key"], "ParityInt")
        self.assertEqual(props["value_type"], "UTBlackboardValueType.INT")
        self.assertEqual(props["int_value"], "10")

    def test_check_blackboard_compare_enum(self):
        self.gen.make_task("CheckBlackboard", {
            "key": "ParityInt",
            "valueType": "Int",
            "compareOp": "GreaterOrEqual",
            "expectedInt": 15,
        }, FakeUObject())
        task_props = self.last_props("CheckBlackboard")
        self.assertEqual(task_props["compare_op"], "UTBlackboardCompareOp.GREATER_OR_EQUAL")
        self.assertEqual(task_props["expected_int"], "15")

    def test_add_blackboard_int(self):
        self.gen.make_task("AddBlackboard", {
            "key": "ParityInt", "valueType": "Int", "intDelta": 5,
        }, FakeUObject())
        props = self.last_props("AddBlackboard")
        self.assertEqual(props["int_delta"], "5")
        self.assertEqual(props["value_type"], "UTBlackboardValueType.INT")

    def test_has_target_class_prop(self):
        self.gen.make_task("HasTarget", {
            "targetKey": "TargetActor", "targetClass": "/Script/UETasks.TargetDummy",
        }, FakeUObject())
        props = self.last_props("HasTarget")
        self.assertEqual(props["target_key"], "TargetActor")
        self.assertEqual(props["target_class"], "TargetDummy")

    def test_log_bool_prop(self):
        self.gen.make_task("Log", {"text": "hello-bt", "logWarning": True}, FakeUObject())
        props = self.last_props("Log")
        self.assertEqual(props["text"], "hello-bt")
        self.assertEqual(props["log_warning"], "True")

    def test_cast_skill_anim_end_props(self):
        """v1.6.0：CastSkill 的 animEnd 动画覆盖参数要真的写进节点并回读（含 FName / float）。"""
        self.gen.make_task("CastSkill", {
            "skillId": "skill_a",
            "duration": 1.7,
            "cooldown": 0.0,
            "hitRadius": 500,
            "damage": 10,
            "animClipName": "Combo_Attack_02_All",
            "animLength": 4.25,
            "animEnd": 0.4,
            "retractDuration": 0.5,
        }, FakeUObject())
        props = self.last_props("CastSkill")
        self.assertEqual(props["skill_id"], "skill_a")
        self.assertEqual(props["anim_clip_name"], "Combo_Attack_02_All")
        self.assertEqual(props["anim_length"], "4.25")
        self.assertEqual(props["anim_end"], "0.4")
        self.assertEqual(props["retract_duration"], "0.5")

    def test_cast_skill_anim_end_defaults_absent(self):
        """不加 animEnd 参数时不写这些属性（默认值 1.0 / 0 由 C++ 负责）。"""
        task, _ = self.gen.make_task("CastSkill", {"duration": 1.2}, FakeUObject())
        self.assertEqual(task.get_editor_property("duration"), 1.2)
        for prop in ("anim_clip_name", "anim_length", "anim_end", "retract_duration"):
            self.assertIsNone(task.get_editor_property(prop))

    def test_cast_best_skill_arrays(self):
        """新增的数组参数支持：TArray<FString> skills + TArray<float> cooldowns，回读要能证明写进去了。"""
        self.gen.make_task("CastBestSkill", {
            "skills": ["skill_a", "skill_b"],
            "cooldowns": [6.0, 5.0],
            "defaultCooldown": 4.0,
            "duration": 0.4,
            "hitRadius": 200,
            "damage": 10,
        }, FakeUObject())
        props = self.last_props("CastBestSkill")
        self.assertIn("skill_a", props["skill_ids"])
        self.assertIn("skill_b", props["skill_ids"])
        self.assertIn("6.0", props["skill_cooldowns"])
        self.assertIn("5.0", props["skill_cooldowns"])
        self.assertEqual(props["default_cooldown"], "4.0")

    def test_array_prop_accepts_numeric_strings(self):
        obj = FakeUObject()
        self.gen.apply_array_prop(obj, "skill_cooldowns", ["6.0", 5], [], "CastBestSkill", "float")
        self.assertEqual(obj.get_editor_property("skill_cooldowns"), [6.0, 5.0])

    def test_guard_decorator(self):
        dec, info = self.gen.make_decorator({
            "type": "Guard",
            "args": {
                "conditionType": "BlackboardKey",
                "key": "bPanic",
                "valueType": "Bool",
                "expectedBool": True,
            },
        }, FakeUObject())
        self.assertIsNotNone(dec)
        self.assertEqual(info["ue"], "BTDecorator_Guard")
        self.assertEqual(info["props"]["key"], "bPanic")
        self.assertEqual(info["props"]["condition_type"], "UTGuardConditionType.BLACKBOARD_KEY")
        self.assertEqual(info["props"]["value_type"], "UTBlackboardValueType.BOOL")
        self.assertEqual(str(dec.get_editor_property("key")), "bPanic")

    def test_repeater_decorator_still_works(self):
        dec, info = self.gen.make_decorator({"type": "Repeater", "args": {"NumLoops": 2}}, FakeUObject())
        self.assertIsNotNone(dec)
        self.assertEqual(info["props"]["num_loops"], "(DefaultValue=2)")

    def test_build_parity_subtree(self):
        """整棵小树：ReactiveSelector + Guard + Invert + 黑板任务，验证类映射/服务补挂/报告。"""
        tree = {
            "type": "ReactiveSelector",
            "children": [
                {
                    "type": "Sequence",
                    "decorators": [{
                        "type": "Guard",
                        "args": {"conditionType": "BlackboardKey", "key": "bPanic",
                                 "valueType": "Bool", "expectedBool": True},
                    }],
                    "children": [
                        {"type": "Invert", "children": [
                            {"type": "CheckBlackboard",
                             "args": {"key": "ParityBool", "valueType": "Bool", "expectedBool": True}},
                        ]},
                        {"type": "Log", "args": {"text": "alert"}},
                    ],
                },
                {"type": "Sequence", "children": [
                    {"type": "SetBlackboard",
                     "args": {"key": "ParityFloat", "valueType": "Float", "floatValue": 1.5}},
                    {"type": "CastBestSkill",
                     "args": {"skills": ["skill_a", "skill_b"], "cooldowns": [6.0, 5.0]}},
                ]},
            ],
        }
        bt = FakeUObject()
        comp = self.gen.build(tree, bt, None)
        self.assertIsNotNone(comp)
        self.assertIs(bt.get_editor_property("root_node"), comp)

        created = {entry["node"]: entry["ue"] for entry in self.gen.report["created"]}
        self.assertEqual(created["ReactiveSelector"], "BTComposite_ReactiveSelector")
        self.assertEqual(created["Invert"], "BTComposite_Invert")
        self.assertEqual(created["CheckBlackboard"], "BTTask_CheckBlackboard")
        self.assertEqual(created["SetBlackboard"], "BTTask_SetBlackboard")
        self.assertEqual(created["CastBestSkill"], "BTTask_CastBestSkill")

        decorators = self.gen.report["decorators_applied"]
        self.assertEqual(decorators[0]["applied"][0]["ue"], "BTDecorator_Guard")

        services = self.gen.report["composite_services_readback"]
        self.assertEqual(services[0]["node"], "ReactiveSelector")
        self.assertIn("BTService_ReactiveSelectorDriver", services[0]["services"])
        self.assertFalse(self.gen.report.get("unsupported"))
        self.assertFalse(self.gen.report.get("errors"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
