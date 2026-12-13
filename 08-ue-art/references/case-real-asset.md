# 真实验证案例：UE 美术验收三件事 + 五段采样复用

日期：2026-12-12。环境：macOS（Apple M5）、UE 5.8.4（`/Users/Shared/Epic Games/UE_5.8`）、
Blender 5.3.0（Steam）、工程 `~/Documents/ue-cpp`（模块 UETasks + UETasksEditor）。
所有命令与证据均可复现，证据在 `evidence/`。

---

## 1. 运行方式（复现命令）

```bash
# 编译（证据 evidence/compile_editor.log / compile_game.log）
"/Users/Shared/Epic Games/UE_5.8/Engine/Build/BatchFiles/Mac/Build.sh" UETasksEditor Mac Development -project=~/Documents/ue-cpp/UETasks.uproject -NoUBA
"/Users/Shared/Epic Games/UE_5.8/Engine/Build/BatchFiles/Mac/Build.sh" UETasks Mac Development -project=~/Documents/ue-cpp/UETasks.uproject -NoUBA

# Data Validation（编辑器内 Python；evidence/ue_validate.log / ue_validate_report.json）
"/Users/Shared/Epic Games/UE_5.8/Engine/Binaries/Mac/UnrealEditor-Cmd" ~/Documents/ue-cpp/UETasks.uproject \
  -ExecutePythonScript="$PWD/scripts/ue_validate.py $PWD/evidence/ue_validate_report.json --path=/Game/AI --ensure-test-cube" \
  -unattended -nosplash -nullrhi -stdout -ScriptErrorsAreFatal

# 运行期探针（-game；evidence/artprobe_game.log，约 1.6 秒后自行退出）
"/Users/Shared/Epic Games/UE_5.8/Engine/Binaries/Mac/UnrealEditor-Cmd" ~/Documents/ue-cpp/UETasks.uproject \
  /Game/Maps/TestMap -game -nullrhi -unattended -nosplash -stdout -artprobe

# 五段采样 / 结构审计（Blender；FBX 来自 Unity 包解包，见第 4 节）
B="$(python3 scripts/blender_env.py --blender)"
"$B" -b --python scripts/blender_five_segment.py -- \
  --fbx /tmp/archer-work/fbx/Combo_Attack_02_All.fbx \
  --out evidence/five_segment_Combo_Attack_02_All.json \
  --png evidence/five_segment_Combo_Attack_02_All.png --hand hand_r --plot-python "$PY"
"$B" -b --python scripts/blender_fbx_audit.py -- --out evidence/fbx_audit.json \
  /tmp/archer-work/fbx/Combo_Attack_02_All.fbx /tmp/archer-work/fbx/9CG_Archer.fbx

# 证据断言
python3 scripts/verify_ue_art.py --log evidence/verify_ue_art.log   # 10 PASS / 0 FAIL
```

---

## 2. 三件事各自的运行期证据（关键行）

### 2.1 挂点 = Socket（对应 Unity AttachmentPoint）

`evidence/artprobe_game.log`（-game，`-artprobe`）：

```
[ARTPROBE] SOCKET parent mesh=SM_TestCube sockets=[Sock_Prop] socket_rel_loc=(0,0,100) socket_rel_rot=R=45
[ARTPROBE] SOCKET attach prop=ArtSocketProp_0 -> parent=CubeMesh socket=Sock_Prop attached=1
[ARTPROBE] SOCKET snap_check  actual=(0,600,100)   expected=(0,600,100)   error_cm=0.000000
[ARTPROBE] SOCKET rotate1 pitch=90 ...  (父组件旋转)
[ARTPROBE] SOCKET follow1 actual=(-100,600,0) expected=(-100,600,0) error_cm=0.000000 displacement_cm=141.421
[ARTPROBE] SOCKET rotate2 pitch=180 ... (父组件再旋转)
[ARTPROBE] SOCKET follow2 actual=(-0,600,-100) expected=(-0,600,-100) error_cm=0.000000 displacement_cm=141.421
[ARTPROBE] SOCKET RESULT snap_error_cm=0.000000 follow1_error_cm=0.000000 follow2_error_cm=0.000000 disp1_cm=141.421 disp2_cm=141.421 tolerance_cm=0.0010 PASS=1
```

结论：**挂点随父组件变换逐帧跟随，三次断言误差 0.000000 cm < 1e-3 cm**，位移与
`GetSocketTransform("Sock_Prop", RTS_World)` 完全一致；Socket 相对变换（0,0,100 / R=45）
来自资产 `SM_TestCube`（由 `UArtAssetTools::EnsureTestCube()` 编辑器侧创建并保存）。

