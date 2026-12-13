# UE 侧验收矩阵（L1–L5）

> 本文件是 UE 侧行为树的"哪一层算通过、证据在哪、什么还没验"。分层原则与
> Unity 侧 `behavior-skill-v2/references/acceptance-matrix.md` 一致：
> **分层记录、只认实际执行、聚合报告不能代替逐条证据**。
>
> 层级名称按 UE 侧任务书：L1 结构 / L2 行为 / L3 动画 / L4 生命周期 / L5 打包。
> 与 Unity 侧的对应关系：L1↔结构、L2↔运行时行为、L3↔`docs/animation-alignment.md` 的动画对齐、
> L4↔生命周期/对象复用、L5↔打包后可运行（Unity 侧的"资源/画布/可感知"在 UE 侧分别落在
> L1 依赖报告、编辑器资产回读与运行期日志，不单独设层）。

## 原则

- **分层记录**：上层通过不代替下层。生成 ok ≠ 资产对；资产对 ≠ 行为对；行为对 ≠ 打包能跑。
- **只认实际执行**：没跑过的写"未验证"，没有对象的写"不适用"并给理由；不把退出码 0 当行为通过。
- **证据可指**：每一层必须能指到原始 JSON 报告或运行期日志文件（`evidence/`），而不是只写结论。
- **可重复**：起始条件 + 命令 + 预期 + 实际。命令见文末"复现命令"。

## 总表

| 层 | 查什么 | UE 侧怎么验 | 通过标准 | 当前状态 | 证据（`evidence/`） |
|---|---|---|---|---|---|
| **L1 结构** | 节点类/参数/树形/黑板/装饰器/依赖闭合 | `run_ue.py` 生成 + `validate_bt.py`（独立进程回读）+ `deps_report.py` + 单元测试 | 生成报告 `ok=true` 且无 warning/unsupported；校验全 true；依赖 `independent=true` | ✅ | `bt_build_report_animend.json`、`bt_validate_report_animend.json`（**10/10**，v1.9.0 含真实动画软引用跨进程回读）、`deps_report_animend.json`（v1.9.0：5 项）、`unit_tests_v160.txt` |
| **L2 行为** | 选敌/锁定/移动/施放/命中/冷却回退/抢占/黑板 | `-game -nullrhi` 真跑，读 `~/Library/Logs/UETasks/UETasks.log` 的 `[BT]`/`[TEST]` 行 | 每个行为都有对应日志行且与预期一致；命中数/伤害账目一致 | ✅ | `ue_runtime_full.log`、`ue_runtime_parity.log`、`ue_runtime_animend.log`、`ue_runtime_full_v160.log` |
| **L3 动画** | `animEnd` 收招切回进度 + **真实骨骼动画时钟** + **骨骼 Socket 随动画跟随** | 真实 `AnimSequence` 在 AI 的 `SkeletalMeshComponent` 上 `PlayAnimation`，`animNorm = 动画实例已播放时长 / 剪辑真实长度`（日志 `clock=real animtime=1`）；未配置动画资产回退 `clock=simulated`；`scripts/verify_realanim.py` 机器断言 | 切回时 `animNorm ∈ 目标 animEnd ±0.05`；defer 早于 switch；`clock=real` 且 `animtime=1`；模拟回退仍可用；骨骼 Socket 道具位移 >1cm、与 `GetSocketTransform` 误差 <1e-3cm | ✅（v1.9.0：36/36 机器断言） | `ue_runtime_realanim.log`（5/5 次 `animNorm=0.400` + 回退段 + Socket 段）、`ue_import_realanim.log`、`ue_build_v190.log`、`verify_realanim_report.json` |
| **L4 生命周期** | 回出生点/死亡/冷却/打断/复用（4 个专项用例）+ 多 AI 规模 | `-game` 运行期日志 + `scripts/verify_l4_evidence.py`（4 用例 91/91）+ `scripts/verify_swarm8.py`（8 AI/30s 91/91） | 死亡销毁且其他 AI 不受影响；EnterStun 打断施放（Aborted + 收招不执行 + 冷却照常开始）；**8 AI / 30s：59 次施放 / 59 次命中、最小间距 137.8cm（1.378m）、0 重叠、0 异常、0 NaN、冷却按 AI 隔离**；destroy 后同位置重建、树/缓存复位 | ✅（4/4 专项用例 + 8 AI/30s 群体验证，机器校验 91/91 + 91/91） | `ue_runtime_l4.log`、`l4_verify_report.json`、**`ue_runtime_swarm8.log`、`swarm8_verify_report.json`**、`place_l4_{die,stun,multi,reuse}_report.json`、`place_swarm8_report.json`、`bt_{build,validate}_report_{die,stun,multi,swarm8}.json`、`deps_report_{die,stun,multi,swarm8}.json` |
| **L5 打包** | 打包产物能跑同一棵树 | `RunUAT.sh BuildCookRun` → 运行 `.app` | BuildCookRun `BUILD SUCCESSFUL`；打包运行日志与编辑器 `-game` 一致（树 tick/命中/animEnd 切回） | ✅ | `ue_package_v160.log`、`ue_runtime_packaged.log`、`package_artifacts_v160.txt`、`ue_runtime_packaged_attempt1.log` |


---

## L1 结构

### 怎么验

```bash
cd ~/Desktop/游戏技能集/01-代码/ue-toolkit
python3 run_ue.py ~/Documents/ue-cpp/UETasks.uproject trees/monster_animend.json /Game/AI
# 1/3 生成 → 2/3 校验 → 3/3 依赖，三步 rc=0
```

- 生成器 `scripts/bt_from_json.py` 把 JSON 变成 `BT_*` 资产 + 黑板资产 + 装饰器，并把每个写入的参数
  用 `get_editor_property` 回读进 `props_applied`；
- 校验器 `scripts/validate_bt.py` 在**另一个编辑器进程**里重新打开资产，比对结构、装饰器、黑板键，
  v1.6.0 起额外回读 `BTTask_CastSkill` 的 `anim_end` / `anim_clip_name` / `anim_length`
  （证明参数不是"只在生成进程里写进去了"）；
- 依赖报告 `scripts/deps_report.py` 列出 `/Game` 依赖，判断树能不能独立交付。

### 通过标准

1. `bt_build_report.json`：`ok=true`、`errors=[]`、`warnings=[]`、`unsupported=[]`，
   且 `props_applied` 里能看到 `anim_end=0.4000000059604645`、`anim_clip_name=Combo_Attack_02_All`、
   `anim_length=4.25`、`retract_duration=0.5`；
2. `bt_validate_report.json`：`ok=true`、`issues=[]`，校验项全 true（本轮 animEnd 树 **10/10**）；
3. `deps_report.json`：`independent=true`、`missing=[]`；
4. 单元测试全绿（生成器参数写入 13/13、UE 环境探测 21/21）。

