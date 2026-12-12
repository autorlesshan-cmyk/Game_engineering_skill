# JSON → UE 行为树 映射

## 已移植节点（23/23）

**计数口径**：23 = `01-behavior-tree` Unity 运行时的节点清单
（组合 4 + 装饰 3 + 基础 4 + 黑板 3 + 战斗 8 + 移动 1）。
v1.5.0 把 v1.4.0 剩下的 9 个节点补齐，**23/23 全部有 UE 实现并做过运行期或结构验证**；
其中 `Inverter` 用自定义复合节点 `BTComposite_Invert` 做等价替代（UE 5.8 没有原生 Inverter）。
v1.6.0 不改节点清单，只给 `CastSkill` 补 `animEnd` 动画覆盖参数，并把验收分层固化成
`docs/acceptance-matrix.md`（L1 结构 / L2 行为 / L3 动画 / L4 生命周期 / L5 打包）。
另有 UE 侧额外实现的 `LockTarget`（不计入 23，运行期已验）。

**类型口径**：

| 标注 | 含义 |
|---|---|
| **原生** | UE 5.8 自带节点/装饰器，生成器只负责创建和挂接 |
| **自定义** | 本工程 C++ 实现的 `UBTTaskNode` / `UBTCompositeNode` / `UBTDecorator`，语义与 Unity 节点对齐 |
| **等价替代** | UE 没有同名原生节点，用不同机制实现等价语义（文档里写明差异） |

| # | 类别 | 我们的节点 | UE 类 | 类型 | 验证 |
|---|---|---|---|---|---|
| 1 | 组合 | `Sequence` | `BTComposite_Sequence` | 原生 | ✅ 运行期 |
| 2 | 组合 | `Selector` | `BTComposite_Selector` | 原生 | ✅ 运行期 |
| 3 | 组合 | `Parallel` | `BTComposite_SimpleParallel` | 原生 | ✅ 生成 + 结构校验（运行期语义未单独验） |
| 4 | 组合 | `ReactiveSelector` | `BTComposite_ReactiveSelector` | **等价替代**（自定义复合 + 内置驱动服务） | ✅ 运行期抢占 |
| 5 | 装饰 | `Inverter` | `BTComposite_Invert` | **等价替代**（UE 无 Inverter，改用单子节点复合） | ✅ 运行期双向反转 |
| 6 | 装饰 | `Repeater` | `BTDecorator_Loop` | 原生（装饰器） | ✅ 运行期（NumLoops=2） |
| 7 | 装饰 | `Guard` | `BTDecorator_Guard` | **等价替代**（UE 装饰器是“连线闸门”，没有条件+主体双子节点） | ✅ 运行期条件失效回退；TargetValid 变体结构校验 |
| 8 | 基础 | `Wait` | `BTTask_Wait` | 原生 | ✅ 运行期 |
| 9 | 基础 | `Log` | `BTTask_Log` | 自定义 | ✅ 运行期 |
| 10 | 基础 | `HasTarget` | `BTTask_HasTarget` | 自定义 | ✅ 运行期（有目标/无目标） |
| 11 | 基础 | `IsTargetValid` | `BTTask_IsTargetValid` | 自定义 | ✅ 运行期 |
| 12 | 黑板 | `SetBlackboard` | `BTTask_SetBlackboard` | 自定义 | ✅ 运行期（Float/Int/Bool/Object） |
| 13 | 黑板 | `CheckBlackboard` | `BTTask_CheckBlackboard` | 自定义 | ✅ 运行期（pass/fail 双向） |
| 14 | 黑板 | `AddBlackboard` | `BTTask_AddBlackboard` | 自定义 | ✅ 运行期（10 → 15） |
| 15 | 战斗 | `SelectTarget` | `BTTask_SelectTarget` | 自定义 | ✅ 运行期 |
| 16 | 战斗 | `MoveToTarget` | `BTTask_MoveToTarget` | 自定义 | ✅ 运行期（无 NavMesh 直线退化） |
| 17 | 战斗 | `CastSkill` | `BTTask_CastSkill` | 自定义 | ✅ 运行期（阶段/命中/冷却拒绝 + v1.6.0 animEnd 切回进度） |
| 18 | 战斗 | `CastBestSkill` | `BTTask_CastBestSkill` | 自定义 | ✅ 运行期（冷却跳过/全冷却失败/命中；v1.7.0 多 AI 冷却隔离） |
| 19 | 战斗 | `HitBox` | `BTTask_HitBox` | 自定义 | ✅ 运行期 |
| 20 | 战斗 | `EnterStun` | `BTTask_EnterStun` | 自定义 | ✅ 运行期（v1.7.0：延迟硬直 + 打断施放 interrupt_cast） |
| 21 | 战斗 | `Die` | `BTTask_Die` | 自定义 | ✅ 运行期（v1.7.0：自毁 + 其他 AI 不受影响，remaining_ai 日志） |
| 22 | 战斗 | `ReturnToSpawn` | `BTTask_ReturnToSpawn` | 自定义 | ✅ 运行期 |
| 23 | 移动 | `Patrol` | `BTTask_Patrol` | 自定义 | ✅ 运行期 |
| — | 额外 | `LockTarget`（UE 侧额外） | `BTTask_LockTarget` | 自定义 | ✅ 运行期 |

