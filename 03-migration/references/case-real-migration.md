# 真实迁移案例：漏掉技能 JSON

> 2026-12-05，用 9CG Archer 真实资产在 Unity 2022.3 上实测。
> 这是"文件全了但怪不动"的一次**可复现**验证。

## 先分清两种数据源（2026-12-09 起）

`scripts/verify_install.py` 支持两种数据源，**结论不能混读**：

| 模式 | 怎么触发 | 88 条断言跑在哪 | 报告标注 | 能说明什么 |
|---|---|---|---|---|
| **真实工程** | 设置 `MIGRATE_SOURCE` / `MIGRATE_TARGET` | 真实 Unity 工程（如 `/tmp/migrate-b`） | `数据源：真实工程` | 真实工程上的安装/回滚/依赖拒绝 |
| **内置合成工程** | 两个环境变量都不设（默认） | 包内 `fixtures/minimal-project/` + `fixtures/verify-harness/` 复制出的临时工程 | `数据源：内置最小工程（合成，非真实项目）` | 安装器逻辑可复现；**不是**真实项目验收 |

合成工程里没有真实模型、动画、材质或玩家的场景：FBX 是 1KB 合法占位，
场景只有 Agent / Dummy / Probe 三个对象。它跑出的 88/88 **不等于**真实项目跑过 88 条；
合成模式也不会覆盖 `evidence/` 下真实工程的历史日志。

下面 2026-12-05 / 12-07 的记录都是**真实工程**（`/tmp/migrate-b`，从源工程重建）上的实测；
用默认命令复跑时，报告会标 `内置最小工程（合成，非真实项目）`，那是合成模式。

## 实验设置

把一只完整的怪（模型 + 动画 + 行为树 + 运行时脚本 + 技能 JSON）从 A 工程复制到 B 工程，
**故意只漏掉技能 JSON**。

## 结果（缺依赖）

```
[BT] tree loaded
[BT] select Dummy threat=50
[BT] no skill json, skip attack_01
```

- 模型在、动画在、树加载成功、选敌成功；
- **就是不攻击**；
- 日志里没有 error，只有一句 "skip"。

这正好对应 skill 里那条：**复制完整 ≠ 依赖完整**。

## 补齐依赖后（通过）

```
[BT] skill start attack_01
[BT] phase enter 前摇 (1.05s)
[BT] phase enter 判定 (0.15s)
[BT] hit 1 animNorm=0.206  len=4.25
[BT] phase enter 收招 (0.5s)
[BT] skill end done at 1.70s
（循环重复）
```

## 中途踩的坑：卡住不是依赖问题，是测试环境

第一次补齐后技能卡在"前摇"不动，看起来像迁移漏了东西。排查后发现：

```
[DBG] tick dt=0.0001 elapsed=0.044
```

**无头播放器帧率约 3fps**（39k 面模型 + 动画，无 GPU），`deltaTime` 极小，
1.05 秒的技能要跑几千帧——看起来就是"永远不推进"。

解法：测试脚本里 `Time.timeScale = 10` 加速仿真。

> 教训：**"看起来卡住"和"真的卡住"要分开**。
> 迁移验收时看到某阶段不推进，先确认测试环境的帧率与时间推进，
> 再怀疑依赖缺失——否则会把测试问题误判成迁移问题。

## 重复安装与回滚（2026-12-07 实测）

> 前一版只写了"重复安装、回滚可复现"这一层要求，没有证据。这一节补上三次实验的
> 断言与结果，全部在 `/tmp/migrate-b` 上做，源工程只读。

### 实验环境（如实记录）

- 会话开始时 `/tmp/migrate-b` **已不存在**（`ls` 确认）。按既有迁移证据用
  `scripts/bootstrap_target.py` 从源工程重建：复制 → 构建输出路径改为可配置
  （测试桩，避免与并发的 `/tmp/archer-player.app` 互相覆盖）→ 用迁移包装一次，
  得到"迁移后基线"（`skill_a` 伤害 10）。
- 采集期间源工程被并发修改；包内 payload 是 22:45–22:46 采集的快照，以
  `install/manifest.json` 里的 sha256 为准。
- 包内 `skill_a` 伤害基线为 **10**（与 `evidence/migration_fixed.log` 的历史交付一致）；
  **源工程磁盘当前值是 1**，本包没有改源工程，这一差异已在 manifest 的
  `monster.baseline_note` 标注。
- 播放器输出到私有路径 `MIG_PLAYER_PATH`，不与并发构建共用 `/tmp/archer-player.app`。

### 迁移包的安装面

