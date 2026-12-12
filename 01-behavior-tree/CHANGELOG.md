## 2.12.0 — 多人同步：服务端权威 + 客户端预测回滚 + 确定性仿真

> 补上此前明确标注「没做」的最后一项：多人同步。
> 目标不是「看起来能联机」，而是**引擎无关的权威同步层 + 确定性仿真测试**：
> 不依赖 Unity 网络栈，但保留 Unity 适配接口。范围是**玩法验证级**，不是商用网络架构。

- 新增 `runtime/Net/`（五套文件，零外部依赖、无 `UnityEngine` 引用）：
  - `ITransport.cs`：`Send(destination, bytes)` / `Poll()` 传输接口；进程内 `InMemoryTransportBus`
    （可靠有序基线，端点 id：客户端 0..N-1、服务端 -1）；`TransportFaults` 故障注入
    （丢包率/乱序率/延迟范围，固定种子可复现）；`DeterministicRng`（xorshift64*，不用 `System.Random`）。
  - `NetMessages.cs`：14 种消息（`ClientIntent` / `CastRequest` / `CastAccepted` / `CastRejected`
    / `DamageEvent` / `StateSnapshot` / `Ack` / `JoinRequest` / `JoinAccepted` / `PlayerJoined`
    / `PlayerLeft` / `StunEvent` / `CastInterrupted` / `HitConfirm`）的自写二进制编解码
    （magic + 协议版本 + 类型 + 小端 body；截断/越界/未知类型/尾随字节一律抛 `NetProtocolException`）；
    全量快照；规范化（实体按 id、冷却按技能 id 序数）与 **FNV-1a 64 状态哈希**。
  - `AuthoritativeServer.cs`：固定 30Hz tick 权威仿真。技能 JSON 经 `SkillParser` 换算成整数 tick
    （阶段时长/命中时刻取 `hitbox` 事件，缺省按「判定在阶段 60%」回落，冷却从施放结束/打断起算，
    射程=半径+前向偏移、命中半径=半径）；按 `Dead→Stunned→Busy→UnknownSkill→Cooldown→InvalidTarget→Range`
    顺序校验；移动/命中/伤害/死亡/硬直全部服务端裁决；每 tick 广播事件 + 未确认伤害重传 + 全量快照 + Ack；
    服务端身份取传输层 `packet.Source`，不信任消息自称的 ClientId。
  - `ClientPredictor.cs`：本地立即表现（移动 + 施放 + 显示层伤害覆盖），未确认事件队列；
    收到快照后权威覆盖 → 丢弃被覆盖预测 → 用 `LastProcessedSeq` 之后未确认输入**回滚重放**；
    收到 `CastRejected`/`CastInterrupted` 撤销预测并回滚显示（`CastRollbackCount`）；
    伤害/死亡/硬直结果永远以服务端事件与快照为准；远端实体不预测不插值。
  - `DeterminismTest.cs`：`DeterministicBench`（内存总线 + 服务端 + N 客户端）与 `DeterminismProbe`
    （脚本化输入 + 种子，同输入两遍比终态哈希与整条轨迹；4 客户端 30 秒；乱序丢包收敛）。
  - 确定性手段：状态无浮点（位置整数毫米、时间整数 tick）、仿真/广播顺序固定、哈希前排序规范化、
    自己的 RNG、不读 wall clock。
