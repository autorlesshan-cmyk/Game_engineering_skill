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
| **L1 结构** | 节点类/参数/树形/黑板/装饰器/依赖闭合 | `run_ue.py` 生成 + `validate_bt.py`（独立进程回读）+ `deps_report.py` + 单元测试 | 生成报告 `ok=true` 且无 warning/unsupported；校验全 true；依赖 `independent=true` | ✅ | `bt_build_report_animend.json`、`bt_validate_report_animend.json`（**10/10**）、`deps_report_animend.json`、`unit_tests_v160.txt` |
| **L2 行为** | 选敌/锁定/移动/施放/命中/冷却回退/抢占/黑板 | `-game -nullrhi` 真跑，读 `~/Library/Logs/UETasks/UETasks.log` 的 `[BT]`/`[TEST]` 行 | 每个行为都有对应日志行且与预期一致；命中数/伤害账目一致 | ✅ | `ue_runtime_full.log`、`ue_runtime_parity.log`、`ue_runtime_animend.log`、`ue_runtime_full_v160.log` |
| **L3 动画** | `animEnd` 收招切回进度 | 可测动画时钟（`Elapsed / AnimLength`）+ 运行期日志 | 切回时 `animNorm ∈ 目标 animEnd ±0.05`；defer/switch 成对；命中判定不受影响 | ✅ | `ue_runtime_animend.log`（4/4 次 `animNorm=0.400`） |
| **L4 生命周期** | 回出生点/死亡/冷却/打断/复用 | `-game` 运行期日志 | 回出生点距离收敛；冷却拒绝与恢复可观察；死亡销毁；打断与复用有独立用例 | ⚠️ 部分 | `ue_runtime_full.log`、`ue_runtime_parity.log`、`ue_runtime_animend.log`（打断行） |
| **L5 打包** | 打包产物能跑同一棵树 | `RunUAT.sh BuildCookRun` → 运行 `.app` | BuildCookRun `BUILD SUCCESSFUL`；打包运行日志与编辑器 `-game` 一致（树 tick/命中/animEnd 切回） | ✅ | `ue_package_v160.log`、`ue_runtime_packaged.log`、`package_artifacts_v160.txt`、`ue_runtime_packaged_attempt1.log` |


---

## L1 结构

### 怎么验

```bash
cd ~/Desktop/ue-toolkit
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
- **`Die` 运行期**：只有编译 + 结构校验，未单独构造死亡用例；
- **多 AI / 多怪同屏**：运行期都是单 AI + 单 Dummy，抢占/共享黑板/抢占抖动未验；
- **技能被打断后的完整断言**：animEnd 运行里出现 `skill interrupted ... cooldown starts now`（第 5 次施放
  在 8s 截止时被打断），但没有继续断言"打断后冷却是否正确/是否会切回 idle"。

---

## L3 动画（animEnd）

### 语义（与 Unity 侧对齐）

技能只使用绑定动画剪辑的前 `animEnd`（0~1）比例；收招的"切回 idle"请求**挂起**，
直到动画进度 ≥ `animEnd` 才执行，避免硬切。Unity 侧实测切回进度 `0.395 / 0.400`
（见 `behavior-skill-v2/docs/animation-alignment.md`）。

UE 侧没有真实 Animator，用**可测动画时钟**模拟：`animNorm = 施放经过时间 / AnimLength`。
`BTTask_CastSkill` 参数：

| 参数 | 默认 | 含义 |
|---|---|---|
| `AnimClipName` | `None` | 绑定剪辑名（只用于日志/长度校验） |
| `AnimLength` | `0` | 剪辑长度（秒）；`<=0` 时按 `Duration / AnimEnd` 反推 |
| `AnimEnd` | `1.0` | 只用前多少比例（0~1） |
| `RetractDuration` | `0.5` | 收招时长：`Duration - RetractDuration` 起提交"切回 idle" |

### 通过标准

1. 收招时刻有 `[BT] animEnd defer ... animNorm≈0.282 animEnd=0.400`（不是立即切）；
2. 到点有 `[BT] animEnd switch ... animNorm` 满足 `|animNorm - animEnd| <= 0.05`；
3. 多次施放/循环施放都满足，且 defer 次数 = switch 次数；
4. `animEnd` 不影响命中：命中仍发生在 `Duration * 0.6`。

### 本轮实测（`Duration=1.70`、`AnimLength=4.25`、`AnimEnd=0.4`、`RetractDuration=0.5`）

`0.4 × 4.250 = 1.700s`，`1.200s` 处的收招事件对应 `1.200 / 4.250 = 0.282`。

| 项 | 期望 | 实测 | 偏差 |
|---|---|---|---|
| 收招事件时刻 / 动画进度 | — | `1.200s / animNorm=0.282` | 原硬切点 |
| 实际切回 idle 时刻 | 1.700s | `1.700s`（4/4 次） | 0 |
| 切回时动画进度 | `0.400` | **`0.400`（4/4 次）** | **0**（允许 ±0.05） |
| 命中时刻 | 1.02s（`1.70*0.6`） | `1.02s`（4/4 次） | 0 |
| 命中/伤害账目 | 4×10 | `hits=4`、`hp=60` | 0 |

原始日志（`ue_runtime_animend.log`，原样摘录）：

```
[BT] skill start id=skill_a cast=1 duration=1.70s ... animClip=Combo_Attack_02_All animLen=4.250s animEnd=0.400 retract=0.50s
[BT] skill phase id=skill_a name=hit elapsed=1.02s (60%)
[BT] skill hit id=skill_a target=TargetDummy_0 class=TargetDummy dmg=10
[BT] animEnd defer skill=skill_a clip=idle elapsed=1.200s animNorm=0.282 animEnd=0.400 due=1.700s bindLen=4.250s
[BT] animEnd switch skill=skill_a clip=idle from=Combo_Attack_02_All elapsed=1.700s animNorm=0.400 target=0.400 bindLen=4.250s reason=anim-end reached=1
[BT] skill end id=skill_a elapsed=1.70s animNorm=0.400 lastSwitchNorm=0.400
```

复现命令：

```bash
cd ~/Documents/ue-cpp
DSH_TREE=/Game/AI/BT_MonsterAnimEnd.BT_MonsterAnimEnd DSH_RUN_SECONDS=8 \
DSH_RUNNER_CLASS=RuntimeTestRunnerFull \
"/Users/Shared/Epic Games/UE_5.8/Engine/Binaries/Mac/UnrealEditor-Cmd" \
  "$HOME/Documents/ue-cpp/UETasks.uproject" -run=pythonscript \
  -script="$HOME/Documents/ue-cpp/place_tree_runner.py" -nullrhi -unattended -nosplash -stdout

