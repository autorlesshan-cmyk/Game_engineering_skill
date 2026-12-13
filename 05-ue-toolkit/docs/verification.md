# UE 工具链验证记录

> **冻结说明（v1.8.0 及以前）**：早期记录是"只有合成资源经验"时的结论。
> v1.9.0（2026-12-13）起已用真实 94 骨骼 FBX 把 **animEnd 真实动画时钟** 与
> **骨骼 Socket 随动画跟随** 真跑真验，见下文「真实动画时钟 + 骨骼 Socket 跟随（v1.9.0）」；
> 仍需复核的旧问题（`HitBox` 是否该带持续时间窗口、是否需要独立前摇任务、受击打断）不受影响。


环境：UE 5.8.4，无 Xcode，headless `-run=pythonscript`。

## 已验证

| 项 | 结果 |
|---|---|
| headless 跑 Python | ✅ 0 error |
| JSON → BT 资产 | ✅ 创建/复用成功 |
| 树结构回读 | ✅ `Selector → [Sequence → [Wait, Wait], Wait]` |
| 黑板键自动创建 | ✅ `TargetActor`(Object)、`ThreatValue`(Float) 写入并持久化 |
| 结构校验 | ✅ **7/7**（资产存在 / BT_ 前缀 / 黑板已引用 / 黑板键完整 / 结构一致 / 黑板资产存在 / 无重定向器） |
| 依赖报告 | ✅ 2 项依赖（BB + AIModule），`independent: true` |

## 运行期（新增，已通过）

用 `ARuntimeTestRunner` 放进关卡，运行时自动搭建：目标 Dummy + AIController + Pawn + `RunBehaviorTree`。

```
[TEST] runner begin
[TEST] RunBehaviorTree=1
[BT] HitBox hits=3 dmg=25.0
[TEST] dummy hit dmg=25.0 hp=-150.0 hits=10
...
[TEST] RESULT hits=13 hp=-225.0
```

**树真的 tick 了，C++ 任务真的打出了判定并造成伤害。**

修复两个实战 bug 后（Actor 去重、目标类过滤），`hits=1`、伤害账目一致：13×25=325，100-325=-225。
证据：`evidence/ue_runtime.log`。
注意：日志写在 `~/Library/Logs/UETasks/UETasks.log`，不在项目目录。

## 战斗全链路运行期（v1.3.0，2026-12-09）

5 个新 C++ 节点（`MoveToTarget` / `IsTargetValid` / `LockTarget` / `CastSkill` / `ReturnToSpawn`）
接入工具链并跑通完整链路：**选敌 → 锁定 → 移动 → 施放技能（命中）→ 冷却拒绝 → 回出生点**。

### 编译

```bash
"/Users/Shared/Epic Games/UE_5.8/Engine/Build/BatchFiles/Mac/Build.sh" \
  UETasksEditor Mac Development -project="$HOME/Documents/ue-cpp/UETasks.uproject" -NoUBA
# Result: Succeeded（9 个编译动作，0 error，含 UHT 生成的模块代码）
```

### 生成 → 校验 → 依赖（`run_ue.py` 一键三步）

```bash
cd ~/Desktop/游戏技能集/01-代码/ue-toolkit
python3 run_ue.py ~/Documents/ue-cpp/UETasks.uproject trees/monster_full.json /Game/AI
# 1/3 生成行为树 rc=0
# 2/3 校验结构 rc=0
# 3/3 依赖报告 rc=0
# bt_build_report.json:    ok=True issues=[]
# bt_validate_report.json: ok=True issues=[]
# deps_report.json:        3 项依赖 independent=True missing=[]
```

- 校验 **7/7**，树结构回读与 JSON 完全一致：
  `Selector[ Sequence[SelectTarget, IsTargetValid, LockTarget, MoveToTarget, CastSkill, Wait], ReturnToSpawn ]`；
- 黑板键：`SelfActor`(引擎自加) / `TargetActor`(Object) / `bTargetLocked`(Bool)；
- 依赖 3 项：`/Game/AI/BT_MonsterFull_BB`、`/Script/AIModule`、`/Script/UETasks`；
- 生成报告里的 `props_applied` 证明参数真的写进了节点（含 FName / TSubclassOf）。

### 运行期（真跑，8 秒）

runner：`ARuntimeTestRunnerFull`（放到 `TestMap`，`-game -nullrhi` 启动后自动 spawn
`TestAgentPawn` + `TargetDummy` + `AIController`，加载 `/Game/AI/BT_MonsterFull`）。

证据：`evidence/ue_runtime_full.log`（114 行关键日志）。关键行：

```
[TEST] full runner begin (BT_MonsterFull)
[TEST] spawn agent=TestAgentPawn_0 pos=(0,400,0) dummy=TargetDummy_0 pos=(400,400,0)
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
[BT] ReturnToSpawn direct arrived dist=80 pos=(80,400,0)
[TEST] RESULT t=8.00 hits=2 hp=50 final=(215,400,0) spawn=(0,400,0) distToSpawn=215
```

逐项证据：

| 要求 | 日志证据 |
|---|---|
| 选敌 | `SelectTarget=TargetDummy_0 dist=400` → 后续 `target=TargetDummy_0` |
| 锁定 | `LockTarget ... locked=1 key=bTargetLocked result=ok`；runner 每 0.5s 采样 `locked=1` |
| 移动（位置变化） | `MoveToTarget nav=0 fallback=direct`（**无 NavMesh 退化路径**）；`state t=0.50 agent=(142,400,0)` → `t=1.00 agent=(280,400,0)`；到达 `dist=120` 返回 Succeeded |
| 施放技能 | `skill start` → `skill phase ... name=hit elapsed=0.72s (60%)` → `skill hit ... dmg=25`（Dummy `hits=1`）→ `skill end` |
| 冷却拒绝 | `skill cooldown ... remaining=2.80s reject`，随后 `1.46s`、`0.12s` 各拒绝一次；冷却结束后第二次施放成功（`hits=2 hp=50`） |
| 回出生点 | `ReturnToSpawn begin spawn=(0,400,0) pos=(280,400,0)` → `direct arrived dist=80 pos=(80,400,0)`；8 秒内完成 3 次，第 4 次在截止时还在回程（`RESULT ... distToSpawn=215`） |

### 过程中修掉的真问题（有日志/代码证据）

| 问题 | 现象 | 修法 |
|---|---|---|
| `-game` 的 GameMode 在原点生成 `DefaultPawn` | 测试 Agent 的 sweep 移动被它挡住：`[BT] MoveToTarget direct blocked by DefaultPawn_0 at (-35,0,0) pos=(0,0,0)`，位置一直不变 | 测试区挪到 y=400 的直线上（Agent `(0,400,0)`、Dummy `(400,400,0)`），并在任务里保留 `blocked` 警告日志 |
| `run_ue.py` 用 `subprocess.PIPE` 收输出 | macOS 上 `UnrealTraceServer` fork 成守护进程继承 stdout 写端，editor 退出后管道等不到 EOF，整条流水线卡死 | `_run()` 改用临时文件收输出 |
| `deps_report.py` 输出相对 cwd | `UnrealEditor-Cmd` 会把 cwd 切到 `Engine/Binaries/Mac`，报告写到引擎目录 | 支持 `DSH_DEPS_OUT`，`run_ue.py` 指定到规格目录；默认也改到工具包根目录 |

## 原生复合/装饰器 + 巡逻（v1.4.0，2026-12-09）

v1.4.0 补 4 个节点：`Parallel`（原生 `BTComposite_SimpleParallel`）、
`Repeater`（原生 `BTDecorator_Loop` 装饰器）、`Patrol`（新增 C++ 任务），
并给 `Inverter` 做了技术验证（结论：UE 5.8 无对应类，不可行）。

### 编译

```bash
"/Users/Shared/Epic Games/UE_5.8/Engine/Build/BatchFiles/Mac/Build.sh" \
  UETasksEditor Mac Development -project="$HOME/Documents/ue-cpp/UETasks.uproject" -NoUBA
# Result: Succeeded（第一次编译暴露 UE_LOG 格式串错误，修掉后 2 个动作通过）
```

编译期真问题：`UE_LOG("...%s", SomeFString)` 在 UE 5.8 会被
`UE_VALIDATE_FORMAT_STRING` 静态断言拦下（`'%s' expects dereferenced FString`，且非 POD 不能过可变参数），
必须写 `*SomeFString`。`BTTask_Patrol.cpp` 里 5 处日志已改。

### 装饰器能否脚本化（技术验证）

结论：**能，但只对 UE 里真实存在的装饰器类**。验证脚本 `scripts/probe_decorators.py`
（`create` / `verify` 两个编辑器进程），证据：

| 项 | 结果 |
|---|---|
| 装饰器挂在哪 | 非根节点在父组合节点的 `FBTCompositeChild::Decorators`；根节点在 `UBehaviorTree::RootDecorators`；组合节点自身没有 `decorators` 属性 |
| Python 可写 | ✅ `new_object` + `append` + `set_editor_property` |
| 跨进程持久化 | ✅ `create` 后另起进程 `verify`，根 Loop(5) / 组合连线 Loop(3) / 任务连线 Loop(2) 全部还在（`evidence/bt_decorator_probe_verify.json`） |
| `NumLoops` 写入 | ✅ `unreal.ValueOrBBKey_Int32().import_text("(DefaultValue=N)")` → 回读 `(DefaultValue=3,Key="")`；直接传 int 报 `Cannot nativize 'int' as 'NumLoops'` |
| `Inverter` | ❌ UE 5.8 没有 `UBTDecorator_Inverter`：`hasattr(unreal, "BTDecorator_Inverter") == False`、`load_class()` 返回 `None`；引擎原生装饰器清单里没有它。生成器标 `unsupported`，校验器记 warning |
| 运行期是否生效 | ✅ 见下“运行期装饰器证据”：`Repeater(NumLoops=2)` 让 `SelectTarget` 连续执行两次 |

### 生成 → 校验（三棵树都通过）

```bash
python3 run_ue.py ~/Documents/ue-cpp/UETasks.uproject trees/monster_mixed.json /Game/AI
## bt_build_report.json:    ok=True issues=[]
## bt_validate_report.json: ok=True issues=[]
## 校验 11/11：结构 + 装饰器 + SimpleParallel 子节点约束

python3 run_ue.py ~/Documents/ue-cpp/UETasks.uproject trees/monster_patrol.json /Game/AI
## 校验 8/8（结构 + 装饰器 + 黑板 + 无重定向器）

python3 run_ue.py ~/Documents/ue-cpp/UETasks.uproject trees/monster_decor_runtime.json /Game/AI
## 校验 8/8，生成报告里有 decorators_applied
```