### 2.2 可见性时序（对应 Unity VisibilityGate）

```
[ARTPROBE] VISIBILITY spawn_hidden t=0.00 hidden=1 original_visible=1     # spawn 即 SetActorHiddenInGame(true)
[ARTPROBE] VISIBILITY ready t=0.60 apply=1 state_applied=1 is_hidden=0 frames_before_ready=0
[ARTPROBE] VISIBILITY second_apply t=0.85 accepted=0 (期望 0：门只放行一次显现)
[ARTPROBE] VISIBILITY RESULT frames_total=2893 visible_before_ready=0 show_applies=1 second_apply_accepted=0 hidden_after_show=0 PASS=1
```

结论：**就绪前可见帧数 = 0、只显现一次、二次 Apply 被门拒绝、显现后不再隐藏**，
共统计 2893 帧（-nullrhi 下逐帧计数）。

### 2.3 Data Validation（对应 Unity 制作单校验）

`evidence/ue_validate_report.json` + `evidence/ue_validate.log`：

```
===DATA_VALIDATION=== 校验 32 个资产、15 通过/17 警告
EditorValidatorSubsystem: checked=32 valid=32 invalid=0 warnings=17 skipped=0 unable=0
结构统计 class_counts={"StaticMesh": 1, "BehaviorTree": 17, "BlackboardData": 14}
结构统计 static_meshes=1 skeletal_meshes=0
  静态网格 SM_TestCube triangles=12 vertices=24 materials=0 lods=1 sockets=['Sock_Prop']
```

- 验证器 `UArtAssetValidator`（`UEditorValidatorBase` 子类）检查：命名前缀、悬空硬/软引用、
  行为树黑板；通过 `EditorValidatorSubsystem.AddValidator` 注册后跑官方
  `ValidateAssetsWithSettings`；
- 17 个警告全部**真实**：14 个 BlackboardData 命名 `BT_Monster*_BB` 不符合 `BB_` 前缀约定，
  3 个行为树未设置黑板（任务用到黑板键时运行期会失败）；0 错误；
- 结构统计：静态网格 1 个（12 三角面 / 24 顶点 / 1 LOD / 1 Socket），骨骼网格 0 个
  （本工程无骨骼 FBX，如实为 0）。

---

## 3. 五段采样（复用 blender_five_segment.py）

`evidence/five_segment_Combo_Attack_02_All.json`（+ PNG 轨迹图）：

| # | 段 | 帧 | 秒 | 判定 |
|---|---|---|---|---|
| 1 | 起 start | 10 | 0.150 | heuristic（触达前首个连续 3 帧稳定） |
| 2 | 触达 contact | 71 | 1.167 | deterministic（hand_r 原始速度峰值 43.83 m/s） |
| 3 | 极值 extreme | 80 | 1.317 | heuristic（峰值后窗口内位移极值） |
| 4 | 回收 recover | 81 | 1.333 | heuristic（手速首降回均速以下） |
| 5 | 结束 end | 256 | 4.250 | deterministic（末帧） |

clip=Combo_Attack_02_All，60 fps，256 帧，4.25s，骨架 root（94 骨骼）。
五段帧序单调（10→71→80→81→256），起段未回退（start_fallback=False）。

## 4. archer FBX 来源（v1.0.0：本工程没有骨骼 FBX 的如实处理；v1.1.0 已真实导入）

`/tmp/archer-work/*.fbx` 首次不存在，从
`~/Desktop/游戏技能集/05-素材/Archer Animation Pack 1.0.unitypackage` 重新解包：

```bash
mkdir -p /tmp/archer-work && cd /tmp/archer-work && tar -xzf ~/Desktop/'Archer Animation Pack 1.0.unitypackage'
# 每个 guid 目录里 pathname 第一行是资产路径、asset 是文件：
for d in */; do p=$(head -1 "$d/pathname"); [[ "$p" == *.fbx* ]] && cp "$d/asset" "fbx/$(basename "$p")"; done   # 501 个 FBX
```

9CG_Archer.fbx 结构审计：4 网格（45190 三角面 / 23102 顶点 / 4 材质槽）、94 骨骼骨架。

---

## 4b. v1.1.0 更新：真实骨骼 FBX 已导入并验证骨骼 Socket