- 新增 `tests/MultiplayerSelfTest.cs` **86 条断言**，逐场景钉住：
  1. **两客户端同时打同一目标**：服务端只结算 2 次、总伤害 50；再各打一次累计 100 → 目标死亡；
     四段伤害各 25、每个施放者恰好两次（无双倍结算）；客户端预测在权威确认前可见；
  2. **冷却越权**：冷却中施放 → 服务端 `CastRejected(Cooldown)` → 客户端回滚预测、零伤害、
     显示血量回权威值；本地门禁也拦下普通冷请求；冷却后重试成功；
  3. **乱序/丢包**：20% 丢包 + 20% 乱序（丢 174 / 乱 144 帧）→ 90 tick flush 后两端哈希=服务端、
     伤害总量对账一致、未确认伤害清零、协议零错误、逐实体一致；
  4. **打断同步**：A 施放 `net_heavy`（51 tick、命中 30 tick）第 6 tick 被硬直打断 → 两端都收到
     `CastInterrupted`、冷却从打断时刻起算（6+90=96）、该次施放 0 伤害、A 回滚预测、冷却中重试被拒；
  5. **确定性**：同输入跑两遍终态哈希与整条哈希轨迹一致（`2c5da52a9296e8a4`）；换种子哈希不同；
     4 客户端 × 30 秒（900 tick）一次跑通：4 端哈希都等于服务端、69 次接受施放 / 43 伤害事件 / 955 总伤害；
  6. **掉线重连**：服务端移除实体并广播 `PlayerLeft`；重连 `JoinAccepted` 全量快照 → 客户端哈希=服务端、
     满血回出生点、在线客户端收到 `PlayerJoined`、重连后可继续施放且仍收敛。
  另有协议编解码/异常 17 条、技能规格换算 4 条。
- `scripts/run_tests.py`：`runtime/` 改为递归收集（含 `runtime/Net/`），新增第八套
  `MultiplayerSelfTest 86`，**七套 127 条 → 八套 213 条**；原 127 条保持全绿。
- 新增 `scripts/NetProbe.cs`：生成证据日志的探针（不参与 `run_tests` 编译）。
- 文档：新增 `docs/multiplayer.md`（设计、**消息字段表**、服务端权威边界、预测/回滚算法、
  传输层与 Unity 适配骨架、确定性定义、六场景验收、**明确未做清单**、已知限制）；
  `README.md` / `runtime/README.md` 更新到八套 213 条并新增多人同步章节；`SKILL.md` 制作/验收/边界/参考入口更新。
- 证据：`evidence/multiplayer_selftest.log`（86 PASS）、`evidence/multiplayer_determinism.log`
  （同输入两遍轨迹一致、4 客户端 30s、换种子不同）、`evidence/multiplayer_chaos.log`（丢包乱序收敛）。
- **明确未做**（写进 `docs/multiplayer.md` 未做清单）：Unity Netcode/Mirror/Photon 真实适配（只留 `ITransport`
  接口与接入清单）、延迟补偿、服务端反作弊、带宽优化（每 tick 全量快照）、远端插值、多目标 AoE、物理/寻路同步、
  匹配/大厅/鉴权/持久化、真实网络环境实测；重连是「按出生点重建满血实体 + 全量快照」，不做存档恢复。
- 已知限制：全量快照带宽随实体数线性增长；八方向移动斜向快 √2；测试台等价 1 tick 单程延迟；远端 30Hz 快照直出；
  本套件只在 macOS + Unity 自带 Mono 实测（Windows 未跑）。

## 2.11.0 — 技能编辑器 UI 与编辑器/手写 JSON 等价性证明

> 补上此前明确标注"未做（作者仍需手写 JSON）"的技能编辑器。
> 目标不是"能改"，而是**编辑器产物与手写 JSON 完全等价，并有测试证明**。

- 新增 `editor/`（随包分发的 Unity 编辑器扩展，仅编辑器程序集）：
  - `SkillEditorWindow.cs`：列出 `skills/*.json`；编辑技能 ID、名称、`cooldown`、`animClip`、
    `animEnd`（0~1）、`cancelableFrom`；阶段列表（名称、时长、自动计算的开始/结束时间、上移/下移/删除）；
    事件（`playAnim`/`hitbox`/`vfx`/`move`/自定义；`hitbox` 暴露**命中半径 / 前向偏移 / 伤害 / 最大目标数**）；
    「新建技能 / 复制技能 / 删除技能」；「用运行时重新校验」；
  - 保存前校验：必填项非空、阶段时间单调递增且不重叠、事件 `at` 不越界、`animEnd ∈ [0,1]`、
    `cooldown ≥ 0`；**有错误拒绝保存**，字段红字高亮并列表说明；
  - 保存：写回 `skills/<id>.json`，字段顺序稳定、2 空格缩进、事件单行内联，原子写入；
  - 运行时一致性：每次载入/保存调用运行时 `SkillBook.AddJson` 实际加载，与编辑器模型逐字段比对并提示差异；
  - `SkillJson.cs`：零依赖有序 JSON 读写（不用 Newtonsoft / System.Text.Json），保留数字字面量，
    未编辑字段原样写回，未知字段原样保留；
  - 全部代码 `#if UNITY_EDITOR`，不污染 `runtime/` 零依赖。