- `BT_MonsterMixed` = `Selector{Loop:2}[ Sequence{Loop:3}[SelectTarget, Parallel[CastSkill, Sequence[Wait]]], Patrol ]`：
  `Parallel` 回读为 `BTComposite_SimpleParallel`，校验额外 3 条（子节点数=2、第 1 个是任务、第 2 个是组合）；
  根/非根装饰器的 `NumLoops` 都与 JSON 一致（`want == got`）。
- `BT_MonsterPatrol` = `Selector[ Sequence[SelectTarget, MoveToTarget, CastSkill], Patrol ]`，
  `Patrol` 参数回读：`point_count=4 / radius=300 / arrive_distance=60 / wait_seconds=0.4 / move_speed=600`。
- `BT_MonsterInverterUnsupported`：`unsupported` 记录 Inverter 不可行的完整原因，树其余部分正常生成，
  校验只记 warning（`evidence/bt_build_report_inverter.json`）。

### 运行期巡逻证据（真跑 8 秒）

runner：`ARuntimeTestRunnerFull`（v1.4.0 增加 `TreePath` / `DestroyTargetAt` 参数），
用它加载 `/Game/AI/BT_MonsterPatrol`，**`t=2.0s` 时销毁 Dummy 模拟“目标清空”**。
证据：`evidence/ue_runtime_patrol.log`（72 行）。

```
[TEST] runner begin tree=/Game/AI/BT_MonsterPatrol.BT_MonsterPatrol runSeconds=8.0 destroyTargetAt=2.0
[BT] SelectTarget=TargetDummy_0 dist=400
[BT] MoveToTarget direct arrived dist=120 pos=(280,400,0)
[BT] skill hit id=melee_01 target=TargetDummy_0 class=TargetDummy dmg=25
[TEST] dummy hit dmg=25.0 hp=75.0 hits=1                      # 有目标时打怪：技能命中
[TEST] target cleared t=2.00 dummy=TargetDummy_0 pos=(400,400,0) (simulate target lost)
[BT] SelectTarget=None dist=1500                              # 目标清空 → 选敌失败
[BT] Patrol begin spawn=(0,400,0) points=4 radius=300 arrive=60 wait=0.40 speed=600
[BT] Patrol point=1/4 pos=(280,400,0) arrived=1
[BT] Patrol point=2/4 pos=(41,656,0) arrived=1
[BT] Patrol point=3/4 pos=(-252,436,0) arrived=1
[BT] Patrol point=4/4 pos=(-36,148,0) arrived=1
[BT] Patrol point=1/4 pos=(252,364,0) arrived=1               # 走完一圈回到第 1 个点
[BT] Patrol point=2/4 pos=(36,652,0) arrived=1
[TEST] RESULT t=8.00 hits=-1 hp=-1 final=(-173,495,0) spawn=(0,400,0) distToSpawn=197
```

| 要求 | 日志证据 |
|---|---|
| 有目标时打怪 | `SelectTarget=TargetDummy_0` → `MoveToTarget arrived` → `skill hit ... dmg=25` → `dummy hit ... hits=1` |
| 目标清空 | `[TEST] target cleared t=2.00 ...`，随后 `SelectTarget=None` |
| 自动进入巡逻 | 同一帧之后 `[BT] Patrol begin ...`，无目标期间一直在 Patrol 分支 |
| 位置在多个点间变化 | 4 个路径点依次到达（坐标各不相同），之后回到 `point=1/4/2/4` 继续循环；runner 每 0.5s 采样位置也在变（`t=2.50 (280,400)` → `t=3.00 (102,591)` → … → `t=8.00 (-173,495)`） |

### 运行期装饰器证据（真跑 5 秒）

树：`BT_MonsterDecorRuntime` = `Sequence[ SelectTarget{Repeater(NumLoops=2)}, Wait(0.3), Patrol ]`。
证据：`evidence/ue_runtime_decorator.log`。

```
[TEST] RunBehaviorTree=1 tree=BT_MonsterDecorRuntime runSeconds=5.0
[BT] SelectTarget=TargetDummy_0 dist=400
[BT] SelectTarget=TargetDummy_0 dist=400        # 连续两次：Loop 装饰器强制同一任务再执行一次
[BT] Patrol begin spawn=(0,400,0) points=3 radius=300 arrive=60 wait=0.20 speed=600
[BT] Patrol point=1/3 pos=(240,400,0) arrived=1
...
[TEST] RESULT t=5.00 hits=0 hp=100 final=(-128,358,0) spawn=(0,400,0) distToSpawn=135
```

没有装饰器时 `Sequence` 里的 `SelectTarget` 只会执行一次；连续两行说明装饰器不仅被保存，**运行期真的在生效**。

> 观察：本机 headless `-game -nullrhi` 下日志墙钟间隔通常短于游戏时间（8 秒游戏时间约 2 秒墙钟），
> 核对时长请用日志里的 `t=` 和帧号，不要用时间戳差值。

### 本版修掉的问题

| 问题 | 现象 | 修法 |
|---|---|---|
| `%s` 传 FString | 编译静态断言 `'%s' expects dereferenced FString` + 非 POD 不能过可变参数 | UE_LOG 里写成 `*FStringValue` |
| Python 原生类取类名 | `cls.get_name()` 报 `unbound method ... needs an argument` | 生成报告用 `cls.__name__` |
| 探针脚本 append 错误 | `children.append(task)` 报 `Cannot nativize 'BTTask_Wait' as 'Children'` | `children` 里是 `BTCompositeChild` 包装结构，要先 `set_editor_property("child_task", task)` 再 append |
| 世界时间 vs 墙钟 | 日志时间戳看起来“卡点变快” | 时序以 `t=`/帧号为准（见上） |

## 引擎探测回归（2026-12-09）

新增 `UE_PROJECT` 反查后，在 macOS 上做的回归与单元测试：

| 项 | 命令 | 结果 |
|---|---|---|
| macOS 原行为 | `python3 scripts/ue_env.py` | ✅ 仍找到 `/Users/Shared/Epic Games/UE_5.8`（来源 `common`） |
| 假工程反查 | `UE_PROJECT="/tmp/ue 反查/我的 项目/我的项目.uproject" python3 scripts/ue_env.py` | ✅ 读到 `EngineAssociation=5.8`，回退常见目录命中 UE 5.8 |
| 单元测试 | `python3 tests/test_ue_project.py` | ✅ **21/21** |
| Windows 反查 | 注入假注册表 + `platform_id="win32"` | ✅ `5.5` / `{GUID}` 两种关联都推出 `Engine\Binaries\Win64\UnrealEditor-Cmd.exe` |

单元测试覆盖：中文 + 空格路径、正反斜杠混用、`{GUID}` 源码构建、
`InstalledDirectory` → 编辑器路径、`UE_PROJECT` 完整链路、macOS 常见目录回退、
环境变量优先级、失败时列出扫过路径。

> macOS 没有注册表，所以“反查注册表”分支在 macOS 上只能由单元测试用注入的 dict 覆盖；
> CLI 在 macOS 上会记录“当前平台没有注册表”，再走常见目录分支。

## 23/23 节点补齐 + 运行期验证（v1.5.0，2026-12-09）

v1.5.0 补完最后 9 个节点：`SetBlackboard` / `CheckBlackboard` / `AddBlackboard` / `HasTarget` / `Log`
（C++ 任务）、`ReactiveSelector` / `Invert`（C++ 自定义复合）、`Guard`（C++ 装饰器）、
`CastBestSkill`（技能 + GameInstance 冷却子系统）。23/23 全部有实现，逐节点标注见 `docs/ue-mapping.md`。

### 编译

```bash
"/Users/Shared/Epic Games/UE_5.8/Engine/Build/BatchFiles/Mac/Build.sh" \
  UETasksEditor Mac Development -project="$HOME/Documents/ue-cpp/UETasks.uproject" -NoUBA
# [1/20] Compile ... [20/20] Link libUnrealEditor-UETasks.dylib
# Result: Succeeded（0 error）
```

证据：`evidence/ue_build_v150.log`。

编译期/运行期真问题：`BTTask_CastBestSkill` 构造函数漏了 `INIT_TASK_NODE_NOTIFY_FLAGS()`，
第一轮运行期里任务停在 `InProgress` 永远不结束（`CastBestSkill start` 之后没有 `end`）。
补上标志后 `TickTask` 正常调用，冷却记账/施放结束/命中日志全部出现。

### 生成 → 校验（两棵树全 true）

```bash
cd ~/Desktop/游戏技能集/01-代码/ue-toolkit
python3 run_ue.py ~/Documents/ue-cpp/UETasks.uproject trees/monster_parity.json /Game/AI
## bt_build_report.json:    ok=True issues=[]（unsupported=[] warnings=[]）
## bt_validate_report.json: ok=True，13/13 全 true
## deps_report.json:        3 项依赖 independent=True missing=[]

python3 run_ue.py ~/Documents/ue-cpp/UETasks.uproject trees/monster_parity_runtime.json /Game/AI
## bt_validate_report.json: 11/11 全 true
```

- `BT_MonsterParity`：**23 节点全覆盖**（含 `ReactiveSelector` 根、`Invert` 单子节点、
  `Guard` 的 BlackboardKey + TargetValid 两种变体、`Repeater`、`Parallel`、`CastBestSkill` 数组参数），
  判定项：结构一致、装饰器一致、SimpleParallel 3 条、**Invert 子节点数=1**、
  **ReactiveSelector 有驱动服务**、黑板完整性、无重定向器；
- 生成报告证明参数真的写进去了：`CastBestSkill.skill_ids` 回读 `["skill_a", "skill_b"]`、
  `skill_cooldowns` 回读 `[6.000000, 5.000000]`、Guard 的 `condition_type` 回读
  `<UTGuardConditionType.TARGET_VALID: 1>`；`composite_services_readback` 回读
  `BTService_ReactiveSelectorDriver`。
- 生成器新增参数分组有纯逻辑单元测试：`python3 tests/test_bt_from_json.py` → **11/11**
  （假 `unreal` 模块 import 生成器，不启动 UE；覆盖枚举名转换/数组/布尔/FName 写入与回读、
  Guard 装饰器、ReactiveSelector/Invert 构建与驱动服务补挂）。

### 运行期（真跑 12 秒）

runner：`ARuntimeTestRunnerParity`（`place_tree_runner.py` 用
`DSH_RUNNER_CLASS=RuntimeTestRunnerParity` 放进 `TestMap`），时间线：
`t=1.0` 置 `bPanic=true`（抢占）→ `t=2.0` 销毁 Dummy → `t=2.5` 置 `bPanic=false`（Guard 回退）→ 12s RESULT。

证据：`evidence/ue_runtime_parity.log`（165 行）。关键行：

