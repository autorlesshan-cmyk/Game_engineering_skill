# UE 四条 Skill 一键验收报告

- 生成时间：2026-12-13 17:06:31 +0800
- 平台：Windows（win32 ）
- Python：3.11.9
- 套件目录：`D:\skill-verify-all(7)\ue-verify-kit`
- **套件版本：20261213-1659**
- 验收结论：**全部通过（4/4 PASS）**

## 1. 环境探测

| 组件 | 结果 | 版本 | 路径 | 来源 |
|---|---|---|---|---|
| Unreal Engine | ✅ 找到 | 5.9 | `D:\unreal engine\Epic Games\UE_5.9\Engine\Binaries\Win64\UnrealEditor-Cmd.exe` | common |

- 探测脚本：D:\skill-verify-all(7)\ue-toolkit\scripts\ue_env.py（ue-toolkit v1.8.0 同款，支持 UE_ENGINE_ROOT / UE_PROJECT 注册表反查）

## 2. 工程准备与编译

- 临时工程：`C:\Users\26259\AppData\Local\Temp\ue-verify-kit-78192\project`
- EngineAssociation：`5.8` → `5.9`（自动适配本机版本）
- 改写后按工程反查引擎：D:\unreal engine\Epic Games\UE_5.9\Engine\Binaries\Win64\UnrealEditor-Cmd.exe（来源 project:registry:HKCU\...\Builds）
- 编译：UETasksEditor Win64 Development `-NoUBA` → 退出码 0，用时 56 秒（日志 `D:\skill-verify-all(7)\ue-verify-kit\runs\20261213-170631\build.log`）

## 3. 四条线结果

| # | 包 | 验证入口 | 结果 | 退出码 | 耗时 | 日志 |
|---|---|---|---|---|---|---|
| 01-ue-toolkit | ue-toolkit | python scripts/ue_env.py + python run_ue.py <工程> <规格> /Game/AI | ✅ PASS | 0 | 26 秒 | `runs\20261213-170631\01-ue-toolkit\run_ue.log` |
| 02-ue-migration | ue-migration-skill | python scripts/verify_ue.py（UE_SOURCE=<准备工程> UE_TARGET=<临时>/ue-mig-b） | ✅ PASS | 0 | 874 秒 | `runs\20261213-170631\02-ue-migration\verify_ue.log` |
| 03-ue-art | ue-art-skill | python scripts/verify_ue_art.py evidence/ | ✅ PASS | 0 | 0 秒 | `runs\20261213-170631\03-ue-art\verify_ue_art.log` |
| 04-ue-whitebox | ue-whitebox-skill | python scripts/verify_ue_whitebox.py --skill-root <包> | ✅ PASS | 0 | 0 秒 | `runs\20261213-170631\04-ue-whitebox\verify_ue_whitebox.log` |

## 4. 逐线详情

### 01-ue-toolkit ue-toolkit — ✅ 通过

- 说明：UE 行为树工具链
- 命令：`python scripts/ue_env.py + python run_ue.py <工程> <规格> /Game/AI`
- 退出码：0；耗时 26 秒

关键输出：

```text
== 结果
bt_build_report.json:    ok=True issues=[]
bt_validate_report.json: ok=True issues=[]
deps_report.json:        2 项依赖 independent=True missing=[]
```

末尾 30 行：