### 本轮实际（v1.6.0，animEnd 树 `BT_MonsterAnimEnd`）

- 校验 10/10：资产存在、命名前缀、黑板已引用、黑板键完整、树结构一致、装饰器一致
  （`BTDecorator_Loop:3`）、**CastSkill animEnd 参数跨进程一致**、**animEnd 范围 0~1**、黑板资产存在、无重定向器；
- 依赖 3 项：`BT_MonsterAnimEnd_BB`、`/Script/AIModule`、`/Script/UETasks`，`independent=true`；
- 旧树回归口径仍在：v1.5.0 的 23 节点覆盖树 `BT_MonsterParity` 校验 13/13、
  `BT_MonsterParityRuntime` 11/11（`bt_validate_report_parity*.json`，历史证据未在本轮重跑）。

### 未验证项

- 结构校验只对 **CastSkill 的 animEnd 三个参数**做跨进程回读；其它节点的参数回读只在生成报告（同一进程），
  没有逐参数的第二进程校验；
- 不检查 C++ `UPROPERTY` 默认值（默认值只在运行期日志里可见，例如 `animEnd=1.000` 的默认路径）；
- 重定向器扫描只覆盖 `/Game`，引擎/插件外部资产未覆盖（本工程也不依赖）。

---

## L2 行为

### 怎么验

`-game -nullrhi` 真跑：`UnrealEditor-Cmd <project> /Game/Maps/TestMap -game -nullrhi -unattended -nosplash -stdout`。
Map 里的 runner actor 在 BeginPlay spawn `TestAgentPawn` + `TargetDummy` + `AIController`，
`RunBehaviorTree` 加载指定树，按时间线置黑板/销毁目标，最后打 `[TEST] RESULT` 并退出。

### 通过标准

每个行为在日志里有对应 `[BT]` 行，且能与 `[TEST]` 行对上账（不只看进程退出码 0）：

| 行为 | 预期日志 | 实际证据 |
|---|---|---|
| 选敌 | `[BT] SelectTarget=TargetDummy_0 dist=400` | `ue_runtime_full.log` |
| 锁定 | `[BT] LockTarget ... locked=1` + runner 采样 `locked=1` | `ue_runtime_full.log` |
| 移动（位置变化） | `MoveToTarget direct pos=... dist=...` 逐步变小 → `arrived dist=120` | `ue_runtime_full.log` |
| 施放技能 | `skill start` → `skill phase ... name=hit elapsed=0.72s (60%)` → `skill end` | `ue_runtime_full.log`、`ue_runtime_animend.log` |
| 命中 | `skill hit ... dmg=25` + `[TEST] dummy hit ... hits=1` | `ue_runtime_full.log`、`ue_runtime_animend.log`（`hits=4`、`hp=60`） |
| 冷却拒绝 | `skill cooldown ... remaining=2.80s reject`（连续 3 次）→ 冷却结束后再次命中 | `ue_runtime_full.log` |
| 冷却回退 | `CastBestSkill skip id=skill_a cooling` → `select index=1 id=skill_b` → `all_cooling ... failed` → 冷却结束重选 | `ue_runtime_parity.log` |
| ReactiveSelector 抢占 | `preempt activeChild=1 preemptChild=0` → `alert-branch-enter` | `ue_runtime_parity.log` |
| Guard 回退 | `Guard condition lost ... abort branch` → 同帧 `logic-cycle-start` | `ue_runtime_parity.log` |
| 黑板三件套 | `SetBlackboard` / `AddBlackboard before=10 after=15` / `CheckBlackboard ... result=pass` | `ue_runtime_parity.log` |
| Invert | `Invert child=Failed -> Succeeded`、`Succeeded -> Failed` | `ue_runtime_parity.log` |

### 本轮新增（v1.6.0 animEnd 运行）

`BT_MonsterAnimEnd` 在 8 秒里 4 次完整施放 + 1 次被打断：每次命中都在 `elapsed=1.02s`（`Duration*0.6`），
Dummy 从 `hp=100` 打到 `hp=60`（`hits=4`、每发 `dmg=10`），账目一致；说明 animEnd 只影响收招切回时刻，
没有改命中判定。证据 `ue_runtime_animend.log`。

### 未验证项

- **NavMesh 路径分支**：本工程未烘焙 NavMesh，`MoveToTarget`/`ReturnToSpawn`/`Patrol` 只实测了
  `nav=0 fallback=direct` 直线退化路径；
- **`Parallel` 运行期语义**：只验证到生成 + 结构校验（SimpleParallel 3 条约束），
  中断/背景树清理语义未跑；
- **`Guard` 的 TargetValid 变体**：运行期只跑了 `BlackboardKey` 变体；TargetValid 只有结构/参数回读；
- **`Die` / 多 AI 同屏 / 技能打断的完整断言**：v1.7.0 已移到 L4 专门用例验证（见下方 L4），
  L2 不再重复；多 AI 规模已在 v1.8.0 扩到 **8 AI / 30s**（见 L4 的 v1.8.0 小节），
  16 怪、多目标、不同树混跑未验；
- **NavMesh 路径分支**：本工程未烘焙 NavMesh，`MoveToTarget`/`ReturnToSpawn`/`Patrol` 只实测了
  `nav=0 fallback=direct` 直线退化路径（与 L4 一致）。

---

## L3 动画（animEnd + 真实骨骼动画 + 骨骼 Socket）

> v1.9.0（2026-12-13）起 L3 从「模拟时钟」升级为**真实骨骼动画时钟**；
> v1.6.0 的模拟时钟路径保留为**回退路径**（无动画资产时使用），两条路径都必须有日志证据。

### 语义（与 Unity 侧对齐）

技能只使用绑定动画剪辑的前 `animEnd`（0~1）比例；收招的"切回 idle"请求**挂起**，
直到动画进度 ≥ `animEnd` 才执行，避免硬切。Unity 侧实测切回进度 `0.395 / 0.400`
（见 `behavior-skill-v2/docs/animation-alignment.md`）。

UE 侧有两条时钟：

| 路径 | 触发 | 长度来源 | 进度来源 | 日志 |
|---|---|---|---|---|
| **real**（v1.9.0） | 节点配置 `AnimSequence` 软引用且加载/播放成功 | `UAnimSequence::GetPlayLength()`（剪辑真实长度） | `UAnimSingleNodeInstance::GetCurrentTime()`（AI 的 `SkeletalMeshComponent` 上真实播放进度） | `clock=real animtime=1 play=1` |
| **simulated**（v1.6.0 回退） | 未配置 `AnimSequence`，或加载/播放失败 | 配置 `AnimLength`；`<=0` 时 `Duration / AnimEnd` 反推 | 施放经过时间 `Elapsed / AnimLength` | `clock=simulated play=0 animtime=0` |