```
[BT] ReactiveSelector preempt activeChild=1 preemptChild=0 depth=0 result=abort-old-branch
[BT] alert-branch-enter
[BT] Guard condition lost key=bPanic(Bool) -> abort branch (branch result=failed, reset)
[BT] logic-cycle-start
[BT] SetBlackboard key=ParityTarget type=Object from=TargetActor value=TargetDummy_0
[BT] AddBlackboard key=ParityInt type=Int delta=5 before=10 after=15
[BT] CheckBlackboard key=ParityInt type=Int actual=15 expected=15 op=Equal result=pass
[BT] Invert child=Failed -> Succeeded
[BT] Invert child=Succeeded -> Failed
[BT] HasTarget key=TargetActor target=TargetDummy_0 class=TargetDummy result=ok
[BT] CastBestSkill select index=0 id=skill_a skipped_cooling=0 duration=0.40s cooldown=6.00s
[BT] CastBestSkill hit target=TargetDummy_0 class=TargetDummy dmg=10
[BT] CastBestSkill skip id=skill_a cooling remaining=3.92s
[BT] CastBestSkill select index=1 id=skill_b skipped_cooling=1 duration=0.40s cooldown=5.00s
[BT] CastBestSkill skip id=skill_a cooling remaining=1.51s
[BT] CastBestSkill skip id=skill_b cooling remaining=2.99s
[BT] CastBestSkill all_cooling skills=2 skipped=2 result=failed
[BT] CastBestSkill select index=0 id=skill_a skipped_cooling=0 duration=0.40s cooldown=6.00s
[BT] HasTarget key=TargetActor target=None result=failed
[TEST] set bPanic=1 t=1.00
[TEST] target cleared t=2.00 ...
[TEST] set bPanic=0 t=2.50
[TEST] RESULT t=12.00 ...
```

| 要求 | 日志证据 |
|---|---|
| ReactiveSelector 抢占 | `preempt activeChild=1 preemptChild=0` → `alert-branch-enter`（低优先级 `Wait(2.0)` 被中断） |
| Guard 条件失效回退 | `Guard condition lost ... abort branch` → 同帧 `logic-cycle-start` |
| CastBestSkill 冷却回退 | `skip skill_a cooling → select skill_b`；`all_cooling ... failed`；冷却结束重选 `skill_a` |
| 黑板三件套 | Set Float/Int/Bool/Object + `AddBlackboard before=10 after=15` + Check pass/fail |
| Log / HasTarget | `[BT] logic-cycle-start` 等 `[BT] <text>`；有目标 `result=ok` / 无目标 `result=failed` |
| Invert | `Failed -> Succeeded`、`Succeeded -> Failed` 双向 |
| CastBestSkill 施放 | `CastBestSkill hit ... dmg=10` + `[TEST] dummy hit ... hits=1` |

### 本版修掉/踩到的问题

| 问题 | 现象 | 修法 |
|---|---|---|
| 自定义任务没有 tick 标志 | `CastBestSkill start` 后永远没有 `end`，树卡住；冷却永远不登记 | 构造函数补 `INIT_TASK_NODE_NOTIFY_FLAGS()` |
| 生成器相对路径 | 手动跑 validate 时 `DSH_BT_SPEC=trees/...` 会被 editor 的 cwd 带到引擎目录 | 传绝对路径（`run_ue.py` 已经会 `abspath`） |
| `-game` 日志不在 stdout | grep `/tmp/ue_run_parity.log` 得到 0 行 `[BT]` | 从 `~/Library/Logs/UETasks/UETasks.log` 取日志 |
| Blackboard 里残留已销毁 Actor | 销毁 Dummy 后日志像 `target=...` | 日志用 `IsValid`/`GetNameSafe` 区分 `None / invalid-stale` |

## animEnd 动画覆盖 + 验收矩阵 + 打包运行（v1.6.0，2026-12-09）

v1.6.0 把 UE 侧补到与 Unity 侧 `animEnd` 语义一致，并把验收分层固化成 `docs/acceptance-matrix.md`，
最后首次跑通 macOS 打包（Development）。

### 编译

```bash
"/Users/Shared/Epic Games/UE_5.8/Engine/Build/BatchFiles/Mac/Build.sh" \
  UETasksEditor Mac Development -project="$HOME/Documents/ue-cpp/UETasks.uproject" -NoUBA
# [1/3] Compile BTTask_CastSkill.cpp → [3/3] Link libUnrealEditor-UETasks.dylib
# Result: Succeeded（0 error）
```

另有一次增量编译（`AUTTestGameMode` + `RuntimeTestRunnerFull::ConfigureForRun`）：
第一次被 clang `-Werror,-Wunreachable-code-loop-increment` 拦下（`TActorIterator` 循环体内 `return`），
改成循环外判断后 `Result: Succeeded`。证据 `evidence/ue_build_v160.log`。

### animEnd 实现（`BTTask_CastSkill`）

Unity 侧语义：技能只使用动画前 `animEnd`（0~1）比例；收招"切回 idle"延后到动画进度 >= `animEnd`。
> v1.9.0 更新：本节是 v1.6.0 的模拟时钟实现记录；真实动画时钟已实装（real 路径 + simulated 回退），
> 见文末「真实动画时钟 + 骨骼 Socket 跟随（v1.9.0）」小节。

UE 侧没有真实 Animator，用**可测动画时钟** `animNorm = 施放经过时间 / AnimLength` 模拟：

| 参数 | 默认 | 含义 |
|---|---|---|
| `AnimClipName` | `None` | 绑定剪辑名（日志/长度校验用） |
| `AnimLength` | `0` | 剪辑长度（秒）；`<=0` 时按 `Duration / AnimEnd` 反推 |
| `AnimEnd` | `1.0` | 只使用前多少比例（0~1） |
| `RetractDuration` | `0.5` | 收招时长：`Duration - RetractDuration` 起提交切回 idle |

行为：收招事件提交时进度未到 → 挂起（`reason` 到点后 `anim-end`）；到点执行并打印实际进度；
技能结束仍未到点 → 强制切回并记 `reason=skill-end`；`animEnd` 不改命中判定（仍 `Duration*0.6`）。

### 生成 → 校验（animEnd 树）

```bash
cd ~/Desktop/游戏技能集/01-代码/ue-toolkit
python3 run_ue.py ~/Documents/ue-cpp/UETasks.uproject trees/monster_animend.json /Game/AI
## bt_build_report.json:    ok=True issues=[]（props_applied 有 anim_end=0.4 / anim_clip_name=Combo_Attack_02_All / anim_length=4.25）
## bt_validate_report.json: ok=True，10/10（含 "CastSkill animEnd 参数跨进程一致"）
## deps_report.json:        3 项依赖 independent=True missing=[]
```

生成器 `CUSTOM_TASKS["CastSkill"]` 新增 `animLength`/`animEnd`/`retractDuration`（float）与
`animClipName`（FName）；校验器新增跨进程回读（独立编辑器进程重新读资产上的 `anim_end` 等）。
单元测试：`tests/test_bt_from_json.py` **13/13**、`tests/test_ue_project.py` **21/21**（`evidence/unit_tests_v160.txt`）。

### 运行期（编辑器 -game，真跑 8 秒）

树 `BT_MonsterAnimEnd` = `Sequence[ CastSkill{BTDecorator_Loop:3}, Wait(0.5), Log ]`，
技能 `Duration=1.70s`、`AnimLength=4.25s`、`AnimEnd=0.4`、`RetractDuration=0.5s`。
证据 `evidence/ue_runtime_animend.log`。

```
[BT] skill start id=skill_a cast=1 duration=1.70s ... animClip=Combo_Attack_02_All animLen=4.250s animEnd=0.400 retract=0.50s
[BT] skill phase id=skill_a name=hit elapsed=1.02s (60%)
[BT] animEnd defer skill=skill_a clip=idle elapsed=1.200s animNorm=0.282 animEnd=0.400 due=1.700s bindLen=4.250s
[BT] animEnd switch skill=skill_a clip=idle from=Combo_Attack_02_All elapsed=1.700s animNorm=0.400 target=0.400 bindLen=4.250s reason=anim-end
[BT] skill end id=skill_a elapsed=1.70s animNorm=0.400 lastSwitchNorm=0.400
[TEST] RESULT t=8.00 hits=4 hp=60
```

| 项 | 期望 | 实测 | 偏差 |
|---|---|---|---|
| 收招事件时刻 / 进度 | — | `1.200s / 0.282` | 原硬切点 |
| 切回时刻 | 1.700s | `1.700s`（4/4） | 0 |
| 切回进度 | 0.400 | **0.400（4/4）** | 0（允许 ±0.05） |
| 命中 | 1.02s | `1.02s`（4/4） | 0 |

回归：旧树 `BT_MonsterFull`（不带 animEnd，默认 `AnimEnd=1.0`、`AnimLength` 反推 1.200s）重跑 8 秒，
`animEnd defer ... animNorm=0.584 animEnd=1.000` → `animEnd switch ... elapsed=1.200s animNorm=1.000 target=1.000`，
`RESULT hits=2 hp=50` 与 v1.5.0 行为一致，证明确实不破坏老树。证据 `evidence/ue_runtime_full_v160.log`。

### 打包（macOS Development，三次尝试如实记录）

```bash
"/Users/Shared/Epic Games/UE_5.8/Engine/Build/BatchFiles/RunUAT.sh" BuildCookRun \
  -project="$HOME/Documents/ue-cpp/UETasks.uproject" -noP4 -platform=Mac -clientconfig=Development \
  -cook -build -stage -pak -archive -archivedirectory="$HOME/Documents/ue-cpp/Build" \
  -map=/Game/Maps/TestMap -utf8output
```

| 尝试 | 结果 | 说明 |
|---|---|---|
| 1 | `BUILD SUCCESSFUL`，打包后运行失败 | 只按 `-map` cook，`/Game/AI` 树资产没进 pak → `[TEST] BT asset not found`（证据 `ue_runtime_packaged_attempt1.log`）。修：`Config/DefaultGame.ini` 加 `+DirectoriesToAlwaysCook=(Path="/Game/AI")` |
| 2 | `BUILD SUCCESSFUL`（cook 517/524） | AI 资产已进 pak；确认打包日志在 App Sandbox 容器里 |
| 3 | **`BUILD SUCCESSFUL` + 产物运行通过** | 最终代码重新打包：cook 517/524、stage/pak/archive 全过（96s） |

打包产物运行（`evidence/ue_runtime_packaged.log`，58 行 `[BT]/[TEST]`）：