- 新增 Unity batchmode 验收 `editor/SkillEditorBatchTests.cs` / `SkillEditorCompileProbe.cs`：
  - **编译**：Unity 2022.3.62f3c1 batchmode，`Assembly-CSharp-Editor` 7 个源文件，**0 error**；
    证据 `evidence/unity_skill_editor_compile.log`；
  - **等价**：编辑器从零生成的技能 JSON 与手写基准 `skills/editor_sword_dance.json`
    除格式空白外逐 token 等价（规范化 SHA256 一致），且**逐字节相同**；运行时 `SkillParser`
    解析两份 JSON 语义一致；
  - **幂等**：`melee_01` / `skill_a` / `skill_b` / `editor_sword_dance` 逐文件"载入 → 不改动 → 保存"
    与原文件逐 token 等价；
  - **门禁**：空 ID / animEnd 越界 / 时长为 0 / 负冷却 / 事件越界 / 零阶段 / 空名称全部拦截，
    非法模型 `SaveFile` 拒绝写盘；合法模型可保存回读；
  - **运行时**：`SkillBook` 真实加载编辑器产物、施放、触发 hitbox、冷却从施放结束起算；
    所有现有技能通过运行时一致性检查；
  - 共 **44 条断言全部 PASS**，证据 `evidence/equivalence_test.log`。
- 技能数据新增编辑器规范化产物 `skills/editor_sword_dance.json`（3 阶段、冷却 2.5s、animEnd 0.4）。
- 新增 `tests/EditorArtifactSelfTest.cs` 14 条：验证"编辑器产物可被运行时加载"——
  `run_tests.py` 由六套 113 条变为**七套 127 条**；原 113 条保持全绿。
- 文档：`README.md` 新增「用编辑器编辑技能」章节与验证状态；`editor/README.md`（安装/功能/测试/限制）；
  `SKILL.md` 制作流程补编辑器入口；`docs/verification-checklist.md` 补编辑器验收与待人工项。
- 已知限制：手动 UI 点选流程未自动化（batchmode 无 GUI，UI 只做编译验证）；数值用 FloatField 编辑，
  超 5 位小数的手写值若在 UI 里点过会按 5 位精度回写；自定义事件参数用通用 key/value 表。

## 2.10.1 — 双平台兼容修复与探测脚本

# 变更记录

## 2.10.0 — Windows / macOS 双平台测试入口

- 新增 `scripts/unity_env.py`：纯标准库探测 Unity 编辑器与 Mono（`UNITY_EDITOR_PATH` /
  `UNITY_HUB_EDITORS` → macOS / Windows / Linux 常见位置），支持 `--json` / `--editor` /
  `--mono` / `--mcs` / `--mono-exe`，找不到时退出码 1 并打印手动指定方法。
- 新增 `scripts/run_tests.py`：自动探测 mcs/mono，编译并运行六套自测，输出汇总；
  六套全部 ALL PASS 且共 113 条才返回 0。
- `README.md`、`runtime/README.md`、`verification/README.md` 的写死路径改为探测命令；
  原 `MONO="..."` 命令保留为“手动方式”，并注明 Windows 用 `mcs.bat` / `mono.exe`。

## 2.9.0 — 多怪同屏长时验证与动画覆盖

- 技能 JSON 新增可选字段 `animEnd`（0~1，默认 1.0）：声明该技能只使用绑定动画的前一段比例；
  解析时校验越界/NaN，`animEnd × clipLen` 给出动画窗口时长；
