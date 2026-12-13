# ue-toolkit

> ## 状态：v1.9.0（2026-12-13）——真实骨骼动画时钟 + 骨骼 Socket 跟随：36/36 机器断言
>
> v1.9.0 把此前标注「没做（无骨骼 FBX）」的两件事**真做真验**：
> **① `animEnd` 从模拟时钟换成真实骨骼动画时钟**（真实 `AnimSequence` 在 AI 的 `SkeletalMeshComponent`
> 上 `PlayAnimation`，`AnimLength = GetPlayLength()`，`animNorm = 动画实例已播放时长/真实长度`；
> 未配置动画资产时回退旧模拟时钟，日志带 `clock=real|simulated`）；
> **② 骨骼 Socket 随骨骼动画跟随**（`SK_Archer` 97 骨骼，`WeaponSocket@hand_r` 挂道具，
> 真实播放 `AS_Combo_02`，10 次采样位移 **214.295cm**、与 `GetSocketTransform` 误差 **0.000000cm**）。
>
> 素材来自 `~/Desktop/游戏技能集/05-素材/Archer Animation Pack 1.0.unitypackage` 解包：`9CG_Archer.fbx` →
> `/Game/Archer/SK_Archer`（97 骨骼）、`Combo_Attack_02_All.fbx` → `AS_Combo_02`
> （**4.250s / 255 帧 / 60fps**，与五段采样证据一致）、`Idle.fbx` → `AS_Idle`（10.000s）。
> 运行期（`-game -nullrhi`）：12s 内 5 次完整施放，全部 `clock=real animtime=1 playIdle=1`，
> defer 0.329 → **switch `animNorm=0.400`（5/5，目标 0.400±0.05）**；
> 模拟回退 `-btsimulatedfallback` 仍可用（`clock=simulated`）。
> 新增 `scripts/verify_realanim.py`：**36/36 PASS**（编译 / 导入 / real 时钟 / 回退 / Socket / 跨文件一致）。
>
> v1.8.0 能力保持：8 AI / 30s / 59 施放·59 命中、L4 四用例 91/91、v1.6.0 的 L1–L5 矩阵与打包运行。
>
> 仍然成立的边界：只验了单节点 `PlayAnimation`（没有 AnimBP 状态机/Montage/Retarget）、
> 1 个骨骼 Socket + 1 条动画、打包产物未重跑真实动画（L5 仍是 v1.6.0 模拟时钟）。
> 逐条见验收矩阵「未验证项」。
>
移植待办见 `docs/ue-port-checklist.md`，逐层证据见 `docs/acceptance-matrix.md`。


用 **UE 5.8 的 Python 编辑器脚本**，把我们的 JSON 行为树变成**真正的 UE 资产**，并验证它建对了。

生成/校验不需要 Xcode 与 C++（headless 编辑器 + Python）；运行期验证和打包需要 C++ 工具链
（本机 Xcode 已装，命令见 `docs/ue-cpp.md`）。

## 能做什么

| 步骤 | 脚本 | 产出 |
|---|---|---|
| JSON → 行为树 | `scripts/bt_from_json.py` | `BT_*` 资产 + 黑板资产 + **装饰器** + 构建报告 |
| 结构校验 | `scripts/validate_bt.py` | 命名、黑板引用、树结构 vs JSON、装饰器 vs JSON、SimpleParallel 约束、Invert 单子节点、ReactiveSelector 驱动服务 |
| 装饰器探针 | `scripts/probe_decorators.py` | 实测 UE 5.8 能不能脚本化装饰器（create/verify 双进程） |
| 依赖报告 | `scripts/deps_report.py` | 引用列表、是否可独立交付 |
| 一键运行 | `run_ue.py`（`.sh` / `.bat` 包装） | 三步串联 + 结果摘要 |
| 运行期验证 | `ue-project/place_tree_runner.py` + Map 里的 runner | `-game -nullrhi` 真跑，`[BT]/[TEST]` 日志取证 |
| L4 生命周期验证 | `RuntimeTestRunnerL4`（Die/Stun/Multi/Reuse 四模式）+ `scripts/verify_l4_evidence.py` | 四个专项用例运行期日志 + **91/91** 机器校验报告 |
| 多 AI 规模验证 | `RuntimeTestRunnerL4` 的 Multi（`AiCount` 参数化，默认 8）+ `scripts/verify_swarm8.py` | **8 AI / 30s** 运行期日志 + **91/91** 机器校验（对齐 Unity 口径） |
| 打包运行 | `RunUAT.sh BuildCookRun` + `AUTTestGameMode` | macOS Development `.app`（`-btpackagedtest` 入口） |
| 真实骨骼资产导入 | `scripts/ue_import_realanim.py` | `SK_Archer`（97 骨骼 + `WeaponSocket@hand_r`）/ `AS_Combo_02` / `AS_Idle`（legacy FBX 管线） |
| 真实动画时钟 | `BTTask_CastSkill` 的 `AnimSequence` 软引用 + `-btrealanim` | `clock=real` 运行期日志（切回 `animNorm=0.400`），未配置资产回退 `clock=simulated` |
| 骨骼 Socket 跟随 | `ASkeletalSocketProbe` + `-realsocketprobe` | `[ARTPROBE] SKELETAL SOCKET RESULT ... PASS=1`（位移 >1cm、误差 <1e-3cm） |
| 真实动画机器校验 | `scripts/verify_realanim.py` | 36 条断言（全 PASS 退出码 0）+ `evidence/verify_realanim_report.json` |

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
build/validate: BT_MonsterParity 13/13 全 true；BT_MonsterParityRuntime 11/11 全 true ✅
                BT_MonsterAnimEnd 10/10 全 true（含 CastSkill animEnd 参数跨进程回读） ✅