```
[TEST] RunBehaviorTree=1 tree=BT_MonsterAnimEnd runSeconds=8.0
[BT] skill hit id=skill_a target=TargetDummy_... class=TargetDummy dmg=10
[BT] animEnd defer  ... elapsed=1.200s animNorm=0.282 animEnd=0.400 ...
[BT] animEnd switch ... elapsed=1.700s animNorm=0.400 target=0.400 ...
[TEST] RESULT t=8.00 hits=4 hp=60 final=(0,400,0) spawn=(0,400,0) distToSpawn=0
```

4 次施放全部 `animNorm=0.400`；进程 rc=0。产物路径/大小/运行命令见 `evidence/package_artifacts_v160.txt`。

**如实说明**：UAT 的 Mac Development（非 Distribution）archive 步骤只把 `Binaries/Mac/UETasks.app`
（app 壳，无 `Contents/UE` 内容）复制进归档目录（引擎 `ApplePlatform.Automation.GetFinalAppPath` 行为）；
本工程用 `ditto` 把 stage 产物补进 `Build/Mac/UETasks.app` 后再运行验证。stage 产物本身是完整可运行包。
打包产物带 App Sandbox，`[BT]` 日志（Log 级）不在 stdout，在
`~/Library/Containers/com.YourCompany.UETasks/Data/Library/Logs/UETasks/UETasks.log`。

### 本版修掉/踩到的问题

| 问题 | 现象 | 修法 |
|---|---|---|
| 字符串路径加载的树不会被打包 cook | 打包 app 报 `[TEST] BT asset not found` | `Config/DefaultGame.ini` 加 `+DirectoriesToAlwaysCook=(Path="/Game/AI")` |
| Mac Development archive 只有 app 壳 | `Build/Mac/UETasks.app` 缺 `Contents/UE`，直接运行报 descriptor/ICU 错误 | 用 `ditto` 从 `Saved/StagedBuilds` 补全归档（Distribution 模式未验） |
| 打包日志看不到 | stdout 只有 Display 级；`[BT]` 是 Log 级；日志在 App Sandbox 容器 | 从 `~/Library/Containers/com.YourCompany.UETasks/.../UETasks.log` 取 |
| `TActorIterator` 循环体内 return | clang `-Werror,-Wunreachable-code-loop-increment` 编译失败 | 循环外判断 `bHasRunnerInMap` |
| 打包验证依赖地图里的测试 Actor | 不稳健（cook 路径可能剥离/改行为） | 新增 `AUTTestGameMode` + `-btpackagedtest` 兜底（本次地图 runner 在，只验证到 skip 分支） |

### 验收分层

详见 `docs/acceptance-matrix.md`：L1 结构 ✅、L2 行为 ✅、L3 动画 ✅（本轮补）、
L4 生命周期 ⚠️ 部分、L5 打包 ✅（本轮补，macOS Development）。

## L4 生命周期补齐（v1.7.0，2026-12-09）

v1.6.0 的 L4 只验了"回出生点 / 冷却 / 重复施放"；`Die`、`EnterStun` 打断施放、多 AI 同屏、
对象复用（UE 等价语义）四项一直没有运行期用例。v1.7.0 用**一个 runner 类 + 四个 Mode**
补齐，并新增机器校验脚本对日志做 91 条断言。

### 代码改动（都只为让状态可观察/可打断，不改变原语义）

| 文件 | 改动 |
|---|---|
| `UTSkillCooldownSubsystem` | 除冷却外增加**按 Owner 隔离的观测统计**：施放次数（总/按技能）、命中次数、打断次数、冷却拒绝次数、`TakeLastInterruptedCast`、`DescribeSkillStats`；所有统计以 Owner（Pawn）为 key，换 Pawn 即新状态 |
| `BTTask_Die` | 日志改 `[BT] Die self=%s remaining_ai=%d`（统计其他存活 AI），先 `StopTree` 再 `Destroy`，销毁后补一条 `self_valid=0` |
| `BTTask_EnterStun` | 从"立即 Succeeded"改为**真正的延迟硬直**：进入时停移动、`InProgress` 持续 `Seconds` 秒、到点 Succeeded；进入时取走"最近被打断的技能"打 `interrupt_cast=1 skill=...`；被更高优先级打断打 `EnterStun interrupted` |
| `BTTask_CastSkill` | 日志补 `cast=N`（start/defer/switch/end/interrupted 全带）；冷却拒绝/施放/命中/打断接入子系统统计；打断时登记被打断技能 |
| `BTTask_CastBestSkill` | 所有日志补 `ai=<PawnName>`；施放/命中接入子系统统计 |
| `ARuntimeTestRunnerL4`（新增） | `Mode=Die/Stun/Multi/Reuse` 四个用例；Multi 模式支持 4 个 AI 错开启动（`StaggerSeconds`） |
| `place_tree_runner.py` | 支持 `RuntimeTestRunnerL4` 与 `DSH_L4_MODE` / `DSH_SECONDARY_TREE` / `DSH_STUN_AT` |
| `scripts/verify_l4_evidence.py`（新增） | 解析 `evidence/ue_runtime_l4.log`，逐用例断言 → `evidence/l4_verify_report.json` |

### 编译

```bash
"/Users/Shared/Epic Games/UE_5.8/Engine/Build/BatchFiles/Mac/Build.sh" \
  UETasksEditor Mac Development -project="$HOME/Documents/ue-cpp/UETasks.uproject" -NoUBA
# [1/8] Compile BTTask_EnterStun.cpp … [8/8] Link libUnrealEditor-UETasks.dylib
# Result: Succeeded（0 error）
```

证据：`evidence/ue_build_v170.log`。

### 生成 → 校验（三棵新树全 true）

| 树 | 用途 | 结构校验 | 证据 |
|---|---|---|---|
| `BT_MonsterDie` = `Sequence[Log, Wait(0.5), Die]` | 死亡用例 | **7/7** | `bt_build_report_die.json`、`bt_validate_report_die.json`、`deps_report_die.json` |
| `BT_MonsterStun` = `ReactiveSelector[ Guard(bStunned)→Sequence[EnterStun, Log, SetBlackboard], 战斗分支 ]` | 打断用例 | **11/11** | `bt_build_report_stun.json`、`bt_validate_report_stun.json`、`deps_report_stun.json` |
| `BT_MonsterMulti` = `Selector[Sequence[SelectTarget, IsTargetValid, LockTarget, MoveToTarget, CastBestSkill, Wait], ReturnToSpawn]` | 多 AI / 复用用例 | **8/8** | `bt_build_report_multi.json`、`bt_validate_report_multi.json`、`deps_report_multi.json` |

三棵树的生成报告 `ok=true`、`unsupported=[]`、依赖 `independent=true`；`BT_MonsterStun` 的
`props_applied` 能看到 `EnterStun.seconds=0.4`、`SetBlackboard.value_type=BOOL`、
`CastSkill.anim_end=0.4 / anim_length=4.25 / anim_clip_name=Combo_Attack_02_All`。

### 运行期（编辑器 `-game -nullrhi`，四个用例）

入口 `ARuntimeTestRunnerL4`（`place_tree_runner.py` 放进 `TestMap`）；证据
`evidence/ue_runtime_l4.log`（1094 行 `[BT]/[TEST]` 原样摘录，含分段说明共 1171 行）。机器校验 **91/91 全 PASS**。

| 用例 | 时长 | 关键结果 |
|---|---|---|
| Die | 5s | `[BT] Die self=TestAgentPawn_0 remaining_ai=1`；`[TEST] die RESULT ... self_destroyed=1 self_tree_running=0 other_ai_alive=1 other_moved_after_die=1 other_casts_after_die=2 other_hits_after_die=2` |
| Stun | 7s | `[BT] skill interrupted id=melee_01 cast=1 result=2`（Aborted）→ `[BT] EnterStun ... interrupt_cast=1 skill=melee_01` → 打断后 `skill cooldown remaining=2.60→…→0.17 reject` → `skill start cast=2`；`[TEST] stun RESULT ... interrupts=1 casts=2 hits=1 post_interrupt_rejects=8` |
| Multi | 10s | `[TEST] multi ai=4 casts=13 hits=13 minDist=169.7 overlap_pairs=0 samples=40 alive=4 targets_ok=4 dummy_hits=13 hits_consistent=1`；逐 AI `skill_a=2/2/2/1`、`hits=4/4/3/2` |
| Reuse | 7s | `reuse destroy ... casts=2 cooldown=skill_a:4.86s` → `reuse respawn ... pos=(181,400,0) expected_pos=(181,400,0) casts=0 cooldown=None stale_cooling=0`；第二次 `ReturnToSpawn cache spawn=(181,400,0)`（首次是 `(0,400,0)`）；重建后 `CastBestSkill select index=0 skipped_cooling=0`；`reuse RESULT ... fresh_casts=2 fresh_hits=2 tree_restarted=1` |

关键日志摘录（Stun，原样）：

```
[BT] skill start id=melee_01 cast=1 duration=1.70s cooldown=3.00s ... animLen=4.250s animEnd=0.400
[TEST] stun trigger t=1.50 key=bStunned value=1 casts_before=1 rejects_before=0
[BT] skill interrupted id=melee_01 cast=1 result=2, cooldown starts now (lastEnd=1.50)
[BT] EnterStun self=TestAgentPawn_0 seconds=0.40 interrupt_cast=1 skill=melee_01
[BT] EnterStun end self=TestAgentPawn_0 elapsed=0.40s
[BT] stun-branch-exit
[BT] Guard condition lost key=bStunned(Bool) -> abort branch (branch result=failed, reset)
[BT] skill cooldown id=melee_01 remaining=2.60s cooldown=3.00s reject
...
[BT] skill start id=melee_01 cast=2 ...
[BT] animEnd defer skill=melee_01 cast=2 clip=idle elapsed=1.200s animNorm=0.282 animEnd=0.400
[BT] animEnd switch skill=melee_01 cast=2 ... elapsed=1.700s animNorm=0.400 target=0.400 reason=anim-end
[TEST] stun RESULT t=7.00 triggered=1 interrupts=1 casts=2 hits=1 rejects=8 post_interrupt_rejects=8
```

`cast=1` 没有任何 `animEnd defer/switch`（收招逻辑不执行）；`cast=2` 才有完整 defer→switch。

### 多 AI 冷却是否真隔离（本轮重点结论）

> v1.7.0 结论基于 4 AI / 10s；v1.8.0 已用 **8 AI / 30s** 复验（`cooldown_iso_samples=196` +
> 窗口 start/skip 证据），见下节「8 AI 群体验证」。下面的 4 AI 数字是 v1.7.0 历史证据。

**是。** 证据链：

1. `BTTask_CastBestSkill` 的冷却记录在 `UUTSkillCooldownSubsystem` 里，key 是
   `TWeakObjectPtr<AActor>`（Owner/Pawn）+ SkillId，天然按 AI 隔离；