```
install/manifest.json       30 个受管文件（sha256）+ 10 项必需依赖 + 8 个必需类型 + 4 个必需资源路径
install/payload/...         技能 JSON、行为树 JSON、运行时脚本（带 .meta，保持 GUID）
scripts/install_monster.py  预检 / 备份 / 幂等安装 / 回滚 / 哈希快照
scripts/verify_install.py    五次实验的可复跑驱动（断言全部写死在脚本里；Windows / macOS 通用）
```

安装器把"缺依赖"当作**预检失败**，而不是装完再报错：预检失败直接退出码 3，
目标文件一个都不碰，也不会创建备份目录（证明没进入写入阶段）。

### 实验一：重复安装（26 条断言，全部通过）

步骤：先让目标漂移，再安装两次，最后用播放器取证。

```
1. 漂移：skill_a 伤害 10 → 7        （证明后面是"真覆盖"，不是空转）
2. 安装 #1                          → written=1 unchanged=29，哈希回到基线
3. 安装 #2（同一份包）               → written=0 unchanged=30
4. 同一备份目录再装一次               → 退出码 2，拒绝覆盖备份
5. 静态检查                          → 无重复资产；场景 4 个组件各 1 个
6. 构建 + 运行播放器                  → skill_a 伤害 10
```

关键输出：

```
INSTALL written=1 unchanged=29 total=30
INVARIANTS OK hashes=30/30 duplicates=0
...
INSTALL written=0 unchanged=30 total=30
INVARIANTS OK hashes=30/30 duplicates=0
...
ASSERT PASS  安装 #2 未改写安装 #1 的备份
ASSERT PASS  场景中 BtUnityAgent 组件数量 = 1
ASSERT PASS  受管资产在 Assets 下无第二份副本（重复数） = 0
```

播放器日志（重复安装后）：

```
[BT] skill registered skill_a cooldown=3.00s
[BT] skill registered skill_b cooldown=0.00s
[BT] skills loaded 2
[BT] tree loaded
[BT] skill start skill_a
[BT] dummy took 10, hp=99990
```

`skills loaded 2`、`tree loaded`、`skill registered skill_a/b` 在整份日志里**各只出现 1 次**。
如果重复安装往场景里挂了第二个 `BtUnityAgent`，`Awake` 会跑两次、这些行会翻倍；
如果技能资产出现了第二份副本，注册行也会翻倍。两类重复都由日志和场景 YAML 双向钉住。

**结论**：同一份包装第二次不写任何文件、不建第二份资产、不重复挂组件，
覆盖同名文件后行为与基线一致。

### 实验二：回滚（18 条断言，全部通过）

```
1. 安装 #3，备份 30 个受管文件（全部"安装前已存在"）
2. 改 skill_a 伤害 10 → 99
3. 构建 + 运行                       → dummy took 99，日志无 "took 10"
4. rollback（用安装前备份）           → restored=30 removed=0
5. 比对 30 个哈希                     → 与安装前完全一致
6. 构建 + 运行                       → dummy took 10，日志无 "took 99"
```

关键输出：

```
[BT] dummy took 99, hp=99901
...
ROLLBACK RESTORED restored=30 removed=0
ROLLBACK VERIFY OK hashes=30/30
ASSERT PASS  回滚后 30 个受管文件哈希与安装前完全一致
ASSERT PASS  回滚后 skill_a 文件哈希 = cef5ada8d0f157920da9923f9ad7f285d0eb4baeededb1ff43607c99650e2cfc
...
[BT] dummy took 10, hp=99990
```

**结论**：磁盘哈希和运行行为都回到了安装前的值——这正是"回滚可复现"该有的样子：
只回滚文件、不回滚进程/缓存，是不够的；必须构建一次再用日志确认数值。

### 实验三：缺依赖必须拒绝（15 条断言，全部通过）

| 构造 | 退出码 | 拒绝输出 | 目标改动 |
|---|---|---|---|
| 包内删掉 `skill_b.json` | 3 | `REFUSE[payload] ... skill_b.json` | 0 个文件 |
| 移走目标场景 `MultiSkill.unity` | 3 | `REFUSE[dependency] scene-multiskill` | 0 个文件 |
| 目标里放一份 `skill_a 1.json` | 3 | `REFUSE[duplicate] ... 同名副本` | 0 个文件 |

三种情况都额外断言：**没有创建备份目录**、30 个受管文件哈希与操作前一致。
即"检测到 → 拒绝 → 零改动"，而不是"装了一半再报错"或"静默成功"。

## 依赖分类检测（2026-12-07 实测）

实验三只覆盖了 payload（包内缺文件）、dependency（目标缺场景）和 duplicate（同名副本）。
这一节把预检补成三类，并各造一次真实缺失，证明**脚本程序集**与**资源引用**也会在写入前被拒绝。

### 三类依赖与拒绝信号

