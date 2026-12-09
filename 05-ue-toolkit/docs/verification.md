# UE 工具链验证记录

> **冻结说明**：本记录是"只有合成资源经验"时的结论。
> 真实动画跑通后需要复核：`HitBox` 是否该改成带持续时间的窗口、是否需要独立前摇任务、
> 受击打断如何实现。API 事实与编译配置不受影响。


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
cd ~/Desktop/ue-toolkit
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

## 未验证 / 限制

| 项 | 原因 |
|---|---|
| 有 NavMesh 时的路径移动分支 | 本工程未烘焙 NavMesh，`MoveToTarget`/`ReturnToSpawn` 只实测了直线退化路径（`nav=0 fallback=direct`） |
| 多 AI 共享同一棵树的冷却记账 | 冷却状态存在节点实例内存（per tree instance），但本次只用一个 AI 验证 |
| 技能被打断 | `OnTaskFinished` 里按打断时刻记冷却，未单独构造打断用例 |
| 打包后运行 | 只在 `-game` 未打包环境跑过 |
| `Parallel` | 已映射未单独实测 |
| `IsTargetValid` 失败分支 | 空/已销毁/类不匹配是编译期逻辑，运行期只跑了成功路径 |

## 证据文件

| 文件 | 内容 |
|---|---|
| `evidence/ue_runtime_full.log` | v1.3.0 战斗全链路运行期日志（114 行） |
| `evidence/bt_build_report_full.json` | `BT_MonsterFull` 生成报告（含 `props_applied`） |
| `evidence/bt_validate_report_full.json` | 结构校验 7/7 |
| `evidence/deps_report_full.json` | 依赖报告（3 项，`independent: true`） |
| `evidence/ue_runtime.log` | v1.0.0 HitBox 运行期日志 |
| `evidence/ue_runtime_combat.log` | 旧战斗树运行期日志 |
| `evidence/ue_runtime_dedup.log` | 去重/过滤修复后的日志 |
