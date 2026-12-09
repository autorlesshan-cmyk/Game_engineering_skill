# UE C++ 自定义任务

Xcode 装好并接受许可后，UE C++ 才能编译。本目录是验证过的工程骨架。

## 已验证

| 步骤 | 命令 | 结果 |
|---|---|---|
| 编译 | `Build.sh UETasksEditor Mac Development -project=... -NoUBA` | ✅ `Result: Succeeded` |
| 类被编辑器识别 | Python `hasattr(unreal, "BTTask_HitBox")` | ✅ 默认值可读 |
| 进入生成的树 | JSON 里的 `HitBox` 节点 | ✅ 回读为 `BTTask_HitBox` |
| v1.4.0 新任务 | `BTTask_Patrol` + 扩展后的 `RuntimeTestRunnerFull` | ✅ 编译通过，运行期 8 秒验证（见 `docs/verification.md`） |
| v1.5.0 新节点 | 5 任务 + `BTComposite_ReactiveSelector`/`BTComposite_Invert` + `BTDecorator_Guard` + `UTSkillCooldownSubsystem` | ✅ 编译 0 error；生成/校验全 true；12 秒运行期验证抢占/回退/冷却（见 `docs/ue-mapping.md`） |
| v1.6.0 animEnd | `BTTask_CastSkill` 增加 `AnimClipName`/`AnimLength`/`AnimEnd`/`RetractDuration`；`AUTTestGameMode` 打包运行入口 | ✅ 编译 0 error；运行期切回进度 `animNorm=0.400`（4/4，目标 0.400）；macOS Development 打包产物运行通过（见 `docs/acceptance-matrix.md` L5） |
| v1.7.0 L4 生命周期 | 冷却子系统观测统计、`EnterStun` 延迟硬直 + 打断记账、`Die` 的 `remaining_ai`、新增 `ARuntimeTestRunnerL4`（Die/Stun/Multi/Reuse） | ✅ 编译 0 error（8 动作）；四用例运行期日志 + 机器校验 **91/91**（见 `docs/acceptance-matrix.md` L4） |

## 两个关键坑

| 坑 | 现象 | 解法 |
|---|---|---|
| `/tmp` 路径 | `unable to read PCH file ... .gch` | 工程放真实路径（如 `~/Documents`），别放 `/tmp` |
| UBA 加速器 | PCH 写入失败 | 加 `-NoUBA` |

## 编译命令

```bash
# UE 安装根由 scripts/ue_env.py 探测（Windows / macOS 通用）
# Windows 可先 set UE_PROJECT=D:\...\我的项目.uproject，自动从注册表反查引擎
UE="$(python3 scripts/ue_env.py --root)"   # Windows PowerShell: $UE = python scripts\ue_env.py --root

# macOS / Linux
"$UE/Engine/Build/BatchFiles/Mac/Build.sh" \
  UETasksEditor Mac Development -project="$HOME/Documents/ue-cpp/UETasks.uproject" -NoUBA

# Windows（在 cmd/PowerShell 里把平台参数改成 Win64）
# "%UE%\Engine\Build\BatchFiles\Build.bat" UETasksEditor Win64 Development -project="%USERPROFILE%\Documents\ue-cpp\UETasks.uproject" -NoUBA
```

## 自定义任务样板

```cpp
UCLASS()
class UETASKS_API UBTTask_HitBox : public UBTTaskNode
{
    GENERATED_BODY()
public:
    virtual EBTNodeResult::Type ExecuteTask(UBehaviorTreeComponent& OwnerComp, uint8* NodeMemory) override;
    UPROPERTY(EditAnywhere, Category="HitBox") float Radius = 150.f;
    UPROPERTY(EditAnywhere, Category="HitBox") float Damage = 20.f;
};
```

在 JSON 生成器里注册：