`BTTask_CastSkill` 参数：

| 参数 | 默认 | 含义 |
|---|---|---|
| `AnimSequence` | None | 真实动画剪辑软引用；配置后走 real 时钟 |
| `IdleSequence` | None | 切回时真实播放的 idle 动画（可选） |
| `AnimClipName` | `None` | 绑定剪辑名（只用于日志/对照） |
| `AnimLength` | `0` | simulated 路径的剪辑长度；real 路径被真实长度覆盖（日志 `configLen=`） |
| `AnimEnd` | `1.0` | 只用前多少比例（0~1） |
| `RetractDuration` | `0.5` | 收招时长：`Duration - RetractDuration` 起提交"切回 idle" |

骨骼 Socket 语义：Socket 定义在**骨骼网格资产**上（`USkeletalMeshSocket`，`WeaponSocket@hand_r`），
道具 `AttachToComponent(SkelMesh, SocketName, SnapToTarget)` 后，世界坐标由
`SkelMesh->GetSocketTransform(SocketName, RTS_World)` 驱动，随骨骼动画**逐帧跟随**。

### 通过标准

1. real 路径：`[BT] skill start ... clock=real play=1`，`animLen` = 剪辑真实长度；
2. real 路径：存在 `[BT] animEnd defer ... animNorm < animEnd`（不是提交即切）；
3. real 路径：`[BT] animEnd switch ... clock=real animtime=1 playIdle=1 reason=anim-end`，
   且 `|animNorm - animEnd| <= 0.05`，多次施放都满足；
4. `animEnd` 不影响命中：命中仍发生在 `Duration * 0.6`；
5. 回退路径：树里没有 `AnimSequence` 时日志必须是 `clock=simulated`，且切回仍发生；
6. 骨骼 Socket：真实播放动画期间道具位移 `> 1cm`，与 `GetSocketTransform` 误差 `< 1e-3 cm`，
   采样点 ≥5；
7. `python3 scripts/verify_realanim.py` 全 PASS。

### 本轮实测（v1.9.0，`trees/monster_animend.json`：`Duration=2.2`、`AnimEnd=0.4`、`RetractDuration=0.8`、`AnimSequence=AS_Combo_02`）

真实剪辑：`AS_Combo_02` 长度 **4.250s**（255 帧 / 60fps，由 FBX 导入实测）。
`0.4 × 4.250 = 1.700s`，`1.400s` 处的收招事件对应 `1.400 / 4.250 = 0.329`。

| 项 | 期望 | 实测 | 偏差 |
|---|---|---|---|
| 时钟类型 | real | `clock=real play=1`（6 次施放） | 0 |
| 真实剪辑长度 | 4.250s | `animLen=4.250s`（= `GetPlayLength()`） | 0 |
| 收招事件时刻 / 动画进度 | — | `1.400s` / `animNorm=0.329` | defer 早于到点 |
| 实际切回 idle 时刻 | 1.700s | `1.700s`（5/5 次完整施放） | 0 |
| 切回时动画进度 | `0.400` | **`0.400`（5/5 次）** | **0**（允许 ±0.05） |
| 切回进度来源 | 动画实例 | `animtime=1`（5/5） | 0 |
| 切回 idle 真实播放 | 播放 | `playIdle=1`（5/5） | 0 |
| 命中时刻 | 1.32s（`2.2*0.6`） | `hits=5`、`hp=50`（每发 10） | 0 |
| 回退路径 | `clock=simulated` 仍可用 | `-btsimulatedfallback`（`BT_MonsterFull`）：`clock=simulated play=0`、切回 `animNorm=1.000` | 0 |
| 骨骼 Socket 位移 | > 1cm | **214.295 cm**（10 采样） | 远超阈值 |
| 骨骼 Socket 误差 | < 1e-3 cm | **0.000000 cm**（10/10） | 0 |

原始日志（`ue_runtime_realanim.log`，原样摘录）：

```
[BT] skill start id=skill_a cast=1 duration=2.20s ... animClip=Combo_Attack_02_All animLen=4.250s animEnd=0.400 retract=0.80s clock=real play=1
[BT] animEnd real seq=AS_Combo_02 animLen=4.250s animNorm=0.000 animEnd=0.400 clock=real configLen=4.250s (real 长度覆盖配置值)
[BT] animEnd defer skill=skill_a cast=1 clip=idle elapsed=1.400s animNorm=0.329 animEnd=0.400 due=1.700s bindLen=4.250s clock=real seq=AS_Combo_02 played=1.400s
[BT] animEnd real seq=AS_Combo_02 animLen=4.250s animNorm=0.400 animEnd=0.400
[BT] animEnd switch skill=skill_a cast=1 ... elapsed=1.700s animNorm=0.400 target=0.400 bindLen=4.250s reason=anim-end reached=1 clock=real seq=AS_Combo_02 played=1.700s animtime=1 playIdle=1
[BT] skill end id=skill_a cast=1 elapsed=2.20s animNorm=0.118 lastSwitchNorm=0.400 clock=real seq=AS_Combo_02

# 回退段（-btsimulatedfallback，BT_MonsterFull）
[BT] skill start id=melee_01 cast=1 ... animClip=None animLen=1.200s animEnd=1.000 retract=0.50s clock=simulated play=0
[BT] animEnd switch ... animNorm=1.000 ... clock=simulated seq=None played=0.000s animtime=0 playIdle=0

# 骨骼 Socket 段（-realsocketprobe）
[ARTPROBE] SKELETAL mesh=SK_Archer bones=97 sockets=1 socket=WeaponSocket socket_found=1 socket_bone=hand_r ...
[ARTPROBE] SKELETAL anim seq=AS_Combo_02 animLen=4.250s play=1 clock=real
[ARTPROBE] SKELETAL SOCKET RESULT socket=WeaponSocket bone=hand_r samples=10 max_disp_cm=214.295 max_error_cm=0.000000 tolerance_cm=0.0010 attached=1 anim_play=1 pass_samples=1 pass_moved=1 pass_follow=1 PASS=1
```

复现命令（v1.9.0）：

