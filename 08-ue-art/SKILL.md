---
name: ue-art
description: Take a character, prop or monster asset from "we have a model and some animations" to "it is correctly wired into Unreal Engine", and prove each step. Covers the production sheet, grey-box structural checks (Blender), five-point action sampling, UE wiring (Socket attachment points, first-frame visibility ordering, Data Validation), and layered L1-L5 acceptance. Engine-agnostic Blender/recipe scripts are shared with the Unity art skill (natural-language-game-art). Do NOT use for: designing AI behavior (use monster-behavior-design), building levels (use plan-to-playable-whitebox), or judging pure art quality.
compatibility: 需要 Blender（命令行）+ Unreal Engine（5.x，项目启用 PythonScriptPlugin）；脚本只用 Python 标准库（Blender 侧用 bpy，UE 侧用 unreal 模块）。
metadata:
  version: "1.1.0"
  status: "UE 侧三件事 + 真实骨骼动画对齐全部在真实工程真跑取证：Socket 挂点跟随 / 可见性时序 / Data Validation / 骨骼 Socket 随骨骼动画跟随（真实 94 骨骼 FBX 导入，v1.1.0 新增）"
---

# UE 美术资产验收：从资产到可用

目标不是"有个模型"，而是三件事，每一件都要能**分别验证**：

1. **结构对**：比例、朝向、部件、骨架、UV、材质，能分别检查；
2. **动作能验**：每个动作有起、触达、极值、回收、结束五段可采样；
3. **进引擎不出错**：挂点（Socket）、承托面、可见性时序、资产引用完整性。

与 Unity 版 skill（natural-language-game-art）同方法、同制作单、同五段采样脚本；
差异只在第 4 节"装进引擎"：挂点 = **Socket**、可见性时序 = **SetActorHiddenInGame 门**、
制作单校验 = **EditorValidatorSubsystem Data Validation**。

---

## 0. 模式门禁

| 模式 | 触发 | 允许 | 禁止 |
|---|---|---|---|
| **审查模式**（默认） | "看看这个资产行不行" | 只读检查、出问题清单 | 改资产、改工程 |
| **接入模式** | "接到 UE 里 / 修一下" | 加 Socket、改导入设置、接动画、写验证器 | 覆盖原资产、丢弃备份 |

---

## 1. 制作单（Production Sheet）

任何资产先写一张制作单，哪怕是已有模型。字段与 Unity 版一致：

| 字段 | 回答什么 |
|---|---|
| `identity` | 这是什么、给谁用、视觉上必须保留什么 |
| `parts` | 哪些部件要**独立运动**（披风、尾巴、武器、头发） |
| `attachments` | 挂点在哪：手、背、头、腰；朝向与缩放（UE 侧落地为 **Socket**） |
| `support` | 承托面：脚底、坐面、桌面（**不是包围盒最低点**） |
| `actions` | 每个动作的名字、时长、关键帧、判定帧（如有） |
| `budget` | 三角面、材质数、贴图尺寸、骨骼数 |
| `quality` | 什么程度算通过（轮廓？细节？） |

模板与校验：`assets/recipe.example.json` + `scripts/check_recipe.py`（引擎无关，与 Unity 版同一文件）。

```bash
python3 scripts/check_recipe.py assets/recipe.example.json
# 期望：OK: assets/recipe.example.json（0 个警告）
```

> 制作单的价值：把"看着像"拆成**可以分别验证的决定**。

---

## 2. 结构检查（灰模）

不看材质，先看几何（与 Unity 版同一套检查点）：

- 脸与胸前图案是否**同侧**；后脑与背饰是否同侧；
- 手脚方向、是否有多余肢体、是否出现内腔；
- 左右不对称部件（耳、角、单侧武器）是否在正确一侧；
- 三角面、UV、骨架、形态键数量是否在预算内。

自动化：`scripts/blender_fbx_audit.py`（FBX 版审计，Blender 命令行跑，只读不改文件）。

```bash
B="$(python3 scripts/blender_env.py --blender)"   # Windows PowerShell: $B = python scripts\blender_env.py --blender
"$B" -b --python scripts/blender_fbx_audit.py -- --out evidence/fbx_audit.json file.fbx
```

它输出网格/骨架/动作/帧范围/三角面统计。**它只查结构，不判断好不好看，也不判断动作自不自然。**

