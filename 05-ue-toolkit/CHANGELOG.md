## 1.9.1 — Windows + UE 5.9 兼容（2026-12-13）

Windows 侧首次在 **UE 5.9** 上跑通四条验收线（同一套件版本，单次运行 4/4 PASS）。

### 修复
- **格式串编译错误**：UE 5.9 编译期校验 `TCheckedFormatString` 变严格，`UE_ARRAY_COUNT`
  用 `%d` 打印报 C7595 → 加 `static_cast<int32>`（WbProbeRunner 2 处）。
- **黑板键反射不可用**：5.9 上 `BlackboardData.get_editor_property("keys")` 报
  `Failed to find property 'keys'` → 新增编辑器模块工具 **`UTBtEditorTools`**
  （`AddBlackboardKey` / `GetBlackboardKeyNames`），生成与校验两条路径都改为
  "先试反射属性，失败走 C++ 直接写 `UBlackboardData::Keys`"。

### 环境前置（Windows）
- .NET 10（UBT 运行需要；缺了会误报 `Platform Win64 is not a valid platform`）
- Windows SDK 10.0.22621.0（UE 5.9 要求；缺了会报 `SDK validation failed`）
- Visual Studio 2022 + MSVC

### 证据
- `docs/windows-verification/UE-Windows-UE5.9-4of4-20261213-170631.md`
  （编译 56s、四条线全 PASS、套件版本 20261213-1659）

# 变更记录

## 1.9.0 — 真实骨骼动画时钟 + 骨骼 Socket 跟随（真跑真验，36/36 机器断言）

v1.8.0 的边界里写着「UE 侧没有真实 FBX/Animator，`animEnd` 用可测时钟模拟」。
本版把这条边界消掉：从 `Archer Animation Pack 1.0.unitypackage` 解包的真实骨骼 FBX 导入 UE，
让 `animEnd` 走**真实动画播放时钟**，并新增**骨骼 Socket 随骨骼动画跟随**的运行期验证。

### 真实骨骼资产导入（`scripts/ue_import_realanim.py`，工程侧 `import_archer_assets.py`）

- `9CG_Archer.fbx` → `/Game/Archer/SK_Archer`（**97 骨骼**，Skeleton `SK_Archer_Skeleton`，
  Socket `WeaponSocket@hand_r`）；
- `Combo_Attack_02_All.fbx` → `/Game/Archer/AS_Combo_02`（**4.250s / 255 帧 / 60fps**，
  与 `five_segment_Combo_Attack_02_All.json` 的 `duration_s=4.25 / fps=60` 一致）；
- `Idle.fbx` → `/Game/Archer/AS_Idle`（10.000s / 240 帧 / 24fps）；
- 三条资产捆绑同一 Skeleton（新进程 `load_asset` 回读证明落盘）。
- **UE 5.8 两个工程坑写进脚本**：① 默认 Interchange 导入 FBX 时动画-only FBX 报
  「提供的源数据中没有要导入的内容」，必须设 CVar `Interchange.FeatureFlags.Import.FBX 0` 走 legacy 管线；
  ② Python 枚举名是 `unreal.FBXImportType.FBXIT_*`（不是 `FbxImportType`），写错会静默把网格导成 StaticMesh。

### animEnd：真实动画时钟（`BTTask_CastSkill`，保留模拟回退）

- 新增 `TSoftObjectPtr<UAnimSequence> AnimSequence` / `IdleSequence`；
- real 路径：`AnimLength = Seq->GetPlayLength()`（真实长度覆盖配置值，日志 `configLen=`），
  在 AI Pawn 的 `USkeletalMeshComponent` 上 `SetAnimationMode(AnimationSingleNode)` + `PlayAnimation`；
  `animNorm = 已播放时长 / 真实长度`，已播放时长优先取 `UAnimSingleNodeInstance::GetCurrentTime()`
  （日志 `animtime=1`），切回时真实播放 idle（`playIdle=1`）；
- simulated 回退：未配置动画资产/加载失败时沿用旧时钟，日志 `clock=simulated`；
  所有相关日志都带 `clock=real|simulated`，不再有「看不出走哪条路径」的模糊日志；