```bash
UE="/Users/Shared/Epic Games/UE_5.8/Engine/Binaries/Mac/UnrealEditor-Cmd"
PROJ="$HOME/Documents/ue-cpp/UETasks.uproject"

# 1) 导入真实骨骼 FBX（幂等；从 unitypackage 解包到 /tmp/archer-fbx）
cd ~/Desktop/游戏技能集/01-代码/ue-toolkit
"$UE" "$PROJ" -ExecutePythonScript="scripts/ue_import_realanim.py /tmp/realanim/import_report.json" \
  -unattended -nosplash -nullrhi -stdout

# 2) 重新生成 animEnd 树（真实动画软引用）+ 跨进程校验 + 依赖
python3 run_ue.py "$PROJ" trees/monster_animend.json /Game/AI

# 3) 清空地图里的历史 runner（一次性；之后由 GameMode 命令行开关 spawn）
"$UE" "$PROJ" -ExecutePythonScript="$HOME/Documents/ue-cpp/clean_testmap_runners.py" \
  -unattended -nosplash -nullrhi -stdout

# 4) 三个运行期用例
"$UE" "$PROJ" /Game/Maps/TestMap -game -nullrhi -unattended -nosplash -stdout -btrealanim
"$UE" "$PROJ" /Game/Maps/TestMap -game -nullrhi -unattended -nosplash -stdout -btsimulatedfallback
"$UE" "$PROJ" /Game/Maps/TestMap -game -nullrhi -unattended -nosplash -stdout -realsocketprobe

# 5) 机器断言
python3 scripts/verify_realanim.py    # 36/36 PASS
```

### 未验证项

- **AnimBP 状态机 / Montage / Notifies / Retarget**：本轮只做了单节点 `PlayAnimation` 播放路径；
- **多技能各自绑定不同剪辑**：`CastBestSkill` 还没有 `AnimSequence` 参数，多剪辑绑定未验；
- **打断时的 animEnd**：v1.7.0 L4 已补"被打断的 cast 不执行 defer/switch"；real 时钟下打断同样不做切回，
  未单独跑 real+打断组合用例；
- **打包后的真实动画**：v1.9.0 真实动画只在编辑器 `-game -nullrhi` 验证；L5 打包证据仍是 v1.6.0 模拟时钟；
- **多骨骼 Socket / 多剪辑**：只验证 `WeaponSocket@hand_r` + `AS_Combo_02`；
- **Socket 旋转跟随**：只断言了位置（`error_cm`），没有逐帧比对道具与骨骼的旋转/缩放。

### 历史：v1.6.0 模拟时钟（已由 v1.9.0 取代，保留为回退路径证据）

v1.6.0 用 `animNorm = Elapsed / AnimLength` 模拟，4/4 次切回 `animNorm=0.400`；
证据 `ue_runtime_animend.log`，实现说明见 `docs/verification.md` 的 v1.6.0 小节。
该路径现在是 `clock=simulated` 回退分支，v1.9.0 用 `-btsimulatedfallback` 重新取证。

---

## L4 生命周期

> v1.7.0 补齐：v1.6.0 及以前 L4 只验了"回出生点 / 冷却 / 重复施放"，死亡、EnterStun 打断、
> 多 AI 同屏、对象复用四项都没有运行期用例。本轮新增 4 个专项用例并逐项取证，
> 机器校验脚本 `scripts/verify_l4_evidence.py` 对日志做 **91 条断言**（`l4_verify_report.json`）。
>
> v1.8.0 起 Multi 用例扩到**参数化 N（默认 8，可扩 16）并跑满 30 秒**，对齐 Unity 侧
> "8 只怪 + 1 目标 / 30 秒"那次验证的规模；新增 8 AI 对位树 `BT_MonsterSwarm8` 与机器校验
> `scripts/verify_swarm8.py`（**91/91**，`evidence/swarm8_verify_report.json`），详见下方 v1.8.0 小节。

### 怎么验

入口是 `ue-project/Source/UETasks/Public/Test/RuntimeTestRunnerL4.h` 的 `ARuntimeTestRunnerL4`：
一个 runner 类按 `Mode` 跑四种用例（`Die` / `Stun` / `Multi` / `Reuse`），
由 `place_tree_runner.py`（新增 `DSH_L4_MODE` / `DSH_SECONDARY_TREE` / `DSH_STUN_AT` 等环境变量）
放进 `TestMap` 并写属性；`-game -nullrhi` 真跑，最后打 `[TEST] <mode> RESULT ...` 退出。

```bash
cd ~/Documents/ue-cpp
UE="/Users/Shared/Epic Games/UE_5.8/Engine"
# 1) 放 runner（以 Die 为例；其它用例只改 DSH_L4_MODE/DSH_TREE/时长）
DSH_RUNNER_CLASS=RuntimeTestRunnerL4 DSH_L4_MODE=Die \
DSH_TREE=/Game/AI/BT_MonsterDie.BT_MonsterDie \
DSH_SECONDARY_TREE=/Game/AI/BT_MonsterMulti.BT_MonsterMulti \
DSH_RUN_SECONDS=5 DSH_DESTROY_AT=-1 DSH_PLACE_OUT="$HOME/Documents/ue-cpp/place_l4_die_report.json" \
"$UE/Binaries/Mac/UnrealEditor-Cmd" "$HOME/Documents/ue-cpp/UETasks.uproject" \
  -run=pythonscript -script="$HOME/Documents/ue-cpp/place_tree_runner.py" \
  -nullrhi -unattended -nosplash -stdout

# 2) 跑
"$UE/Binaries/Mac/UnrealEditor-Cmd" "$HOME/Documents/ue-cpp/UETasks.uproject" /Game/Maps/TestMap \
  -game -nullrhi -unattended -nosplash -stdout

# 3) 机器校验（4 个用例的日志拼在 evidence/ue_runtime_l4.log）
cd ~/Desktop/游戏技能集/01-代码/ue-toolkit && python3 scripts/verify_l4_evidence.py
```

本轮四个用例参数：

| 用例 | 树 | 时长 | 时间线 |
|---|---|---|---|
| Die | `BT_MonsterDie`（`Sequence[Log, Wait(0.5), Die]`）+ 另一只 AI 用 `BT_MonsterMulti` | 5s | AI0 在 t≈0.5s 执行 Die |
| Stun | `BT_MonsterStun`（`ReactiveSelector[ Guard(bStunned)→Sequence[EnterStun, Log, SetBlackboard], 战斗分支 ]`） | 7s | t=1.5s 置 `bStunned=true`；战斗分支 `CastSkill(Duration=1.7s)` 正在施放 |
| Multi | `BT_MonsterMulti`（`Selector[Sequence[SelectTarget, MoveToTarget, CastBestSkill, Wait], ReturnToSpawn]`） | 10s | 4 AI 围 Dummy 600 处，行为树错开 `0.8s` 启动 |
| Reuse | 同 `BT_MonsterMulti`（单 AI） | 7s | t=2.5s destroy 控制器+Pawn，0.3s 后同位置重新 spawn |

> 上表是 **v1.7.0 的历史参数**。v1.8.0 的 Multi 改用新树 `BT_MonsterSwarm8`
> （`MoveToTarget.stopDistance=180`）、**8 AI**、**30s**，参数化与实测数字见下方
> 「v1.8.0：多 AI 规模对齐 8 AI / 30s」小节；v1.7.0 的四用例证据仍保留在 `ue_runtime_l4.log`。

### 通过标准（逐项）