2. 运行期日志里同时出现（同一 1 秒窗口）：
   `[BT] CastBestSkill start ai=TestAgentPawn_1 id=skill_a` 与
   `[BT] CastBestSkill skip ai=TestAgentPawn_0 id=skill_a cooling remaining=5.80s`；
   若冷却全局共享，AI1 在 AI0 冷却期间不可能 start `skill_a`；
3. 4 个 AI 的逐项统计各自独立累计：`skill_a=2/2/2/1`、`skill_b=2/2/1/1`、`hits=4/4/3/2`。
   为让这条可观察，Multi 用例让 4 个 AI 的行为树**错开 0.8s 启动**（`StaggerSeconds`）；
   完全对称的同时启动无法从日志区分"按 AI 隔离"和"全局同冷却"；
4. 机器校验脚本把它固化成断言：`A 冷却 skip + B start 同一技能，时间差 ≤1s` → PASS。

### 打断后的冷却判定（要求记录）

**判定：打断的施放照常进入冷却，从打断时刻起算。** 依据：
`BTTask_CastSkill::OnTaskFinished` 在 `Aborted` 时写 `LastEndTime = Now`，下次 `ExecuteTask` 用
`Now - LastEndTime < Cooldown` 拒绝；日志实测 `lastEnd=1.50` → `remaining=2.60s` 递减 → 冷却结束再施放。
与 Unity `SkillBook` 语义一致，因此没有改成"打断不消耗冷却"。副作用：打断的施放没有命中、没有收招切回。

### 本版修掉/踩到的问题

| 问题 | 现象 | 修法 |
|---|---|---|
| `SetValueAsBool` 返回 `void` | 想用返回值判断黑板键是否存在 → 编译报 `invalid argument type 'void' to unary expression` | 改为写入后再 `GetValueAsBool` 校验 |
| Stun 用例冷却拒绝刷屏 | `CastSkill` 失败后 Sequence 立即循环，0.25s 内 33 行 reject、7 秒 1064 行 | 树里把 `CastSkill` 包成 `Selector[CastSkill, Wait(0.2)]` 做失败节流（日志保留、频率降到 ~2.5/s） |
| `stun-branch-exit` 不出现 | 分支里先 `SetBlackboard(bStunned=false)`，Guard 观察者同帧中断分支，Log 没执行 | 分支顺序改为 `EnterStun → Log → SetBlackboard(false)`；日志先落盘，再由 Guard 正常中断回战斗分支 |
| Reuse 证据不够强 | 同位置重建 → 第二次 cache 与第一次同值，无法区分"重建"和"残留" | destroy 发生在回程途中（`pos=(181,400,0)`），重建 cache 与首次 `(0,400,0)` 不同，直接证明实例内存重新初始化 |
| 复用后 `ReturnToSpawn` 在 `dist=99` 处来回抖 | 冷却中反复"回出生点 19 单位 + 追回 19 单位"循环 | 如实记录：这是 `BT_MonsterMulti` 的树结构（CastBestSkill 全冷却 → 回出生点）在多单位坐标下的正常表现，不影响断言；日志有 368 行但都是同一路径 |

### 未验证（L4）

- 真实对象池不存在于 UE，验证的是等价语义（destroy + 同位置重建 + 状态复位），不是复用同一 UObject；
- 多 AI 规模：v1.8.0 已扩到 **8 AI / 30s**（见下节「8 AI 群体验证」）；**16 怪、多目标、不同树混跑**未验；
- Die 只验 Pawn 销毁 + 树停止，AIController 未做回收/复用时序；
- 打断来源只用 `ReactiveSelector + Guard` 抢占；未验 `StopTree`/Pawn 死亡/外部 Abort；
- `EnterStun` 只停移动 + 任务占位，没有真实 movement mode/输入禁用；
- L4 四用例只在编辑器 `-game` 跑过，未重新打包（L5 打包证据仍是 animEnd 树）。

## 8 AI 群体验证（v1.8.0，2026-12-10）

v1.7.0 的 L4 Multi 只验了 4 AI / 10s（`casts=13 hits=13 minDist=169.7`）。v1.8.0 把多 AI 用例
**参数化**并跑满 **30 秒**，对齐 Unity 侧"8 只怪 + 1 目标 / 30 秒"那次验证的规模。本轮只改
`ARuntimeTestRunnerL4` 的 Multi 模式、`place_tree_runner.py` 和一棵新树，`Die/Stun/Reuse`
三个 v1.7.0 用例与代码路径不变（旧证据 `ue_runtime_l4.log` 仍由 `verify_l4_evidence.py` 校验 91/91）。

### 代码改动

| 文件 | 改动 |
|---|---|
| `RuntimeTestRunnerL4.h/.cpp` | Multi 新增 `AiCount`（默认 8，`2..32`）与 `SwarmRadius`（默认 600）：AI 按 `2π/N` 均匀围 Dummy 出生；命令行支持 `-ai=8` / `-runseconds=30` / `-swarmradius=600` 覆盖；**逐帧**收集 `DeltaTime`，用 `FCoreUObjectDelegates` 的 Pre/PostGarbageCollect 统计 GC 次数/耗时；每 0.25s 采样检查位置 NaN、维护异常计数；每个采样点检查"同一技能 A 在冷却、B 可施放"的冷却隔离并累计；汇总打印 `[TEST] multi perf ...` 与带 `anomalies/nan/cooldown_iso_samples` 的 `[TEST] multi ai=8 ...` |
| `place_tree_runner.py` | 新增 `DSH_AI_COUNT` / `DSH_SWARM_RADIUS`，写 `ai_count` / `swarm_radius` 属性；原有 `DSH_L4_MODE` / `DSH_RUN_SECONDS` 路径不变 |
| `trees/monster_swarm8.json`（新增） | `BT_MonsterSwarm8`：结构同 `BT_MonsterMulti`，`MoveToTarget.stopDistance` 120→180 |
| `scripts/verify_swarm8.py`（新增） | 解析 `evidence/ue_runtime_swarm8.log` 的 91 条断言 → `evidence/swarm8_verify_report.json` |

### 编译

```bash
"/Users/Shared/Epic Games/UE_5.8/Engine/Build/BatchFiles/Mac/Build.sh" \
  UETasksEditor Mac Development -project="$HOME/Documents/ue-cpp/UETasks.uproject" -NoUBA
# [1/3] Compile Module.UETasks.cpp  [2/3] Compile RuntimeTestRunnerL4.cpp
# [3/3] Link libUnrealEditor-UETasks.dylib
# Result: Succeeded（0 error / 0 warning，Total execution time: 6.93 秒）
```

证据：`evidence/ue_build_v180.log`。

### 生成 → 校验（8 AI 对位树）

```bash
cd ~/Desktop/游戏技能集/01-代码/ue-toolkit
python3 run_ue.py ~/Documents/ue-cpp/UETasks.uproject trees/monster_swarm8.json /Game/AI
# 1/3 生成 rc=0 / 2/3 校验 rc=0 / 3/3 依赖 rc=0
# bt_build_report.json:    ok=True issues=[]
# bt_validate_report.json: ok=True issues=[]（8/8）
# deps_report.json:        3 项依赖 independent=True missing=[]
```

- `BT_MonsterSwarm8` = `Selector[Sequence[SelectTarget, IsTargetValid, LockTarget,
  MoveToTarget(stopDistance=180), CastBestSkill, Wait], ReturnToSpawn]`；
- **几何**：8 只 AI 停在半径 180 的圆上 → 相邻最小间距 `2*180*sin(22.5°)=137.766cm≈1.377m`，
  与 Unity 侧那次验证的最小间距 **1.377m** 同一几何口径；
- 证据：`evidence/bt_build_report_swarm8.json`、`bt_validate_report_swarm8.json`（8/8）、`deps_report_swarm8.json`。

### 放置 + 运行（8 AI / 30 秒）

```bash
cd ~/Documents/ue-cpp
UE="/Users/Shared/Epic Games/UE_5.8/Engine"
# 1) 放 runner（覆盖地图里的旧 runner）
DSH_RUNNER_CLASS=RuntimeTestRunnerL4 DSH_L4_MODE=Multi \
DSH_TREE=/Game/AI/BT_MonsterSwarm8.BT_MonsterSwarm8 \
DSH_RUN_SECONDS=30 DSH_AI_COUNT=8 DSH_SWARM_RADIUS=600 DSH_DESTROY_AT=-1 \
DSH_PLACE_OUT="$HOME/Documents/ue-cpp/place_swarm8_report.json" \
"$UE/Binaries/Mac/UnrealEditor-Cmd" "$HOME/Documents/ue-cpp/UETasks.uproject" \
  -run=pythonscript -script="$HOME/Documents/ue-cpp/place_tree_runner.py" \
  -nullrhi -unattended -nosplash -stdout

# 2) 跑满 30 秒（runner 到点 RequestExit）
"$UE/Binaries/Mac/UnrealEditor-Cmd" "$HOME/Documents/ue-cpp/UETasks.uproject" /Game/Maps/TestMap \
  -game -nullrhi -unattended -nosplash -stdout

# 3) 机器校验
cd ~/Desktop/游戏技能集/01-代码/ue-toolkit && python3 scripts/verify_swarm8.py
```

- 8 只 AI 出生在 Dummy（`(2000,2000,0)`）半径 600 的 8 等分圆上，行为树按 `0.8s` 错开启动
  （最后一只 5.6s 启动），30s 采样 120 次（0.25s/次）；
- **"30 秒"口径**：指**引擎世界时间**（`[TEST] multi state t=0.25 → t=30.00`）。本机 headless
  `-game` 的世界时间推进比墙钟快（本次进程墙钟约 11s，日志内 `t=0→30.00`），核对时长用日志里的
  `t=`/帧号，不要用时间戳差值（该现象此前已记录在 `docs/ue-cpp.md`）；
- 放置记录：`evidence/place_swarm8_report.json`（`properties.ai_count="8"`、`run_seconds="30.0"`、
  `tree_path=/Game/AI/BT_MonsterSwarm8...`、`saved=true`）。

### 实测结果（`evidence/ue_runtime_swarm8.log`）

```
[TEST] multi ai=8 casts=59 hits=59 minDist=137.8 overlap_pairs=0 samples=120 alive=8
       brain_running=8 targets_ok=8 dummy_hits=59 hits_consistent=1 anomalies=0 nan=0
       invalid_samples=0 cooldown_iso_samples=196 run_seconds=30.0
[TEST] multi perf duration=30.00 frames=59942 avgFps=1998.0 frameAvgMs=0.50
       frameP95Ms=0.50 frameMaxMs=24.09 hitches50=0 hitches100=0 gcCount=0 gcMs=0.00
[TEST] multi cooldown-isolation t=2.25 skill=skill_a cooling_ai=TestAgentPawn_0
       cooling_remaining=5.58s cooling_casts=1 free_ai=TestAgentPawn_1 free_casts=1
```