```python
CUSTOM_TASKS = {
    "HitBox": {"class": "/Script/UETasks.BTTask_HitBox",
               "props": {"radius": "radius", "forwardOffset": "forward_offset", "damage": "damage"}},
}
```

## 运行期验证（已通过）

`ARuntimeTestRunner` 在 BeginPlay 里：spawn Dummy + AIController + Pawn → Possess → RunBehaviorTree。

```
[TEST] RunBehaviorTree=1
[BT] HitBox hits=3 dmg=25.0
[TEST] dummy hit dmg=25.0 hp=-150.0 hits=10
[TEST] RESULT hits=13 hp=-225.0
```

## 两个模式坑

| 坑 | 现象 | 解法 |
|---|---|---|
| `?game=/Script/...` 覆盖 | GameMode 不生效 | 改成"把 Actor 放进关卡"更稳 |
| 日志位置 | stdout 里看不到 | 去 `~/Library/Logs/<Project>/<Project>.log` |


## 巡逻任务 `BTTask_Patrol`（v1.4.0）

```cpp
UCLASS()
class UETASKS_API UBTTask_Patrol : public UBTTaskNode
{
    GENERATED_BODY()
public:
    UPROPERTY(EditAnywhere, Category = "Patrol") int32 PointCount = 4;
    UPROPERTY(EditAnywhere, Category = "Patrol") float Radius = 500.f;
    UPROPERTY(EditAnywhere, Category = "Patrol") float ArriveDistance = 60.f;
    UPROPERTY(EditAnywhere, Category = "Patrol") float WaitSeconds = 1.f;
    UPROPERTY(EditAnywhere, Category = "Patrol") float MoveSpeed = 300.f;
};
```

实现要点：

- 出生点在 `InitializeMemory`（树实例初始化，Pawn 还在出生点）缓存，和 `ReturnToSpawn` 同一时机；
- 路径点 = 出生点 + `(cos θ, sin θ) * Radius`，θ = `2π * i / PointCount`，不需要存 TArray
  （节点实例内存保持可平凡析构，避开放置 new/析构的坑）；
- 到点后 `WaitSeconds` 倒计时，到时间再走下一个；最后一个点回到第一个点，永不返回 Succeeded；
- 有 NavData 走 `MoveToLocation`，没有则直线退化（`AddActorWorldOffset` + 挡路告警），和 `MoveToTarget` 一致；
- 到点日志固定格式：`[BT] Patrol point=2/4 pos=(41,656,0) arrived=1`。


## v1.5.0 新增类（源码在 `ue-project/Source/UETasks/`）

| 类 | 类型 | 作用 |
|---|---|---|
| `UBTTask_SetBlackboard` | 任务 | 写黑板：Float/Int/Bool/Object（Object 从另一个键复制） |
| `UBTTask_CheckBlackboard` | 任务 | 比较黑板值：类型 + 比较符 + 容差；Object 支持“非空”或按键比较 |
| `UBTTask_AddBlackboard` | 任务 | 黑板数值自增（Float/Int，日志回读 before/after） |
| `UBTTask_HasTarget` | 任务 | 黑板目标非空（可选类过滤）→ Succeeded |
| `UBTTask_Log` | 任务 | 打一条 `[BT] <text>` |
| `UBTTask_CastBestSkill` | 任务 | `TArray<FString> SkillIds` 顺序选第一个不在冷却的技能施放；全冷却 Failed |
| `UBTComposite_ReactiveSelector` | 复合 | 每帧重评 + 高优先级可用时抢占并复位旧分支 |
| `UBTComposite_Invert` | 复合 | 单子节点，Succeeded↔Failed 互换（等价 Inverter） |
| `UBTDecorator_Guard` | 装饰器 | `FlowAbortMode=Self`：条件失效中断所在分支并复位 |
| `UBTService_ReactiveSelectorDriver` | 服务 | ReactiveSelector 的每帧驱动（`bTickIntervals=false`），构造时挂到 Services |
| `UUTSkillCooldownSubsystem` | GameInstance 子系统 | 按 Owner + SkillId 记冷却，同一 AI 多技能共享 |
| `ARuntimeTestRunnerParity` | 测试 | 12 秒时间线 runner（抢占 / 清目标 / Guard 回退） |