1. **Die**：`[BT] Die self=... remaining_ai=1`；自身 Pawn 销毁、树停止（`self_tree_running=0`）；
   另一只 AI 的树继续跑（Die 之后仍有它的 `SelectTarget`/`CastBestSkill`/命中日志）。
2. **EnterStun 打断**：技能任务返回 **Aborted**（`result=2`）；`[BT] EnterStun ... interrupt_cast=1 skill=melee_01`；
   被打断的 `cast=1` **没有** `animEnd defer/switch`（收招逻辑不执行）；冷却从打断时刻起算并可在日志里
   观察到拒绝递减，之后能再次施放。
3. **多 AI**：4 个 AI 各自独立选敌/移动/施放；`[TEST] multi ai=4 casts=... hits=... minDist=...`；
   每个 AI `alive=1 target=TargetDummy_0 casts≥1 hits≥1`；命中账目与 Dummy 受击一致；
   两两距离 < 50 的次数 = 0；**A 的 `skill_a` 在冷却（skip）时 B 仍能 start `skill_a`**（冷却按 AI 隔离）。
4. **对象复用（UE 等价）**：destroy 后同位置重新 spawn，位置一致；行为树从初始状态重跑
   （重新 `SelectTarget`、`CastBestSkill select index=0 skipped_cooling=0`）；
   `BTTask_ReturnToSpawn` 的出生点缓存重新初始化（第二次 `ReturnToSpawn cache spawn=` = 新 spawn 位置，
   与第一次的值不同）；旧 Pawn 的冷却不串到新 Pawn（`stale_cooling=0`、新 Pawn `casts=0 cooldown=None`）。

### 本轮实际（v1.7.0，证据 `ue_runtime_l4.log`）

| 项 | 关键日志（原样） | 结果 |
|---|---|---|
| Die 自毁 | `[BT] Die self=TestAgentPawn_0 remaining_ai=1` → `[BT] Die destroyed self_valid=0 remaining_ai=1` | ✅ |
| 其他 AI 不受影响 | `[TEST] die RESULT ... other_ai_alive=1 other_moved_after_die=1 other_casts_after_die=2 other_hits_after_die=2 remaining_ai=1`；Die 之后仍有 `[BT] CastBestSkill start ai=TestAgentPawn_1 ...`、`[BT] SelectTarget=`、`[TEST] dummy hit` | ✅ |
| 打断返回 Aborted | `[BT] skill interrupted id=melee_01 cast=1 result=2, cooldown starts now (lastEnd=1.50)`（`2` = `EBTNodeResult::Aborted`） | ✅ |
| EnterStun 打断记账 | `[BT] EnterStun self=TestAgentPawn_0 seconds=0.40 interrupt_cast=1 skill=melee_01` → `[BT] EnterStun end ... elapsed=0.40s` → `[BT] stun-branch-exit` → `[BT] Guard condition lost key=bStunned(Bool) -> abort branch` | ✅ |
| 收招不执行 | `cast=1` 只有 `skill start`/`skill interrupted`，**无** `animEnd defer`/`animEnd switch`；`cast=2`（冷却结束后的完整施放）才有 `defer 1.200s/0.282` → `switch 1.700s/0.400` | ✅ |
| 冷却照常开始 | 打断后 `[BT] skill cooldown id=melee_01 remaining=2.60s → 2.19 → 1.79 → … → 0.17 reject`，随后 `[BT] skill start id=melee_01 cast=2`；`[TEST] stun RESULT ... interrupts=1 casts=2 hits=1 post_interrupt_rejects=8` | ✅ |
| 4 AI 独立 | `[TEST] multi ai=4 casts=13 hits=13 minDist=169.7 overlap_pairs=0 samples=40 alive=4 targets_ok=4 dummy_hits=13 hits_consistent=1`；逐 AI：`casts=4/4/3/2`、`skill_a=2/2/2/1`、`hits=4/4/3/2` | ✅ |
| 冷却按 AI 隔离 | `[BT] CastBestSkill start ai=TestAgentPawn_1 id=skill_a` 与 `[BT] CastBestSkill skip ai=TestAgentPawn_0 id=skill_a cooling remaining=5.80s` 在 1s 窗口内同时存在（若冷却全局共享，AI1 不可能 start） | ✅ |
| 无位置重叠 | `overlap_pairs=0`（两两距离 < 50 的采样为 0 次），最小两两距离 `minDist=169.7` | ✅ |
| destroy + 同位置重建 | `[TEST] reuse destroy ... agent=TestAgentPawn_0 pos=(181,400,0) casts=2 cooldown=skill_a:4.86s,skill_b:4.47s` → `reuse destroyed ... agent_valid=0 controller_valid=0` → `reuse respawn ... agent=TestAgentPawn_1 pos=(181,400,0) expected_pos=(181,400,0) casts=0 cooldown=None stale_cooling=0` | ✅ |
| 出生点缓存复位 | 第一次 `[BT] ReturnToSpawn cache spawn=(0,400,0)`；重建后第二次 `[BT] ReturnToSpawn cache spawn=(181,400,0)`（= 新 spawn 位置，证明节点实例内存重新初始化而非复用旧缓存） | ✅ |
| 行为树从初始状态重跑 | 重建后重新 `[BT] SelectTarget=TargetDummy_0` → `MoveToTarget` → `[BT] CastBestSkill select ai=TestAgentPawn_1 index=0 id=skill_a skipped_cooling=0`；`[TEST] reuse RESULT ... fresh_casts=2 fresh_hits=2 tree_restarted=1` | ✅ |

机器校验：`python3 scripts/verify_l4_evidence.py` → **91/91 checks passed**（Die/Stun/Multi/Reuse 四段全 PASS），
报告 `evidence/l4_verify_report.json`。

### 打断后的冷却判定与理由（要求逐条记录）

**判定：打断的施放照常进入冷却，且从打断时刻起算。**

理由（代码 + 日志两侧）：

- `BTTask_CastSkill::OnTaskFinished` 在任务以非 Succeeded 结束（`Aborted`/`Failed`）且 `bCasting=true` 时，
  把 `Memory->LastEndTime = 当前世界时间`；下一次 `ExecuteTask` 用
  `Now - LastEndTime < Cooldown` 判断并返回 `Failed`——所以冷却窗口从打断时刻开始；
- 运行期日志正好是这条路径：打断发生在 `t=1.50s`（`lastEnd=1.50`），1.7s 技能的 3s 冷却在
  `1.9s` 处报 `remaining=2.60s`，之后 `2.19→1.79→…→0.17` 递减到 0，然后 `cast=2` 正常开始；
