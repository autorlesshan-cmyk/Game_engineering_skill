# 变更记录

# 变更记录

## 1.5.0 — 23/23 节点补齐（等价实现）+ 运行期验证

- 新增 5 个 C++ 任务：`BTTask_SetBlackboard`（Float/Int/Bool/Object 写黑板）、
  `BTTask_CheckBlackboard`（按类型/比较符检查，相等 Succeeded）、`BTTask_AddBlackboard`（数值自增）、
  `BTTask_HasTarget`（黑板目标非空 Succeeded）、`BTTask_Log`（打 `[BT] <text>`）。
- 新增组合/装饰（C++ 自定义类）：
  - `UBTComposite_ReactiveSelector` + 内置驱动服务 `UBTService_ReactiveSelectorDriver`：
    每帧从第一个子节点重评装饰器条件，高优先级分支可用时 `RequestExecution(..., Aborted)` 抢占并复位旧分支
    （等价 Unity `ReactiveSelector`）；驱动服务是组合节点的默认子对象，`InitializeFromAsset` 兜底。
  - `UBTComposite_Invert`：单子节点复合，`NotifyNodeDeactivation` 里 Succeeded↔Failed 互换
    （UE 5.8 无 Inverter，这是 v1.4.0 结论之后落的等价实现；任务/子树子节点都覆盖，Aborted 不反转）。
  - `UBTDecorator_Guard`：挂在“父组合→分支”连线上，`FlowAbortMode=Self`，激活时做条件闸门、
    运行期每帧检查，条件失效即 `ConditionalFlowAbort` 中断并复位分支（等价 Unity `Guard`）；
    支持 `BlackboardKey` 与 `TargetValid` 两种条件。
- 新增技能节点 `BTTask_CastBestSkill`：按 `TArray<FString> SkillIds` 顺序挑第一个不在冷却的技能施放，
  全冷却则 Failed；冷却记账放进 `UUTSkillCooldownSubsystem`（GameInstance 子系统，按 Owner 分 key，
  同一 AI 多技能共享；从施放结束起算，打断也计一次）。
- 生成器 `scripts/bt_from_json.py`：新增 `CUSTOM_COMPOSITES`（ReactiveSelector/Invert）与
  `Guard` 装饰器映射；参数分组扩展 `bool_props` / `enum_props`（UENUM→UPPER_SNAKE）/
  `array_str_props` / `array_float_props`（TArray 参数，如 `CastBestSkill.skills/cooldowns`，
  支持 list 直写与 `unreal.Array` 回退）；`props_applied` 回读覆盖枚举/布尔/数组，
  新增 `composite_services_readback`（ReactiveSelector 驱动服务）。
- 新增纯逻辑单元测试 `tests/test_bt_from_json.py`（假 `unreal` 模块 import 生成器，不启动 UE）**11/11**。
- `scripts/validate_bt.py`：映射新复合/装饰器/任务；新增“Invert 子节点数=1”与
  “ReactiveSelector 有驱动服务”两条结构约束；`Inverter` 装饰器写法记 warning 提示改用 Invert 复合。
- 新树：`trees/monster_parity.json`（23 节点全覆盖，含两种 Guard 变体 + 驱动服务）、
  `trees/monster_parity_runtime.json`（运行期时间线：抢占→清目标→Guard 回退→冷却回退）。
  两棵树生成/校验全 true：parity **13/13**、parity_runtime **11/11**，依赖 3 项 `independent: true`。
- 新增 `ARuntimeTestRunnerParity`（spawn Agent/Dummy，t=1.0 置 `bPanic=true`、t=2.0 销毁 Dummy、
  t=2.5 置 false、12 秒 RESULT 退出）；`ue-project/place_tree_runner.py` 支持
  `DSH_RUNNER_CLASS` 选择 runner。
- 运行期真跑 12 秒（`evidence/ue_runtime_parity.log`，165 行）：`ReactiveSelector preempt` 抢占、
  `Guard condition lost ... abort branch` 回退、`CastBestSkill skip cooling → skill_b` /
  `all_cooling ... failed` / 冷却结束重选 skill_a、黑板写/读/自增、Invert 双向、HasTarget 有/无目标、
  CastBestSkill 命中 `dummy hit dmg=10 hits=1` 全部有日志。
- 编译 0 error（20 个动作，`Result: Succeeded`）；踩到并修掉：自定义任务构造函数忘记
  `INIT_TASK_NODE_NOTIFY_FLAGS()` 导致 `TickTask` 不被调用、任务永远 InProgress。