实现要点（踩坑记录）：

- 自定义 `UBTTaskNode` 只要重写了 `TickTask`，构造函数就必须 `INIT_TASK_NODE_NOTIFY_FLAGS()`，
  否则行为树组件不会调 `TickTask`，任务会停在 InProgress（v1.5.0 `CastBestSkill` 第一轮实测踩到）；
- 复合节点构造函数用 `CreateDefaultSubobject<驱动服务>()` + `Services.AddUnique()`，
  并在 `InitializeFromAsset` 兜底补建（BehaviorTreeManager 在遍历 Services 之前调 `InitializeFromAsset`，
  所以兜底补建的服务会被正常实例化、tick）；
- 复合节点/驱动服务都有 `UPROPERTY(EditAnywhere)` 开关参数（`bEnablePreemption`/`bLogPreemption`、
  `bInvertResult`/`bLogResult`、`bEnabled`）；注意 Python 侧属性名去掉前导 `b`（`enable_preemption`）；
- `UBTComposite_Invert` 的反转放在 `NotifyNodeDeactivation`（结果向上冒泡前），
  这样任务子节点和整棵子树子节点都能覆盖；`Aborted` 不反转；
- `UBTDecorator_Guard` 的 `FlowAbortMode` 在构造函数里设 `Self`（不主动抢占），
  抢占交给 `ReactiveSelector`；`TickNode` 里只在“结果变化”时调用 `ConditionalFlowAbort`，避免每帧刷日志；
- UENUM 在 Python 里是 `unreal.UTBlackboardValueType.INT` 这种（UENUM 名去掉前导 E、成员 UPPER_SNAKE）；
- `TArray<FString>` / `TArray<float>` 属性可以直接 `set_editor_property(prop, [..])`，生成器已封装。

## v1.7.0 L4 相关的改动（源码在 `ue-project/Source/UETasks/`）

| 类/文件 | 改动 |
|---|---|
| `UUTSkillCooldownSubsystem` | 增加按 Owner 隔离的观测统计：`RecordCast`/`RecordHit`/`RecordInterruptedCast`/`RecordCooldownReject` + 读取接口 + `DescribeSkillStats`；`TakeLastInterruptedCast` 供 EnterStun 打 `interrupt_cast=1 skill=...` |
| `BTTask_EnterStun` | 真正的延迟硬直：停移动 → InProgress `Seconds` 秒 → Succeeded；被高优先级打断打 `EnterStun interrupted`；进入时记录被中断的技能 |
| `BTTask_Die` | `[BT] Die self=... remaining_ai=...`（统计其他存活 AI）；先 StopTree 再 Destroy |
| `BTTask_CastSkill` | 日志全带 `cast=N`；冷却拒绝/施放/命中/打断接入统计；打断登记技能 id |
| `BTTask_CastBestSkill` | 日志全带 `ai=<PawnName>`；施放/命中接入统计 |
| `ARuntimeTestRunnerL4` | 四模式 runner（`Mode=Die/Stun/Multi/Reuse`）；Multi 支持 4 AI 错开 `StaggerSeconds` 启动；Reuse 支持 destroy + 同位置重建 |
| `place_tree_runner.py` | 支持 `RuntimeTestRunnerL4`：`DSH_L4_MODE` / `DSH_SECONDARY_TREE` / `DSH_STUN_AT` |

L4 runner 用法（其余用例只改 `DSH_L4_MODE`/`DSH_TREE`/时长）：