- 与 Unity 侧 `SkillBook` 的语义一致（被打断也算一次施放结束），因此没有改成"打断不消耗冷却"。
- 副作用（已如实记录）：打断的那次施放**没有命中**（`hit` 阶段在 `Duration*0.6=1.02s`，而打断在
  施放后 0.55s），也没有收招切回（`animEnd switch`）；这两个"没发生"正是收招/命中的预期行为。

### v1.8.0：多 AI 规模对齐 8 AI / 30s（对齐 Unity 侧那次验证）

v1.7.0 的 Multi 只验 4 AI / 10s（`casts=13 hits=13 minDist=169.7`），规模小于 Unity 侧
"8 只怪 + 1 目标 / 30 秒"那次验证。v1.8.0 把多 AI 用例扩到**参数化 N（默认 8，支持扩到 16）**
并跑满 **30 秒**。

**参数化与几何（为什么最小间距能和 Unity 直接比）**

- Runner：`ARuntimeTestRunnerL4` 新增 `AiCount`（默认 8，`2..32`）与 `SwarmRadius`（默认 600），
  AI 按 `2π/N` 均匀围在 Dummy 四周；也支持命令行覆盖 `-ai=8` / `-runseconds=30` / `-swarmradius=600`；
  `place_tree_runner.py` 新增 `DSH_AI_COUNT` / `DSH_SWARM_RADIUS`，不重新放地图也能换规模；
- 树：新增 `BT_MonsterSwarm8`（结构同 `BT_MonsterMulti`，`MoveToTarget.stopDistance` 120→180）。
  8 只 AI 停在半径 180 的圆上 → 相邻最小间距 `2*180*sin(22.5°)=137.766cm≈1.377m`，
  与 Unity 侧最小间距 **1.377m** 是同一几何口径，可直接对比；
- 启动：8 只 AI 仍按 `StaggerSeconds=0.8s` 错开启动（最后一只 5.6s 启动），用于证明冷却按 AI 隔离；
  30 秒窗口内所有 AI 都跑满多轮施放/回出生点循环。
- **"30 秒"口径**：引擎世界时间（`[TEST] multi state t=0.25 → t=30.00`，120 次 0.25s 采样）。
  本机 headless `-game` 世界时间推进比墙钟快（进程墙钟约 11s），核对时长用日志 `t=`/帧号，
  不要用时间戳差值（现象记录于 `docs/ue-cpp.md`）。

**通过标准（`scripts/verify_swarm8.py`，91 条断言）**

1. **规模**：`[TEST] multi ai=8`（begin / 逐 AI / 汇总三处一致）、`run_seconds=30`、
   状态采样覆盖 `t=0.25 → t=30.00` 共 120 次、8 条 spawn + 8 条 tree-start（`run=1`）；
2. **施放/命中**：`casts>0`、`hits>0`；每只 AI `casts>=1 hits>=1`；逐 AI 之和 = 总数；
   `[BT] CastBestSkill start` 事件数 = 总施放数，`[TEST] dummy hit` 行数 = 总命中数，
   且 `hits_consistent=1`（逐 AI hits 之和 = Dummy 受击数）；
3. **间距**：`minDist>50`、`overlap_pairs=0`，日志中无 `multi overlap` 行；
4. **异常/NaN**：`anomalies=0`、`nan=0`、`invalid_samples=0`、`alive=8`、`brain_running=8`、
   `targets_ok=8`；运行段日志无 `Error/Warning/Ensure/Fatal` 行；
5. **冷却按 AI 隔离**：a) 运行时采样 `cooldown_iso_samples>0`，且有
   `[TEST] multi cooldown-isolation ... cooling_ai=... free_ai=...`（同一时刻同一技能 A 在冷却、B 可施放）；
   b) 窗口强证据：1.5s 内同时出现 "B start 某技能" 与 "A skip 同一技能 remaining>0"；
   c) 8 只 AI 都独立 start 过；d) 逐 AI 的 start 次数/技能分布 = 统计行；
6. **性能**：`[TEST] multi perf` 行记录 30s 窗口的 frames/avgFps/帧时间 p95/max/hitch 数/GC 次数与耗时。

**本轮实际（v1.8.0，证据 `ue_runtime_swarm8.log`，2026-12-10）**

| 项 | 关键日志（原样） | 结果 |
|---|---|---|
| 规模/时长 | `[TEST] multi begin ais=8 runSeconds=30.0 stagger=0.80 radius=600.0 tree=BT_MonsterSwarm8 dummy=TargetDummy_0 pos=(2000,2000,0)`；`state t=0.25 samples=1` → `state t=30.00 samples=120` | ✅ |
| 施放/命中 | `[TEST] multi ai=8 casts=59 hits=59 minDist=137.8 overlap_pairs=0 samples=120 alive=8 brain_running=8 targets_ok=8 dummy_hits=59 hits_consistent=1 anomalies=0 nan=0 invalid_samples=0 cooldown_iso_samples=196 run_seconds=30.0` | ✅ |
| 逐 AI 统计 | `ai0..ai7`：`casts=8/8/8/8/8/7/6/6`、`hits=8/8/8/8/8/7/6/6`、`skill_a=4/4/4/4/4/4/3/3`、`skill_b=4/4/4/4/4/3/3/3`，全部 `alive=1 brain_running=1 target=TargetDummy_0` | ✅ |
| 最小间距 / 重叠 | `minDist=137.8`（137.766cm ≈ **1.378m**，与 Unity 1.377m 同几何口径）；`overlap_pairs=0`，无 overlap 行 | ✅ |
| 异常 / NaN | `anomalies=0 nan=0 invalid_samples=0`；运行段 2886 行中 `Error/Warning/Ensure/Fatal` = 0 | ✅ |
| 冷却隔离（运行时） | `[TEST] multi cooldown-isolation t=2.25 skill=skill_a cooling_ai=TestAgentPawn_0 cooling_remaining=5.58s cooling_casts=1 free_ai=TestAgentPawn_1 free_casts=1`；30s 内 `cooldown_iso_samples=196` | ✅ |
| 冷却隔离（窗口） | `[BT] CastBestSkill start ai=TestAgentPawn_0 id=skill_a` 与 `[BT] CastBestSkill skip ai=TestAgentPawn_1 id=skill_a cooling remaining=5.80s` 在 0.2s 内同时存在（若冷却全局共享，AI0 不可能 start） | ✅ |
| 性能 | `[TEST] multi perf duration=30.00 frames=59942 avgFps=1998.0 frameAvgMs=0.50 frameP95Ms=0.50 frameMaxMs=24.09 hitches50=0 hitches100=0 gcCount=0 gcMs=0.00`（`-nullrhi` headless 无渲染限帧；30s 内 0 GC、0 hitch） | ✅ |

**与 Unity 侧对比（同口径）**