deps:            3 项（BB + AIModule + UETasks），independent = true                ✅
C++ 编译:        animEnd 3 动作 + GameMode 3 动作，Result: Succeeded，0 error        ✅
运行期 12s:      ReactiveSelector 抢占（preempt activeChild=1 preemptChild=0）      ✅
                 Guard 条件失效回退（Guard condition lost ... abort branch）       ✅
                 CastBestSkill 冷却回退（skip skill_a → skill_b → all_cooling）    ✅
                 黑板三件套 写/读/自增（10 → 15）、Invert 双向、HasTarget 有/无目标 ✅
运行期 animEnd:  defer 1.200s/animNorm=0.282 → switch 1.700s/animNorm=0.400（4/4）  ✅
运行期 L4:        Die 自毁 + 其他 AI 继续跑（remaining_ai=1、other_casts_after_die=2） ✅
                 EnterStun 打断：result=2/Aborted、interrupt_cast=1、无 animEnd switch、
                 打断后冷却 remaining 2.60→0.17 递减后再次施放                        ✅
                 复用：destroy→同位置重建，ReturnToSpawn cache 重新初始化（0,400→181,400），
                 新 Pawn casts=0/stale_cooling=0、首次 select index=0 skipped_cooling=0 ✅
运行期 8AI 30s: 8 AI + 1 Dummy：casts=59 hits=59 minDist=137.8cm overlap_pairs=0
                 anomalies=0 nan=0 alive=8、冷却隔离采样 196 次 + 窗口 start/skip 证据   ✅
30s 性能:        frames=59942 p95=0.50ms max=24.09ms hitch(>50ms)=0 GC=0（headless）   ✅
8 AI 机器校验:   evidence/ue_runtime_swarm8.log → 91/91 checks passed（含逐 AI 账目、
                 间距、异常/NaN、冷却隔离、帧时间、Unity 对照）                       ✅
L4 机器校验:     evidence/ue_runtime_l4.log → 91/91 checks passed（四用例全 PASS）    ✅
打包运行 8s:     macOS Development .app 跑 BT_MonsterAnimEnd，hits=4、4/4 切回 0.400  ✅
单元测试:        生成器参数 13/13、UE 环境探测 21/21                                ✅
v1.9.0 真实导入:  SK_Archer 97 骨骼 + WeaponSocket@hand_r 1 个；AS_Combo_02 4.250s/255 帧/60fps；
                 AS_Idle 10.000s/240 帧；三条资产同一 Skeleton（新进程回读）          ✅
v1.9.0 animEnd:  clock=real play=1 animtime=1；defer 1.400s/0.329 → switch 1.700s/0.400（5/5）；
                 回退 -btsimulatedfallback：clock=simulated play=0（旧路径仍在）      ✅
v1.9.0 Socket:   SK_Archer WeaponSocket@hand_r 挂道具播放 AS_Combo_02：10 采样
                 max_disp=214.295cm、max_error=0.000000cm（阈值 1e-3）、PASS=1        ✅
