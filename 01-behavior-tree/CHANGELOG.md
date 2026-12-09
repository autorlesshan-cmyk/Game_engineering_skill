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