---

## 3. 动作验收（五段采样）

每个动作至少采五个时刻（脚本与 Unity 版同一文件）：

```
起 → 触达 → 极值 → 回收 → 结束
```

```bash
B="$(python3 scripts/blender_env.py --blender)"
PY="${PLOT_PYTHON:-python3}"   # 画 PNG 需要 Pillow；没有就只出 JSON
"$B" -b --python scripts/blender_five_segment.py -- \
  --fbx /tmp/archer-work/fbx/Combo_Attack_02_All.fbx \
  --out evidence/five_segment_Combo_Attack_02_All.json \
  --png evidence/five_segment_Combo_Attack_02_All.png \
  --hand hand_r --plot-python "$PY"
```

检查点：

- 正、侧两个视角各看一遍（衣袍、手指、武器穿透）；
- 判定帧（如有）是否落在"触达"附近；
- 动作首尾是否可循环、是否有跳帧；
- 位移类动作（冲锋/跳劈）要看根位移与脚是否打滑。

**UE 侧边界（v1.1.0 已补）**：五段采样在 Blender 里做，引擎无关，直接复用。
"骨骼动画在 UE 里对齐"（真实 FBX 导入、Socket 随骨骼动画跟随）已在 v1.1.0 用
`Archer Animation Pack 1.0` 的真实 94 骨骼 FBX 真跑取证：
`9CG_Archer.fbx` → `SK_Archer`（UE RefSkeleton 97）、`Combo_Attack_02_All.fbx` → `AS_Combo_02`
（4.250s / 255 帧 / 60fps，与五段采样一致）、`WeaponSocket@hand_r` 挂道具随 `AS_Combo_02` 跟踪
（位移 214.295cm、误差 0.000000cm）。仍未验：AnimBP 状态机 / Montage / Notify / 骨骼重定向
（见 `references/case-real-asset.md` 的"未验证项"）。

---

## 4. 装进 UE（与 Unity 对应的三件事）

### 4.1 挂点 = Socket（对应 Unity AttachmentPoint）

UE 的生产做法：**Socket 定义在网格资产上**（`UStaticMeshSocket` / 骨骼网格的 Socket），
运行时用 `USceneComponent::AttachToComponent(..., SocketName, SnapToTarget)` 挂道具，
挂上后随父骨骼/组件变换**逐帧跟随**——这是"武器挂手、背包挂背"的标准实现。

对应关系：

| Unity | UE |
|---|---|
| `AttachmentPoint.Parent` | `AttachToComponent` 的父组件 |
| `LocalOffset / LocalRotation / Scale` | Socket 的 `RelativeLocation / RelativeRotation / RelativeScale` |
| `LateUpdate` 每帧同步 | 挂载关系本身保证逐帧跟随（不需要手写同步） |

本仓库运行期验证（真实跑过，证据见 `evidence/`）：

- `UETasks` 模块里 `AArtWiringProbe`：加载带 `Sock_Prop` Socket（相对 0,0,100 / 0,0,45）的
  `/Game/AI/SM_TestCube`，把道具立方体 `AttachToComponent(SnapToTarget)` 挂上去；
- 旋转父组件两次（俯仰 +90、+180），断言子物体世界坐标与
  `GetSocketTransform("Sock_Prop", RTS_World)` 一致（误差 < 1e-3 cm），且确实发生位移；
- 日志关键行：`[ARTPROBE] SOCKET RESULT snap_error_cm=... follow1_error_cm=... PASS=1`。

```bash
"$UE" UETasks.uproject /Game/Maps/TestMap -game -nullrhi -unattended -nosplash -stdout -artprobe
```

#### 4.1b 骨骼 Socket 随骨骼动画跟随（v1.1.0 已验证）

上一节验证的是**组件 Socket**（静态网格随组件变换）。骨骼动画的标准做法是
**骨骼网格资产上的 Socket**（`USkeletalMeshSocket`，挂在某根骨骼上）：

1. 编辑器侧 `UArtAssetTools::EnsureSocketOnSkeletalMesh(mesh, SocketName, BoneName, Loc, Rot)`
   幂等创建/校准 Socket 并保存资产（`WeaponSocket@hand_r`）；