全部 23 个节点都出现在 `trees/monster_parity.json` 里（`ReactiveSelector` 为根，
`Inverter`/`Guard`/`Repeater` 用复合/装饰器形态），生成报告 `bt_build_report_parity.json`
的 `created` 覆盖 23 类节点，校验报告 13/13 全 true。

## animEnd 动画覆盖（CastSkill，v1.6.0 模拟 → v1.9.0 真实动画）

Unity 侧语义：技能只使用绑定动画剪辑的前 `animEnd`（0~1）比例；收招的“切回 idle”延后到
动画进度到达 `animEnd` 再执行，避免硬切（Unity 实测切回时 `animNorm=0.395/0.400`，见
`behavior-skill-v2/docs/animation-alignment.md`）。

**v1.9.0 起两条时钟**：

| 时钟 | 触发 | `animNorm` | 日志 |
|---|---|---|---|
| **real** | 节点配置 `AnimSequence` 软引用，且 AI Pawn 有 `SkeletalMeshComponent`、剪辑加载成功 | `UAnimSingleNodeInstance::GetCurrentTime()` / `AnimSequence::GetPlayLength()`（真实播放进度） | `clock=real play=1 animtime=1` |
| **simulated**（v1.6.0 回退） | 未配置动画资产 / 加载播放失败 | 施放经过时间 / `AnimLength` | `clock=simulated play=0 animtime=0` |

`BTTask_CastSkill` 参数（v1.9.0 全量）：

| 参数 | 类型 | 默认 | 行为 |
|---|---|---|---|
| `AnimSequence` | TSoftObjectPtr<UAnimSequence> | None | **真实动画剪辑**；配置后走 real 时钟，`AnimLength` 取 `GetPlayLength()` |
| `IdleSequence` | TSoftObjectPtr<UAnimSequence> | None | 切回时真实播放的 idle 动画（real 路径） |
| `AnimClipName` | FName | None | 绑定剪辑名，只用于日志/对照 |
| `AnimLength` | float | 0 | simulated 回退路径的剪辑长度；real 路径被真实长度覆盖（日志 `configLen=`）；`<=0` 时按 `Duration / AnimEnd` 反推 |
| `AnimEnd` | float | 1.0 | 只用前多少比例（0~1）；收招切回延后到该进度 |
| `RetractDuration` | float | 0.5 | 收招时长：`Duration - RetractDuration` 起提交“切回 idle”事件 |

行为（两条时钟一致）：

- 收招事件提交时若 `animNorm < AnimEnd`，挂起并打 `[BT] animEnd defer ...`（带 `clock=real|simulated`）；
- 到点执行挂起的切回并打 `[BT] animEnd switch ... reason=anim-end`（real 路径另有
  `[BT] animEnd real seq=AS_Combo_02 animLen=4.250s animNorm=0.400 animEnd=0.400` 汇总行）；
- 技能结束仍未到点（剪辑比技能长 / animEnd 太大）→ 结束前强制切回，`reason=skill-end`，如实记录实际进度；
- real 路径切回 idle 时真实 `PlayAnimation(IdleSequence, true)`（`playIdle=1`）；
- `animEnd` 只限制终点，**不改命中判定**（仍是 `Duration * 0.6` 的球形判定）。

运行期实测（v1.9.0，`BT_MonsterAnimEnd` + `AS_Combo_02` 4.250s）：defer 1.400s/`animNorm=0.329`
→ switch 1.700s/`animNorm=0.400`（5/5，`animtime=1 playIdle=1`）；未配置动画的 `BT_MonsterFull`
回退 `clock=simulated` 仍可用。证据 `evidence/ue_runtime_realanim.log`，机器断言
`scripts/verify_realanim.py`（36/36 PASS）。参数与实现细节见 `docs/verification.md` 的 v1.9.0 小节。

## v1.5.0 新增的 9 个节点

所有节点的参数都是 `UPROPERTY(EditAnywhere)`、NodeName 为中文，执行时打印 `[BT]` 前缀日志。

### 黑板三件套

| 节点 | 参数 | 行为 |
|---|---|---|
| `SetBlackboard` | `Key`、`ValueType`(Float/Int/Bool/Object)、`FloatValue`/`IntValue`/`BoolValue`、`ObjectSourceKey` | 按类型写黑板；Object 类型从 `ObjectSourceKey` 复制（通常就是 `TargetActor`）。日志回读写入值 |
| `CheckBlackboard` | `Key`、`ValueType`、`CompareOp`(Equal/NotEqual/…)、期望值与 `Tolerance`；Object 可选 `ExpectedObjectKey` | 按类型比较，相等/满足关系 → Succeeded，否则 Failed；Object 未配 `ExpectedObjectKey` 时只要求目标存在且有效 |
| `AddBlackboard` | `Key`、`ValueType`(Float/Int)、`Delta`/`IntDelta` | 数值自增并回读前后值（`before=10 after=15`） |

> Unity 只用 `double/bool/object` 三种值；UE 黑板键是强类型的，所以节点上显式声明
> `ValueType`，由任务调用对应的 `SetValueAsFloat/Int/Bool/Object`。