- 行为树规格 `trees/monster_animend.json`：`duration=2.2 / animEnd=0.4 / retract=0.8 /
  animSequence=/Game/Archer/AS_Combo_02 / idleSequence=/Game/Archer/AS_Idle`；
- 生成器新增 `soft_props`（`TSoftObjectPtr` 必须传已加载 UObject，传 `SoftObjectPath` 会
  `Cannot nativize`），校验器新增两条软引用的**跨进程回读**：生成 ok、校验 **10/10**、依赖 5 项 independent。

### 骨骼 Socket 随骨骼动画跟随

- 编辑器工具 `UArtAssetTools::EnsureSocketOnSkeletalMesh` 幂等创建/校准骨骼 Socket（`WeaponSocket@hand_r`）并保存；
- 运行期探针 `ASkeletalSocketProbe`（`-realsocketprobe`）：`SkeletonMeshComponent` 载入 `SK_Archer`，
  在 Socket 上挂 `SM_TestCube` 道具，真实播放 `AS_Combo_02`，10 个时间点采样
  道具世界坐标 vs `GetSocketTransform(WeaponSocket, RTS_World)`；
- 实测：**位移 214.295cm**（要求 >1cm）、**误差 0.000000cm**（要求 <1e-3cm）、10/10 采样为 0、`PASS=1`。

### 运行期实测（`-game -nullrhi`，真实动画）