- 新增纯逻辑 `DeferredAnimSwitch`：收招的 `playAnim idle` 在 `animEnd<1` 时先挂起，
  到动画归一化进度 `animEnd`（或技能结束）才执行；技能先结束时打 `under-run` 警告；
- `BtUnityAgent`：施放时 `anim.Play(clip, 0, startNorm=0)`；切回前记录真实 `normalizedTime`，
  关键日志 `animEnd defer/switch` 不受 `logDecisions` 开关影响；新增 `CastCount` / `HitCount` /
  `AnimDeferCount` / `AnimSwitchCount` / `LastAnimSwitchNorm` 计数；
- 自测新增 `tests/AnimEndSelfTest.cs` 20 条；原 93 条保持全绿，累计 **113 条**；
- Unity 端到端（`skill_a.animEnd=0.4`，Combo 4.25s）：1.200s 的收招请求被挂起（归一化 0.282），
  1.700s 才切回 Idle，实测归一化 **0.395**（目标 0.400，容差 ±0.05）；证据 `evidence/unity_animend.log`；
- 多怪同屏验证：8 只 `9CG_Archer` 围成一圈 + 中心目标，树
  `ReactiveSelector[Guard(SelectTarget, Sequence[MoveToTarget, CastBestSkill]), Patrol]`，
  无头播放器跑 30s：56 次施放 / 48 次命中（8 次收招前施放未到判定帧），
  0 异常 / 0 NaN / 0 堆叠（两两最小距离 1.377m）；8 只怪各 6 次 animEnd 切回，进度均为 0.400；
  平均帧时间 0.21ms、最差帧 20.00ms（启动首帧），稳态最差 5.10ms；证据 `evidence/unity_swarm.log`。

## 2.8.0 — 多技能与动画时序对齐

> 2.8.0 发布条目未单列，内容见下方 2.7.0（多技能/冷却/动画相位修复）。

## 2.7.0 — 多技能与冷却

- 技能 JSON 新增可选字段 `cooldown`（秒）：从**施放结束**起算，缺省 0＝无冷却，负值解析报错；
- 新增 `SkillBook`：一本簿子管多个技能，各自记冷却与上次施放结束时刻；时钟由宿主 `Tick` 推进，保持零依赖；
  - 冷却期内 `TryCast` 返回 false；代理的 `TryCastSkill` 随之返回 false；
  - 被打断也计一次冷却（从打断时刻起算），否则"打断→立刻重放"可绕过冷却；
  - 重复 `TryCast` 不延长、不叠加冷却，正在施放时不记账；
  - 正常收招按技能真实结束时刻记账，大步长 `Tick` 不会凭空多出冷却；
- 新增节点 `CastBestSkill`（`skills` 数组）：按顺序挑第一个可用且不在冷却的技能；全部冷却/不可用返回 Failure；
- 新增可选接口 `ISkillStateSource`（`HasSkill` / `IsSkillCoolingDown` / `GetSkillCooldownRemaining`），
  节点据此区分"冷却中"与"不可用"，旧 `IBtAgent` 实现不改也能编译；
- Unity 适配层：`BtUnityAgent` 改用 `SkillBook`，支持多个技能 JSON（`skillJsonList`），冷却日志可观测；
- 自测新增 `tests/MultiSkillSelfTest.cs` 34 条；原有 59 条保持全绿，累计 93 条；
- Unity 端到端：真实 archer 场景用 `CastBestSkill` 连续施放快斩 A（3s 冷却）→ 重斩 B（无冷却），
  日志可见 A 冷却中回退 B、冷却结束后回到 A（证据 `evidence/unity_multiskill.log`）；
- 多技能各自绑定动画：技能 JSON 新增可选 `animClip`（剪辑 asset 名），命中日志同时打印
  `stateLen` / `clipLen` / `bindLen` / `animNorm` / `expectNorm` / `lenMatch` / `clipMatch`；
  A 命中校验为 4.25s 的 `Combo_Attack_02_All`、B 为 10s 的 `Idle`；
