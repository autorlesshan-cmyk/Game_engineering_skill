# 变更记录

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