12s 内 **5 次完整施放**：每次 `clock=real play=1 animtime=1`、`animLen=4.250s`、
defer 1.400s/`animNorm=0.329` → switch 1.700s/**`animNorm=0.400`（5/5，目标 0.400±0.05）**、
`playIdle=1`、`lastSwitchNorm=0.400`；命中不受影响（`hits=5`）。
模拟回退 `-btsimulatedfallback`（`BT_MonsterFull`）仍可用：`clock=simulated play=0`。

### 本版修掉的问题

| 问题 | 修法 |
|---|---|
| Interchange 导入动画-only FBX 无产出 | 导入前关 CVar，走 legacy FBX 管线 |
| `FBXImportType` 枚举名错误导致网格按 StaticMesh 导入 | 改用 `unreal.FBXImportType.FBXIT_*` 并回读 UI 参数 |
| `TSoftObjectPtr` 用 `SoftObjectPath` 赋值报 `Cannot nativize` | Python 里传已加载 UObject；校验器加跨进程回读 |
| GameMode 用 `SpawnActor` spawn runner 时 `BeginPlay` 先于 `ConfigureForRun`，日志里树/时长是默认值 | 改 `SpawnActorDeferred` + `ConfigureForRun` + `FinishSpawningActor`（v1.6.0 打包 spawn 兜底同样潜在 bug） |
| Skeleton 资产未落盘（新进程失效、Socket 重复累加） | 导入后 `save_directory` + 新进程回读验证 |
| TestMap 历史 runner 干扰新用例 | `ue-project/clean_testmap_runners.py` 清空 + 命令行开关 deferred spawn |
| 任务书数据（24fps/10.67s）与素材实际（60fps/4.25s）不符 | 以导入实测 + 既有五段采样为准，差异写进文档 |

### 新增/更新的证据与脚本

- 新增 `scripts/verify_realanim.py`：**36/36 PASS**（编译 / 导入 / real 时钟 / defer / 回退 /
  Socket 位移·误差 / 跨文件长度一致），报告 `evidence/verify_realanim_report.json`；
- 新增 `scripts/ue_import_realanim.py`、`scripts/ue_verify_imported_assets.py`、
  `ue-project/clean_testmap_runners.py`；
- 新增证据：`ue_import_realanim.log`、`ue_runtime_realanim.log`（real + 回退 + Socket 三段）、
  `ue_build_v190.log`、`import_report_realanim.json`、`asset_verify_realanim.json`；
- 刷新证据：`bt_build_report_animend.json` / `bt_validate_report_animend.json` /
  `deps_report_animend.json`（v1.9.0 真实动画软引用）；
- 文档：`docs/verification.md`（新增 v1.9.0 小节，并把「未验证：真实动画资产」移除）、
  `docs/acceptance-matrix.md`（L3 改为真实动画 + Socket，新增 v1.9.0 证据索引）、`README.md`。

### 边界（未验证，如实声明）

- 只验证了单节点 `PlayAnimation`：AnimBP 状态机 / Montage / Notify / Retarget 未验；
- 只验证 1 个骨骼 Socket（`WeaponSocket@hand_r`）+ 1 条动画（`AS_Combo_02`），
  多 Socket/多剪辑、Socket 旋转跟随未断言；
- v1.9.0 真实动画只在编辑器 `-game -nullrhi` 验证，**未重新打包**（L5 证据仍是 v1.6.0 模拟时钟）；
- 骨骼数 UE RefSkeleton=97 vs Blender 审计=94：UE 含 FBX 全部节点（非变形骨），两者都按原始值记录。

---

## 1.8.0 — 多 AI 规模对齐 Unity：8 AI / 30s / 59 次施放·59 次命中 / 0 异常

v1.7.0 的 L4 Multi 只验了 4 AI / 10 秒（`casts=13 hits=13 minDist=169.7`）。本版把多 AI 用例
扩到**参数化 N（默认 8，支持扩到 16）**并跑满 **30 秒**，对齐 Unity 侧"8 只怪 + 1 目标 / 30 秒"
那次验证的规模；同时新增 8 AI 对位树、30s 帧时间/GC 统计与 `scripts/verify_swarm8.py`
机器校验（**91/91**）。

- **`ARuntimeTestRunnerL4` Multi 参数化**：新增 `AiCount`（默认 8，`2..32`）、`SwarmRadius`（默认 600）；
  Multi 的 AI 按 `2π/N` 均匀分布在 Dummy 四周的圆上，行为树仍按 `StaggerSeconds=0.8s` 错开启动；
  支持命令行 `-ai=8` / `-runseconds=30` / `-swarmradius=600` 覆盖；`place_tree_runner.py` 新增
  `DSH_AI_COUNT` / `DSH_SWARM_RADIUS` —— **不重新放地图也能换规模**。
- **新增 8 AI 对位树 `BT_MonsterSwarm8`**（`trees/monster_swarm8.json`）：结构同 `BT_MonsterMulti`，
  `MoveToTarget.stopDistance` 120 → **180**。8 只 AI 停在半径 180 的圆上，相邻最小间距
  `2*180*sin(22.5°) = 137.766cm ≈ 1.377m`，与 Unity 侧最小间距 **1.377m** 同一几何口径，可直接对比。
  生成/校验/依赖：`bt_build_report_swarm8.json`（ok）、结构校验 **8/8**、`independent=true`。
- **性能观测（30s 窗口）**：runner 逐帧收集 `DeltaTime`（`Tick`），通过
  `FCoreUObjectDelegates` 的 Pre/PostGarbageCollect 统计 GC 次数与耗时；汇总打印
  `[TEST] multi perf duration=30.00 frames=... avgFps=... frameAvgMs=... frameP95Ms=... frameMaxMs=... hitches50=... hitches100=... gcCount=... gcMs=...`。
- **NaN / 异常计数**：每个 0.25s 采样检查 8 只 AI 位置是否 NaN（`FMath::IsNaN`）并计数；
  异常计数覆盖 spawn/树启动失败、无效采样、目标丢失、行为树停止、命中账目不一致等，汇总进
  `anomalies=` / `nan=` / `invalid_samples=`。
- **冷却按 AI 隔离的运行时证据**：每个采样点检查"同一技能 A 仍在冷却、B 已冷却完且施放过"，
  第一次出现时打印 `[TEST] multi cooldown-isolation t=... skill=... cooling_ai=... cooling_remaining=... free_ai=...`，
  并累计 `cooldown_iso_samples`；机器校验同时要求日志窗口内存在
  "B start 同一技能 + A skip 同一技能 remaining>0（±1.5s）"的强证据。
- **实测（8 AI + 1 Dummy / 30s，2026-12-10）**：
  `[TEST] multi ai=8 casts=59 hits=59 minDist=137.8 overlap_pairs=0 samples=120 alive=8
  brain_running=8 targets_ok=8 dummy_hits=59 hits_consistent=1 anomalies=0 nan=0
  invalid_samples=0 cooldown_iso_samples=196 run_seconds=30.0`；
  逐 AI：`casts=8/8/8/8/8/7/6/6`、`hits=8/8/8/8/8/7/6/6`、`skill_a=4/4/4/4/4/4/3/3`、
  `skill_b=4/4/4/4/4/3/3/3`；`[TEST] multi perf duration=30.00 frames=59942 avgFps=1998.0
  frameAvgMs=0.50 frameP95Ms=0.50 frameMaxMs=24.09 hitches50=0 hitches100=0 gcCount=0 gcMs=0.00`
  （`-nullrhi` headless 无渲染限帧，帧时间不代表带渲染；30s 内无 GC、无 >50ms hitch）。
  与 Unity 对比：施放 59 vs 56、命中 59 vs 48、最小间距 1.378m vs 1.377m、异常 0/0、NaN 0/0、堆叠 0/0。
- **新增机器校验** `scripts/verify_swarm8.py`：解析 `evidence/ue_runtime_swarm8.log` →
  **91/91 checks passed**，报告 `evidence/swarm8_verify_report.json`
  （含逐 AI 账目、30s 覆盖、帧时间、冷却隔离窗口证据、Unity 对照）。
- **证据**：`evidence/ue_runtime_swarm8.log`（2886 行完整运行段日志，从 runner BeginPlay 到进程退出，
  逐行原样保留；运行段内 Error/Warning/Ensure/Fatal = 0）、`evidence/swarm8_verify_report.json`、
  `evidence/place_swarm8_report.json`、`evidence/ue_build_v180.log`、
  `evidence/bt_{build,validate}_report_swarm8.json`、`evidence/deps_report_swarm8.json`。
- **编译** 0 error（3 动作：`Module.UETasks.cpp` + `RuntimeTestRunnerL4.cpp` + Link，
  `Result: Succeeded`，6.93 秒）。本版踩到/修掉：4 AI 硬编码（改 `AiCount` + `2π/N` 动态生成）、
  4 AI 状态行定长格式（改成 `positions=[...] targets=[...] casts=[...]` 列表，机器可解析）、
  早期采样部分 AI 还是 `no-bb`（错开启动的正常现象，校验改为"全部启动后 t>=6.0 全部有目标"）。
- **文档**：`docs/acceptance-matrix.md` L4 行与 L4 整节更新为 **8 AI / 30s** 口径（含与 Unity 对照表）；
  `docs/verification.md` 新增 v1.8.0 8 AI 群体验证；README / `docs/ue-mapping.md` /
  `docs/ue-cpp.md` / `docs/ue-port-checklist.md` 同步；单元测试与两个 verify 脚本回归全绿。

## 1.7.0 — L4 生命周期补齐（Die / EnterStun 打断 / 多 AI / 对象复用）

v1.6.0 的 L4 只验了"回出生点 / 冷却 / 重复施放"，本轮补齐四个专项运行期用例，
并用机器校验脚本把断言固化下来。L4 从 ⚠️ 部分 → **✅（4/4 用例，91/91 断言）**。

- **冷却子系统扩展** `UUTSkillCooldownSubsystem`：除冷却外增加按 Owner（Pawn）隔离的观测统计——
  施放次数（总/按技能）、命中次数、打断次数、冷却拒绝次数，以及
  `TakeLastInterruptedCast` / `DescribeSkillStats`。全部以 Owner 为 key：这条既用于
  "多 AI 冷却隔离"证据，也用于"destroy 重建后统计/冷却从 0 开始"的复用证据。
- **`BTTask_Die` 运行期**：日志改 `[BT] Die self=<Pawn> remaining_ai=<其他存活 AI>`，
  先 `OwnerComp.StopTree()` 再 `Destroy()`，销毁后补 `[BT] Die destroyed self_valid=0`。
  实测：`remaining_ai=1`、自身树停止（`self_tree_running=0`）、另一只 AI 的树继续跑
  （Die 之后仍有它的选敌/施放/命中；`other_casts_after_die=2 other_hits_after_die=2`）。
- **`BTTask_EnterStun` 改为真正的延迟硬直**：进入时停移动 → `InProgress` 持续 `Seconds` 秒 →
  到点 Succeeded；进入时取走"最近被打断的技能"打
  `[BT] EnterStun ... interrupt_cast=1 skill=...`；被更高优先级打断打 `EnterStun interrupted`。
  配套 `BTTask_CastSkill` 在 `OnTaskFinished(Aborted)` 时把技能 id 登记进子系统。
- **打断用例（Stun）**：`ReactiveSelector[ Guard(bStunned)→Sequence[EnterStun, Log, SetBlackboard],
  战斗分支 ]`；t=1.5s 时把 `bStunned` 置 true，抢占正在施放的 `CastSkill`。实测：
  - 技能任务返回 **Aborted**：`[BT] skill interrupted id=melee_01 cast=1 result=2, cooldown starts now (lastEnd=1.50)`；
  - **收招逻辑不执行**：`cast=1` 没有 `animEnd defer/switch`；冷却结束后 `cast=2` 才有
    `defer 1.200s/animNorm=0.282` → `switch 1.700s/animNorm=0.400`；
  - **冷却照常开始（判定）**：`OnTaskFinished` 以打断时刻写 `LastEndTime`，下一次 `ExecuteTask`
    按 `Now-LastEndTime<Cooldown` 拒绝；实测 `remaining=2.60s→2.19→1.79→…→0.17 reject`，
    冷却结束后 `cast=2` 正常施放。与 Unity `SkillBook` 语义一致，因此不改为"打断不消耗冷却"；
  - 副作用如实记录：被打断的施放没有命中（打断发生在施放后 0.55s，早于命中帧 1.02s）。
- **多 AI 同屏（Multi）**：4 个 AI + 1 个 Dummy 跑 10 秒，4 个 AI 的行为树**错开 0.8s 启动**
  （完全对称的同时启动无法从日志区分"按 AI 隔离"与"全局共享冷却"）。实测：
  `[TEST] multi ai=4 casts=13 hits=13 minDist=169.7 overlap_pairs=0 samples=40 alive=4 targets_ok=4
  dummy_hits=13 hits_consistent=1`；逐 AI `skill_a=2/2/2/1`、`skill_b=2/2/1/1`、`hits=4/4/3/2`；
  **冷却按 AI 隔离**的关键证据：同一 1s 窗口内
  `[BT] CastBestSkill start ai=TestAgentPawn_1 id=skill_a` 与
  `[BT] CastBestSkill skip ai=TestAgentPawn_0 id=skill_a cooling remaining=5.80s` 并存；
  位置重叠（两两 <50）采样 0 次。
- **对象复用（Reuse，UE 等价语义）**：`BT_MonsterMulti` 单 AI，t=2.5s 时 destroy 控制器+Pawn，
  0.3s 后在**同一位置**重新 spawn（新控制器 + 新 Pawn + 新树实例）。实测：
  - `[TEST] reuse destroy ... agent=TestAgentPawn_0 pos=(181,400,0) casts=2 cooldown=skill_a:4.86s,skill_b:4.47s`
    → `reuse destroyed ... agent_valid=0 controller_valid=0` →
    `reuse respawn ... agent=TestAgentPawn_1 pos=(181,400,0) expected_pos=(181,400,0) casts=0 cooldown=None stale_cooling=0`；
  - `BTTask_ReturnToSpawn` 的实例级出生点缓存**重新初始化**：首次 `cache spawn=(0,400,0)`，
    重建后第二次 `cache spawn=(181,400,0)`（= 新 spawn 位置，与首次不同）；
  - `BTTask_CastBestSkill` 实例状态复位：重建后首次 `select index=0 id=skill_a skipped_cooling=0`；
  - 旧 Pawn 的冷却不串到新 Pawn（`stale_cooling=0`）；`reuse RESULT ... fresh_casts=2 fresh_hits=2
    tree_restarted=1`。
- **日志格式补充**：`BTTask_CastSkill` 的 defer/switch/end/interrupted 全部带 `cast=N`；
  `BTTask_CastBestSkill` 的 skip/all_cooling/select/start/phase/end/interrupted/hit/hits 全部带
  `ai=<PawnName>`。两条改动让"多 AI / 复用"证据可就地归属到具体 AI，老日志行语义不变。
- **新增 runner** `ARuntimeTestRunnerL4`（`Mode=Die/Stun/Multi/Reuse`，Multi 支持 `StaggerSeconds`）；
  `place_tree_runner.py` 支持 `RuntimeTestRunnerL4` 与 `DSH_L4_MODE`/`DSH_SECONDARY_TREE`/`DSH_STUN_AT`。
- **新增三棵树**：`trees/monster_die.json`（`BT_MonsterDie` 校验 7/7）、
  `trees/monster_stun.json`（`BT_MonsterStun` 校验 11/11，含 Guard + EnterStun + animEnd CastSkill）、
  `trees/monster_multi.json`（`BT_MonsterMulti` 校验 8/8，CastBestSkill + ReturnToSpawn）；
  三棵树生成报告 `ok=true`、依赖 `independent=true`。
- **新增证据机器校验** `scripts/verify_l4_evidence.py`：解析 `evidence/ue_runtime_l4.log`，
  对四个用例逐项断言（Die 销毁/其他 AI 继续、Stun Aborted/无收招/冷却递减、Multi 逐 AI 统计/
  冷却隔离/无重叠/账目一致、Reuse 重建/缓存复位/冷却不串），输出
  `evidence/l4_verify_report.json` —— **91/91 checks passed**。
- **运行期证据**：`evidence/ue_runtime_l4.log`（1094 行 `[BT]/[TEST]` 原样摘录，四个用例分段 +
  每段放置命令与断言说明）、`evidence/place_l4_{die,stun,multi,reuse}_report.json`、
  `evidence/ue_build_v170.log`（编译 8 动作 0 error）、`evidence/bt_*_{die,stun,multi}.json`。
- **编译** 0 error（8 个动作，`Result: Succeeded`）。本版修掉/踩到：
  `SetValueAsBool` 返回值是 `void`（改用写入后 `GetValueAsBool` 校验）；
  Stun 用例冷却拒绝刷屏（树里加 `Selector[CastSkill, Wait(0.2)]` 节流，7 秒 1064 行 → 8 行）；
  `stun-branch-exit` 被 Guard 同帧中断（分支顺序改为 `EnterStun→Log→SetBlackboard`）。
- **文档**：`docs/acceptance-matrix.md` L4 重写（通过标准/逐项证据/冷却判定/未验证项）；
  `docs/verification.md` 新增 v1.7.0 全链路；`docs/ue-mapping.md`、`docs/ue-cpp.md`、
  `docs/ue-port-checklist.md`、README 同步；单元测试回归 13/13 + 21/21。

## 1.6.0 — animEnd 动画覆盖 + L1–L5 验收矩阵 + macOS 打包运行

- `BTTask_CastSkill` 新增 4 个动画参数：`AnimClipName`（FName）、`AnimLength`（float，`<=0` 时按
  `Duration / AnimEnd` 反推）、`AnimEnd`（0~1，默认 1.0）、`RetractDuration`（默认 0.5）。
  用**可测动画时钟**模拟 `animNorm = 施放经过时间 / AnimLength`：收招的"切回 idle"请求在
  `animNorm < AnimEnd` 时挂起，到点才执行并打印实际进度；技能结束仍未到点则强制切回
  （`reason=skill-end`）；`animEnd` 只限制终点，**不改命中判定**（仍 `Duration*0.6`）。
- 日志与 Unity 侧对齐：`[BT] animEnd defer skill=... clip=idle elapsed=1.200s animNorm=0.282
  animEnd=0.400 due=1.700s bindLen=4.250s` → `[BT] animEnd switch ... elapsed=1.700s
  animNorm=0.400 target=0.400 ... reason=anim-end`。
- 生成器 `scripts/bt_from_json.py`：`CUSTOM_TASKS["CastSkill"]` 增加
  `animLength`/`animEnd`/`retractDuration`（float）与 `animClipName`（FName）参数；
  生成器单元测试 11→**13**（新增 animEnd 参数写入/缺省两条）。
- 校验器 `scripts/validate_bt.py`：新增 **CastSkill animEnd 参数跨进程回读**（独立编辑器进程重新
  读资产上的 `anim_end`/`anim_clip_name`/`anim_length`）与 `animEnd ∈ [0,1]` 范围检查；
  animEnd 树校验 **10/10** 全 true。
- 新增验证树 `trees/monster_animend.json` =
  `Sequence[ CastSkill{BTDecorator_Loop:3}, Wait(0.5), Log ]`，技能
  `Duration=1.70s / AnimLength=4.25s / AnimEnd=0.4 / RetractDuration=0.5s`。
- 运行期实测（编辑器 `-game -nullrhi`，8 秒）：收招事件在 `1.200s / animNorm=0.282` 挂起，
  **4/4 次都在 1.700s / animNorm=0.400 切回**（目标 0.400，偏差 0）；命中仍 `1.02s`，
  `hits=4 / hp=60`，第 5 次施放在 8s 截止时被中断。证据 `evidence/ue_runtime_animend.log`。
- 回归：旧树 `BT_MonsterFull`（不带 animEnd，默认 `AnimEnd=1.0`、`AnimLength` 反推 1.200s）重跑 8 秒，
  `defer 0.700s/0.584` → `switch 1.200s/1.000`，`hits=2 hp=50`，行为与 v1.5.0 一致。
  证据 `evidence/ue_runtime_full_v160.log`。
- 新增 `docs/acceptance-matrix.md`：按 **L1 结构 / L2 行为 / L3 动画 / L4 生命周期 / L5 打包** 分层，
  每层写"怎么验 + 通过标准 + 实际证据路径 + 未验证项"。当前状态：L1 ✅、L2 ✅、L3 ✅、L4 ⚠️ 部分、L5 ✅。
- **macOS 打包首次跑通（Development）**：`RunUAT.sh BuildCookRun -cook -build -stage -pak -archive`
  → `BUILD SUCCESSFUL`（cook 517/524、96s），产物运行 8 秒，4 次 animEnd 切回全 0.400、
  `[TEST] RESULT t=8.00 hits=4 hp=60`。三次尝试如实记录：
  1. 第一次只按 `-map` cook，**字符串路径加载的行为树没进 pak** → 打包后 `[TEST] BT asset not found`；
     修复 `Config/DefaultGame.ini` 加 `+DirectoriesToAlwaysCook=(Path="/Game/AI")`；
  2. 第二次确认 AI 资产进 pak；
  3. 第三次最终代码打包，产物运行通过。
- 打包踩到的坑（已记录，未全部解决）：Mac **Development** 模式的 UAT archive 只把
  `Binaries/Mac/UETasks.app`（app 壳，无 `Contents/UE`）复制进归档目录，本轮用 `ditto` 从
  stage 产物 `Saved/StagedBuilds/Mac/UETasks.app` 补全 `Build/Mac/UETasks.app` 后再验证；
  打包产物带 App Sandbox，`[BT]` 日志（Log 级）不在 stdout，在
  `~/Library/Containers/com.YourCompany.UETasks/Data/Library/Logs/UETasks/UETasks.log`。
- 新增打包运行入口 `AUTTestGameMode`（`-btpackagedtest` 时自动 spawn runner，不依赖地图里烘焙的
  测试 Actor）+ `ARuntimeTestRunnerFull::ConfigureForRun`；踩到并修掉 clang
  `-Werror,-Wunreachable-code-loop-increment`（`TActorIterator` 循环体内 `return`）。
- 编译 0 error（animEnd 3 个动作 + GameMode 3 个动作，`Result: Succeeded`）。
- 文档：新增 `docs/acceptance-matrix.md`；`docs/verification.md` 补 v1.6.0 编译/生成/运行期/打包全链路；
  README 更新状态与限制；`docs/ue-mapping.md` 补 animEnd 参数表与证据；
  `docs/ue-cpp.md`、`docs/ue-port-checklist.md` 同步；`ue-project/` 镜像新增 `Config/`
  （`DefaultEngine.ini` 默认地图/GameMode、`DefaultGame.ini` cook 目录）。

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