- 修复 `Animator.Play` 对已在播放的状态不重启导致的相位漂移：B 的命中归一化从
  0.100→0.370（期望 0.050）回到 0.050（8 次命中误差 0）；证据 `evidence/unity_multiskill_anim.log`，
  文档 `docs/animation-alignment.md` 新增"多技能各自绑定动画"。

## 2.6.0 — 真实资产与完整流程

- 真实动画判定帧对齐：骨骼速度峰值定位 1.05s，实测偏差 ≤ 1 帧；
- 构建播放器跑通完整流程：巡逻 → 选敌 → 追击 3.7m → 技能三连 → 目标死亡 → 回巡逻；
- 修复三个"静默失败"：`anim.Play` 状态名不存在、无 NavMesh 时 `SetDestination` 返回 false、Unity 假 null；
- 新增 `docs/animation-alignment.md`、`docs/silent-failures.md` 与两份运行日志证据。

## 2.5.0 — 判定帧对齐方法

- 用骨骼速度峰值从动画数据算出触达帧，替代估算；
- 技能 JSON 的 phase 时长改为来自实测（前摇 1.05s）；
- 记录 Animator 状态名、资源刷新、假 null 三类坑。

## 2.4.0 — 巡逻、技能位移、仇恨可视化

- 新增 `Patrol` 节点：引擎无关，适配层提供 `PatrolStep` 与路径点；
- 技能新增 `move` 事件：`ISkillMotionHost` 在指定时刻收到位移请求，打断即停；
- Unity 适配层：路径点巡逻（往返/循环）、位移插值、打断清状态；
- 仇恨可视化：`OnDrawGizmos` 画仇恨线与当前目标（可开关）；
- 选敌日志改为"仅目标变化时输出"，避免每帧刷屏；
- 自测新增 9 条；Unity 播放器跑通"巡逻→选敌→冲锋→命中→回巡逻"。

## 2.3.0 — 打断与黑板

- 新增 `Guard`（条件失效即中断并复位）与 `ReactiveSelector`（每帧重评、高优先抢占）；
- 新增黑板节点：`SetBlackboard` / `CheckBlackboard` / `AddBlackboard`，支持 `$key` 引用；
- 自测 8/8；Unity 播放器实测"目标丢失→立刻回退"，日志可证；
- 回归：行为树与技能自测全部仍通过。

## 2.2.0 — 技能运行时

- 新增技能 JSON 格式：阶段（name/duration）+ 事件（type/at/args）+ `cancelableFrom`；
- 新增 `SkillRuntime`：按时间推进、到点触发事件、命中窗口、打断、重入复位；
- `CastSkill` 节点改为驱动技能运行时（Running 直到收招）；
- Unity 适配层实现 `ISkillHost`：playAnim / vfx / hitbox 三类事件落到引擎；
- 自测：技能 12/12、行为树全套通过；
- 播放器实测：前摇→判定命中→收招→结束，0.90s。

## 2.0.0 — 通用化重写

从"某公司内部节点体系"重写为"可移植方法 + Behavior Designer 参考实现"。

**移除**
- 全部公司内部节点研究（约 190 篇），不随包分发
- 公司内部术语与项目代号
- 依赖内部工具链的生成脚本

**新增**
- 双模式门禁（设计模式默认，制作模式需显式触发）
- 节点契约方法（五字段 + 证据规则）
- 生产→消费数据链审查
- L1–L5 分层验收矩阵
- BD 核心节点契约 45 条 + 高频 Unity 包装 22 条
- 缺口分析与 10 个自定义 BD 节点
- ThreatTable 数据层与 PlayMode 测试
- 可执行脚本：制作单校验、版本握手、三模式生成、术语扫描、清单生成、评测台账
- 验证清单（区分已验证 / 待人工验证）
- 面试导览与设计决策记录

**明确未完成**
- 节点契约仍为 desk-check，未逐个实测
- 自定义节点未在 Unity 中编译验证
- 示例场景与行为树资产未提供

## 1.2.0 — 历史版本

内部开发版：节点契约、行为闭环审查、逐项报告、独立验证入口。仅存档，不对外。