### 基础两件

| 节点 | 参数 | 行为 |
|---|---|---|
| `HasTarget` | `TargetKey`、可选 `TargetClass` | 读黑板目标：非空且有效（可选类过滤）→ Succeeded，否则 Failed；日志区分 `None / destroyed / class_mismatch` |
| `Log` | `Text`(FString)、`bLogWarning` | 打一条 `[BT] <Text>`，永远 Succeeded |

### `ReactiveSelector`（等价替代）

- 类：`UBTComposite_ReactiveSelector`（`/Script/UETasks.BTComposite_ReactiveSelector`）
- 行为：选中低优先级分支后，**内置驱动服务每帧从第一个子节点重评**；一旦更高优先级分支的
  **装饰器条件**从“不通过”变成“通过”，就 `RequestExecution(..., Aborted)` 抢占：中断并复位
  正在跑的低优先级分支，从该分支重新开始执行。
- “可用”的判定沿用 UE 的装饰器条件（`DoDecoratorsAllowExecution`）：
  有装饰器 → 条件全部通过才可用；没有装饰器 → 视为始终可用。
- 驱动：`UBTService_ReactiveSelectorDriver` 作为组合节点的 `Services` 默认子对象存在，
  `bTickIntervals=false` 每帧 tick（不是每 0.5s）。C++ 构造函数挂载，`InitializeFromAsset` 兜底，
  生成器也会回读 `services`（报告字段 `composite_services_readback`）。
- 参数：`bEnablePreemption`（关掉后退化为普通 Selector，对照用）、`bLogPreemption`。
- 与 Unity `ReactiveSelector` 的差异（如实）：
  - Unity 每帧会真正 tick 第一个子节点；UE 的“可用”只能是条件闸门，所以**条件要写成装饰器**
    （如 `Guard`），不能指望“子节点跑一趟才知道行不行”；
  - UE 抢占是“中断旧分支 + 从高优先级分支重新搜索”，旧分支的内部状态会复位
    （Unity 里普通 Selector 粘住的 Running 节点不会被复位，这是 ReactiveSelector 的差异点，也是它的目的）。
- 运行期证据：`[BT] ReactiveSelector preempt activeChild=1 preemptChild=0 depth=0 result=abort-old-branch`。

### `Guard`（等价替代）

- 类：`UBTDecorator_Guard`（`/Script/UETasks.BTDecorator_Guard`），挂在“父组合 → 分支”的连线上。
- 行为：
  - **激活闸门**：`CalculateRawConditionValue` 为 false 时该分支不会进入；
  - **运行期守卫**：`FlowAbortMode=Self`，分支激活后装饰器作为可 tick 的 aux 节点每帧检查，
    条件一旦从“通过”变“不通过”，`ConditionalFlowAbort` 请求停用本分支 → 分支被打断/复位，
    等价于 Unity `Guard` 的“条件失效 → 子节点 Reset → 返回 Failure”。
- 条件来源 `ConditionType`：
  - `BlackboardKey`：`Key` + `ValueType` + `CompareOp` + 期望值（运行期用这个变体验证）；
  - `TargetValid`：读 `TargetKey` 的目标 Actor，存在 + 有效 +（可选）类过滤（结构校验覆盖）。
- 恢复“通过”时 Guard **不主动抢占**（Self 只管自己）；要抢占低优先级分支请把分支放到
  `ReactiveSelector` 下。这样两个节点的职责正好和 Unity 一致：Guard 管“失效回退”，
  ReactiveSelector 管“高优先级可用时抢占”。
- 运行期证据：`[BT] Guard condition lost key=bPanic(Bool) -> abort branch (branch result=failed, reset)`
  之后同一帧重新进入低优先级分支（`[BT] logic-cycle-start`）。

### `Invert`（等价替代）

- 类：`UBTComposite_Invert`（`/Script/UETasks.BTComposite_Invert`），**单子节点**复合。
- 行为：子节点 Succeeded ↔ Failed 互换；Running 原样；Aborted（父节点抢占）不反转。
- 参数：`bInvertResult`（关掉后变成“透传单子节点”，对照用）、`bLogResult`。
- 实现：反转在 `NotifyNodeDeactivation`（搜索离开本节点、结果向上冒泡之前）里做，
  所以**任务子节点和整棵子树子节点都覆盖**（子树在 UE 里是组合节点，走的是同一条结果冒泡路径）。
- v1.4.0 曾验证“用装饰器 `BTDecorator_Inverter` 映射”不可行（引擎无此类、装饰器只做条件闸门）；
  v1.5.0 改用复合节点，是真正的“反转返回值”等价物。
- 运行期证据（双向）：
  `[BT] Invert child=Failed -> Succeeded`、`[BT] Invert child=Succeeded -> Failed`，
  后者后面紧跟 `[BT] invert-success-fallback`（父 Selector 正确看到 Failed 走了兜底）。

### `CastBestSkill`

- 类：`UBTTask_CastBestSkill`；参数：`SkillIds`（`TArray<FString>`，顺序即优先级）、
  `SkillCooldowns`（`TArray<float>`，与 SkillIds 下标对齐，缺省用 `DefaultCooldown`）、
  `Duration`、`HitRadius`、`Damage`、`TargetClass`。