- 文档：`docs/ue-mapping.md` 更新为 **23/23**（逐节点标注原生/自定义/等价替代 + 语义差异）、
  `docs/verification.md` 补 v1.5.0 编译/生成/校验/运行期证据、README/`docs/ue-cpp.md` 同步。

## 1.4.0 — 原生复合/装饰器脚本化 + 巡逻节点

- 生成器 `scripts/bt_from_json.py` 支持**节点级装饰器**：`"decorators": [{"type": "Repeater",
  "args": {"NumLoops": 3}}]`。UE 的装饰器不是子节点，非根节点挂到父组合节点的
  `FBTCompositeChild::Decorators`（连线），根节点写 `UBehaviorTree::RootDecorators`；
  生成报告新增 `decorators_applied`（含 `num_loops` 回读）。
  `BTDecorator_Loop::NumLoops` 在 5.8 是 `FValueOrBBKey_Int32`，必须 `import_text`。
- 新增 `Parallel` 映射（`BTComposite_SimpleParallel`）：按“主任务 + 背景子树”固定 2 子节点生成，
  子节点数量/类型不符时进构建报告 warning；`validate_bt.py` 额外校验 3 条 SimpleParallel 约束。
- **`Inverter` 技术验证结论：不可行**——UE 5.8 没有 `UBTDecorator_Inverter`（引擎 19 个原生
  装饰器里没有，Python 绑定与 `load_class` 都取不到；装饰器只做条件闸门，不反转子节点返回值）。
  生成器把它记入 `unsupported` 并说明原因，校验器记 warning；要等价语义只能自定义 C++/Blueprint 任务。
  验证脚本 `scripts/probe_decorators.py`（create/verify 双进程）+ 证据
  `evidence/bt_decorator_probe_create.json` / `_verify.json`。
- 新增 C++ 任务 `BTTask_Patrol`（`PointCount`/`Radius`/`ArriveDistance`/`WaitSeconds`/`MoveSpeed`）：
  树实例初始化时缓存出生点 → 按角度均分路径点 → 循环巡逻，到点等待后再走下一个；
  有 NavData 走路径，否则直线退化；到点日志 `[BT] Patrol point=2/4 pos=... arrived=1`。
- `ARuntimeTestRunnerFull` 增加 `TreePath` / `DestroyTargetAt` 参数（默认值保持 v1.3 行为），
  到点销毁 Dummy 模拟“目标清空”；新增 `ue-project/place_tree_runner.py` 一键换树/计时。
- 新增三棵树：`trees/monster_patrol.json`（`Selector[Sequence[SelectTarget, MoveToTarget, CastSkill], Patrol]`）、
  `trees/monster_mixed.json`（`Parallel` + 根/连线装饰器）、`trees/monster_decor_runtime.json`
  （`Repeater(2)` 运行期证据），以及 Inverter 负例 `trees/probe_inverter_unsupported.json`。
- `scripts/validate_bt.py` 期望结构包含装饰器（含 `NumLoops` 值比对）、`Parallel` → `BTComposite_SimpleParallel`、
  `Patrol` → `BTTask_Patrol`，并把根/每层连线的装饰器差异写进报告。
- 运行期验证（真跑）：巡逻树 8 秒——技能命中（hits=1）→ `t=2.0` 清目标 → `SelectTarget=None` →
  `[BT] Patrol begin` → 4 个路径点依次到达并循环；装饰器树 5 秒——`SelectTarget` 连续执行两次。
  证据 `evidence/ue_runtime_patrol.log`、`evidence/ue_runtime_decorator.log`。
- 文档：`docs/ue-mapping.md` 节点覆盖按 Unity 23 节点清单重算 **11/23 → 14/23**（v1.3 文档的 10/23
  是自定义任务口径，含 UE 独有 `LockTarget`、未含 Sequence/Selector），新增“装饰器脚本化”结论章节；
  `docs/verification.md` 补 v1.4.0 编译/生成/校验/运行期证据与限制。

## 1.3.0 — 5 个战斗节点 + 全链路运行期验证

- 新增 C++ 任务（`ue-project/Source/UETasks/`）：`BTTask_MoveToTarget`、`BTTask_IsTargetValid`、
  `BTTask_LockTarget`、`BTTask_CastSkill`（简化版：`Duration*0.6` 判定帧 + 施放结束起算冷却）、
  `BTTask_ReturnToSpawn`。全部带 `UPROPERTY(EditAnywhere)` 参数、中文 NodeName、`[BT]` 前缀日志；
  无 NavMesh 时 `MoveToTarget`/`ReturnToSpawn` 退化直线移动。
