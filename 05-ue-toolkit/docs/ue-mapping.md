# JSON → UE 行为树 映射

## 已移植节点（14/23）

**计数口径**：23 = `01-behavior-tree` Unity 运行时的节点清单
（组合 4 + 装饰 3 + 基础 4 + 黑板 3 + 战斗 8 + 移动 1）。
v1.3.0 文档写的 `10/23` 是“C++ 自定义任务表”的口径（含 UE 独有的 `LockTarget`、未含
`Sequence`/`Selector`），和 23 节点清单对不上。本版按 23 节点清单重算：
v1.3.0 实际覆盖 11/23，v1.4.0 新增 3 个后为 **14/23**；另外实现了一个 UE 独有任务 `LockTarget`。

| 我们的节点 | UE 类 | 状态 |
|---|---|---|
| `Sequence` | `BTComposite_Sequence`（原生） | ✅ 运行期验证 |
| `Selector` | `BTComposite_Selector`（原生） | ✅ 运行期验证 |
| `Parallel` | `BTComposite_SimpleParallel`（原生） | ✅ 生成 + 结构校验（运行期语义未单独验，见下） |
| `Inverter` | **无原生类（UE 5.8 没有 `BTDecorator_Inverter`）** | ❌ 不可行，见“装饰器脚本化” |
| `Repeater` | `BTDecorator_Loop`（原生装饰器，`NumLoops`） | ✅ 生成 + 持久化 + **运行期生效** |
| `Wait` | `BTTask_Wait`（原生） | ✅ 运行期验证 |
| `IsTargetValid` | `BTTask_IsTargetValid` | ✅ 运行期验证（成功路径） |
| `SelectTarget` | `BTTask_SelectTarget` | ✅ 运行期验证（按类过滤、写黑板） |
| `MoveToTarget` | `BTTask_MoveToTarget` | ✅ 运行期验证（无 NavMesh → 直线退化路径） |
| `CastSkill` | `BTTask_CastSkill` | ✅ 运行期验证（阶段日志 / 命中 / 冷却拒绝） |
| `HitBox` | `BTTask_HitBox` | ✅ 运行期验证（含去重与目标过滤） |
| `EnterStun` | `BTTask_EnterStun` | ✅ 运行期验证 |
| `Die` | `BTTask_Die` | ✅ 编译通过（未单独跑） |
| `ReturnToSpawn` | `BTTask_ReturnToSpawn` | ✅ 运行期验证（回出生点） |
| `Patrol` | `BTTask_Patrol`（v1.4.0 新增 C++） | ✅ 运行期验证（多路径点循环 + 到点等待） |
| （UE 独有）`LockTarget` | `BTTask_LockTarget` | ✅ 运行期验证（锁定标记写回黑板） |

### 未移植的 9 个（如实说明）

| 节点 | 类别 | 原因 / 替代 |
|---|---|---|
| `ReactiveSelector` | 组合 | UE 没有“每帧重评、可抢占”的原生组合；用 `Selector` + Observer Aborts（`Self`/`Both`）+ 黑板装饰器近似 |
| `Inverter` | 装饰 | **UE 5.8 没有 `UBTDecorator_Inverter`**：引擎 `AIModule` 的 19 个原生装饰器里没有它，Python 绑定和 `load_class` 都取不到；UE 装饰器只做“进入节点前的条件闸门”，不反转子节点返回值。唯一 NOT 是装饰器逻辑运算 `FBTDecoratorLogic::Not`（Python 里 `Operation`/`Number` 是 protected 写不了，且只反转条件）。要等价语义只能自定义 C++/Blueprint 任务 |
| `Guard` | 装饰 | 无“2 子节点（条件+主体）”装饰器；用 `BTDecorator_Blackboard`/`BTDecorator_BlueprintBase` + 子节点近似 |
| `Log` | 基础 | 无原生任务；需自定义任务或 Blueprint 任务 |
| `HasTarget` | 基础 | 可用 `IsTargetValid` 近似（本工程已实现后者） |
| `SetBlackboard` | 黑板 | 无原生任务；需自定义任务 |
| `CheckBlackboard` | 黑板 | 用 `BTDecorator_Blackboard` 可表达“条件检查”，但没有对应任务封装 |
| `AddBlackboard` | 黑板 | 无原生任务；需自定义任务 |
| `CastBestSkill` | 战斗 | 需要技能表与评分逻辑；本版只到单技能 `CastSkill` |

## 装饰器脚本化（v1.4.0 实测结论）

**结论：装饰器可以脚本化，但只对 UE 里真实存在的装饰器类成立。**
`Repeater → BTDecorator_Loop` 从 JSON 生成、保存、跨进程回读、运行期生效全部实测通过；
`Inverter → BTDecorator_Inverter` 不可行——UE 5.8 根本没有这个类。