| 项 | UE（v1.8.0） | Unity（已验收） | 差异 |
|---|---|---|---|
| 规模 | 8 AI + 1 Dummy | 8 怪 + 1 目标 | 一致 |
| 时长 | 30s | 30s | 一致 |
| 总施放 | **59** | 56 | +3 |
| 总命中 | **59** | 48 | +11（UE 侧每次施放命中 1 次、无丢失） |
| 最小间距 | **1.378m**（137.8cm） | 1.377m | +0.001m（同一几何口径） |
| 异常 / NaN / 重叠 | **0 / 0 / 0** | 0 / 0 / 0 | 一致 |

机器校验：`python3 scripts/verify_swarm8.py` → **91/91 checks passed**，
报告 `evidence/swarm8_verify_report.json`（含逐 AI 账目、帧时间、冷却隔离窗口证据、Unity 对照）。

> 口径说明：UE 的 `casts` 是 `CastBestSkill` **成功开始**的施放次数、`hits` 是 `ApplyDamage`
> **命中**次数；两者相等是因为 `hitRadius=500`、AI 施放前已移动到距离 180，30s 内没有
> "施放但落空"。Unity 侧 56/48 的差额来自其命中判定/时机，这里只做同口径对比，不强行对齐数值。

### 未验证项

- **真实对象池**：UE 没有 Unity 的对象池概念，本用例验证的是**等价语义**（destroy → 同位置新建
  Actor/控制器/树实例 → 节点实例内存/统计/冷却全部重建），不是"从池里取出复用同一 UObject"；
- **多 AI 规模**：v1.8.0 已验证 **8 AI + 1 Dummy / 30s**（`anomalies=0`、`nan=0`、
  `overlap_pairs=0`、冷却按 AI 隔离）；未做 **16 怪**、多目标、不同树混跑；
- **性能口径**：30s 的帧时间/GC 是 `-nullrhi` headless 口径（无渲染、无限帧），
  不能外推到带渲染/打包环境；本次 30s 内 GC=0、hitch=0，没有出现需要解释的性能问题；
- **Die 的后续清理**：验证了 Pawn 销毁 + 树停止，但 AIController 本身仍留在世界里（未做控制器回收/复用时序）；
- **打断的其它来源**：只用 `ReactiveSelector + Guard` 抢占制造打断；未验 `StopTree`、Pawn 死亡、外部
  直接 `Abort` 等打断来源；也没有"打断后主动切回 idle"（当前语义就是不做）；
- **`EnterStun` 的移动禁用**：只 `StopMovementImmediately` + 任务持续 `Seconds`，没有做真实 movement mode/
  输入禁用（UE 侧没有 CharacterMovement 的测试 Pawn），所以"硬直期间不能移动"只由任务占位保证；
- **NavMesh 路径**：多 AI/回出生点仍只跑了 `nav=0 fallback=direct` 直线退化路径（本工程无 NavMesh）；
- **打包后跑 L4**：L4 四个用例只在编辑器 `-game` 下跑过，没有重新打包重跑（L5 打包证据仍是 animEnd 树）。

## L5 打包

### 怎么验

```bash
UE="/Users/Shared/Epic Games/UE_5.8/Engine"
"$UE/Build/BatchFiles/RunUAT.sh" BuildCookRun \
  -project="$HOME/Documents/ue-cpp/UETasks.uproject" -noP4 -platform=Mac \
  -clientconfig=Development -cook -build -stage -pak -archive \
  -archivedirectory="$HOME/Documents/ue-cpp/Build" -map=/Game/Maps/TestMap -utf8output

# 运行打包产物（-btpackagedtest 由 AUTTestGameMode 识别；不依赖地图里是否烘焙了 runner）
"$HOME/Documents/ue-cpp/Build/Mac/UETasks.app/Contents/MacOS/UETasks" \
  -nullrhi -unattended -nosplash -stdout -btpackagedtest
```

**日志位置坑**：macOS 打包产物带 App Sandbox，`[BT]` 日志**不在 stdout**（stdout 只有 Display 级），
也不在 `~/Library/Logs`，而在
`~/Library/Containers/com.YourCompany.UETasks/Data/Library/Logs/UETasks/UETasks.log`。

### 通过标准

1. `BuildCookRun` 退出码 0 / `BUILD SUCCESSFUL`（cook + build + stage + pak + archive 全过）；
2. 打包产物能启动、加载 `TestMap`、跑同一棵 `BT_MonsterAnimEnd`（`RunBehaviorTree=1`）；
3. 打包运行日志与编辑器 `-game` 一致：命中 `elapsed=1.02s`、`hits=4`、`hp=60`，
   4 次收招切回 `animNorm=0.400`（`animEnd=0.4`），`RESULT t=8.00` 后正常退出（rc=0）；
4. 打包入口不依赖"地图里一定烘焙了测试 Actor"（`AUTTestGameMode` + `-btpackagedtest` 兜底）。

### 本轮实际（2026-12-09，v1.6.0）

| 尝试 | 时间 | 结果 | 说明 |
|---|---|---|---|
| 1 | 23:17:55–23:18:57 | `BUILD SUCCESSFUL`，**打包后运行失败** | 只按 `-map` cook，`/Game/AI` 行为树资产没进 pak → 打包 app 报 `[TEST] BT asset not found` 并退出。**真问题，已修**：`Config/DefaultGame.ini` 加 `+DirectoriesToAlwaysCook=(Path="/Game/AI")` |
| 2 | 23:25:39–23:27:00 | `BUILD SUCCESSFUL`（cook 517/524） | AI 资产已进 pak；确认日志在 App Sandbox 容器里 |
| 3 | 23:30:07–23:31:43 | **`BUILD SUCCESSFUL` + 产物运行通过** | 最终代码（含 `AUTTestGameMode`）重新打包，产物跑完 8 秒、4 次施放全部切回 0.400 |

最终产物与运行结果：

- stage 产物：`Saved/StagedBuilds/Mac/UETasks.app`（870M，含 `Content/Paks`）；
- 归档目录：`Build/Mac/UETasks.app`（870M）。**如实说明**：UAT 在 Mac Development 模式
  （非 Distribution）的 archive 步骤只把 `Binaries/Mac/UETasks.app`（app 壳、无 `Contents/UE` 内容）
  复制到归档目录（`ApplePlatform.Automation.cs: GetFinalAppPath` 行为），本工程随后用 `ditto`
  把 stage 产物补进归档目录再验证；stage 产物本身是完整可运行包；
- 打包运行日志（`ue_runtime_packaged.log`，58 行 `[BT]/[TEST]`）：
  `RunBehaviorTree=1 tree=BT_MonsterAnimEnd`、`skill hit ... dmg=10`（`hits=4`、`hp=60`）、
  4 次 `animEnd defer animNorm=0.282` → `animEnd switch animNorm=0.400 target=0.400`、
  `[TEST] RESULT t=8.00 hits=4 hp=60`，进程 rc=0。

### 未验证项