- 行为：按顺序挑第一个“不在冷却”的技能施放（按 `Duration*0.6` 做一次球形命中判定、
  `Duration` 结束返回 Succeeded）；**全部在冷却 → 直接 Failed**（不做排队等待，和 Unity 一致）；
  施放结束（或被打断）时登记冷却。
- 冷却记账：`UUTSkillCooldownSubsystem`（**GameInstance 子系统**），`TMap<Owner, TMap<SkillId, EndTime>>`，
  同一 AI 的多个技能节点/多棵子树共享；从施放结束起算，打断也算一次。
- 日志字段（v1.7.0 起全部带 `ai=<PawnName>`，便于把多 AI 的行归属到具体 AI）：
  `[BT] CastBestSkill select ai=... index=... id=... skipped_cooling=...` /
  `skip ai=... id=... cooling remaining=...s` / `start ai=... id=...` /
  `hit ai=... target=...` / `all_cooling ai=...`。
- 运行期证据（12 秒，单 AI）：
  - 首次 `select index=0 id=skill_a skipped_cooling=0` → 命中 `dummy hit dmg=10 hits=1`；
  - 冷却后 `skip id=skill_a cooling remaining=3.92s` → `select index=1 id=skill_b skipped_cooling=1`；
  - 双冷却 `skip skill_a remaining=1.51s` + `skip skill_b remaining=2.99s` →
    `all_cooling skills=2 skipped=2 result=failed`；
  - 冷却结束 `select index=0 id=skill_a skipped_cooling=0`（再次轮到高优先技能）。
- **多 AI 冷却隔离（v1.7.0）**：4 个 AI 各自跑同一棵 `BT_MonsterMulti`（`CastBestSkill` cooldowns
  `skill_a=6s / skill_b=5s`），行为树错开 0.8s 启动。实测 10 秒
  `[TEST] multi ai=4 casts=13 hits=13 minDist=169.7 overlap_pairs=0 alive=4 targets_ok=4
  dummy_hits=13 hits_consistent=1`，逐 AI `skill_a=2/2/2/1`、`skill_b=2/2/1/1`。
  隔离证据：同一 1s 窗口内 `[BT] CastBestSkill start ai=TestAgentPawn_1 id=skill_a` 与
  `[BT] CastBestSkill skip ai=TestAgentPawn_0 id=skill_a cooling remaining=5.80s` 并存——
  若冷却全局共享，AI1 不可能在 AI0 冷却期间开始同一技能。证据 `evidence/ue_runtime_l4.log`。
- **多 AI 规模（v1.8.0，8 AI / 30s）**：8 个 AI 跑同一棵 `BT_MonsterSwarm8`（结构同
  `BT_MonsterMulti`，`MoveToTarget.stopDistance=180` → 8 等分圆上相邻间距 137.77cm ≈ 1.377m）。
  实测 30 秒 `[TEST] multi ai=8 casts=59 hits=59 minDist=137.8 overlap_pairs=0 samples=120
  alive=8 targets_ok=8 anomalies=0 nan=0 cooldown_iso_samples=196`，逐 AI
  `casts=8/8/8/8/8/7/6/6`、`hits=8/8/8/8/8/7/6/6`；冷却隔离运行时采样 196 次 +
  `[BT] CastBestSkill start ...` / `skip ... remaining=5.80s` 窗口证据。
  AI 数量由 `AiCount` 参数化（默认 8，可扩 16），证据 `evidence/ue_runtime_swarm8.log`。

## v1.7.0 L4 相关的节点语义补充

### `EnterStun`（延迟硬直 + 打断记账）

- 类：`UBTTask_EnterStun`；参数 `Seconds`（默认 0.6s）。
- 行为（v1.7.0 起）：进入时 `StopMovementImmediately`，任务 `InProgress` 持续 `Seconds` 秒，
  到点返回 Succeeded；被更高优先级分支打断时打 `[BT] EnterStun interrupted self=... result=...`。
- 打断记账：进入时向 `UUTSkillCooldownSubsystem::TakeLastInterruptedCast` 取“最近一次被打断的技能”，
  打 `[BT] EnterStun self=<Pawn> seconds=0.40 interrupt_cast=1 skill=<SkillId>`；
  “被打断技能”由 `BTTask_CastSkill`/`BTTask_CastBestSkill` 的 `OnTaskFinished(Aborted)` 写入。
- 与 Unity 的差异（如实）：UE 侧没有 CharacterMovement 的测试 Pawn，硬直只保证“停移动 + 任务占位”，
  没有 movement mode/输入禁用。
- 运行期证据（v1.7.0）：`[BT] skill interrupted id=melee_01 cast=1 result=2` →
  `[BT] EnterStun ... interrupt_cast=1 skill=melee_01` → `EnterStun end` → `stun-branch-exit` →
  `Guard condition lost key=bStunned(Bool) -> abort branch`。

### `Die`（自毁 + remaining_ai）