验证脚本：`scripts/probe_decorators.py`（`create` 建资产 / `verify` 新进程回读），
证据：`evidence/bt_decorator_probe_create.json`、`evidence/bt_decorator_probe_verify.json`。

| 问题 | 实测答案 |
|---|---|
| 装饰器是“子节点”吗？ | **不是**。非根节点的装饰器挂在**父组合节点到该子节点的连线**上（`FBTCompositeChild::Decorators`）；根节点的装饰器在 `UBehaviorTree::RootDecorators`。组合节点自身没有 `decorators` 属性（`BTComposite_Selector` 只有 `children` / `services`） |
| Python 能写这些数组吗？ | 能。`get_editor_property("decorators")` → `append` → `set_editor_property("decorators", arr)`；根节点用 `root_decorators` |
| 保存后还在吗？ | 在。`create` 后起**另一个编辑器进程** `verify` 回读，子节点/根节点的 Loop 装饰器与 `NumLoops` 都在 |
| 运行期真的执行吗？ | 真执行。`BT_MonsterDecorRuntime` 的 `SelectTarget` 挂 `Repeater(NumLoops=2)`，日志连续两行 `[BT] SelectTarget=...`（无装饰器时只会执行一次），见 `evidence/ue_runtime_decorator.log` |
| `Inverter` 能映射吗？ | **不能**。`hasattr(unreal, "BTDecorator_Inverter") == False`，`load_class(None, "/Script/AIModule.BTDecorator_Inverter")` 返回 `None`；生成器把它记进构建报告 `unsupported`（`evidence/bt_build_report_inverter.json`），校验器只记 warning、不硬失败 |

实测得到的关键 API 事实：

```python
# 装饰器挂在父节点的 FBTCompositeChild 上；先 append 再挂父节点
dec = unreal.new_object(unreal.BTDecorator_Loop, outer=bt)
value = unreal.ValueOrBBKey_Int32()          # 5.8 的 NumLoops 是结构体，不是 int
value.import_text("(DefaultValue=3)")        # 直接传 int 会报 Cannot nativize 'int' as 'NumLoops'
dec.set_editor_property("num_loops", value)

link = unreal.BTCompositeChild()
link.set_editor_property("child_composite", seq)   # 或 child_task
arr = link.get_editor_property("decorators")
arr.append(dec)
link.set_editor_property("decorators", arr)        # 写回连线
# 再把 link 挂到父组合节点的 children 数组上

# 根节点装饰器
root_arr = bt.get_editor_property("root_decorators")
root_arr.append(loop_dec)
bt.set_editor_property("root_decorators", root_arr)

unreal.EditorAssetLibrary.save_loaded_asset(bt)    # 跨进程回读仍在
```

JSON 写法（`trees/monster_mixed.json`、`trees/monster_decor_runtime.json`）：

```json
{
  "type": "Sequence",
  "decorators": [
    { "type": "Repeater", "args": { "NumLoops": 3 } }
  ],
  "children": []
}
```

生成报告会回读每个装饰器（没有对应的 `get_editor_property` 就记 `<读取失败>`）：

```json
"decorators_applied": [
  {"node": "Selector", "is_root": true,
   "applied": [{"type": "Repeater", "ue": "BTDecorator_Loop",
                "props": {"num_loops": "(DefaultValue=2,Key=\"\")"}}]}
]
```

## `Parallel`（`BTComposite_SimpleParallel`）的结构约束

UE 的 SimpleParallel 不是“任意多子节点并行”，它固定 **2 个子节点**：

1. 第 1 个必须是**单个任务**（主任务，可带装饰器）——跑完就结束并行；
2. 第 2 个必须是**完整子树**（组合节点）——背景行为。

生成器会把 JSON 的 `children` 按顺序装进去，并校验/告警子节点数量和类型；
`validate_bt.py` 额外检查 3 条：子节点数=2、第 1 个是 `BTTask_*`、第 2 个是 `BTComposite_*`。
`finish_mode` 在 5.8 是 `EBTParallelMode`（`ABORT_BACKGROUND` / `WAIT_FOR_BACKGROUND`），Python 可写。

> 本版只验证到“生成 + 结构校验 + 资产回读”（`BT_MonsterMixed` 校验 11/11），
> **没有跑运行期**：SimpleParallel 的中断语义（主任务完成时背景树怎么清理）需要单独设计用例。

`BT_MonsterMixed` 校验通过后的结构回读：

```
Selector{Loop:2}[
  Sequence{Loop:3}[SelectTarget, SimpleParallel[CastSkill, Sequence[Wait]]],
  Patrol
]
```

`num_loops` 的值也会一起比对（`want={'root': [('BTDecorator_Loop', 2)], 'root/0': [('BTDecorator_Loop', 3)]}`）。