v1.9.0 机器校验: scripts/verify_realanim.py → 36/36 PASS                              ✅
```

逐层通过标准与未验证项见 `docs/acceptance-matrix.md`。

节点覆盖（按 Unity 运行时 23 节点清单）：**23/23 全部有 UE 实现并验证**
（原生 5：Sequence/Selector/Parallel/Repeater/Wait；自定义 15；
等价替代 3：ReactiveSelector/Inverter/Guard）。逐节点标注与语义差异见 `docs/ue-mapping.md`，运行期证据
`evidence/ue_runtime_parity.log`。另有 UE 侧额外节点 `LockTarget`（不计入 23，运行期已验）。

## 限制（如实）

- ~~黑板键不能脚本创建~~ → **已解决**：按路径 `load_class("/Script/AIModule.BlackboardKeyType_Object")` + `post_edit_change()`；
- ~~战斗节点要 Blueprint~~ → **已解决**：10 个 C++ 自定义任务（含巡逻与无 NavMesh 直线退化），映射表见 `docs/ue-mapping.md`；
- ~~没跑运行期~~ → **已解决**：`BT_MonsterFull`/`BT_MonsterPatrol` 在 `-game -nullrhi` 下真跑 8 秒，
  证据 `evidence/ue_runtime_full.log`、`evidence/ue_runtime_patrol.log`；
- ~~`Inverter` 无法映射~~ → **已解决**：UE 5.8 确实没有 `BTDecorator_Inverter`，
  v1.5.0 改用自定义复合节点 `BTComposite_Invert`（单子节点，Succeeded↔Failed 互换），运行期双向验证；
- ~~`ReactiveSelector`/`Guard`/`CastBestSkill`/黑板三件套缺实现~~ → **已解决**：v1.5.0 全部 C++ 实现并跑运行期；
  其中 `ReactiveSelector`/`Guard` 是**等价替代**（用 UE 装饰器条件 + 组合节点/装饰器机制），语义差异见 `docs/ue-mapping.md`；
- ~~动画同步没有实现~~ → **已补**：v1.6.0 `CastSkill` 支持 `animEnd`（收招挂起到动画进度到点），
  实测切回进度 0.400；
- ~~UE 侧没有真实动画资产~~ → **已解决**：v1.9.0 真实导入 94 骨骼 Archer FBX（UE RefSkeleton 97），
  `animEnd` 走真实播放时钟（`clock=real animtime=1`），回退路径保留；
- ~~打包后运行未验证~~ → **已验**：v1.6.0 macOS Development 打包产物跑通（见 `docs/acceptance-matrix.md` L5）；
- **只做单节点 `PlayAnimation`**：AnimBP 状态机 / Montage / Notify / Retarget 未验（v1.9.0 边界）；
- **`CastBestSkill` 未接真实动画**：多技能各自绑定不同剪辑未验；
- **打包后真实动画未验**：v1.9.0 真实动画只在编辑器 `-game -nullrhi` 跑过，打包证据仍是 v1.6.0 模拟时钟；
- **多骨骼 Socket / 多剪辑未验**：只验证 `WeaponSocket@hand_r` + `AS_Combo_02`，Socket 旋转跟随未断言；
- **`animEnd` 的强制切回分支**（`reason=skill-end`）只有代码路径，运行期未构造"剪辑比技能长"用例；
- **Windows 打包 / Shipping / 签名公证未验**：只做了 macOS Development；
- **Mac Development archive 需要补全**：UAT 只复制 app 壳，`ditto` 从 stage 产物补全后运行通过（Distribution 未验）；
- **`Parallel` 只验证到生成 + 结构校验**：SimpleParallel 的中断/背景树清理语义未跑运行期；
- **`Guard` 的 TargetValid 变体**：运行期只跑了 `BlackboardKey` 变体，TargetValid 变体只有结构/参数校验；
- ~~`Die` 未单独跑运行期~~ → **已补**：v1.7.0 L4 用 `BT_MonsterDie` 验证自毁、树停止、其他 AI 的树继续跑（`evidence/ue_runtime_l4.log`）；AIController 回收/复用时序仍未验；
- **有 NavMesh 的路径分支未实测**：本工程没有烘焙 NavMesh，只验证了 `nav=0 fallback=direct` 直线退化路径；
- **对象池不存在于 UE**：L4 的"对象复用"验证的是 destroy + 同位置新建（新 Actor/控制器/树实例 +
  节点实例内存重建）的等价语义，不是复用同一 UObject；
- **多 AI 规模**：v1.8.0 已验证 **8 AI + 1 Dummy / 30s**（`evidence/ue_runtime_swarm8.log`：
  0 异常 / 0 NaN / 0 重叠、冷却按 AI 隔离）；**16 怪、多目标、不同树混跑未验**；
- **多 AI 性能口径**：30s 帧时间/GC 是 `-nullrhi` headless 口径（无渲染、无限帧），
  不能外推到带渲染/打包环境；
- **L4 未打包回归**：四个 L4 用例只在编辑器 `-game` 跑过，打包证据仍是 animEnd 树（L5）。

## C++ 自定义任务（Xcode 装好后已打通）

```
Build.sh UETasksEditor Mac Development -project=... -NoUBA
→ Result: Succeeded
→ unreal.BTTask_HitBox 可被编辑器识别
→ 生成的树回读为 BTTask_HitBox
```

v1.5.0 起共 16 个 C++ 任务类：`HitBox` / `SelectTarget` / `EnterStun` / `Die` /
`MoveToTarget` / `IsTargetValid` / `LockTarget` / `CastSkill` / `ReturnToSpawn` / `Patrol` /
`SetBlackboard` / `CheckBlackboard` / `AddBlackboard` / `HasTarget` / `Log` / `CastBestSkill`，
外加 2 个自定义复合节点（`BTComposite_ReactiveSelector` / `BTComposite_Invert`）、
1 个装饰器（`BTDecorator_Guard`）、1 个驱动服务（`BTService_ReactiveSelectorDriver`）、
1 个 GameInstance 子系统（`UTSkillCooldownSubsystem`，v1.7.0 起兼做按 Owner 隔离的施放/命中/打断/冷却拒绝统计），
以及运行入口 `AUTTestGameMode`（v1.6.0 打包 `-btpackagedtest`）+ `ARuntimeTestRunnerFull`；
v1.7.0 新增 **`ARuntimeTestRunnerL4`**（Die/Stun/Multi/Reuse 四模式）与
`EnterStun` 延迟硬直、`Die` 的 `remaining_ai` 日志、`CastSkill`/`CastBestSkill` 的 `cast=`/`ai=` 归属日志。
v1.8.0 给 `ARuntimeTestRunnerL4` 的 Multi 加参数化 `AiCount`（默认 8，命令行 `-ai=N`）、
`SwarmRadius`、30s 帧时间/GC 统计、NaN/异常计数与冷却隔离运行时采样；新增
`BT_MonsterSwarm8` 对位树（`stopDistance=180` → 8 AI 相邻最小间距 1.377m）。
`CastSkill` 在 v1.6.0 增加 `AnimClipName`/`AnimLength`/`AnimEnd`/`RetractDuration` 四个动画覆盖参数。
（加上原生 `Wait`、`Sequence`、`Selector`、`Parallel`、`Repeater` 共 **23/23** 个已移植节点。）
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
tests/test_bt_from_json.py  生成器参数写入（枚举/数组/布尔）纯逻辑单元测试（假 unreal）
trees/monster_melee.json  示例树（含黑板键）
trees/monster_full.json   战斗全链路树（10 节点，运行期验证用）
trees/monster_patrol.json 巡逻树（打怪 → 清目标 → 巡逻，运行期验证用）
trees/monster_mixed.json  Parallel + 根/连线装饰器（生成+校验用）
trees/monster_decor_runtime.json  装饰器运行期证据树（Repeater(2)）
trees/monster_parity.json  23 节点全覆盖树（生成+校验 13/13）
trees/monster_parity_runtime.json  运行期时间线树（抢占/Guard 回退/冷却回退，11/11）
trees/monster_animend.json  animEnd 动画覆盖验证树（CastSkill{Loop:3}，10/10）
trees/monster_die.json    L4 死亡树（Sequence[Log, Wait(0.5), Die]，7/7）
trees/monster_stun.json   L4 打断树（ReactiveSelector+Guard+EnterStun，11/11）
trees/monster_multi.json  L4 多 AI/复用树（CastBestSkill + ReturnToSpawn，8/8）
trees/monster_swarm8.json 8 AI 对位树（stopDistance=180 → 相邻间距 1.377m，30s 群体验证用，8/8）
scripts/verify_l4_evidence.py  L4 运行期日志机器校验（91 条断言 → l4_verify_report.json）
scripts/verify_swarm8.py     8 AI / 30s 运行期日志机器校验（91 条断言 → swarm8_verify_report.json）
trees/probe_inverter_unsupported.json  v1.4.0 的 Inverter 负例（历史证据）
docs/acceptance-matrix.md  L1–L5 验收矩阵（通过标准 + 证据路径 + 未验证项）
docs/ue-mapping.md        23/23 节点映射（原生/自定义/等价替代）+ 语义差异 + 坑 + 扩展方法
docs/windows-engine.md    Windows 指定引擎/工程、注册表反查与排错
docs/verification.md      验证记录与限制
evidence/                 构建/校验/依赖报告与运行期日志（parity / patrol / decorator / full / L4 / **8 AI 30s swarm8**）
ue-project/               被测 UE C++ 工程骨架（16 任务 + 2 复合 + 1 装饰器 + 3 个 runner/GameMode + Config）
                          Config/DefaultGame.ini 的 DirectoriesToAlwaysCook 是打包后能加载行为树的关键
```