- 类：`UBTTask_Die`；无参数。
- 行为（v1.7.0 起）：先 `OwnerComp.StopTree()`，再销毁自身 Pawn；销毁前打
  `[BT] Die self=<Pawn> remaining_ai=<N>`（N = 世界里其他“有 Possess Pawn 的 AAIController”数量，
  用于验证其他 AI 是否还活着），销毁后补 `[BT] Die destroyed self_valid=0 remaining_ai=<N>`。
- 运行期证据（v1.7.0）：`[BT] Die self=TestAgentPawn_0 remaining_ai=1`；
  `[TEST] die RESULT ... self_destroyed=1 self_tree_running=0 other_ai_alive=1
  other_moved_after_die=1 other_casts_after_die=2 other_hits_after_die=2`。
- 未验：AIController 本身的回收/复用时序（只停了树、销毁了 Pawn）。

### `CastSkill` 的打断语义（v1.7.0 补充）

- 打断时 `OnTaskFinished(Aborted)`：写 `LastEndTime = Now`（冷却从打断时刻起算），登记“被打断技能”，
  打 `[BT] skill interrupted id=... cast=N result=2, cooldown starts now (lastEnd=...)`；
- **收招逻辑不执行**：`TickTask` 不再运行，`animEnd switch` 不会出现（被打断的 `cast=1` 只有 start/interrupted）；
- 冷却判定沿用 `Now - LastEndTime < Cooldown`：实测打断后 `remaining=2.60→…→0.17 reject`，
  冷却结束再次施放（`cast=2` 有完整 `animEnd defer→switch`）。

## 生成器 v1.5.0 扩展

`scripts/bt_from_json.py`：

- `NATIVE_COMPOSITES` 之外新增 `CUSTOM_COMPOSITES`：
  `ReactiveSelector → /Script/UETasks.BTComposite_ReactiveSelector`、
  `Invert → /Script/UETasks.BTComposite_Invert`（用 `load_class` 取类，避免 unreal 模块属性问题）。
- `CUSTOM_TASKS` 注册 6 个新任务；`DECORATORS` 注册 `Guard`（Repeater 仍走 `BTDecorator_Loop` 特例）。
- **参数分组扩展**（任务与装饰器共用 `apply_property_groups`）：
  `props`(float) / `int_props` / `bool_props` / `str_props`(FName) / `class_props`(TSubclassOf) /
  `enum_props`(UENUM) / `array_str_props`(TArray\<FString\>) / `array_float_props`(TArray\<float\>)。
  枚举按 UE Python 的 UPPER_SNAKE 规则转换：`"BlackboardKey"` → `unreal.UTGuardConditionType.BLACKBOARD_KEY`。
- `props_applied` 回读扩展：枚举/布尔/数组参数也会 `get_editor_property` 回读，
  `CastBestSkill` 的 `skill_ids` 回读为 `["skill_a", "skill_b"]`、`skill_cooldowns` 回读为 `[6.000000, 5.000000]`。
- `ReactiveSelector` 的驱动服务会被回读进 `composite_services_readback`；
  若资产里没有（异常序列化）生成器会补挂并记 warning。
- 新增纯逻辑单元测试 `tests/test_bt_from_json.py`（注入假 `unreal` 模块 import 生成器，不启动 UE）：
  **11/11**，覆盖枚举名转换、FName/布尔/整数/浮点/数组参数写入与回读、Guard 装饰器、
  ReactiveSelector/Invert 构建与驱动服务补挂。

## 校验器 v1.5.0 扩展

`scripts/validate_bt.py`：

- `COMPOSITES`：`ReactiveSelector → BTComposite_ReactiveSelector`、`Invert → BTComposite_Invert`；
- `TASKS`：6 个新任务映射；
- `DECORATORS`：`Guard → BTDecorator_Guard`；
- 新增结构约束：
  - `Invert 子节点数=1`；
  - `ReactiveSelector 有驱动服务`（节点 `services` 里必须有 `BTService_ReactiveSelectorDriver`）；
- `Inverter` 装饰器写法仍记 warning（提示改用 Invert 复合节点），不硬失败。

校验结果：`BT_MonsterParity` **13/13 全 true**、`BT_MonsterParityRuntime` **11/11 全 true**。

## 运行期验证（v1.5.0，真跑 12 秒）

runner：`ARuntimeTestRunnerParity`（`ue-project/` 的 `place_tree_runner.py` 支持
`DSH_RUNNER_CLASS=RuntimeTestRunnerParity` 放进 `TestMap`），时间线：

| 时间 | 动作 | 验证目标 |
|---|---|---|
| t=0 | 启动 `BT_MonsterParityRuntime` | 低优先级逻辑分支循环 |
| t=1.0 | 黑板 `bPanic=true` | **ReactiveSelector 抢占**（低优先级 `Wait(2.0)` 被中断） |
| t=2.0 | 销毁 Dummy | HasTarget/SetBlackboard(Object) 的空目标路径 |
| t=2.5 | 黑板 `bPanic=false` | **Guard 条件失效 → 中断高优先级分支、回退** |
| t=12 | RESULT + 退出 | 汇总 |

证据：`evidence/ue_runtime_parity.log`（165 行）。关键行（去掉时间戳前缀）：