```bash
# 放置（以 Stun 为例）
DSH_RUNNER_CLASS=RuntimeTestRunnerL4 DSH_L4_MODE=Stun \
DSH_TREE=/Game/AI/BT_MonsterStun.BT_MonsterStun DSH_RUN_SECONDS=7 DSH_STUN_AT=1.5 \
DSH_PLACE_OUT="$HOME/Documents/ue-cpp/place_l4_stun_report.json" \
"$UE/Binaries/Mac/UnrealEditor-Cmd" ~/Documents/ue-cpp/UETasks.uproject \
  -run=pythonscript -script=ue-project/place_tree_runner.py -nullrhi -unattended -nosplash -stdout
# 跑 + 机器校验
"$UE/Binaries/Mac/UnrealEditor-Cmd" ~/Documents/ue-cpp/UETasks.uproject /Game/Maps/TestMap \
  -game -nullrhi -unattended -nosplash -stdout
cd ~/Desktop/ue-toolkit && python3 scripts/verify_l4_evidence.py
```

运行期 runner（v1.5.0）：

```bash
DSH_RUNNER_CLASS=RuntimeTestRunnerParity DSH_TREE=/Game/AI/BT_MonsterParityRuntime.BT_MonsterParityRuntime DSH_RUN_SECONDS=12 DSH_DESTROY_AT=2.0 DSH_PLACE_OUT=...   UnrealEditor-Cmd UETasks.uproject -run=pythonscript -script=ue-project/place_tree_runner.py ...
# 然后 -game 跑 /Game/Maps/TestMap，日志在 ~/Library/Logs/UETasks/UETasks.log
```

## 运行期 runner：换树不用改 C++（v1.4.0）

`ARuntimeTestRunnerFull` 新增两个 `UPROPERTY(EditAnywhere)`：

| 参数 | 默认 | 说明 |
|---|---|---|
| `TreePath` | `/Game/AI/BT_MonsterFull.BT_MonsterFull` | 要加载的行为树 |
| `DestroyTargetAt` | `-1` | 多少秒后销毁 Dummy 模拟“目标清空”；<=0 不销毁 |
| `RunSeconds` | `8` | 跑多久后打 RESULT 并退出 |

把 runner 放进关卡用 `ue-project/place_tree_runner.py`（可直接指定树和计时）：

```bash
DSH_TREE=/Game/AI/BT_MonsterPatrol.BT_MonsterPatrol DSH_DESTROY_AT=2.0 \
"/path/to/UnrealEditor-Cmd" ~/Documents/ue-cpp/UETasks.uproject \
  -run=pythonscript -script=ue-project/place_tree_runner.py -nullrhi -unattended -nosplash -stdout

# 然后 -game 跑起来，日志在 ~/Library/Logs/UETasks/UETasks.log
"/path/to/UnrealEditor-Cmd" ~/Documents/ue-cpp/UETasks.uproject /Game/Maps/TestMap \
  -game -nullrhi -unattended -nosplash -stdout
```

> 本机 headless `-game` 下世界时间推进比墙钟快，核对时长用日志里的 `t=`/帧号，不要用时间戳差值。

## 实战 bug：一刀打三下 + 误伤友军

运行期日志暴露了两个真问题：

| 问题 | 现象 | 原因 | 修法 |
|---|---|---|---|
| 一刀打多下 | `hits=3` 但只掉一份血 | 同一 Actor 有多个碰撞组件，Overlap 重复返回 | `TSet<AActor*>` 按 Actor 去重 |
| 误伤友军 | `target=DefaultPawn_0` | 球形判定命中任意 Pawn | 加 `TSubclassOf<AActor> TargetClass` 过滤 |

修复后：

```
[BT] HitBox target=TargetDummy_0 class=TargetDummy
[BT] HitBox hits=1 dmg=25.0
[TEST] RESULT hits=13 hp=-225.0      # 13×25=325，100-325=-225，账对得上
```

证据：`evidence/ue_runtime_dedup.log`。

> 这就是"能建对"和"能跑对"的差别——结构校验永远发现不了这两个问题。
