# JSON → UE 行为树 映射

## 已移植节点（5/23）

| 我们的节点 | C++ 类 | 状态 |
|---|---|---|
| `Wait` | `BTTask_Wait`（原生） | ✅ 运行期验证 |
| `HitBox` | `BTTask_HitBox` | ✅ 运行期验证（含去重与目标过滤） |
| `SelectTarget` | `BTTask_SelectTarget` | ✅ 运行期验证（按类过滤、写黑板） |
| `EnterStun` | `BTTask_EnterStun` | ✅ 运行期验证 |
| `Die` | `BTTask_Die` | ✅ 编译通过（未单独跑） |

运行期日志（`evidence/ue_runtime_combat.log`）：

```
[BT] SelectTarget=TargetDummy_0 dist=200
[BT] HitBox hits=1 dmg=25.0
[BT] EnterStun 0.20s
[TEST] RESULT hits=13 hp=-225.0
```


| 我们的节点 | UE 类 | 状态 |
|---|---|---|
| `Sequence` | `BTComposite_Sequence` | ✅ 实测 |
| `Selector` | `BTComposite_Selector` | ✅ 实测 |
| `Parallel` | `BTComposite_SimpleParallel` | ✅ 已映射（未单独实测） |
| `Wait` | `BTTask_Wait`（`wait_time` 是结构体） | ✅ 实测含回读 |
| `SelectTarget` 等战斗节点 | 无原生任务 | ⚠️ 需自定义 Blueprint 任务 |

## UE 5.8 实测 API

```python
bt = unreal.AssetToolsHelpers.get_asset_tools().create_asset("BT_X", "/Game/AI", unreal.BehaviorTree, None)
seq = unreal.new_object(unreal.BTComposite_Sequence, outer=bt)   # outer 必须是 bt
child = unreal.BTCompositeChild(); child.set_editor_property("child_task", task)
arr = seq.get_editor_property("children"); arr.append(child); seq.set_editor_property("children", arr)
bt.set_editor_property("root_node", seq)
unreal.EditorAssetLibrary.save_loaded_asset(bt)
```

## 三个坑

| 坑 | 现象 | 解法 |
|---|---|---|
| `wait_time` 结构体 | `Cannot nativize 'float' as 'ValueOrBBKey_Float'` | `v = unreal.ValueOrBBKey_Float(); v.import_text("(DefaultValue=1.5)")` |
| outer 传 None | 节点不归属/失败 | `outer=bt` |
| 资产已存在 | `create_asset` 返回 None | 先 `load_asset`，清 `root_node` 再重建 |

## 黑板键（已打通）

`unreal` 模块不暴露 `BlackboardKeyType_*` 子类，但可以**按路径加载**：

```python
cls = unreal.load_class(None, "/Script/AIModule.BlackboardKeyType_Object")
kt  = unreal.new_object(cls, outer=bb)          # outer 用 bb，保证随资产保存
entry = unreal.BlackboardEntry()
entry.set_editor_property("entry_name", "TargetActor")
entry.set_editor_property("key_type", kt)
arr = bb.get_editor_property("keys"); arr.append(entry); bb.set_editor_property("keys", arr)
bb.modify(); bb.post_edit_change()              # 关键：不调用则改动不落盘
```

支持的类型：Object / Float / Vector / Bool / Int / String / Name / Class / Rotator / Enum。

## 扩展自定义任务

```python
if kind == "SelectTarget":
    cls = unreal.load_class(None, "/Game/AI/Tasks/BTTask_SelectTarget.BTTask_SelectTarget_C")
    return unreal.new_object(cls, outer=bt), "BTTask_SelectTarget"
```
树仍是数据，行为交给蓝图实现。