```
[BT] logic-cycle-start
[BT] SelectTarget=TargetDummy_0 dist=400
[BT] SetBlackboard key=ParityFloat type=Float value=1.500
[BT] SetBlackboard key=ParityInt type=Int value=10
[BT] SetBlackboard key=ParityBool type=Bool value=true
[BT] SetBlackboard key=ParityTarget type=Object from=TargetActor value=TargetDummy_0
[BT] AddBlackboard key=ParityInt type=Int delta=5 before=10 after=15
[BT] CheckBlackboard key=ParityInt type=Int actual=15 expected=15 op=Equal result=pass
[BT] CheckBlackboard key=ParityFloat type=Float actual=1.500 expected=1.500 op=Equal result=pass
[BT] CheckBlackboard key=ParityBool type=Bool actual=true expected=true op=Equal result=pass
[BT] CheckBlackboard key=ParityTarget type=Object actual=TargetDummy_0 expected=non-empty result=pass
[BT] HasTarget key=TargetActor target=TargetDummy_0 class=TargetDummy result=ok
[BT] Invert child=Failed -> Succeeded
[BT] Invert child=Succeeded -> Failed
[BT] CastBestSkill select index=0 id=skill_a skipped_cooling=0 duration=0.40s cooldown=6.00s
[BT] CastBestSkill hit target=TargetDummy_0 class=TargetDummy dmg=10
[BT] CastBestSkill hits=1 dmg=10 radius=500
[TEST] dummy hit dmg=10.0 hp=90.0 hits=1
[TEST] set bPanic=1 t=1.00
[BT] ReactiveSelector preempt activeChild=1 preemptChild=0 depth=0 result=abort-old-branch
[BT] alert-branch-enter
[TEST] target cleared t=2.00 ...
[TEST] set bPanic=0 t=2.50
[BT] Guard condition lost key=bPanic(Bool) -> abort branch (branch result=failed, reset)
[BT] logic-cycle-start
[BT] HasTarget key=TargetActor target=None result=failed
[BT] CastBestSkill skip id=skill_a cooling remaining=3.92s
[BT] CastBestSkill select index=1 id=skill_b skipped_cooling=1 duration=0.40s cooldown=5.00s
[BT] CastBestSkill skip id=skill_a cooling remaining=1.51s
[BT] CastBestSkill skip id=skill_b cooling remaining=2.99s
[BT] CastBestSkill all_cooling skills=2 skipped=2 result=failed
[BT] CastBestSkill select index=0 id=skill_a skipped_cooling=0 duration=0.40s cooldown=6.00s
[TEST] RESULT t=12.00 ...
```

逐项对应：

| 要求 | 日志证据 |
|---|---|
| ReactiveSelector 抢占 | `preempt activeChild=1 preemptChild=0` → 下一行就是 `alert-branch-enter`（低优先级 Wait 被中断） |
| Guard 条件失效回退 | `Guard condition lost ... abort branch` → 同一帧 `logic-cycle-start`（重新进入低优先级分支） |
| CastBestSkill 冷却回退 | `skip skill_a cooling` → `select index=1 skill_b`；全冷却 `all_cooling ... result=failed`；冷却结束又选回 `skill_a` |
| 黑板三件套 | `SetBlackboard` Float/Int/Bool/Object 写入 + `AddBlackboard before=10 after=15` + `CheckBlackboard ... result=pass/fail` |
| Log | `[BT] logic-cycle-start` 等（`Log` 节点打出的 `[BT] <text>`） |
| HasTarget | 有目标 `result=ok`；销毁后 `target=None result=failed` |
| Invert | `Failed -> Succeeded` 与 `Succeeded -> Failed` 两个方向 |
| CastBestSkill 施放/命中 | `CastBestSkill hit target=TargetDummy_0 dmg=10` + `[TEST] dummy hit ... hits=1` |

## 未验证 / 已知差异（如实）

| 项 | 说明 |
|---|---|
| `Parallel` 运行期语义 | 仍只验证到生成 + 结构校验（SimpleParallel 中断/背景树清理未单独跑） |
| `Guard` 的 TargetValid 变体 | 运行期只跑了 `BlackboardKey` 变体；TargetValid 变体在 `BT_MonsterParity` 里做了结构 + 参数回读校验 |
| `ReactiveSelector` 与 Unity 的语义差异 | “可用”只能由装饰器条件表达（UE 没有“试跑才知道”的每帧 tick）；抢占会复位旧分支（Unity 普通 Selector 不会） |
| 有 NavMesh 的路径分支 | 本工程未烘焙 NavMesh，移动类节点只验证了直线退化路径 |
| 打包后运行 | 只在 `-game` 未打包环境跑过 |
| L4 多 AI 规模 | v1.8.0 已验证 8 AI + 1 Dummy / 30s（逐 AI 施放/命中、0 异常/0 NaN/0 重叠、冷却按 AI 隔离）；16 怪、多目标、不同树混跑未验 |
| 对象复用 | UE 无对象池；L4 验的是 destroy + 同位置新建（新 Actor/控制器/树实例）的等价语义 |
| `Die` 的控制器回收 | 只验 Pawn 销毁 + 树停止；AIController 仍留在世界，未验回收/复用时序 |
| L4 打包回归 | L4 四用例只在编辑器 `-game` 跑过，打包证据仍是 animEnd 树（L5） |