2. 运行期 `AttachToComponent(SkeletalMeshComp, SocketName, SnapToTarget)` + 相对变换清零，
   道具世界坐标 = `SkeletalMeshComp->GetSocketTransform(SocketName, RTS_World)`；
3. `USkeletalMeshComponent` 必须 `AlwaysTickPoseAndRefreshBones`（`-nullrhi` 不渲染时也要刷新骨骼），
   本例用单节点模式 `SetAnimationMode(AnimationSingleNode)` + `PlayAnimation(序列, false)` 真实播放；
4. 多点采样断言：位移 > 1cm、与 Socket 期望坐标误差 < 1e-3 cm。

```bash
# 工程：~/Documents/ue-cpp；先按 scripts/ue_import_realanim.py 导入 SK_Archer / AS_Combo_02
"$UE" "$PROJ" /Game/Maps/TestMap -game -nullrhi -unattended -nosplash -stdout -realsocketprobe
```

关键日志（`evidence/ue_skeletal_socket.log`，原样）：

```
[ARTPROBE] SKELETAL mesh=SK_Archer bones=97 sockets=1 socket=WeaponSocket socket_found=1 socket_bone=hand_r bone_index=44
[ARTPROBE] SKELETAL anim seq=AS_Combo_02 animLen=4.250s play=1 clock=real
[ARTPROBE] SKELETAL SAMPLE i=5 t=2.70 prop=(-22.8667,-406.3035,85.7668) socket=(...) error_cm=0.000000 disp_cm=168.268
[ARTPROBE] SKELETAL SOCKET RESULT ... samples=10 max_disp_cm=214.295 max_error_cm=0.000000 tolerance_cm=0.0010 PASS=1
```

**UE 5.8 导入真实 FBX 的两个坑**（脚本 `scripts/ue_import_realanim.py` 已处理）：
① 默认 Interchange 管线导入动画-only FBX 会报「提供的源数据中没有要导入的内容」，
要设 CVar `Interchange.FeatureFlags.Import.FBX 0` 走 legacy 管线；
② Python 枚举名是 `unreal.FBXImportType.FBXIT_SKELETAL_MESH / FBXIT_ANIMATION`，
写成 `FbxImportType` 会静默失败、把骨骼网格导成 StaticMesh。

### 4.2 可见性时序（对应 Unity VisibilityGate）

```
spawn 即隐藏 → 就绪后只显现一次
```

- 实体从"隐藏"到"显现"只应发生**一次**；
- 恢复的是**原始可见状态**，不要把原本就隐藏的节点全打开；
- 结束、中断、切场景、回收时恢复状态。

UE 实现：spawn 后立刻 `SetActorHiddenInGame(true)`；就绪后调用门
`UArtWiringLibrary::ApplyVisibility(State, Actor, bOriginalVisible)`——状态类
`FArtVisibilityState.bApplied` 保证**只显现一次**，第二次调用返回 false（被拒）。

本仓库运行期验证（真实跑过）：

- `AArtWiringProbe` 逐帧统计：`visible_before_ready=0`（就绪前可见帧数）、
  `show_applies=1`（只显现一次）、`second_apply_accepted=0`（二次 Apply 被拒）、
  `hidden_after_show=0`（显现后不再隐藏）；
- 日志关键行：`[ARTPROBE] VISIBILITY RESULT frames_total=... visible_before_ready=0 show_applies=1 second_apply_accepted=0 hidden_after_show=0 PASS=1`。

### 4.3 Data Validation（对应 Unity 制作单校验）

用 UE 的 Data Validation 体系写一个**最小验证器** `UArtAssetValidator`
（`UEditorValidatorBase` 子类，在编辑器模块 `UETasksEditor` 里），检查：

1. **资产命名前缀**：BT_（行为树）、BB_（黑板）、SM_（静态网格）、SK_（骨骼网格）、
   T_（贴图）、M_（材质）、BP_（蓝图）——不符合给**警告**，不阻断；
2. **无悬空引用**：
   - 硬引用：对象属性指向的 UObject 必须有效（IsValidLowLevelFast 且未被标记销毁）；
   - 软引用：`FSoftObjectProperty` 指向的包必须真实存在于磁盘（不加载、只查文件）；
   - 行为树黑板：`BlackboardAsset` 为空给警告，非空必须有效；
3. 返回结构体 `FArtValidationReport`（通过/错误/警告计数 + 消息），供 Python 断言。