| 项 | UE 实测（v1.8.0） | Unity 已验收 | 说明 |
|---|---|---|---|
| 规模 / 时长 | 8 AI + 1 Dummy / 30s | 8 怪 + 1 目标 / 30s | 一致 |
| 总施放 / 总命中 | **59 / 59** | 56 / 48 | UE 每次施放都命中（hitRadius=500，施放前已到 180 距离） |
| 逐 AI 施放 | `8/8/8/8/8/7/6/6` | — | 8 只 AI 都独立选敌/移动/施放 |
| 逐 AI 命中 | `8/8/8/8/8/7/6/6` | — | 与 Dummy 受击 59 次账目一致（`hits_consistent=1`） |
| 技能分布 | `skill_a=30`、`skill_b=29` | — | 两技能都被选到 |
| 最小两两间距 | **137.8cm = 1.378m** | 1.377m | 同一几何口径（8 等分半径 180 圆） |
| <50 重叠采样 | **0** | 0 | `overlap_pairs=0`，无 overlap 日志行 |
| 异常 / NaN | **0 / 0** | 0 / 0 | `anomalies=0 nan=0 invalid_samples=0`；运行段无 Error/Warning |
| 冷却隔离 | 运行时采样 **196** 次 + 1.5s 窗口 start/skip 证据 | — | 见下方"冷却隔离证据链" |
| 30s 性能 | 59942 帧、p95 0.50ms、max 24.09ms、hitch(>50ms)=0、GC=0 | — | `-nullrhi` headless 无限帧口径，不代表带渲染 |

机器校验：`python3 scripts/verify_swarm8.py` → **91/91 checks passed**，
报告 `evidence/swarm8_verify_report.json`（含逐 AI 账目、帧时间、冷却隔离窗口证据、Unity 对照）。

### 冷却隔离证据链（要求：同一时间窗口内 A 冷却时 B 仍能施放）

1. **结构**：`CastBestSkill` 的冷却记录在 `UUTSkillCooldownSubsystem`，key = `Owner(Pawn) + SkillId`，
   天然按 AI 隔离；本版又新增运行时采样把它固化成数字：
   `[TEST] multi cooldown-isolation ... cooling_ai=TestAgentPawn_0 cooling_remaining=5.58s
   free_ai=TestAgentPawn_1 free_casts=1`（同一时刻同一技能：A 在冷却、B 已冷却完且施放过），
   30s 内累计 196 次采样命中该条件；
2. **窗口强证据**：`[BT] CastBestSkill start ai=TestAgentPawn_0 id=skill_a` 与
   `[BT] CastBestSkill skip ai=TestAgentPawn_1 id=skill_a cooling remaining=5.80s`
   在 0.2s 内同时出现（`verify_swarm8.py` 断言时间差 ≤1.5s、AI 不同、remaining>0）。
   若冷却全局共享，AI0 的 start 必然被拒绝，不可能出现这条组合；
3. **逐 AI 独立账目**：8 只 AI 的 `casts/skill_a/skill_b/hits` 分别独立累计，
   且逐 AI 的 `[BT] CastBestSkill start` 次数与统计行完全一致（机器校验逐只比对）；
4. **错开启动**：8 只 AI 按 0.8s 错开（完全对称同时启动时无法从日志区分"按 AI 隔离"与"全局同冷却"）。

### 帧时间 / GC（30s 窗口）

- `frames=59942`、`avgFps=1998.0`、`frameAvgMs=0.50`、`frameP95Ms=0.50`、`frameMaxMs=24.09`、
  `hitches50=0`、`hitches100=0`、`gcCount=0`、`gcMs=0.00`；
- 说明：`-game -nullrhi` 不渲染、不限帧，帧时间主要是逻辑 tick 成本 + 偶发 24ms 尖峰；
  30s 内**没有 GC、没有 >50ms 的 hitch**，没有出现需要解释的性能问题。该口径不能外推到带渲染/打包环境。
- runner 在 `Tick()` 里逐帧收 `DeltaTime`；GC 用 `FCoreUObjectDelegates::GetPreGarbageCollectDelegate()` /
  `GetPostGarbageCollect()` 计数与计时（`EndPlay` 时解绑）。

### 本版修掉/踩到的问题

| 问题 | 现象 | 修法 |
|---|---|---|
| 4 AI 硬编码 | `StartMultiMode` 固定 4 个 offset、状态采样/汇总都写死 4 | 改为 `AiCount` 参数 + `2π/N` 均匀角度生成；状态行/汇总全部按 N 动态拼接（支持 2..32，方便扩 16） |
| 位置对位与 Unity 不可比 | `BT_MonsterMulti` 的 stopDistance=120 → 8 AI 最小间距 91.8cm，和 Unity 1.377m 不同几何 | 新增 `BT_MonsterSwarm8`（stopDistance=180）→ 最小间距 137.77cm ≈ 1.377m，与 Unity 同口径 |
| 状态行 8 只 AI 太长 | 原格式 `ai0=... ai1=...` 固定 4 个占位 | 改成 `positions=[...] targets=[...] casts=[...]` 列表格式（机器校验按 `[...]` 解析） |
| 早期采样目标为 `no-bb` | 8 只 AI 错开启动，t<5.6s 时部分 AI 还没跑树 | 不算异常：校验只要求"全部启动后（t>=6.0）所有采样有目标"，另断言最后一次采样 8 只都有目标 |
| 无帧时间/GC 观测 | 原 runner `bCanEverTick=false`，只有世界时间 | 打开 Tick 逐帧收 DeltaTime + GC 委托计数；汇总打印 `[TEST] multi perf ...` |

## 真实动画时钟 + 骨骼 Socket 跟随（v1.9.0，2026-12-13）

v1.9.0 把此前标注「没做（无骨骼 FBX）」的两件事**真做真验**：

1. `animEnd` 从「模拟时钟」升级为**真实骨骼动画播放时钟**（配置了 `AnimSequence` 就走 real，保留模拟回退）；
2. **骨骼 Socket 随骨骼动画跟随**（`SK_Archer` 的 `WeaponSocket@hand_r` 挂道具，真实播放 `AS_Combo_02` 采样验证）。

### 素材与导入（真 FBX 进 UE）

素材：`~/Desktop/游戏技能集/05-素材/Archer Animation Pack 1.0.unitypackage`（172 MB）解包后的 3 个 FBX，
放在 `/tmp/archer-fbx/`（`ARCHER_FBX_DIR` 可覆盖）：

| 文件 | 字节 | 用途 |
|---|---|---|
| `9CG_Archer.fbx` | 2,297,120 | 骨骼网格 `SK_Archer` |
| `Combo_Attack_02_All.fbx` | 1,596,032 | 动画 `AS_Combo_02` |
| `Idle.fbx` | 1,837,312 | 动画 `AS_Idle` |

导入脚本：`scripts/ue_import_realanim.py`（工程内副本 `~/Documents/ue-cpp/import_archer_assets.py`）。

```bash
UE="/Users/Shared/Epic Games/UE_5.8/Engine/Binaries/Mac/UnrealEditor-Cmd"
"$UE" ~/Documents/ue-cpp/UETasks.uproject \
  -ExecutePythonScript="scripts/ue_import_realanim.py /tmp/realanim/import_report.json" \
  -unattended -nosplash -nullrhi -abslog=/tmp/realanim/import_editor.log -stdout
```

**UE 5.8 上必须处理的两个工程事实**（都踩到了，已写进脚本）：

- 默认走 **Interchange** 导入 FBX；**动画-only FBX** 在 Interchange 下报
  `提供的源数据中没有要导入的内容`。要设 CVar `Interchange.FeatureFlags.Import.FBX 0`
  切回 legacy FBX 管线，并显式给 `FbxImportUI.mesh_type_to_import`
  （Python 枚举名是 `unreal.FBXImportType.FBXIT_SKELETAL_MESH` / `FBXIT_ANIMATION`，
  不是 `unreal.FbxImportType`——写成后者会静默不生效、被导入成 StaticMesh）。
- 导入后要 `EditorAssetLibrary.save_directory` 并**新进程 `load_asset` 回读**：
  否则 `Skeleton` 可能只在内存里，下次启动动画资产的 Skeleton 引用失效
  （实测删除目录重导时表现为 Socket 重复累加/资产删不掉）。

导入结果（新进程回读，`evidence/ue_import_realanim.log`）：

| 资产 | 结果 |
|---|---|
| `/Game/Archer/SK_Archer` | 骨骼 **97**（RefSkeleton 全量）；Skeleton `/Game/Archer/SK_Archer_Skeleton` |
| `SK_Archer` Socket | `WeaponSocket` @ 骨骼 `hand_r`，相对变换 (0,0,0)/(0,0,0)，**恰好 1 个** |
| `/Game/Archer/AS_Combo_02` | **4.250 s / 255 帧 / 60 fps**，与 `five_segment_Combo_Attack_02_All.json` 的 `duration_s=4.25 / fps=60` 一致 |
| `/Game/Archer/AS_Idle` | 10.000 s / 240 帧 / 24 fps |
| Skeleton 一致性 | 三条资产同一 Skeleton（`skeleton_matches_combo_idle=1`） |

**两处口径差异如实记录（不凑数）**：任务书给的「Combo 256 帧 / 24fps / 结束约 10.67s、帧 71≈2.96s」
与素材实际不符——FBX 存的是 60fps，1..256 帧即 4.25s，f71=1.167s；与既有五段采样证据一致，以实测为准。
骨骼数 UE=97 vs Blender 审计=94：UE 的 RefSkeleton 含 FBX 全部节点（多出 `Weapon_Bow_L/R`、
`Bow_String` 等非变形骨），两者都按原始数值记录。

### animEnd：真实动画时钟（`BTTask_CastSkill`）

代码（`~/Documents/ue-cpp/Source/UETasks`）：

- `UBTTask_CastSkill` 新增两个软引用：`TSoftObjectPtr<UAnimSequence> AnimSequence` / `IdleSequence`；
- **real 路径**：加载 `AnimSequence` → `AnimLength = Seq->GetPlayLength()`（不再用配置的 `AnimLength`/反推），
  在 AI Pawn 的 `USkeletalMeshComponent` 上 `SetAnimationMode(AnimationSingleNode)` + `PlayAnimation(Seq,false)`；
  `animNorm = 已播放时长 / 真实长度`，已播放时长优先取
  `UAnimSingleNodeInstance::GetCurrentTime()`（日志 `animtime=1`），取不到才回退施放经过时间并打警告；