## 装饰器脚本化（v1.4.0 结论，继续有效）

**结论：装饰器可以脚本化，但只对 UE 里真实存在的装饰器类成立。**
`Repeater → BTDecorator_Loop` 从 JSON 生成、保存、跨进程回读、运行期生效全部实测通过；
v1.5.0 的 `Guard` 是自定义装饰器（`/Script/UETasks.BTDecorator_Guard`），同样走连线挂接。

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

JSON 写法：

```json
{
  "type": "Sequence",
  "decorators": [
    { "type": "Guard", "args": { "conditionType": "BlackboardKey", "key": "bPanic",
                                "valueType": "Bool", "expectedBool": true } }
  ],
  "children": []
}
```

## `Parallel`（`BTComposite_SimpleParallel`）的结构约束

UE 的 SimpleParallel 固定 **2 个子节点**：

1. 第 1 个必须是**单个任务**（主任务，可带装饰器）——跑完就结束并行；
2. 第 2 个必须是**完整子树**（组合节点）——背景行为。

生成器按顺序装 `children` 并校验/告警；`validate_bt.py` 额外检查 3 条：
子节点数=2、第 1 个是 `BTTask_*`、第 2 个是 `BTComposite_*`。

## UE 5.8 实测 API

```python
bt = unreal.AssetToolsHelpers.get_asset_tools().create_asset("BT_X", "/Game/AI", unreal.BehaviorTree, None)
seq = unreal.new_object(unreal.BTComposite_Sequence, outer=bt)   # outer 必须是 bt
child = unreal.BTCompositeChild(); child.set_editor_property("child_task", task)
arr = seq.get_editor_property("children"); arr.append(child); seq.set_editor_property("children", arr)
bt.set_editor_property("root_node", seq)
unreal.EditorAssetLibrary.save_loaded_asset(bt)
```

- 自定义复合节点：`unreal.new_object(unreal.BTComposite_ReactiveSelector, outer=bt)` 直接可用；
  构造函数里创建的服务子对象在 `get_editor_property("services")` 里能读到。
- 枚举属性：`unreal.UTBlackboardValueType.INT`、`unreal.UTGuardConditionType.TARGET_VALID`
  （UENUM 名去掉前导 E，成员名 UPPER_SNAKE）。
- TArray 属性：直接传 Python list（`set_editor_property("skill_ids", ["a", "b"])`）可写，回读为数组字符串。

## 坑（累积记录）

| 坑 | 现象 | 解法 |
|---|---|---|
| `wait_time` / `NumLoops` 结构体 | `Cannot nativize 'float' as 'ValueOrBBKey_Float'` | `unreal.ValueOrBBKey_*` + `import_text("(DefaultValue=…​)")` |
| 装饰器不是子节点 | `comp.get_editor_property("decorators")` 报 Failed to find property | 挂父节点的 `FBTCompositeChild::Decorators`；根节点用 `bt.root_decorators` |
| `Inverter` 无类 | `module 'unreal' has no attribute 'BTDecorator_Inverter'` | v1.5.0 改用自定义复合 `BTComposite_Invert` |
| FName 属性 | 直接传 str 静默失败 | 传 `unreal.Name(...)`；生成报告用 `props_applied` 回读 |
| 枚举属性 | 传字符串/int 都失败 | `getattr(unreal.<Enum>, <UPPER_SNAKE>)` |
| 数组属性 | 某些版本要求包装 | 先传 list；失败时回退 `unreal.Array(values)`（生成器已实现） |
| 布尔属性名 | `bEnablePreemption` 在 Python 里是 `enable_preemption`（UHT 生成 Python 属性名时去掉前导 `b`） | 用 `get/set_editor_property("enable_preemption", True)`；探针 `evidence/bt_parity_probe.json` 有回读 |
| outer 传 None | 节点不归属/失败 | `outer=bt` |
| 资产已存在 | `create_asset` 返回 None | 先 `load_asset`，清 `root_node`/`root_decorators` 再重建 |
| `TickTask` 不执行 | 任务停在 InProgress 不返回 | 自定义任务构造函数必须 `INIT_TASK_NODE_NOTIFY_FLAGS()`（v1.5.0 踩到） |
| `-game` 日志位置 | stdout 里没有 `[BT]` 行 | 去 `~/Library/Logs/<Project>/<Project>.log` |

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

支持类型：Object / Float / Vector / Bool / Int / String / Name / Class / Rotator / Enum。

## 扩展自定义节点

1. C++ 类（`ue-project/Source/UETasks/`）：任务继承 `UBTTaskNode`、复合继承 `UBTCompositeNode`、
   装饰器继承 `UBTDecorator`；构造函数设中文 `NodeName`，任务/服务记得
   `INIT_TASK_NODE_NOTIFY_FLAGS()` / `INIT_COMPOSITE_NODE_NOTIFY_FLAGS()` / `INIT_DECORATOR_NODE_NOTIFY_FLAGS()`。
2. 生成器注册：任务进 `CUSTOM_TASKS`、复合进 `CUSTOM_COMPOSITES`、装饰器进 `DECORATORS`，
   参数按分组映射（`props`/`int_props`/`bool_props`/`str_props`/`class_props`/`enum_props`/`array_*_props`）。