## v1.4.0 新增 `BTTask_Patrol` 的行为

| 参数 | 默认 | 说明 |
|---|---|---|
| `PointCount` | 4 | 路径点数量，绕出生点按角度均分 |
| `Radius` | 500 | 巡逻半径（厘米），路径点在出生点周围该半径的圆上 |
| `ArriveDistance` | 60 | 离路径点多近算到达（厘米） |
| `WaitSeconds` | 1.0 | 到点后停留时间（秒） |
| `MoveSpeed` | 300 | 无 NavMesh 时直线移动速度（厘米/秒） |

行为：树实例初始化时缓存 Pawn 出生点（和 `ReturnToSpawn` 同一时机）→ 生成
`(cos θ, sin θ) * Radius` 的 `PointCount` 个点 → 依次前往 → 到点后等待 `WaitSeconds` 再走下一个 →
最后一个点回到第一个点循环；节点永远 `Running`（离开巡逻只能靠父节点中断）。
有 NavData 走 `MoveToLocation`，没有就直线退化。每次到点日志：

```
[BT] Patrol point=2/4 pos=(41,656,0) arrived=1
```

运行期证据（`trees/monster_patrol.json` → `BT_MonsterPatrol`，8 秒）：

```
[BT] Patrol begin spawn=(0,400,0) points=4 radius=300 arrive=60 wait=0.40 speed=600
[BT] Patrol point=1/4 pos=(280,400,0) arrived=1
[BT] Patrol point=2/4 pos=(41,656,0) arrived=1
[BT] Patrol point=3/4 pos=(-252,436,0) arrived=1
[BT] Patrol point=4/4 pos=(-36,148,0) arrived=1
[BT] Patrol point=1/4 pos=(252,364,0) arrived=1
[BT] Patrol point=2/4 pos=(36,652,0) arrived=1
```

## 战斗全链路运行期（v1.3.0）

5 个战斗节点（`MoveToTarget` / `IsTargetValid` / `LockTarget` / `CastSkill` / `ReturnToSpawn`）
接入工具链并跑通完整链路：**选敌 → 锁定 → 移动 → 施放技能（命中）→ 冷却拒绝 → 回出生点**。
证据：`evidence/ue_runtime_full.log`，关键行：

```
[BT] SelectTarget=TargetDummy_0 dist=400
[BT] IsTargetValid target=TargetDummy_0 class=TargetDummy result=ok
[BT] LockTarget target=TargetDummy_0 locked=1 key=bTargetLocked result=ok
[BT] MoveToTarget nav=0 fallback=direct target=TargetDummy_0 dist=400
[BT] MoveToTarget direct arrived dist=120 pos=(280,400,0)
[BT] skill start id=melee_01 duration=1.20s cooldown=3.00s hitRadius=200 dmg=25
[BT] skill phase id=melee_01 name=hit elapsed=0.72s (60%)
[BT] skill hit id=melee_01 target=TargetDummy_0 class=TargetDummy dmg=25
[BT] skill end id=melee_01 elapsed=1.20s
[BT] skill cooldown id=melee_01 remaining=2.80s cooldown=3.00s reject
[BT] ReturnToSpawn begin spawn=(0,400,0) pos=(280,400,0) dist=280 speed=300
[TEST] RESULT t=8.00 hits=2 hp=50 final=(215,400,0) spawn=(0,400,0) distToSpawn=215
```

## 新增节点的行为（v1.3.0）

所有节点的参数都是 `UPROPERTY(EditAnywhere)`，NodeName 为中文（编辑器里显示“移动到目标”等），
每次执行都有 `[BT]` 前缀的 `UE_LOG`。

| 节点 | 参数 | 行为 |
|---|---|---|
| `MoveToTarget` | `TargetKey`(FName)、`StopDistance`、`MoveSpeed` | 读黑板目标 → 有 NavData 时 `MoveToActor`；没有 NavigationSystem/NavMesh 时退化为直线移动（`AddActorWorldOffset`，每帧按速度推进且不冲过 `StopDistance`）→ 到达返回 Succeeded，否则 Running |
| `IsTargetValid` | `TargetKey`、`TargetClass`（可选） | 空 / 已销毁 / 类不匹配 → Failed，否则 Succeeded。日志带失败原因 `empty / destroyed / class_mismatch` |
| `LockTarget` | `TargetKey`、`LockKey`(Bool 键) | 目标有效 → 锁定标记写回黑板并 Succeeded；无效 → 解锁并 Failed |
| `CastSkill` | `SkillId`(FName)、`Duration`、`Cooldown`、`HitRadius`、`Damage`、`TargetClass` | `Duration*0.6` 时做一次球形判定（复用 HitBox 的 Actor 去重 + 目标类过滤，`ApplyDamage`）→ `Duration` 时 Succeeded。同一任务实例按**施放结束时间**记冷却，冷却中直接 Failed 并打印剩余秒数 |
| `ReturnToSpawn` | `ArriveDistance`、`MoveSpeed` | 树实例首次初始化时缓存出生点；朝出生点移动（有 NavData 走路径，否则直线退化），到达返回 Succeeded |
| `Patrol` | `PointCount`、`Radius`、`ArriveDistance`、`WaitSeconds`、`MoveSpeed` | 见上节 |