```text
UE 环境
================================================================
平台:            Windows
UE 根目录:       D:\unreal engine\Epic Games\UE_5.9
版本:            5.9
UnrealEditor-Cmd: D:\unreal engine\Epic Games\UE_5.9\Engine\Binaries\Win64\UnrealEditor-Cmd.exe
项目:            C:\Users\26259\AppData\Local\Temp\ue-verify-kit-78192\project\UETasks.uproject
规格:            D:\skill-verify-all(7)\ue-verify-kit\runs\20261213-170631\01-ue-toolkit\monster_melee.json
== 1/3 生成行为树
   $ "D:\unreal engine\Epic Games\UE_5.9\Engine\Binaries\Win64\UnrealEditor-Cmd.exe" C:\Users\26259\AppData\Local\Temp\ue-verify-kit-78192\project\UETasks.uproject -run=pythonscript ...
   | [2026.12.13-09.07.34:894][  0]LogPythonScriptCommandlet: Display: Running Python script: D:\skill-verify-all(7)\ue-toolkit\scripts\bt_from_json.py
   | [2026.12.13-09.07.34:908][  0]LogPythonScriptCommandlet: Display: Python script executed successfully
   | [2026.12.13-09.07.34:908][  0]LogInit: Display: Success - 0 error(s), 0 warning(s)
   rc=0  8.6s
== 2/3 校验结构
   $ "D:\unreal engine\Epic Games\UE_5.9\Engine\Binaries\Win64\UnrealEditor-Cmd.exe" C:\Users\26259\AppData\Local\Temp\ue-verify-kit-78192\project\UETasks.uproject -run=pythonscript ...
   | [2026.12.13-09.07.44:218][  0]LogPythonScriptCommandlet: Display: Running Python script: D:\skill-verify-all(7)\ue-toolkit\scripts\validate_bt.py
   | [2026.12.13-09.07.44:249][  0]LogPythonScriptCommandlet: Display: Python script executed successfully
   | [2026.12.13-09.07.44:250][  0]LogInit: Display: Success - 0 error(s), 0 warning(s)
   rc=0  9.4s
== 3/3 依赖报告
   $ "D:\unreal engine\Epic Games\UE_5.9\Engine\Binaries\Win64\UnrealEditor-Cmd.exe" C:\Users\26259\AppData\Local\Temp\ue-verify-kit-78192\project\UETasks.uproject -run=pythonscript ...
   | [2026.12.13-09.07.52:739][  0]LogPythonScriptCommandlet: Display: Python script executed successfully
   | [2026.12.13-09.07.52:739][  0]LogInit: Display: Warning/Error Summary (Unique only)
   | [2026.12.13-09.07.52:739][  0]LogInit: Display: Success - 0 error(s), 1 warning(s)
   rc=0  8.5s
== 结果
bt_build_report.json:    ok=True issues=[]
bt_validate_report.json: ok=True issues=[]
deps_report.json:        2 项依赖 independent=True missing=[]
```

### 02-ue-migration ue-migration-skill — ✅ 通过

- 说明：UE 交付迁移
- 命令：`python scripts/verify_ue.py（UE_SOURCE=<准备工程> UE_TARGET=<临时>/ue-mig-b）`
- 退出码：0；耗时 874 秒

关键输出：

```text
PHASE summary            断言总览
总断言: PASS=126 FAIL=0  用时 874 秒
OVERALL PASS
```

末尾 80 行：