"/Users/Shared/Epic Games/UE_5.8/Engine/Binaries/Mac/UnrealEditor-Cmd" \
  "$HOME/Documents/ue-cpp/UETasks.uproject" /Game/Maps/TestMap \
  -game -nullrhi -unattended -nosplash -stdout
# 日志：~/Library/Logs/UETasks/UETasks.log
```

### 未验证项

- **真实 Animator/AnimNotify/动画资产**：UE 侧没有 FBX 动画资产，动画时钟是模拟；
  不能从这条证据推出"UE 的动画播放本身正确"；
- **多技能各自绑定不同剪辑**：`CastBestSkill` 还没有 `animEnd` 参数，多技能剪辑绑定未验；
- **打断/瞬时切换时 animEnd 的处理**：`OnTaskFinished` 只记冷却，没有"打断后切回 idle"的断言；
- **默认路径（`AnimEnd=1.0`、`AnimLength<=0` 反推）**：见 L4 回归说明（`BT_MonsterFull` 旧树重跑，
  `animLen=1.200s animEnd=1.000` 的 defer/switch 行为，证明确实不破坏老树，但没有独立断言"反推长度=Duration"）。

---

## L4 生命周期

### 通过标准

- **回出生点**：`ReturnToSpawn` 记录出生点并收敛（`already-at-spawn` 或 `arrived`），不抖动；
- **冷却**：冷却中拒绝可观察（`remaining` 递减），冷却结束能再次施放；`CastBestSkill` 能跳过冷却技能；
- **死亡**：`Die` 后 Pawn 销毁、树停止（无后续 tick）；
- **打断/复用**：任务被中断时冷却从打断时刻起算；同一节点实例重复施放状态不串（`cast=1..N`）。

### 已执行证据

| 项 | 证据 | 结果 |
|---|---|---|
| 回出生点 | `ue_runtime_full.log`：`ReturnToSpawn cache spawn=(0,400,0)` → `begin dist=280` → `direct arrived dist=80`；`RESULT distToSpawn` 收敛 | ✅ |
| 冷却拒绝/恢复 | `ue_runtime_full.log`：`remaining=2.80s → 1.46s → 0.12s reject`，之后再次 `skill hit`（`RESULT hits=2`） | ✅ |
| 冷却回退（多技能） | `ue_runtime_parity.log`：`skip skill_a cooling` → `skill_b` → `all_cooling` → 冷却结束重选 | ✅ |
| 重复施放状态隔离 | `ue_runtime_animend.log`：`cast=1..5` 每次 `animNorm` 从头算，defer/switch 不串 | ✅ |
| 打断记账 | `ue_runtime_animend.log`：`skill interrupted id=skill_a result=2, cooldown starts now` | ⚠️ 只有日志，无后续断言 |
| 死亡 | — | ❌ 未执行 |
| 对象池/复用 | — | ❌ 未执行（UE 侧没有对象池，只有节点实例内存复用） |
| EnterStun 打断技能 | — | ❌ 未执行 |

### 未验证项

- `Die` 没有运行期用例：只有编译 + 结构校验，`OwnerComp.StopTree()` + `Destroy()` 的实际行为未跑；
- `EnterStun` 与技能打断没有构造用例；
- 多 AI 共享同一棵树的冷却记账：`UTSkillCooldownSubsystem` 按 Owner 分 key，结构支持，但未实测；
- 没有对象池，因此"池化复用后状态复位"在 UE 侧不适用（节点实例内存复用已间接验证）。

---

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