- `scripts/bt_from_json.py` 的 `CUSTOM_TASKS` 注册 5 个节点（FName 走 `str_props`、`TSubclassOf` 走
  `class_props`）；生成报告新增 `props_applied` 回读参数；修复无 `props` 节点触发的 `KeyError`；
  `str_props` 改用 `unreal.Name` 写入 FName。
- `scripts/validate_bt.py` 结构映射补齐 5 个节点；新增 `trees/monster_full.json`
  （`Selector[ Sequence[SelectTarget, IsTargetValid, LockTarget, MoveToTarget, CastSkill, Wait], ReturnToSpawn ]`）。
- 运行期新增 `ATestAgentPawn` / `ARuntimeTestRunnerFull`（`place_full_runner.py` 放进 TestMap），
  `-game -nullrhi` 跑 8 秒。日志证明：选敌 → 锁定 → 移动（位置变化）→ 施法命中 → 冷却中拒绝 → 回出生点；
  证据 `evidence/ue_runtime_full.log`。
- 修工具链两个实战 bug：`run_ue.py` 用 `PIPE` 收输出时被 `UnrealTraceServer` 守护进程继承写端卡死
  （改临时文件）；`scripts/deps_report.py` 输出依赖 cwd（`UnrealEditor-Cmd` 会切到
  `Engine/Binaries/Mac`），改为 `DSH_DEPS_OUT` + 工具包根目录默认。
- 文档：`docs/ue-mapping.md` 节点覆盖 **5/23 → 10/23** 并补 5 个节点行为说明；
  `docs/verification.md` 新增全链路运行期证据与踩坑记录。

## 1.2.0 — 从 .uproject 反查引擎（Windows）

- `scripts/ue_env.py` 新增 `UE_PROJECT`：读 `.uproject` 的 `EngineAssociation`，按
  `HKLM\SOFTWARE\EpicGames\Unreal Engine\<关联值>\InstalledDirectory` 或
  `HKCU\SOFTWARE\Epic Games\Unreal Engine\Builds\{GUID}` 反查引擎，再拼
  `Engine\Binaries\Win64\UnrealEditor-Cmd.exe`。
- 探测顺序改为：`UE_ENGINE_ROOT` / `UE_ROOT`（兼容 `UE_BIN`）→ `UE_PROJECT` 反查 →
  常见安装目录 → Windows `where UnrealEditor-Cmd`。找不到时列出扫过的路径，
  并给出“设 `UE_ENGINE_ROOT`”和“设 `UE_PROJECT`”两种修法。
- 路径统一走 `pathlib`：支持含空格/中文、`D:/a/b` 与 `D:\a\b` 混用；工程版本号
  可用于在多个常见安装目录中挑同版本。
- `run_ue.py` 会把本次 `.uproject` 传给探测逻辑，一键流程无需额外设 `UE_PROJECT`。
- 新增 `tests/test_ue_project.py`（21 条，假 `.uproject` + 注入假注册表）。
- 新增 `docs/windows-engine.md`；README 增加“Windows 上如何指定引擎/工程”。
- macOS 行为保持不变（`/Users/Shared/Epic Games/UE_5.8` 回归通过）。

## 1.1.0 — Windows / macOS 双平台

- 新增 `scripts/ue_env.py`：纯标准库探测 UE 根目录与 `UnrealEditor-Cmd`
  （`UE_ROOT` → macOS `/Users/Shared/Epic Games/UE_5.8` → Windows
  `C:\Program Files\Epic Games\UE_5.8`；兼容 `UE_BIN`），支持 `--json` / `--editor` /
  `--root` / `--version`，找不到时退出码 1 并打印手动指定方法。
- `run_ue.sh` 改写为跨平台的 `run_ue.py`；`.sh` 保留为 macOS/Linux 包装，
  新增 `run_ue.bat` 给 Windows。
- `README.md` 与 `docs/ue-cpp.md` 的引擎路径改为探测命令，不再写死
  `/Users/Shared/Epic Games/UE_5.8`。

## 1.0.0 — 阶段性冻结

- 用 UE 5.8 Python 编辑器脚本把 JSON 行为树变成 UE 资产：生成、结构校验、依赖报告；
- C++ 自定义任务工程骨架与 headless 运行期验证；
- 已知边界：战斗节点需 Blueprint、未打包运行、Parallel 未单独实测。