```text
ASSERT PASS  模块依赖含 /Script/UETasks  (['/Script/AIModule', '/Script/UETasks'])
ASSERT PASS  模块依赖含 /Script/AIModule  (['/Script/AIModule', '/Script/UETasks'])
ASSERT PASS  missing 为空
ASSERT PASS  工程无悬空 redirector
ASSERT PASS  断裂场景 deps_report 退出码 0  (rc=0)
ASSERT PASS  断裂场景 independent=false
ASSERT PASS  断裂场景 missing 命中黑板资产  (['/Game/AI/BT_MonsterFull_BB'])
==============================================================================
PHASE final              收尾：预检通过 + 受管哈希与清单一致
==============================================================================
ASSERT PASS  最终预检通过  (rc=0)
ASSERT PASS  最终受管哈希 == 清单  (不一致=[])
==============================================================================
PHASE cook-precheck      cook 前置：工具探测 + 目标配置（缺配置预检必须提前拒绝）
==============================================================================
ASSERT PASS  引擎根目录可定位  (D:\unreal engine\Epic Games\UE_5.9)
ASSERT PASS  RunUAT 存在（cook 入口）  (D:\unreal engine\Epic Games\UE_5.9\Engine\Build\BatchFiles\RunUAT.bat)
ASSERT PASS  UnrealPak 存在（pack 列表取证用）  (D:\unreal engine\Epic Games\UE_5.9\Engine\Binaries\Win64\UnrealPak.exe)
ASSERT PASS  编辑器存在（cook 用 UnrealEditor-Cmd）  (D:\unreal engine\Epic Games\UE_5.9\Engine\Binaries\Win64\UnrealEditor-Cmd.exe)
ASSERT PASS  源工程地图存在：/Game/Maps/TestMap
ASSERT PASS  manifest 声明 cook_requires（cook 前置进预检）  ([{'type': 'config_contains', 'path': 'Config/DefaultGame.ini', 'contains': '+DirectoriesToAlwaysCook=(Path="/Game/AI")', 'refuse_kind': 'cook-config', 'why': '运行期用字符串路径加载 /Game/AI 行为树，资产不是关卡硬引用；不写进 cook 列表时 cook 不会打包 AI 资产（cook 退出码仍为 0），打包产物里缺树'}])
ASSERT PASS  cook 目标复制 + 完整安装成功（success）  (复制+安装完成)
ASSERT PASS  目标 DefaultGame.ini 含 +DirectoriesToAlwaysCook=(Path="/Game/AI")
ASSERT PASS  缺 cook 前置配置时预检退出码 = 3  (rc=3)
ASSERT PASS  拒绝信号 REFUSE[cook-config]
ASSERT PASS  拒绝理由点名 +DirectoriesToAlwaysCook
ASSERT PASS  恢复 cook 前置配置后预检通过  (rc=0)
==============================================================================
PHASE cook-success       BuildCookRun -cook -stage -pak 成功路径（BT 必须进 pack 列表）
==============================================================================
ASSERT PASS  cook 目标就绪（干净副本 + 完整安装）  (本进程内已准备)
[cook:success] 用时 285.9s exit=0 timeout=False log=evidence\ue_cook_success.log
ASSERT PASS  cook 未超时（硬超时 1200s，如实记录耗时）  (285.9s)
ASSERT PASS  cook 退出码 0  (rc=0)
ASSERT PASS  UAT 输出 BUILD SUCCESSFUL
ASSERT PASS  cook 成功关键字：Packages Cooked
ASSERT PASS  cook 包数 > 400（含 AI 目录）  (571)
ASSERT PASS  stage 完成：STAGE COMMAND COMPLETED
ASSERT PASS  成功路径耗时 < 600s（如实记录）  (285.9s)
ASSERT PASS  staged pak 文件生成且非空  (['Saved\\StagedBuilds\\Windows\\UETasks\\Content\\Paks\\UETasks-Windows.pak'])
ASSERT PASS  IoStore 容器生成（.utoc/.ucas）  (['Saved\\StagedBuilds\\Windows\\UETasks\\Content\\Paks\\UETasks-Windows.utoc', 'Saved\\StagedBuilds\\Windows\\UETasks\\Content\\Paks\\global.utoc'])
ASSERT PASS  找到 UnrealPak 的 pack 列表文件  (D:\unreal engine\Epic Games\UE_5.9\Engine\Programs\AutomationTool\Saved\ResponseFiles\PakListIoStore_UETasks-Windows.txt)
ASSERT PASS  pack 列表含行为树 BT_MonsterFull.uasset
ASSERT PASS  pack 列表含黑板 BT_MonsterFull_BB.uasset
ASSERT PASS  pack 列表含全部行为树资产（>= 30 个 BT_*）  (count=33)
==============================================================================
PHASE cook-missing-asset 删掉被引用黑板资产 → 预检拒绝；cook 日志点名缺失依赖
==============================================================================
ASSERT PASS  cook 目标就绪（干净副本 + 完整安装）  (复制+安装完成)
ASSERT PASS  黑板资产存在（删除前）  (Content/AI/BT_MonsterFull_BB.uasset)
ASSERT PASS  文件级预检拒绝该目标（rc=3）  (rc=3)
ASSERT PASS  REFUSE[asset] 点名缺失黑板
[cook:missing-asset] 用时 284.7s exit=0 timeout=False log=evidence\ue_cook_missing_asset.log
ASSERT PASS  cook 未超时  (284.7s)
ASSERT PASS  cook 日志点名缺失依赖（引用断裂在 cook 现形）  (Package /Game/AI/BT_MonsterFull has a dependency on package /Game/AI/BT_MonsterFull_BB which does not exist.)
ASSERT PASS  cook 日志点名引用方 /Game/AI/BT_MonsterFull
ASSERT PASS  UE 5.8 实测：缺失依赖为 LogCook Display、cook 退出码=0（不失败）  (rc=0（因此 cook 通过 ≠ 依赖闭合，必须扫日志）)
ASSERT PASS  缺失依赖场景 stage 仍完成
ASSERT PASS  产物列表仍含树（cook 成功不代表交付完整）
ASSERT PASS  产物列表缺黑板（依赖已断）
==============================================================================
PHASE cook-corrupt-asset 被引用资产内容损坏（预检放行）→ cook 硬失败并点名文件
==============================================================================
ASSERT PASS  cook 目标就绪（干净副本 + 完整安装）  (复制+安装完成)
ASSERT PASS  黑板资产存在（损坏前）  (Content/AI/BT_MonsterFull_BB.uasset)
ASSERT PASS  资产被截断为 300 字节（存在、非空）  (before=2675)
ASSERT PASS  文件级预检放行内容损坏（只查存在性/大小）  (rc=0)
[cook:corrupt-asset] 用时 246.7s exit=25 timeout=False log=evidence\ue_cook_corrupt_asset.log
ASSERT PASS  cook 未超时  (246.7s)
ASSERT PASS  cook 失败（退出码非 0）  (rc=25)
ASSERT PASS  错误点名被损坏资产 Content/AI/BT_MonsterFull_BB.uasset
ASSERT PASS  错误含损坏证据（Requested read / most likely corrupt）
ASSERT PASS  UAT 输出 Cook failed / BUILD FAILED
cook 耗时记录：evidence\ue_cook_timing.json
==============================================================================
PHASE summary            断言总览
==============================================================================
总断言: PASS=126 FAIL=0  用时 874 秒
OVERALL PASS
日志: D:\skill-verify-all(7)\ue-migration-skill\evidence\verify_ue.log
```

