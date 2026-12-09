# ue-toolkit

> ## 状态：阶段性冻结（2026-12-02）
>
> 这份工具是在**还没有真实资产经验**时做的。Unity 端跑通真实动画后，
> 节点语义（判定窗口、前摇、打断）大概率要改。
>
> **不会变的部分**：UE Python API 事实、编译配置、6 个已踩过的坑——这些是硬知识。
> **会变的部分**：任务粒度、命中窗口模型、与动画的同步方式——这些要等实测数据。
>
> 移植待办见 `docs/ue-port-checklist.md`。


用 **UE 5.8 的 Python 编辑器脚本**，把我们的 JSON 行为树变成**真正的 UE 资产**，并验证它建对了。

不需要 Xcode，不需要 C++ ——在 headless 编辑器里跑。

## 能做什么

| 步骤 | 脚本 | 产出 |
|---|---|---|
| JSON → 行为树 | `scripts/bt_from_json.py` | `BT_*` 资产 + 黑板资产 + **装饰器** + 构建报告 |
| 结构校验 | `scripts/validate_bt.py` | 命名、黑板引用、树结构 vs JSON、装饰器 vs JSON、SimpleParallel 约束 |
| 装饰器探针 | `scripts/probe_decorators.py` | 实测 UE 5.8 能不能脚本化装饰器（create/verify 双进程） |
| 依赖报告 | `scripts/deps_report.py` | 引用列表、是否可独立交付 |
| 一键运行 | `run_ue.py`（`.sh` / `.bat` 包装） | 三步串联 + 结果摘要 |

## 用法

```bash
# 先看引擎探测结果
python3 scripts/ue_env.py                  # Windows 用 python
python3 scripts/ue_env.py --editor         # 只输出 UnrealEditor-Cmd
python3 scripts/ue_env.py --project "D:/项目/我的项目.uproject"   # Windows 推荐

# 一键：生成 → 校验 → 依赖（会从 .uproject 的 EngineAssociation 自动反查引擎）
python3 run_ue.py /path/to/Project.uproject trees/monster_melee.json /Game/AI
# macOS / Linux 也可用包装：./run_ue.sh ...
# Windows：run_ue.bat ... 或 python run_ue.py ...
```

引擎路径不写死：`scripts/ue_env.py` 按 **`UE_ENGINE_ROOT` / `UE_ROOT`**
（兼容旧 `UE_BIN`）→ **`UE_PROJECT` 反查注册表** → 平台常见安装目录
（macOS `/Users/Shared/Epic Games/UE_5.8`，Windows `C:\Program Files\Epic Games\UE_*`）
→ Windows `where UnrealEditor-Cmd` 探测。找不到时退出码 1，列出扫过的路径并打印两种手动指定方法。

## Windows 上如何指定引擎/工程

Windows 的 UE 安装位置写在注册表里，**不用手抄**。只给 `.uproject`，工具会读
`EngineAssociation`（如 `5.5`、`4.27` 或 `{GUID}`），再查：

| EngineAssociation | 注册表位置 | 取值 |
|---|---|---|
| `5.5` / `4.27` | `HKLM\SOFTWARE\EpicGames\Unreal Engine\<版本>` | `InstalledDirectory` |
| `{GUID}`（源码构建） | `HKCU\SOFTWARE\Epic Games\Unreal Engine\Builds` | GUID 对应的构建根目录 |

> HKCU 实际是 `Epic Games`（带空格）；无空格的 `EpicGames` 写法也兼容。GUID 匹配忽略大小写与花括号。

```bat
rem 推荐：只给工程路径（路径可含空格、中文，正反斜杠都行）
set UE_PROJECT=D:\unreal engine\project\我的项目\我的项目.uproject
python scripts\ue_env.py
```

也可以直接指定引擎根：

```bat
set UE_ENGINE_ROOT=C:\Program Files\Epic Games\UE_5.5
python scripts\ue_env.py
```

PowerShell 写法：

```powershell
$env:UE_PROJECT = "D:\unreal engine\project\我的项目\我的项目.uproject"
$env:UE_ENGINE_ROOT = "C:\Program Files\Epic Games\UE_5.5"
```

`run_ue.py` 本身接收 `.uproject`，所以只跑一键流程时**不需要**先设 `UE_PROJECT`：

```bat
python run_ue.py "D:\unreal engine\project\我的项目\我的项目.uproject" trees\monster_melee.json /Game/AI
```

细节与排错见 `docs/windows-engine.md`。

## 实测结果