运行期验证用的最小 AI Pawn 是 `ATestAgentPawn`（球形根组件 + Pawn 碰撞），runner 是
`ARuntimeTestRunnerFull`（spawn Dummy + AIController + Pawn，加载可配置的行为树跑 `RunSeconds` 秒；
`DestroyTargetAt > 0` 时到点销毁 Dummy，模拟“目标清空”）。

## 复合节点

| 我们的节点 | UE 类 | 状态 |
|---|---|---|
| `Sequence` | `BTComposite_Sequence` | ✅ 实测 |
| `Selector` | `BTComposite_Selector` | ✅ 实测 |
| `Parallel` | `BTComposite_SimpleParallel` | ✅ 生成 + 结构校验（v1.4.0），运行期语义未单独验 |
| `Wait` | `BTTask_Wait`（`wait_time` 是结构体） | ✅ 实测含回读 |
| 战斗/巡逻节点 | C++ 自定义任务 | ✅ 已实现（见上表） |

## UE 5.8 实测 API

```python
bt = unreal.AssetToolsHelpers.get_asset_tools().create_asset("BT_X", "/Game/AI", unreal.BehaviorTree, None)
seq = unreal.new_object(unreal.BTComposite_Sequence, outer=bt)   # outer 必须是 bt
child = unreal.BTCompositeChild(); child.set_editor_property("child_task", task)
arr = seq.get_editor_property("children"); arr.append(child); seq.set_editor_property("children", arr)
bt.set_editor_property("root_node", seq)
unreal.EditorAssetLibrary.save_loaded_asset(bt)
```

装饰器 API 见上文“装饰器脚本化”；`ValueOrBBKey_Int32` / `ValueOrBBKey_Float` 都是
`import_text("(DefaultValue=N)")` 写入。

## 七个坑

| 坑 | 现象 | 解法 |
|---|---|---|
| `wait_time` 结构体 | `Cannot nativize 'float' as 'ValueOrBBKey_Float'` | `v = unreal.ValueOrBBKey_Float(); v.import_text("(DefaultValue=1.5)")` |
| `NumLoops` 结构体 | `Cannot nativize 'int' as 'NumLoops'` | 同上，用 `unreal.ValueOrBBKey_Int32()`；`bt_from_json.py` 的 `int_props`/装饰器映射已处理 |
| 装饰器不是子节点 | `comp.get_editor_property("decorators")` 直接报 “Failed to find property” | 挂父节点的 `FBTCompositeChild::Decorators`；根节点用 `bt.root_decorators` |
| `Inverter` 无类 | `module 'unreal' has no attribute 'BTDecorator_Inverter'` | 没有等价原生类，生成器标 unsupported（见上文） |
| outer 传 None | 节点不归属/失败 | `outer=bt` |
| 资产已存在 | `create_asset` 返回 None | 先 `load_asset`，清 `root_node`/`root_decorators` 再重建 |
| FName 属性 | `set_editor_property("target_key", "TargetActor")` 静默失败 | 传 `unreal.Name(...)`；生成报告里用 `props_applied` 回读确认 |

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

在 `scripts/bt_from_json.py` 的 `CUSTOM_TASKS` 里注册类路径与参数映射，然后 JSON 里直接用 `type`：

```python
CUSTOM_TASKS = {
    "CastSkill": {"class": "/Script/UETasks.BTTask_CastSkill",
                  "props": {"duration": "duration", "cooldown": "cooldown",
                            "hitRadius": "hit_radius", "damage": "damage"},
                  "str_props": {"skillId": "skill_id"},              # FName 用 str_props
                  "class_props": {"targetClass": "target_class"}},   # TSubclassOf 用 class_props
    "Patrol": {"class": "/Script/UETasks.BTTask_Patrol",
               "int_props": {"PointCount": "point_count"},           # int32 用 int_props
               "props": {"Radius": "radius", "ArriveDistance": "arrive_distance",
                         "WaitSeconds": "wait_seconds", "MoveSpeed": "move_speed"}},
}
```

装饰器在 `DECORATORS` 里注册（`Repeater` 已有）；引擎没有的类放进 `UNSUPPORTED_DECORATORS`，
构建报告会写清楚原因，不静默跳过。

生成后 `trees/bt_build_report.json` 的 `props_applied` / `decorators_applied` 会回读实际属性值，
避免“参数没写进去但树看起来正常”。
