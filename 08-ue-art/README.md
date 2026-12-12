# ue-art-skill

把角色/道具/怪物资产从"有模型和动作"做到"在 Unreal Engine 里正确接入"，并且**每一步都能验**。

Take a character, prop or monster asset from "we have a model and some animations" to "correctly wired into Unreal Engine", and **prove each step**.

与 Unity 版美术 skill（`natural-language-game-art-v2`）同方法：同一张制作单、同一套 Blender 结构审计与
五段采样脚本（引擎无关，直接复用）；差异在"装进引擎"一节——UE 侧的挂点 = Socket、
可见性时序 = SetActorHiddenInGame 门、制作单校验 = EditorValidatorSubsystem Data Validation。

---

## 能做什么

| 输入 | 输出 |
|---|---|
| 已有模型 + 动作 | 制作单、FBX 结构审计、五段动作采样清单 |
| UE 工程 + 资产目录 | Data Validation（命名前缀/悬空引用）+ 静态网格/骨骼结构统计 |
| 要接挂点/防首帧闪现的资产 | Socket 挂点跟随、可见性时序的运行期验证（-game 日志） |
| 真实骨骼 FBX（模型 + 动画） | 导入 UE（骨骼网格/Skeleton/AnimSequence/Socket）+ 骨骼 Socket 随骨骼动画跟随的运行期验证（`-realsocketprobe`，v1.1.0） |

## 快速开始

```bash
# 1. 制作单校验（引擎无关）
python3 scripts/check_recipe.py assets/recipe.example.json

# 2. Blender 结构审计（FBX，只读）
B="$(python3 scripts/blender_env.py --blender)"
"$B" -b --python scripts/blender_fbx_audit.py -- --out evidence/fbx_audit.json /path/file.fbx

# 3. 五段动作采样（起/触达/极值/回收/结束；输出 JSON + 轨迹 PNG）
PY="${PLOT_PYTHON:-python3}"   # 画 PNG 需要 Pillow
"$B" -b --python scripts/blender_five_segment.py -- \
  --fbx /tmp/archer-work/fbx/Combo_Attack_02_All.fbx \
  --out evidence/five_segment_Combo_Attack_02_All.json \
  --png evidence/five_segment_Combo_Attack_02_All.png \
  --hand hand_r --plot-python "$PY"

# 4. UE 资产校验（引擎内 Python：Data Validation + 结构统计）
UE="/Users/Shared/Epic Games/UE_5.8/Engine/Binaries/Mac/UnrealEditor-Cmd"
"$UE" ~/Documents/ue-cpp/UETasks.uproject \
  -ExecutePythonScript="scripts/ue_validate.py evidence/ue_validate_report.json --path=/Game/AI --ensure-test-cube" \
  -unattended -nosplash -nullrhi -stdout -ScriptErrorsAreFatal

# 5. UE 运行期接线验证（Socket 挂点跟随 + 可见性时序）
"$UE" ~/Documents/ue-cpp/UETasks.uproject /Game/Maps/TestMap \
  -game -nullrhi -unattended -nosplash -stdout -artprobe

# 6. 证据断言（机器可判）
python3 scripts/verify_ue_art.py   # 全 PASS → 退出码 0
```

## 目录结构

```
SKILL.md                          技能本体（制作单 → 结构审计 → 五段采样 → UE 接入 → L1-L5）
README.md                         本文件
CHANGELOG.md                      版本记录
LICENSE / LICENSE-docs            MIT（脚本）+ CC BY 4.0（文档）
assets/recipe.example.json        制作单模板（UE Socket 字段示例）
references/case-real-asset.md     真实验证案例（跑法、关键日志、未验证项）
scripts/check_recipe.py           制作单校验（从 Unity 包复用，引擎无关）
scripts/blender_env.py            跨平台探测 Blender（复用）
scripts/blender_fbx_audit.py      Blender FBX 结构审计（复用）
scripts/blender_five_segment.py   五段动作采样（复用）
scripts/ue_validate.py            UE 资产校验（引擎内 Python）
scripts/ue_import_realanim.py     真实骨骼 FBX 导入 UE（legacy FBX 管线 + Skeleton 绑定 + 骨骼 Socket，v1.1.0）
scripts/ue_verify_imported_assets.py 新进程回读导入资产（骨骼数/Socket/动画长度，v1.1.0）
scripts/verify_ue_art.py          证据断言（机器可判）
evidence/                         全部运行证据（日志/报告/采样输出）
```

## UE 侧与 Unity 对应的三件事（已真跑取证）