- 切回 idle 时真实 `PlayAnimation(IdleSequence, true)`（日志 `playIdle=1`）；
- **simulated 回退**：未配置 `AnimSequence`（或加载/播放失败）时沿用旧时钟，日志 `clock=simulated`；
- 所有相关日志都带 `clock=real|simulated`，不会出现「看不出走的哪条路径」的日志。

行为树配置（`trees/monster_animend.json` → `run_ue.py` 重新生成 `/Game/AI/BT_MonsterAnimEnd`）：
`duration=2.2s`、`animEnd=0.4`、`retractDuration=0.8s`、`animSequence=/Game/Archer/AS_Combo_02`、
`idleSequence=/Game/Archer/AS_Idle`。生成器新增 `soft_props`（`TSoftObjectPtr` 必须传已加载的 UObject，
传 `SoftObjectPath` 会报 `Cannot nativize`），校验器新增这两条软引用的**跨进程回读**。
本轮生成/校验/依赖：`bt_build_report.json ok=True`；`bt_validate_report.json ok=True`（10/10，
含「CastSkill animEnd 参数 + 真实动画软引用跨进程一致」）；`deps_report.json` 5 项 independent=True。

运行（`-btrealanim` 由 `AUTTestGameMode` deferred-spawn runner，12s）：

```bash
"$UE" ~/Documents/ue-cpp/UETasks.uproject /Game/Maps/TestMap -game -nullrhi \
  -unattended -nosplash -stdout -btrealanim -abslog=/tmp/realanim/animend_real.log
```

日志（原样，`evidence/ue_runtime_realanim.log` A 段）：

```
[BT] skill start id=skill_a cast=1 duration=2.20s ... animLen=4.250s animEnd=0.400 retract=0.80s clock=real play=1
[BT] animEnd real seq=AS_Combo_02 animLen=4.250s animNorm=0.000 animEnd=0.400 clock=real configLen=4.250s (real 长度覆盖配置值)
[BT] animEnd defer skill=skill_a cast=1 clip=idle elapsed=1.400s animNorm=0.329 animEnd=0.400 due=1.700s bindLen=4.250s clock=real seq=AS_Combo_02 played=1.400s
[BT] animEnd switch skill=skill_a cast=1 ... elapsed=1.700s animNorm=0.400 target=0.400 bindLen=4.250s reason=anim-end reached=1 clock=real seq=AS_Combo_02 played=1.700s animtime=1 playIdle=1
[BT] skill end id=skill_a cast=1 elapsed=2.20s animNorm=0.118 lastSwitchNorm=0.400 clock=real seq=AS_Combo_02
```

实测：12s 内 **5 次完整施放**（第 6 次进行中），每次
defer（animNorm=0.329）→ **switch（animNorm=0.400，目标 0.400±0.05）**，`animtime=1`（进度取自动画实例）、
`playIdle=1`（真实播放 idle）、`lastSwitchNorm=0.400`；命中照旧（`hits=5`，animEnd 不改命中判定）。

**模拟回退仍可用**（`-btsimulatedfallback` 跑 `BT_MonsterFull`，树里没有 AnimSequence）：

```
[BT] skill start id=melee_01 cast=1 ... animClip=None animLen=1.200s animEnd=1.000 retract=0.50s clock=simulated play=0
[BT] animEnd switch ... animNorm=1.000 ... clock=simulated seq=None played=0.000s animtime=0 playIdle=0
```

### 骨骼 Socket 随骨骼动画跟随

- 编辑器工具 `UArtAssetTools::EnsureSocketOnSkeletalMesh` 在 `SK_Archer` 上创建/校准
  `WeaponSocket`（骨骼 `hand_r`）并保存；
- 运行期 `ASkeletalSocketProbe`（`-realsocketprobe`）：`SkeletalMeshComponent` 载入 `SK_Archer`，
  在 Socket 上挂 `SM_TestCube` 道具（`AttachToComponent(SnapToTarget)` + 相对变换清零），
  真实播放 `AS_Combo_02`，在 **10 个时间点**采样道具世界坐标与
  `SkelMesh->GetSocketTransform(WeaponSocket, RTS_World)` 期望坐标。

日志（原样，`evidence/ue_runtime_realanim.log` C 段）：

```
[ARTPROBE] SKELETAL mesh=SK_Archer bones=97 sockets=1 socket=WeaponSocket socket_found=1 socket_bone=hand_r bone=hand_r bone_index=44
[ARTPROBE] SKELETAL anim seq=AS_Combo_02 animLen=4.250s play=1 clock=real
[ARTPROBE] SKELETAL attach prop=SkeletalPropActor_0 parent=SkelMesh socket=WeaponSocket attached=1 ...
[ARTPROBE] SKELETAL SAMPLE i=0 t=0.20 prop=(23.6880,-545.1144,168.7023) socket=(...) error_cm=0.000000 disp_cm=0.000
...
[ARTPROBE] SKELETAL SAMPLE i=5 t=2.70 prop=(-22.8667,-406.3035,85.7668) socket=(...) error_cm=0.000000 disp_cm=168.268
[ARTPROBE] SKELETAL SOCKET RESULT socket=WeaponSocket bone=hand_r samples=10 max_disp_cm=214.295 max_error_cm=0.000000 tolerance_cm=0.0010 attached=1 anim_play=1 pass_samples=1 pass_moved=1 pass_follow=1 PASS=1
[ARTPROBE] SKELETAL DONE socket_pass=1
```

实测：道具随骨骼动画位移 **214.295 cm**（要求 > 1cm），与 `GetSocketTransform` 误差
**0.000000 cm**（要求 < 1e-3），10 次采样全部为 0。

### 机器校验

```bash
cd ~/Desktop/游戏技能集/01-代码/ue-toolkit && python3 scripts/verify_realanim.py
# PASS 36 / FAIL 0（退出码 0）
```

`scripts/verify_realanim.py` 断言的 36 项覆盖：编译 0 error、导入骨骼/动画长度/帧率/Skeleton 一致性、
真机日志 `clock=real` 与 `animNorm=0.400±0.05`、defer 早于切回、`animtime=1`、`playIdle=1`、
模拟回退 `clock=simulated`、Socket 位移/误差/采样数、三处动画长度一致。报告：
`evidence/verify_realanim_report.json`，输出：`evidence/verify_realanim.log`。

### 本版修掉/踩到的问题

| 问题 | 现象 | 修法 |
|---|---|---|
| Interchange 默认导入 | 动画-only FBX 报「提供的源数据中没有要导入的内容」，导入产出 0 资产 | 导入前设 CVar `Interchange.FeatureFlags.Import.FBX 0` 走 legacy 管线 |
| `FBXImportType` 枚举名写错 | `unreal.FbxImportType` 不存在被静默跳过 → 网格按 StaticMesh 导入、动画失败 | 改用 `unreal.FBXImportType.FBXIT_*` 并回读 UI 参数 |
| 软引用写不进行为树 | `Cannot nativize 'SoftObjectPath' as 'AnimSequence'` | `TSoftObjectPtr` 属性传**已加载 UObject**；校验器同时加跨进程回读 |
| GameMode spawn runner 用 `SpawnActor` | `BeginPlay` 在 `ConfigureForRun` 之前跑，日志里树/时长是默认值（`BT_MonsterFull 8s`） | 改 `SpawnActorDeferred` + `ConfigureForRun` + `FinishSpawningActor`（v1.6.0 打包 spawn 兜底也有同样的潜在 bug） |
| Skeleton 未落盘 | 新进程里动画资产的 Skeleton 引用无效、Socket 重复累加 | 导入后 `save_directory` + 新进程回读验证 |
| TestMap 历史 runner 残留 | `-game` 时旧 runner 抢先跑/提前退出，干扰新用例 | `clean_testmap_runners.py` 清空并用命令行开关 spawn |
| 任务书数据与素材不符 | 任务书写 24fps/10.67s；实测 FBX 60fps/4.25s | 以导入实测 + 既有五段采样证据为准，差异写进本节 |

### 未验证（v1.9.0 新增边界）

- 只做了「单节点 `PlayAnimation`」路径，**没有**验证 AnimBP 状态机、Montage/Notifies、动画重定向（Retarget）；
- 只验证了 1 个骨骼 Socket（`WeaponSocket@hand_r`）+ 1 条动画（`AS_Combo_02`），多 Socket/多剪辑未覆盖；
- Socket 采样窗口 0~4.7s（动画 4.25s），未逐帧比对道具与骨骼旋转；
- 打包产物（L5）未重新打包验证真实动画；L5 证据仍是 v1.6.0 的模拟时钟版本；
- `AS_Idle` 只验证了「能被真实播放」（`playIdle=1`），未验证 idle 循环/过渡观感。

## 未验证 / 限制

| 项 | 原因 |
|---|---|
| 有 NavMesh 时的路径移动分支 | 本工程未烘焙 NavMesh，`MoveToTarget`/`ReturnToSpawn`/`Patrol` 只实测了直线退化路径（`nav=0 fallback=direct`） |
| `CastBestSkill` 的 animEnd | 多技能绑定不同剪辑未接 animEnd（`CastSkill` 已在 v1.9.0 接真实动画） |
| `animEnd` 强制切回分支 | `reason=skill-end` 分支只有代码路径，运行期没有构造"剪辑比技能长"的用例 |
| Windows 打包 | 只做了 macOS Development；Windows BuildCookRun/签名未验 |
| Shipping/Distribution 打包 | 未执行；签名/公证未验 |
| 打包后其它树 | 只打包跑了 `BT_MonsterAnimEnd`；战斗全链路/巡逻/parity 未逐个打包重跑 |
| `AUTTestGameMode` spawn 兜底 | 打包产物地图自带 runner，只验证到 "runner already in map, skip spawn" 分支 |
| `Parallel` 运行期语义 | 只验证到生成 + 结构校验；SimpleParallel 的中断/背景树清理需要单独用例 |
| `Guard` 的 TargetValid 变体 | 运行期只跑了 BlackboardKey 变体；TargetValid 变体在 `BT_MonsterParity` 做结构 + 参数回读校验 |
| `ReactiveSelector` 语义差异 | UE 的“可用”只能由装饰器条件表达；抢占会复位旧分支（Unity 普通 Selector 不会） |
| 巡逻被高优先级分支打断 | 巡逻树的目标清空是单向的（清空后不再恢复），没构造“巡逻中发现新目标、切回战斗”的用例 |
| `IsTargetValid` 失败分支 | 空/已销毁/类不匹配是编译期逻辑，运行期只跑了成功路径 |
| 真实对象池 | UE 无对象池；L4 只验证 destroy + 同位置重建的等价语义，不是复用同一 UObject |
| 多 AI 规模 | v1.8.0 已验证 8 AI + 1 Dummy / 30s（0 异常/0 NaN/0 重叠，冷却按 AI 隔离）；16 怪、多目标、不同树混跑未验 |
| 多 AI 性能口径 | 30s 帧时间/GC 是 `-nullrhi` headless 口径（无渲染、无限帧），不能外推到带渲染/打包环境 |
| `Die` 的控制器回收 | 只验 Pawn 销毁 + 树停止；AIController 仍留在世界，未验回收/复用时序 |
| `EnterStun` 的移动禁用 | 只 `StopMovementImmediately` + 任务占位，没有真实 movement mode / 输入禁用 |
| L4 打包回归 | L4 四个用例只在编辑器 `-game` 跑过，未重新打包（L5 打包证据仍是 animEnd 树） |
| 打包后的真实动画 | v1.9.0 真实动画只在编辑器 `-game -nullrhi` 验证；未重新 BuildCookRun 打包验证（L5 仍是 v1.6.0 模拟时钟） |
| AnimBP / Montage / Retarget | v1.9.0 只验证单节点 `PlayAnimation`，没有状态机、Montage/Notify、骨骼重定向 |
| 多骨骼 Socket / 多剪辑 | 只验证 `WeaponSocket@hand_r` + `AS_Combo_02`，多 Socket、多动画混跑未覆盖 |

