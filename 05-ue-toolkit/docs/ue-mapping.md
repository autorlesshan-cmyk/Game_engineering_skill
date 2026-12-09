# JSON → UE 行为树 映射

## 已移植节点（10/23）

| 我们的节点 | C++ 类 | 状态 |
|---|---|---|
| `Wait` | `BTTask_Wait`（原生） | ✅ 运行期验证 |
| `HitBox` | `BTTask_HitBox` | ✅ 运行期验证（含去重与目标过滤） |
| `SelectTarget` | `BTTask_SelectTarget` | ✅ 运行期验证（按类过滤、写黑板） |
| `EnterStun` | `BTTask_EnterStun` | ✅ 运行期验证 |
| `Die` | `BTTask_Die` | ✅ 编译通过（未单独跑） |
| `MoveToTarget` | `BTTask_MoveToTarget` | ✅ 运行期验证（无 NavMesh → 直线退化路径） |
| `IsTargetValid` | `BTTask_IsTargetValid` | ✅ 运行期验证（成功路径） |
| `LockTarget` | `BTTask_LockTarget` | ✅ 运行期验证（锁定标记写回黑板） |
| `CastSkill` | `BTTask_CastSkill` | ✅ 运行期验证（阶段日志 / 命中 / 冷却拒绝） |
| `ReturnToSpawn` | `BTTask_ReturnToSpawn` | ✅ 运行期验证（回出生点） |

全链路运行期日志（`trees/monster_full.json` → `BT_MonsterFull`，`evidence/ue_runtime_full.log`）：

```
[BT] SelectTarget=TargetDummy_0 dist=400
[BT] IsTargetValid target=TargetDummy_0 class=TargetDummy result=ok
[BT] LockTarget target=TargetDummy_0 locked=1 key=bTargetLocked result=ok
[BT] MoveToTarget nav=0 fallback=direct target=TargetDummy_0 dist=400
[BT] MoveToTarget direct arrived dist=120 pos=(280,400,0)
[BT] skill start id=melee_01 duration=1.20s cooldown=3.00s hitRadius=200 dmg=25
[BT] skill phase id=melee_01 name=hit elapsed=0.72s (60%)
[BT] skill hit id=melee_01 target=TargetDummy_0 class=TargetDummy dmg=25
[BT] skill hits id=melee_01 hits=1 dmg=25 radius=200
[BT] skill end id=melee_01 elapsed=1.20s
[BT] skill cooldown id=melee_01 remaining=2.80s cooldown=3.00s reject
[BT] ReturnToSpawn begin spawn=(0,400,0) pos=(280,400,0) dist=280 speed=300
[BT] ReturnToSpawn direct arrived dist=80 pos=(80,400,0)
[TEST] RESULT t=8.00 hits=2 hp=50 final=(215,400,0) spawn=(0,400,0) distToSpawn=215
```

## 新增 5 个节点的行为（v1.3.0）

所有节点的参数都是 `UPROPERTY(EditAnywhere)`，NodeName 为中文（编辑器里显示“移动到目标”等），
每次执行都有 `[BT]` 前缀的 `UE_LOG`。

| 节点 | 参数 | 行为 |
|---|---|---|
| `MoveToTarget` | `TargetKey`(FName, 默认 `TargetActor`)、`StopDistance`、`MoveSpeed` | 读黑板目标 → 有 NavData 时 `AAIController::MoveToActor`；**没有 NavigationSystem/NavMesh 时退化为直线移动**（`AddActorWorldOffset`，每帧按速度推进且不冲过 `StopDistance`）→ 到达 `StopDistance` 返回 Succeeded，否则 Running。日志：`MoveToTarget begin/nav=0 fallback=direct/direct pos=.../arrived` |
| `IsTargetValid` | `TargetKey`、`TargetClass`（可选） | 空 / 已销毁 / 类不匹配 → Failed，否则 Succeeded。日志带失败原因 `empty / destroyed / class_mismatch` |
| `LockTarget` | `TargetKey`、`LockKey`(Bool 键，默认 `bTargetLocked`) | 目标有效 → 把锁定标记写回黑板并 Succeeded；目标无效 → 解锁（写 false）并 Failed |
| `CastSkill` | `SkillId`(FName)、`Duration`、`Cooldown`、`HitRadius`、`Damage`、`TargetClass`（可选） | 进入时记录开始 → `Duration * 0.6` 时做一次球形判定（复用 HitBox 的 **Actor 去重 + 目标类过滤**，`ApplyDamage`）→ `Duration` 时 Succeeded。同一任务实例按**施放结束时间**记冷却，冷却中直接 Failed 并打印剩余秒数。日志：`skill start / phase / hit / hits / end / cooldown ... reject` |
| `ReturnToSpawn` | `ArriveDistance`、`MoveSpeed` | 树实例第一次初始化（BeginPlay 后的首次树 tick，此时 Pawn 还在出生点）缓存 `GetActorLocation()`；朝出生点移动（有 NavData 走路径，否则直线退化），到达 `ArriveDistance` 返回 Succeeded |

运行期验证用的最小 AI Pawn 是 `ATestAgentPawn`（球形根组件 + Pawn 碰撞），
runner 是 `ARuntimeTestRunnerFull`（spawn Dummy + AIController + Pawn，加载 `/Game/AI/BT_MonsterFull` 跑 8 秒）。

## 复合节点

| 我们的节点 | UE 类 | 状态 |
|---|---|---|
| `Sequence` | `BTComposite_Sequence` | ✅ 实测 |
| `Selector` | `BTComposite_Selector` | ✅ 实测 |
| `Parallel` | `BTComposite_SimpleParallel` | ✅ 已映射（未单独实测） |
| `Wait` | `BTTask_Wait`（`wait_time` 是结构体） | ✅ 实测含回读 |
| `SelectTarget` 等战斗节点 | C++ 自定义任务 | ✅ 已实现（见上表） |

## UE 5.8 实测 API

```python
bt = unreal.AssetToolsHelpers.get_asset_tools().create_asset("BT_X", "/Game/AI", unreal.BehaviorTree, None)
seq = unreal.new_object(unreal.BTComposite_Sequence, outer=bt)   # outer 必须是 bt
child = unreal.BTCompositeChild(); child.set_editor_property("child_task", task)
arr = seq.get_editor_property("children"); arr.append(child); seq.set_editor_property("children", arr)
bt.set_editor_property("root_node", seq)
unreal.EditorAssetLibrary.save_loaded_asset(bt)
```

## 四个坑

| 坑 | 现象 | 解法 |
|---|---|---|
| `wait_time` 结构体 | `Cannot nativize 'float' as 'ValueOrBBKey_Float'` | `v = unreal.ValueOrBBKey_Float(); v.import_text("(DefaultValue=1.5)")` |
| outer 传 None | 节点不归属/失败 | `outer=bt` |
| 资产已存在 | `create_asset` 返回 None | 先 `load_asset`，清 `root_node` 再重建 |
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
}
```

生成后 `trees/bt_build_report.json` 的 `props_applied` 会回读每个节点的实际属性值，
避免“参数没写进去但树看起来正常”。