```
build:    ok=True   dump = Selector[ Sequence[SelectTarget, MoveToTarget, CastSkill],
                                  Patrol ]（BT_MonsterPatrol）                     ✅
validate: 8/8（树结构 + 装饰器 + 黑板 + 无重定向器）                               ✅
deps:     3 项（BB + AIModule + UETasks），independent = true                    ✅
运行期:   BT_MonsterPatrol 真跑 8 秒：技能命中（hits=1）→ t=2s 清目标 →
          SelectTarget 失败 → [BT] Patrol begin → 4 个路径点依次到达并循环        ✅
装饰器:   Repeater(NumLoops=2) 挂到 SelectTarget，运行期日志连续两行 SelectTarget ✅
Inverter: UE 5.8 没有 BTDecorator_Inverter，生成器标 unsupported（不可行）        ❌
```

节点覆盖（按 Unity 运行时 23 节点清单）：**14/23**，另有 UE 独有 `LockTarget`。详见 `docs/ue-mapping.md`。

## 限制（如实）

- ~~黑板键不能脚本创建~~ → **已解决**：按路径 `load_class("/Script/AIModule.BlackboardKeyType_Object")` + `post_edit_change()`；
- ~~战斗节点要 Blueprint~~ → **已解决**：10 个 C++ 自定义任务（含巡逻与无 NavMesh 直线退化），映射表见 `docs/ue-mapping.md`；
- ~~没跑运行期~~ → **已解决**：`BT_MonsterFull`/`BT_MonsterPatrol` 在 `-game -nullrhi` 下真跑 8 秒，
  证据 `evidence/ue_runtime_full.log`、`evidence/ue_runtime_patrol.log`；
- **`Inverter` 无法映射**：UE 5.8 没有 `UBTDecorator_Inverter`（装饰器只做条件闸门、不反转节点返回值），
  生成器如实标 unsupported，见 `docs/ue-mapping.md`；
- **`Parallel` 只验证到生成 + 结构校验**：SimpleParallel 的中断/背景树清理语义未跑运行期；
- **有 NavMesh 的路径分支未实测**：本工程没有烘焙 NavMesh，只验证了 `nav=0 fallback=direct` 直线退化路径；
- **打包后运行未验证**：只在 `-game` 未打包环境跑过。

## C++ 自定义任务（Xcode 装好后已打通）

```
Build.sh UETasksEditor Mac Development -project=... -NoUBA
→ Result: Succeeded
→ unreal.BTTask_HitBox 可被编辑器识别
→ 生成的树回读为 BTTask_HitBox
```

v1.4.0 起共 10 个 C++ 任务类：`HitBox` / `SelectTarget` / `EnterStun` / `Die` /
`MoveToTarget` / `IsTargetValid` / `LockTarget` / `CastSkill` / `ReturnToSpawn` / `Patrol`
（加上原生 `Wait`、`Sequence`、`Selector`、`Parallel`、`Repeater` 共 14/23 个已移植节点）。
源码在 `ue-project/`（与 `~/Documents/ue-cpp` 逐文件一致），说明见 `docs/ue-cpp.md`。

## 为什么资产走 Python、行为走 C++

建资产（树/黑板/节点组装）用 UE 的 Python 编辑器 API，不需要 C++ 编译；行为语义（移动、判定、冷却）
用 C++ 任务实现，因为原生任务没有这些战斗节点。本机已装 Xcode，C++ 模块可编译。


## 目录

```
run_ue.py                 一键：生成 → 校验 → 依赖（跨平台）
run_ue.sh / run_ue.bat    平台包装
scripts/ue_env.py         跨平台探测 UE / UnrealEditor-Cmd（支持 UE_PROJECT 反查注册表）
scripts/bt_from_json.py   JSON → UE 行为树（复合/任务/装饰器）
scripts/validate_bt.py    结构校验（含装饰器与 SimpleParallel 约束）
scripts/probe_decorators.py  装饰器脚本化探针（create/verify 双进程）
scripts/deps_report.py    Asset Registry 依赖报告
tests/test_ue_project.py  UE_PROJECT 反查 / 中文空格 / 混用斜杠 / {GUID} 单元测试
trees/monster_melee.json  示例树（含黑板键）
trees/monster_full.json   战斗全链路树（10 节点，运行期验证用）
trees/monster_patrol.json 巡逻树（打怪 → 清目标 → 巡逻，运行期验证用）
trees/monster_mixed.json  Parallel + 根/连线装饰器（生成+校验用）
trees/monster_decor_runtime.json  装饰器运行期证据树（Repeater(2)）
trees/probe_inverter_unsupported.json  Inverter 负例（生成器标 unsupported）
docs/ue-mapping.md        节点映射 + 装饰器脚本化结论 + 坑 + 扩展方法
docs/windows-engine.md    Windows 指定引擎/工程、注册表反查与排错
docs/verification.md      验证记录与限制
evidence/                 构建/校验/依赖报告与运行期日志（patrol / decorator / full）
ue-project/               被测 UE C++ 工程骨架（含 10 个自定义任务、runner 与放关卡脚本）
```