v1.0.0 时本工程没有骨骼 FBX；v1.1.0 从 `~/Desktop/游戏技能集/05-素材/Archer Animation Pack 1.0.unitypackage`
解包，把 3 个真实 FBX 导入 UE 工程（`scripts/ue_import_realanim.py`）：

| 资产 | 结果 |
|---|---|
| `/Game/Archer/SK_Archer`（`9CG_Archer.fbx`） | 骨骼 **97**（UE RefSkeleton 全量；Blender 审计 94，差值是非变形骨） |
| `SK_Archer` 的 Socket | `WeaponSocket@hand_r`，恰好 1 个，相对变换全 0 |
| `/Game/Archer/AS_Combo_02`（`Combo_Attack_02_All.fbx`） | **4.250s / 255 帧 / 60fps**，与 `five_segment_Combo_Attack_02_All.json` 的 `duration_s=4.25 / fps=60` 一致 |
| `/Game/Archer/AS_Idle`（`Idle.fbx`） | 10.000s / 240 帧 / 24fps |

运行期验证（`ASkeletalSocketProbe`，`-realsocketprobe`）：`SkeletalMeshComponent` 载入
`SK_Archer`，把 `SM_TestCube` 道具挂到 `WeaponSocket`，真实播放 `AS_Combo_02`，10 个时间点
采样道具世界坐标 vs `GetSocketTransform(WeaponSocket, RTS_World)`：

```
[ARTPROBE] SKELETAL mesh=SK_Archer bones=97 sockets=1 socket=WeaponSocket socket_found=1 socket_bone=hand_r ...
[ARTPROBE] SKELETAL anim seq=AS_Combo_02 animLen=4.250s play=1 clock=real
[ARTPROBE] SKELETAL SOCKET RESULT ... samples=10 max_disp_cm=214.295 max_error_cm=0.000000 tolerance_cm=0.0010 PASS=1
```

**结论：骨骼 Socket 随骨骼动画跟随已验证**（位移 214.295cm > 1cm，误差 0.000000cm < 1e-3cm）。
证据：`evidence/ue_skeletal_socket.log`、`evidence/ue_import_realanim.log`、
`evidence/asset_verify_realanim.json`、`evidence/compile_editor_v190.log`；
导入脚本 `scripts/ue_import_realanim.py`，回读脚本 `scripts/ue_verify_imported_assets.py`。
机器断言：`scripts/verify_ue_art.py` → 16/16 PASS（`evidence/verify_ue_art.log`）。

## 5. 未验证项（如实声明）

1. ~~**UE 侧骨骼动画对齐**：本工程没有骨骼 FBX~~ → **v1.1.0 已补**（见 4b 节）；
   仍未验：**骨骼重定向 / AnimBP 状态机 / Montage / Notify**，以及
   **多 Socket / 多动画剪辑**、**Socket 旋转跟随**（只断言了位置）。
2. **PoolReset 运行期覆盖**：`UArtWiringLibrary::PoolReset`（隐藏 + 复位相对变换 +
   清空覆盖材质）已实现，未在 `-game` 证据里断言。
2. **PoolReset 运行期覆盖**：`UArtWiringLibrary::PoolReset`（隐藏 + 复位相对变换 +
   清空覆盖材质）已实现，未在 `-game` 证据里断言。
3. **打包（cook）路径**：以上证据均为编辑器 `-game` 运行；打包产物的 Socket/可见性
   行为未单独验证（`SM_TestCube` 的 Socket 属于资产序列化数据，打包后应一致）。
4. 验证器只扫**对象属性直接引用**（数组元素/嵌套结构体内部引用不在最小验证器范围）。

## 6. 分层验收结论

| 层 | 结论 | 证据 |
|---|---|---|
| L1 结构 | 通过 | `check_recipe.log` OK + `fbx_audit.json`（94 骨骼 / 45190 三角面） |
| L2 动作 | 通过（复用能力演示） | `five_segment_Combo_Attack_02_All.json/.png` |
| L3 接入 | 通过（v1.0.0 组件 Socket；v1.1.0 增骨骼 Socket） | `artprobe_game.log` SOCKET/VISIBILITY 均 PASS=1；`ue_skeletal_socket.log` `SKELETAL SOCKET RESULT ... PASS=1` |
| L3' 资产 | 通过（17 警告已清点） | `ue_validate_report.json` 校验 32、15 通过/17 警告 |
| L4 生命周期 | 未执行（PoolReset 未运行期覆盖） | 见未验证项 2 |
| L5 观感 | 未执行 | 主观，需用户终验 |