| 类别 | 检查对象 | 检测方式 | 拒绝信号 |
|---|---|---|---|
| **payload** | 包内受管文件 | `manifest.files` 的存在性 + sha256 | `REFUSE[payload] <相对路径>` |
| **assembly** | 目标脚本程序集 | 扫目标 `Assets/**/*.cs` 的 `class/struct/interface/enum` 定义 | `REFUSE[assembly] <类型名>` |
| **asset** | 场景/控制器引用的资源 | `manifest.asset_requires` 逐个 `os.path.exists` | `REFUSE[asset] <资源相对路径>` |

三者都在**写入前**判定：失败即退出码 3，不创建备份目录，30 个受管文件哈希不变。
（另有 `REFUSE[dependency]` 覆盖场景、构建入口等既有必需项，不在本节展开。）

### 为什么 assembly 扫源码，不扫 Library/ScriptAssemblies

- `Library/ScriptAssemblies/*.dll` 是上一次编译的缓存。源码删了，DLL 里往往还留着类型名；
  拿它当通过依据，正好会放过"安装成功、导入后编译/运行才炸"的场景。
- 预检回答的是"目标**现在**是否具备运行底座"，包内同名源码是待写入内容，不能替代目标当前状态。
  如果目标连脚本层都没有，正确动作是先补齐脚本层（或换目标），而不是让一次覆盖把问题掩盖到运行时。
- 只做文本级类型定义匹配，方便复现，但它不是编译器：挡得住"整份脚本没了/工程不对"，
  挡不住"类型在但签名不兼容"（见剩余风险 3）。

### 实际输出

```
$ 移走 BtUnityAgent.cs → install
REFUSE[assembly] BtUnityAgent: 目标 Assets/**/*.cs 里找不到类型 BtUnityAgent 的定义（脚本程序集依赖缺失，装完会在运行时报类型/脚本解析失败）
PREFLIGHT FAILED problems=1；拒绝安装，目标未被修改

$ 移走 BtRunnerBehaviour.cs → install
REFUSE[assembly] BtRunnerBehaviour: 目标 Assets/**/*.cs 里找不到类型 BtRunnerBehaviour 的定义（…）
PREFLIGHT FAILED problems=1；拒绝安装，目标未被修改

$ 移走 Monster.controller → install
REFUSE[asset] Assets/Archer/Monster.controller: 目标缺少资源 Assets/Archer/Monster.controller（场景/控制器引用的材质、贴图或控制器，装完会丢引用）
PREFLIGHT FAILED problems=1；拒绝安装，目标未被修改

$ 移走 9CG_Archer.fbx → install
REFUSE[asset] Assets/Archer/9CG_Archer.fbx: 目标缺少资源 Assets/Archer/9CG_Archer.fbx（…）
REFUSE[dependency] model-archer: 缺少必需依赖 …/Assets/Archer/9CG_Archer.fbx（技能动画与渲染依赖该模型）
PREFLIGHT FAILED problems=2；拒绝安装，目标未被修改
```

四次运行的退出码均为 3，均未创建备份目录，30 个受管文件哈希不变。
同一个文件可以同时是 asset 与 dependency：前者回答"场景引用还在不在"，后者回答
"迁移清单里这条依赖是否满足"，两条信号都打出来，不合并、不吞掉。

### 本工程的材质/贴图在哪

- 本工程没有独立 `.mat`/`.png`：Archer 的材质/贴图内嵌在 `Assets/Archer/9CG_Archer.fbx`，
  场景通过 FBX 子资源（GUID `bef95bf4…`）引用；`Monster.controller` 则是场景 `m_Controller`
  直接引用的控制器。
- 所以 `asset_requires` 记的是这条引用链上真实存在的资源：控制器 + 模型（材质/贴图载体）+ 两个动画 FBX。
- 检测代码对 `.mat` 和对 FBX 是同一条 `os.path.exists`；若目标工程把材质拆成独立文件
  （例如 `Assets/ArcherAnimationPack/Materials/*.mat`），把路径加进 `asset_requires`
  即同样会被 `REFUSE[asset]` 拦下。

### 实验四：脚本程序集依赖（13 条断言，全部通过）

| 构造 | 退出码 | 拒绝输出 | 目标改动 |
|---|---|---|---|
| 移走 `BtUnityAgent.cs` | 3 | `REFUSE[assembly] BtUnityAgent` | 0 个受管文件 |
| 移走 `BtRunnerBehaviour.cs` | 3 | `REFUSE[assembly] BtRunnerBehaviour` | 0 个受管文件 |

每个构造都断言：未创建备份目录、30 个受管文件哈希不变、文件恢复后哈希不变；
恢复 `BtUnityAgent.cs` 后再跑预检 → rc=0，证明拒绝确由该类型缺失引起（不是包或别的依赖坏了）。