### 03-ue-art ue-art-skill — ✅ 通过

- 说明：UE 美术验收
- 命令：`python scripts/verify_ue_art.py evidence/`
- 退出码：0；耗时 0 秒

关键输出：

```text
RESULT: 16 PASS / 0 FAIL
```

末尾 17 行：

```text
PASS 编译 UETasks(游戏目标) 0 error | 日志包含 Result: Succeeded 且无 error 行
PASS 编译 UETasksEditor(编辑器目标) 0 error | 日志包含 Result: Succeeded 且无 error 行
PASS 真实骨骼 FBX 导入（legacy 管线 + SK_Archer 骨骼约 94） | bones=97 legacy=True skeleton一致=True socket=WeaponSocket@hand_r True
PASS 导入动画长度与五段采样一致（4.250s / 255 帧 / 60fps） | AS_Combo_02 len=4.250s frames=255 fps=60.0
PASS 骨骼 Socket 定义（SK_Archer 的 WeaponSocket@hand_r） | mesh=SK_Archer bones=97 socket=WeaponSocket socket_found=1 socket_bone=hand_r
PASS 骨骼 Socket 探针真实播放动画（AS_Combo_02 / real 时钟） | seq=AS_Combo_02 animLen=4.250s play=1 clock=real
PASS 骨骼 Socket 跟随（取样 10 次、位移 214.295 cm、误差 0.000000 cm、PASS=1） | 阈值 tolerance=0.0010 cm；sample_error_max=0.000000
PASS 骨骼 Socket 探针 socket_pass=1 | DONE 行
PASS Socket 挂点跟随（-game 日志 SOCKET RESULT） | snap=0.000000 follow1=0.000000 follow2=0.000000 cm（阈值 0.0010 cm） disp1=141.4 disp2=141.4 cm
PASS 可见性时序（就绪前可见帧数=0、只显现一次、二次 Apply 被拒） | frames_total=2893 visible_before_ready=0 show_applies=1 second_apply_accepted=0 hidden_after_show=0
PASS Data Validation：校验 32 个资产、15 通过/17 警告 | 官方子系统 checked=32 valid=32 invalid=0 warnings=17 skipped=0
PASS 结构统计：静态网格 SM_TestCube tris=12 verts=24 mats=0 lods=1 sockets=['Sock_Prop']
PASS 制作单校验 check_recipe.py | OK: assets/recipe.example.json（0 个警告）
PASS Blender FBX 结构审计 | 网格=4 骨架=2（骨骼=[94, 94]） 动作=2
PASS 五段动作采样（起/触达/极值/回收/结束） | keys=['start', 'contact', 'extreme', 'recover', 'end'] frames=[10, 71, 80, 81, 256] clip=Combo_Attack_02_All fps=60.0 bones=94
PASS 五段动作采样 PNG | D:\skill-verify-all(7)\ue-art-skill\evidence\five_segment_Combo_Attack_02_All.png（228606 字节）
RESULT: 16 PASS / 0 FAIL
```