- **Windows 打包**：本轮只做了 macOS；Windows 的 BuildCookRun/签名流程未验；
- **Shipping / Distribution 打包**：只打了 Development；Distribution 会走 `.xcarchive` 分支
  （可能避开了上面的 archive 壳问题），未执行，也未做签名/公证；
- **归档目录由 UAT 原生产出**：本轮是 `ditto` 补全后才完整（见上"如实说明"），
  UAT 直接产出可运行 archive 需要 Distribution 模式或引擎侧改动，未验证；
- **`AUTTestGameMode` 的 spawn 分支**：本次打包产物里地图自带 runner，GameMode 只走到
  "runner already in map, skip spawn"；spawn 兜底分支没有单独构造用例；
- 打包运行是 `-nullrhi` 无渲染，画面/音效/输入未验；打包后只跑了 `BT_MonsterAnimEnd`，
  其它树（战斗全链路/巡逻/parity）没有逐个打包重跑。

---

## 证据索引（v1.9.0）

| 文件（`evidence/`） | 内容 |
|---|---|
| `ue_import_realanim.log` | 真实骨骼 FBX 导入：legacy 管线 / SK_Archer 97 骨骼 / WeaponSocket@hand_r 1 个 / AS_Combo_02 4.250s 255 帧 60fps / AS_Idle 10.000s / 新进程回读 |
| `ue_runtime_realanim.log` | A 真实动画时钟（5 次切回 0.400、defer 0.329、animtime=1、playIdle=1）+ B 模拟回退 + C 骨骼 Socket（10 采样、位移 214.295cm、误差 0） |
| `ue_build_v190.log` | v1.9.0 编译日志（Result: Succeeded，0 error） |
| `import_report_realanim.json` / `asset_verify_realanim.json` | 导入报告 / 新进程资产回读报告 |
| `bt_build_report_animend.json` / `bt_validate_report_animend.json` / `deps_report_animend.json` | v1.9.0 重新生成 animEnd 树：生成 ok / 校验 10/10（含真实动画软引用跨进程回读）/ 依赖 5 项 independent |
| `verify_realanim_report.json` / `verify_realanim.log` | `scripts/verify_realanim.py` 机器断言 **36/36 PASS** |

## 证据索引（v1.8.0）

| 文件 | 内容 |
|---|---|
| `evidence/ue_runtime_swarm8.log` | **8 AI / 30s 完整运行段日志**（从 runner BeginPlay 到进程退出，2886 行逐行原样保留，含引擎启动/退出消息；运行段内 Error/Warning/Ensure/Fatal = 0） |
| `evidence/swarm8_verify_report.json` | **8 AI / 30s 机器校验报告：91/91 checks passed**（规模/施放·命中/间距/异常·NaN/冷却隔离/性能；含与 Unity 侧对照） |
| `evidence/ue_build_v180.log` | v1.8.0 编译日志（3 个动作：Module + RuntimeTestRunnerL4 + Link，`Result: Succeeded`，0 error） |
| `evidence/bt_build_report_swarm8.json` / `bt_validate_report_swarm8.json` / `deps_report_swarm8.json` | `BT_MonsterSwarm8` 生成 + 结构校验 **8/8** + 依赖（independent=true） |
| `evidence/place_swarm8_report.json` | 8 AI / 30s runner 放置记录（Mode=Multi、ai_count=8、swarm_radius=600、run_seconds=30、树=BT_MonsterSwarm8、保存成功） |
| `trees/monster_swarm8.json` | 8 AI 对位树规格（`MoveToTarget.stopDistance=180` → 相邻间距 1.377m） |

## 证据索引（v1.7.0）

| 文件 | 内容 |
|---|---|
| `evidence/ue_runtime_l4.log` | **L4 四个用例运行期日志**（Die/Stun/Multi/Reuse，1094 行 `[BT]/[TEST]` 原样摘录；含分段说明共 1171 行） |
| `evidence/l4_verify_report.json` | **L4 机器校验报告：91/91 checks passed**（Die/Stun/Multi/Reuse 四段） |
| `evidence/ue_build_v170.log` | v1.7.0 编译日志（8 个动作，`Result: Succeeded`，0 error） |
| `evidence/bt_build_report_die.json` / `bt_validate_report_die.json` / `deps_report_die.json` | `BT_MonsterDie` 生成 + 结构校验 7/7 + 依赖 |
| `evidence/bt_build_report_stun.json` / `bt_validate_report_stun.json` / `deps_report_stun.json` | `BT_MonsterStun` 生成 + 结构校验 11/11 + 依赖 |
| `evidence/bt_build_report_multi.json` / `bt_validate_report_multi.json` / `deps_report_multi.json` | `BT_MonsterMulti` 生成 + 结构校验 8/8 + 依赖 |
| `evidence/place_l4_die_report.json` / `_stun_` / `_multi_` / `_reuse_` | 4 个 L4 用例的 runner 放置记录（Mode/树/时长/保存成功） |
| `evidence/unit_tests_v170.txt` | 单元测试回归（生成器 13/13、UE 环境探测 21/21） |

## 证据索引（v1.6.0）

| 文件 | 内容 |
|---|---|
| `evidence/ue_build_v160.log` | 编译日志（animEnd 3 动作 + GameMode 3 动作，均 `Result: Succeeded`） |
| `evidence/bt_build_report_animend.json` | `BT_MonsterAnimEnd` 生成报告（animEnd 参数回读 + Loop:3） |
| `evidence/bt_validate_report_animend.json` | 结构校验 **10/10**（含 animEnd 跨进程一致） |
| `evidence/deps_report_animend.json` | 依赖报告（3 项 `independent=true`） |
| `evidence/unit_tests_v160.txt` | 生成器 13/13 + UE 环境探测 21/21 |
| `evidence/ue_runtime_animend.log` | 编辑器 `-game` 的 animEnd 运行证据（4/4 次 `animNorm=0.400`） |
| `evidence/ue_runtime_full_v160.log` | 旧树 `BT_MonsterFull` 回归（默认 `animEnd=1.000` 路径 + 命中/冷却/回出生点） |
| `evidence/ue_runtime_packaged.log` | **打包产物运行证据**（8s / hits=4 / 4 次切回 0.400 / RESULT） |
| `evidence/ue_runtime_packaged_attempt1.log` | 打包尝试 1 的失败证据（树资产未 cook → `BT asset not found`） |
| `evidence/ue_package_v160.log` | 三次 BuildCookRun 的关键日志摘录 + archive 行为说明 |
| `evidence/package_artifacts_v160.txt` | 打包产物路径/大小/运行命令/日志位置 |
| `evidence/place_animend_report.json` | animEnd runner 放进 `TestMap` 的记录 |
| `evidence/place_full_v160_report.json` | 回归用 runner（`BT_MonsterFull`）放置记录 |