### 实验五：资源引用依赖（12 条断言，摘要里含收尾 2 条共 14 条）

| 构造 | 退出码 | 拒绝输出 | 目标改动 |
|---|---|---|---|
| 移走 `Monster.controller` | 3 | `REFUSE[asset] Assets/Archer/Monster.controller` | 0 个受管文件 |
| 移走 `9CG_Archer.fbx` | 3 | `REFUSE[asset] Assets/Archer/9CG_Archer.fbx`（同时 `REFUSE[dependency] model-archer`） | 0 个受管文件 |

同样断言：未建备份、30 个受管文件零改动、恢复后哈希不变；全部资源恢复后预检重新 rc=0。

### 断言总览

```
实验                     通过  失败  结论
EXP-1 repeat-install     26    0    PASS
EXP-2 rollback           18    0    PASS
EXP-3 refuse-missing     15    0    PASS
EXP-4 assembly-missing   13    0    PASS
EXP-5 asset-missing      14    0    PASS
（基线 2 条在实验之外；收尾 2 条按脚本计入最后一个实验）
总断言: PASS=88 FAIL=0
OVERALL PASS
```

本次在原 63 条基础上新增 25 条（EXP-4 13 + EXP-5 12）。原 63 条全部仍在且通过；
收尾 2 条的归属从 EXP-3 移到了 EXP-5，所以日志里 EXP-3 由 17 变成 15、总数由 63 变成 88。

复跑（默认内置合成工程，报告会标「内置最小工程（合成，非真实项目）」）：

```bash
python3 scripts/verify_install.py        # Windows: python scripts\verify_install.py
```

要在真实工程上复跑，显式指定环境变量（目标缺失时先跑 `bootstrap_target.py`）：

```bash
MIGRATE_SOURCE=/tmp/archer-unity MIGRATE_TARGET=/tmp/migrate-b \
  python3 scripts/verify_install.py
```

真实工程模式保持原语义：目标不存在 / 不在迁移后基线时 FATAL 退出 1，不会悄悄改用合成工程。

### 本次实测没有覆盖到的（剩余风险）

1. **回滚范围只到受管文件**：场景、控制器、材质等目标侧资产不在回滚范围；
   安装器只保证写入清单里的 30 个文件可回滚。
2. **回滚是整文件覆盖，不是字段级回滚**：安装后对同一文件的其它修改会被一起覆盖。
3. **依赖检查是存在性/文本级**：payload 比对 sha256，assembly 只做类型名文本匹配
   （不校验签名、可见性、基类），asset 只查路径存在（不校验 GUID/子资源 ID 能否解析）；
   能挡住"文件没了 / 类型没了"，挡不住"文件在但引用解析错"，后者仍要靠构建 + 运行日志。
4. **数值基线不一致**：包内伤害 10、源工程当前 1。这是刻意保留交付快照的结果，
   不是漏同步——但也说明"包与源当前磁盘值"需要单独核对（四个基线之一）。
5. **测试环境噪声**：无头播放器帧率低，日志时间戳受环境影响；本次断言用的是伤害值
   与出现次数，不依赖时序，但它不能替代真机帧率下的验证。
6. **目标工程是重建的**：原 `/tmp/migrate-b` 缺失，场景与构建脚本取自重建时快照。

## 判读方法

| 现象 | 说明 |
|---|---|
| 树加载成功、选敌成功、无 hit | 运行能力（技能数据）缺失，不是资源问题 |
| 日志出现 "skip <skillId>" | 缺技能配置 |
| 完全不动、连 select 都没有 | 缺行为执行层（脚本/节点实现） |
| 安装成功，进游戏报 Missing script / 类型解析失败 | assembly 依赖：目标源码里缺行为树/技能类型定义 |
| 模型在但材质丢失、动画不播、控制器引用为空 | asset 依赖：场景/控制器引用的资源不在目标 |

## 证据

- `evidence/migration_missing_dep.log`：漏技能 JSON 时的复现
- `evidence/migration_fixed.log`：补齐后的完整技能循环
- `evidence/install_rollback.log`：重复安装 / 回滚 / 依赖分类拒绝全量实测（88 条断言，真实工程，2026-12-07）
- `evidence/install_depclasses.log`：同一次运行的依赖分类专项证据（EXP-4 脚本程序集 / EXP-5 资源引用）
- `fixtures/minimal-project/` + `fixtures/verify-harness/`：内置**合成**最小工程与验收骨架；
  同样能跑 88 条，但报告明确标注"合成，非真实项目"，不写 `evidence/`
- `scripts/verify_install.py`：上述五项实验的可复跑驱动（`.sh` / `.bat` 为平台包装）
- `scripts/install_monster.py`：预检、备份、幂等安装与回滚
- `install/manifest.json`：安装器用的哈希与依赖清单