### 04-ue-whitebox ue-whitebox-skill — ✅ 通过

- 说明：UE 关卡白盒
- 命令：`python scripts/verify_ue_whitebox.py --skill-root <包>`
- 退出码：0；耗时 0 秒

关键输出：

```text
结果：23/23 PASS，全部 PASS
```

末尾 28 行：

```text
# UE 关卡白盒验收 2026-12-13 17:22:27
skill_root=D:\skill-verify-all(7)\ue-whitebox-skill
[PASS] 包结构 — 12 个必需文件齐全
[PASS] plan.json 与 Unity 包逐字节一致 — sha256=19a44c48c9f1…
[PASS] measured.json 22 接口双向实测+证据 — 22 条全部与期望一致
[PASS] check_interfaces.py 对账 exit 0 — 对账通过：所有接口双向实测、证据齐全、无漏测与额外接口。
[PASS] 墙体数 ≥ 60 — wall_boxes=72, rooms=15, method=cubes
[PASS] 构建方式如实记录 — method=cubes, geometry_script_available=False
[PASS] 编译 0 error — 0 errors, Succeeded=True
[PASS] 走访到达 ≥ 10 房间（目标 15） — 15/15
[PASS] 走访无卡死 — stuck=0, nudges=0
[PASS] 碰撞自检 PASS
[PASS] 实墙反向自检 10/10
[SKIP] git tag v1.1.0 — 分发副本不含 .git 或未装 git（WB_NO_GIT=1 显式放行；tag 验证以 macOS 原包仓库为准）
[PASS] skills.tsv 已登记 ue-whitebox-skill
[PASS] 多层产物齐全 — 8 个文件齐全
[PASS] 多层 plan.json 与 Unity 包逐字节一致 — sha256=967e45585d86…
[PASS] check_interfaces.py 支持多层且与 Unity 同文件 — 逐字节一致
[PASS] 多层 measured.json 34 接口（18 pass + 15 block + 1 楼梯） — 行数=34 pass=18 block=15 stair=1
[PASS] 多层按层计数 1F 19 / 2F 15 — 1F=19 / 2F=15
[PASS] 多层 check_interfaces.py 对账 exit 0 — 对账通过：所有接口双向实测、证据齐全、无漏测与额外接口。
[PASS] 多层建关证据（2 层 / 161 盒体 / 150 碰撞 / 踏步无碰撞 / 1 斜坡代理） — floors=2 boxes=161 colliders=150 steps_off=12 ramp=1 ramp_angle=46.97°
[PASS] 楼梯上下行证据（真走 + 脚底轨迹 + 默认 44° 调参记录） — up=True down=True CMC+调参=True 轨迹采样=138
[PASS] 两层走访 15/15 空间、0 卡死、楼梯上下行、不传送 — spaces=15/15 stuck=0 nudges=0 stair=True/True teleports=0 route=134 path=144.36m
[PASS] evidence/ue_multifloor_*.log 证据 — 7 个：ue_multifloor_build.log, ue_multifloor_engine.log, ue_multifloor_game_stdout.log, ue_multifloor_probe.log, ue_multifloor_stair.log, ue_multifloor_summary.log, ue_multifloor_walkthrough.log
[PASS] 文档已更新（SKILL/README/CHANGELOG/case 多层小节 + 1F-S01） — SKILL/README/CHANGELOG/case 均含多层内容
结果：23/23 PASS，全部 PASS
日志已写入 D:\skill-verify-all(7)\ue-whitebox-skill\evidence\verify_ue_whitebox.log
```

## 附：产物位置

- 报告：`验证报告-Windows-20261213-170631.md` / `验证报告-Windows-20261213-170631.json`
- 逐线日志：`runs/20261213-170631/`
- 临时工程：`C:\Users\26259\AppData\Local\Temp\ue-verify-kit-78192\project`（可整目录删除）