| Unity（natural-language-game-art-v2） | UE（本仓库） | 运行期证据 |
|---|---|---|
| AttachmentPoint（挂点跟随父骨骼） | Socket + `AttachToComponent(SnapToTarget)`；旋转父组件后子物体世界坐标跟随，误差 < 1e-3 cm | `[ARTPROBE] SOCKET RESULT ... PASS=1` |
| AttachmentPoint（**骨骼** Socket 随骨骼动画跟随，v1.1.0） | 真实 94 骨骼 FBX 导入 `SK_Archer`（UE RefSkeleton 97），`WeaponSocket@hand_r` 挂道具，真实播放 `AS_Combo_02` 多点采样 | `[ARTPROBE] SKELETAL SOCKET RESULT ... samples=10 max_disp_cm=214.295 max_error_cm=0.000000 PASS=1` |
| VisibilityGate（就绪前隐藏、只显现一次） | spawn 时 `SetActorHiddenInGame(true)` + `FArtVisibilityState` 门 | `[ARTPROBE] VISIBILITY RESULT visible_before_ready=0 show_applies=1 ... PASS=1` |
| check_recipe.py 制作单校验 | `UEditorValidatorBase` 子类 + `EditorValidatorSubsystem`（命名前缀/悬空引用/行为树黑板） | `===DATA_VALIDATION=== 校验 N 个资产、X 通过/Y 警告` |

UE 侧代码位置（真实工程 `~/Documents/ue-cpp`）：

- `Source/UETasks/Public/Art/ArtWiring.h` + `Private/Art/ArtWiring.cpp`：接线层
  （CaptureAndHide / ApplyVisibility / AttachToSocket / PoolReset），对应 Unity `ArtWiring.cs`；
- `Source/UETasks/Public/Test/ArtWiringProbe.h` + `Private/Test/ArtWiringProbe.cpp`：运行期探针
  （Socket 跟随 + 可见性时序，`-artprobe` 触发）；
- `Source/UETasksEditor/`：编辑器专用模块（校验器 `UArtAssetValidator`、资产工具 `UArtAssetTools`）。
  为什么独立模块：`UEditorValidatorBase` 来自编辑器模块 DataValidation，游戏目标的 UHT
  解析运行时模块时无法解析其父类；Editor 类型模块只参与编辑器构建，是官方推荐做法。

## v1.1.0：真实骨骼动画对齐 + 骨骼 Socket（真跑真验）

v1.0.0 的边界是「本工程没有骨骼 FBX，骨骼 Socket 随骨骼动画跟随待补」。
v1.1.0 从 `Archer Animation Pack 1.0.unitypackage` 解包真实 FBX 导入 UE 补上了这一段：

| 项 | 结果 | 证据（`evidence/`） |
|---|---|---|
| 骨骼网格 | `9CG_Archer.fbx` → `/Game/Archer/SK_Archer`，**97 骨骼**（Blender 审计 94：UE 含 FBX 全部节点） | `ue_import_realanim.log` |
| 动画 | `Combo_Attack_02_All.fbx` → `AS_Combo_02`（**4.250s / 255 帧 / 60fps**，与五段采样一致）；`Idle.fbx` → `AS_Idle`（10.000s） | 同上 |
| 骨骼 Socket | `WeaponSocket@hand_r`（恰好 1 个，导入后编辑器工具创建并保存） | 同上 |
| Socket 随动画跟随 | 真实播放 `AS_Combo_02`，10 次采样：位移 **214.295cm**（>1cm）、与 `GetSocketTransform` 误差 **0.000000cm**（<1e-3） | `ue_skeletal_socket.log` |
| 导入即踩的 UE 5.8 坑 | 动画-only FBX 必须关 Interchange 走 legacy 管线；`unreal.FBXImportType.FBXIT_*` 枚举名写错会静默导成 StaticMesh | `scripts/ue_import_realanim.py` 注释 |

机器断言仍由 `scripts/verify_ue_art.py` 覆盖（v1.1.0 起 16 条，含真实导入与骨骼 Socket），
跑法：`python3 scripts/verify_ue_art.py evidence --log evidence/verify_ue_art.log`（16/16 PASS）。

## 已知边界（如实声明）

- **v1.1.0 已补**：真实骨骼 FBX 已导入并验证骨骼 Socket 随骨骼动画跟随（见上一节）；
  但仍**只验证了 1 个 Socket + 1 条动画**（`WeaponSocket@hand_r` / `AS_Combo_02`），
  只断言位置跟随、未逐帧比对旋转/缩放，未验证 AnimBP 状态机 / Montage / Notify / 骨骼重定向。
- **PoolReset 未运行期覆盖**：已实现（隐藏 + 复位相对变换 + 清空覆盖材质），未在 `-game`
  证据里断言。
- 验证器扫描**对象属性直接引用**（数组元素与嵌套结构体内部引用不在最小验证器覆盖范围）。
- 本仓库针对 **UE 5.8** 实测；其余 5.x 版本 API 可能有细微差异（脚本对 Python API 做了防御性探测）。

## 许可

脚本：MIT（`LICENSE`）；文档：CC BY 4.0（`LICENSE-docs`）。
复用自 `natural-language-game-art-v2` 的脚本保持原样（详见各文件头注释与 CHANGELOG）。