## 证据文件

| 文件 | 内容 |
|---|---|
| `evidence/ue_import_realanim.log` | **v1.9.0 真实骨骼 FBX 导入证据**（legacy 管线 / SK_Archer 97 骨 / WeaponSocket@hand_r / AS_Combo_02 4.250s 255 帧 60fps / AS_Idle 10.000s，新进程回读） |
| `evidence/ue_runtime_realanim.log` | **v1.9.0 真实动画时钟 + 模拟回退 + 骨骼 Socket 跟随真跑日志**（`clock=real`×5 次切回 0.400 / `clock=simulated` 回退 / Socket 10 采样 位移 214.295cm 误差 0） |
| `evidence/ue_build_v190.log` | v1.9.0 编译日志（Result: Succeeded，0 error） |
| `evidence/import_report_realanim.json` | v1.9.0 导入脚本报告（骨骼/Socket/动画长度/帧率/Skeleton） |
| `evidence/asset_verify_realanim.json` | v1.9.0 新进程资产回读报告 |
| `evidence/bt_{build,validate}_report_animend.json` / `deps_report_animend.json` | v1.9.0 重生成 animEnd 树：生成 ok / 跨进程校验 10/10（含真实动画软引用）/ 依赖 5 项 independent |
| `evidence/verify_realanim_report.json` / `verify_realanim.log` | v1.9.0 机器校验报告 **36/36 PASS** |
| `evidence/ue_runtime_swarm8.log` | **v1.8.0 8 AI / 30s 完整运行段日志**（从 runner BeginPlay 到进程退出，2886 行原样保留；运行段 Error/Warning/Ensure/Fatal = 0） |
| `evidence/swarm8_verify_report.json` | **v1.8.0 8 AI / 30s 机器校验报告 91/91**（规模/逐 AI 施放命中/间距/异常·NaN/冷却隔离/性能 + Unity 对照） |
| `evidence/ue_build_v180.log` | v1.8.0 编译日志（3 动作，0 error） |
| `evidence/bt_{build,validate}_report_swarm8.json` / `deps_report_swarm8.json` | `BT_MonsterSwarm8` 生成 / 校验 8/8 / 依赖 |
| `evidence/place_swarm8_report.json` | 8 AI / 30s runner 放置记录（ai_count=8 / run_seconds=30 / 树 / 保存） |
| `evidence/ue_runtime_l4.log` | **v1.7.0 L4 四个用例运行期证据**（Die/Stun/Multi/Reuse，1094 行 `[BT]/[TEST]`） |
| `evidence/l4_verify_report.json` | **v1.7.0 L4 机器校验报告 91/91**（四用例逐项断言） |
| `evidence/ue_build_v170.log` | v1.7.0 编译日志（8 动作，0 error） |
| `evidence/bt_{build,validate}_report_die.json` / `deps_report_die.json` | `BT_MonsterDie` 生成 / 校验 7/7 / 依赖 |
| `evidence/bt_{build,validate}_report_stun.json` / `deps_report_stun.json` | `BT_MonsterStun` 生成 / 校验 11/11 / 依赖 |
| `evidence/bt_{build,validate}_report_multi.json` / `deps_report_multi.json` | `BT_MonsterMulti` 生成 / 校验 8/8 / 依赖 |
| `evidence/place_l4_die_report.json` 等 4 份 | L4 runner 放置记录（Mode/树/时长/保存） |
| `evidence/unit_tests_v170.txt` | v1.7.0 单元测试回归（13/13 + 21/21） |
| `evidence/ue_runtime_animend.log` | **v1.6.0 animEnd 运行期证据**（defer 0.282 → switch 0.400 ×4、命中/中断） |
| `evidence/ue_runtime_full_v160.log` | v1.6.0 回归：旧树 `BT_MonsterFull` 默认 `animEnd=1.0` 路径 |
| `evidence/ue_runtime_packaged.log` | **v1.6.0 打包产物运行证据**（8s、hits=4、4 次切回 0.400、RESULT） |
| `evidence/ue_runtime_packaged_attempt1.log` | 打包尝试 1 失败证据（树资产未 cook） |
| `evidence/ue_package_v160.log` | 三次 BuildCookRun 关键日志 + archive 行为说明 |
| `evidence/package_artifacts_v160.txt` | 打包产物路径/大小/运行命令/日志位置 |
| `evidence/ue_build_v160.log` | v1.6.0 编译日志（animEnd + GameMode） |
| `evidence/bt_build_report_animend.json` | `BT_MonsterAnimEnd` 生成报告（animEnd 参数回读） |
| `evidence/bt_validate_report_animend.json` | 结构校验 **10/10**（含 animEnd 跨进程一致） |
| `evidence/deps_report_animend.json` | 依赖报告 |
| `evidence/unit_tests_v160.txt` | 单元测试 13/13 + 21/21 |
| `evidence/place_animend_report.json` | animEnd runner 放置记录 |
| `evidence/place_full_v160_report.json` | 回归 runner 放置记录 |
| `evidence/ue_runtime_parity.log` | **v1.5.0 运行期证据**（165 行：抢占 / Guard 回退 / 冷却回退 / 黑板三件套 / Invert / HasTarget） |
| `evidence/ue_build_v150.log` | v1.5.0 编译日志（20 个动作，`Result: Succeeded`） |
| `evidence/bt_build_report_parity.json` | `BT_MonsterParity` 生成报告（23 节点 + 2 种 Guard + 驱动服务 + 数组参数回读） |
| `evidence/bt_validate_report_parity.json` | `BT_MonsterParity` 结构校验 13/13 |
| `evidence/deps_report_parity.json` | `BT_MonsterParity` 依赖报告（3 项，independent） |
| `evidence/bt_build_report_parity_runtime.json` | `BT_MonsterParityRuntime` 生成报告 |
| `evidence/bt_validate_report_parity_runtime.json` | `BT_MonsterParityRuntime` 结构校验 11/11 |
| `evidence/deps_report_parity_runtime.json` | `BT_MonsterParityRuntime` 依赖报告 |
| `evidence/bt_parity_probe.json` | 新类注册 / UENUM 成员 / 驱动服务 / 数组写入探针 |
| `evidence/place_parity_report.json` | parity runner 放进 TestMap 的记录 |
| `evidence/ue_runtime_patrol.log` | **v1.4.0 巡逻运行期日志**（72 行：打怪命中 → 清目标 → 4 个巡逻点循环） |
| `evidence/ue_runtime_decorator.log` | **v1.4.0 装饰器运行期日志**（51 行：`Repeater(2)` 让 SelectTarget 连续执行两次） |
| `evidence/bt_decorator_probe_create.json` | 装饰器脚本化探针（create）：类能力、SimpleParallel、根/连线装饰器、保存 |
| `evidence/bt_decorator_probe_verify.json` | 装饰器脚本化探针（verify）：新进程回读，证明持久化 |
| `evidence/bt_build_report_patrol.json` | `BT_MonsterPatrol` 生成报告（含 `props_applied`、`dump`） |
| `evidence/bt_validate_report_patrol.json` | `BT_MonsterPatrol` 结构校验 8/8 |
| `evidence/deps_report_patrol.json` | `BT_MonsterPatrol` 依赖报告（3 项，`independent: true`） |
| `evidence/bt_build_report_mixed.json` | `BT_MonsterMixed` 生成报告（`Parallel` + 根/连线装饰器） |
| `evidence/bt_validate_report_mixed.json` | `BT_MonsterMixed` 结构校验 11/11（含 SimpleParallel 3 条约束） |
| `evidence/deps_report_mixed.json` | `BT_MonsterMixed` 依赖报告 |
| `evidence/bt_build_report_decor_runtime.json` | `BT_MonsterDecorRuntime` 生成报告（`decorators_applied`） |
| `evidence/bt_validate_report_decor_runtime.json` | `BT_MonsterDecorRuntime` 结构校验 8/8 |
| `evidence/deps_report_decor_runtime.json` | `BT_MonsterDecorRuntime` 依赖报告 |
| `evidence/bt_build_report_inverter.json` | **Inverter 不可行**的构建报告（`unsupported` 里有完整原因） |
| `evidence/bt_validate_report_inverter.json` | Inverter 树校验（ok，warning: 无原生类跳过） |
| `evidence/deps_report_inverter.json` | Inverter 树依赖报告 |
| `evidence/ue_runtime_full.log` | v1.3.0 战斗全链路运行期日志（114 行） |
| `evidence/bt_build_report_full.json` | `BT_MonsterFull` 生成报告（含 `props_applied`） |
| `evidence/bt_validate_report_full.json` | 结构校验 7/7 |
| `evidence/deps_report_full.json` | 依赖报告（3 项，`independent: true`） |
| `evidence/ue_runtime.log` | v1.0.0 HitBox 运行期日志 |
| `evidence/ue_runtime_combat.log` | 旧战斗树运行期日志 |
| `evidence/ue_runtime_dedup.log` | 去重/过滤修复后的日志 |

## 收尾：清理残留进程（必做）

无头 UE 跑崩或超时被杀时，引擎会拉起 `CrashReportClient` 且不退出（每个可占 ~97% CPU），
`UnrealTraceServer` 会变成孤儿进程。文件比对看不出这类污染，但机器会越跑越慢。

```bash
python scripts/cleanup_ue_leftovers.py
```

`verify_all_ue.py` / `run.bat` 已在每次跑完自动调用；手工跑 UE 后建议也执行一次。
实测案例：清理 8 个 `CrashReportClient` + 1 个存活 9 小时的 `UnrealTraceServer`，load 从 10.25 回落。