3. 校验器映射：`TASKS` / `COMPOSITES` / `DECORATORS` 里加类名；有结构约束的加 check。
4. 出一棵用它的树，跑 `python3 run_ue.py …` 生成 + 校验；需要运行期语义的加 runner 时间线。
5. 写单元测试：生成器的纯参数逻辑可以走 `tests/test_bt_from_json.py` 的假 `unreal` 模式。

## 证据文件（v1.5.0 新增）

| 文件 | 内容 |
|---|---|
| `evidence/ue_build_v150.log` | 编译日志（20 个动作，`Result: Succeeded`） |
| `evidence/bt_build_report_parity.json` | `BT_MonsterParity` 生成报告（23 节点 + 2 种 Guard + 驱动服务 + props 回读） |
| `evidence/bt_validate_report_parity.json` | `BT_MonsterParity` 结构校验 13/13 |
| `evidence/deps_report_parity.json` | 依赖报告（3 项，`independent: true`） |
| `evidence/bt_build_report_parity_runtime.json` | `BT_MonsterParityRuntime` 生成报告 |
| `evidence/bt_validate_report_parity_runtime.json` | `BT_MonsterParityRuntime` 结构校验 11/11 |
| `evidence/deps_report_parity_runtime.json` | 依赖报告 |
| `evidence/ue_runtime_parity.log` | **运行期证据**（165 行：抢占 / Guard 回退 / 冷却回退 / 黑板三件套 / Invert / HasTarget） |
| `evidence/bt_parity_probe.json` | 新类注册与枚举探针（`has_classes` / UENUM 成员 / 服务 / 数组写入） |
| `evidence/place_parity_report.json` | parity runner 放进 `TestMap` 的记录 |

## 证据文件（v1.6.0 新增）

| 文件 | 内容 |
|---|---|
| `evidence/ue_build_v160.log` | 编译日志（animEnd 3 个动作 + GameMode 3 个动作，`Result: Succeeded`） |
| `evidence/bt_build_report_animend.json` | `BT_MonsterAnimEnd` 生成报告（CastSkill animEnd 参数回读 + Loop:3） |
| `evidence/bt_validate_report_animend.json` | 结构校验 **10/10**（含 animEnd 跨进程参数一致） |
| `evidence/deps_report_animend.json` | 依赖报告（3 项，`independent: true`） |
| `evidence/ue_runtime_animend.log` | **animEnd 运行期证据**（57 行：defer 0.282 → switch 0.400 ×4 + 命中/中断） |
| `evidence/ue_runtime_full_v160.log` | 旧树 `BT_MonsterFull` 回归（默认 `animEnd=1.0` 路径，hits=2） |
| `evidence/ue_runtime_packaged.log` | **打包产物运行证据**（58 行：8s / hits=4 / 4 次切回 0.400 / RESULT） |
| `evidence/ue_runtime_packaged_attempt1.log` | 打包尝试 1 失败证据（树资产未 cook → `BT asset not found`） |
| `evidence/ue_package_v160.log` | 三次 BuildCookRun 关键日志 + Mac Development archive 行为说明 |
| `evidence/package_artifacts_v160.txt` | 打包产物路径/大小/运行命令/日志位置 |
| `evidence/place_animend_report.json` | animEnd runner 放进 `TestMap` 的记录 |
| `evidence/place_full_v160_report.json` | 回归 runner（`BT_MonsterFull`）放置记录 |
| `evidence/unit_tests_v160.txt` | 单元测试：生成器 13/13（含 animEnd 参数）+ UE 环境探测 21/21 |

## 历史节点与运行期证据（v1.3.0 / v1.4.0）

| 节点 | 参数 | 行为 |
|---|---|---|
| `MoveToTarget` | `TargetKey`、`StopDistance`、`MoveSpeed` | 读黑板目标 → 有 NavData 用 `MoveToActor`；否则直线退化 → 到点 Succeeded，否则 Running |
| `IsTargetValid` | `TargetKey`、`TargetClass` | 空/销毁/类不匹配 → Failed，否则 Succeeded |
| `LockTarget` | `TargetKey`、`LockKey` | 目标有效 → 锁定写黑板；否则解锁并 Failed |
| `CastSkill` | `SkillId`、`Duration`、`Cooldown`、`HitRadius`、`Damage`、`TargetClass`；v1.6.0 增加 `AnimClipName`、`AnimLength`、`AnimEnd`、`RetractDuration` | 0.6 时长做一次球形判定，结束 Succeeded；实例内存记冷却；收招切回 idle 延后到 animEnd（见下节） |
| `ReturnToSpawn` | `ArriveDistance`、`MoveSpeed` | 缓存出生点 → 朝出生点移动 → 到达 Succeeded |
| `Patrol` | `PointCount`、`Radius`、`ArriveDistance`、`WaitSeconds`、`MoveSpeed` | 绕出生点均分路径点循环巡逻，永远 Running |

证据：`evidence/ue_runtime_full.log`、`evidence/ue_runtime_patrol.log`、
`evidence/ue_runtime_decorator.log`、`evidence/ue_runtime_parity.log`。