Python 入口 `scripts/ue_validate.py`（引擎内运行）：

```bash
UE="<UE安装>/Engine/Binaries/Mac/UnrealEditor-Cmd"
"$UE" UETasks.uproject \
  -ExecutePythonScript="scripts/ue_validate.py evidence/ue_validate_report.json --path=/Game/AI --ensure-test-cube" \
  -unattended -nosplash -nullrhi -stdout -ScriptErrorsAreFatal
```

它做三件事：① 逐资产跑 `UArtAssetValidator.ValidateArtAsset()` 统计
"校验 N 个资产、X 通过/Y 警告"；② 把验证器注册进 `EditorValidatorSubsystem` 后跑一次
引擎官方 `ValidateAssetsWithSettings`；③ 结构统计（静态网格三角面/顶点/材质槽/LOD/Socket，
骨骼网格骨骼数）。`--ensure-test-cube` 会幂等保证 `/Game/AI/SM_TestCube` 存在并带
`Sock_Prop` Socket（运行期挂点探针与结构统计的样本）。

### 4.4 枢轴、中心、承托面 / 对象池（与 Unity 版同规则）

- 枢轴（pivot）≠ 包围盒中心 ≠ 承托面；**包围盒最低点常常是披风或尾巴**；
- 对象池复用要复位：可见性（先隐藏）、相对变换、覆盖材质
  （`UArtWiringLibrary::PoolReset`）；池里拿出来的第一帧也要走 4.2 的可见性时序。
  （PoolReset 已实现、未在本轮证据里运行期覆盖，见 case 文档"未验证项"。）

---

## 5. 分层验收

| 层 | 通过标准 | 证据 |
|---|---|---|
| L1 结构 | 制作单字段齐全；灰模检查无阻断项 | `check_recipe` 输出 + `fbx_audit.json` |
| L2 动作 | 五段采样 + 双方位，判定帧位置正确 | `five_segment_*.json/.png` |
| L3 接入 | 组件 Socket 挂点跟随、无首帧闪现；**骨骼 Socket 随骨骼动画跟随**（v1.1.0） | `-game` 日志 `[ARTPROBE] ... PASS=1`（静态网格）+ `[ARTPROBE] SKELETAL SOCKET RESULT ... PASS=1`（骨骼） |
| L3' 资产 | Data Validation 通过/警告清点 | `ue_validate_report.json` |
| L4 生命周期 | 池复用、死亡、切场景后状态正确 | 日志（PoolReset 本轮未验，如实标注） |
| L5 观感 | 用户终验 | 主观，不反推技术层 |

**每一层只能写：通过 / 失败 / 未执行 / 不适用（附依据）。**

---

## 6. 生成（可选适配层）

同 Unity 版：从图/文字生成模型只是**入口之一**，可插拔；生成结果只是候选，
必须过第 2 节结构检查。任何"上传 → 任务 ID → 轮询 → 下载 GLB"的服务都能接。

明确边界：生成成功 ≠ 绑定成功 ≠ 动作可用 ≠ UE 接入正确。

---

## 参考

- `assets/recipe.example.json`：制作单模板（UE Socket 字段示例）
- `scripts/check_recipe.py`：制作单校验（与 Unity 版同一文件）
- `scripts/blender_env.py`：跨平台探测 Blender 可执行文件
- `scripts/blender_fbx_audit.py`：Blender FBX 结构审计
- `scripts/blender_five_segment.py`：五段动作采样（采样 + 出图双模式）
- `scripts/ue_validate.py`：UE 资产校验（Data Validation + 结构统计，引擎内运行）
- `scripts/ue_import_realanim.py`：真实骨骼 FBX 导入 UE（legacy 管线 + Skeleton 绑定 + 骨骼 Socket，v1.1.0）
- `scripts/ue_verify_imported_assets.py`：新进程回读导入资产（骨骼数/Socket/动画长度/帧率，v1.1.0）
- `scripts/verify_ue_art.py`：证据断言（机器可判，PASS/FAIL 退出码；v1.1.0 起 16 条，含骨骼 Socket）
- `references/case-real-asset.md`：真实验证案例（跑法、关键日志、未验证项）
- `evidence/`：全部运行证据（编译日志、-game 日志、校验报告、五段采样输出）
