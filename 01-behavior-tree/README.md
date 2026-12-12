# monster-behavior-design

A portable, evidence-first method for designing, reviewing, **generating** and **verifying** monster AI behavior trees.

一个可移植、以证据为先的怪物 AI 行为树方法：设计、审查、**生成**、**验收**。树是纯 JSON，自带零依赖运行时，**不需要任何商业插件**。

---

## What this is / 这是什么

Most behavior-tree resources give you a framework. This one gives you **a way to decide what "correct" means**, plus a runnable tree you can generate from a requirement.

| 件 | 说明 |
|---|---|
| **方法** | 节点契约五字段、生产者→消费者数据链审查、L1–L5 分层验收 |
| **树格式** | 纯 JSON，程序可生成、可 diff、可 review |
| **运行时** | 24 个节点、零外部依赖、Monorepo 内自带，`mcs` 编译 `mono` 直接跑 |
| **测试** | 213 条自测：全部节点 + 中断传播 + 重入复用 + 非法输入 + 多技能冷却 + animEnd + 编辑器产物加载 + 多人同步 |
| **多人同步** | 引擎无关的服务端权威 + 客户端预测回滚 + 固定 30Hz 确定性仿真（玩法验证级，见 `docs/multiplayer.md`） |
| **技能编辑器** | Unity 可视化编辑技能 JSON，产物与手写 JSON 等价（batchmode 等价性测试） |
| **附录** | 如果目标项目用 Behavior Designer，`docs/bd-mapping.md` 给出映射 |

它**不是**：另一个行为树编辑器、BD 替代品、或一套开箱即用的游戏逻辑。

## Quick start / 快速开始

```bash
# macOS / Linux
python3 scripts/run_tests.py   # 期望：八套 ALL PASS，共 213 条

# Windows（PowerShell / cmd）
python scripts\run_tests.py
```

手动方式（脚本就是下面两条命令的封装；macOS / Linux 用 `python3`，Windows 用 `python`）：

```bash
MONO="$(python3 scripts/unity_env.py --mono)"       # Windows: $Mono = python scripts\unity_env.py --mono
for t in BtSelfTest SkillSelfTest ReactiveSelfTest TodoSelfTest MultiSkillSelfTest AnimEndSelfTest EditorArtifactSelfTest MultiplayerSelfTest; do
  "$MONO/mcs" -out:/tmp/$t.exe runtime/*.cs runtime/Net/*.cs tests/$t.cs && "$MONO/mono" /tmp/$t.exe
done
# Windows 的 mcs 是 mcs.bat、mono 是 mono.exe，路径分隔符用反斜杠
```

`scripts/unity_env.py` 会按 `UNITY_EDITOR_PATH` → `UNITY_HUB_EDITORS` → 平台常见安装位置探测 Unity，
找不到时以退出码 1 打印手动指定方法；不会静默选错版本。

树长这样（`trees/demo.json`）：

```json
{ "type": "Selector", "children": [
  { "type": "Sequence", "children": [
    { "type": "IsTargetValid" },
    { "type": "MoveToTarget", "args": { "stopDistance": 2.0 } },
    { "type": "CastSkill", "args": { "skill": "melee_01" } },
    { "type": "HitBox", "args": { "radius": 1.5, "damage": 10 } }
  ]},
  { "type": "Wait", "args": { "seconds": 0.5 } }
]}
```

## Skill editor / 技能编辑器（v2.11）

技能表可以继续手写 JSON，也可以在 Unity 里可视化编辑——**两种方式产出的 JSON 完全等价**：

```bash
# 1) 工程里放好 runtime/ 与 editor/（editor/*.cs → Assets/Editor/），打开 Tools → DSH → 技能编辑器
# 2) 编辑、校验（失败不允许保存）、保存 → 写回 skills/<id>.json
# 3) 等价性 / 幂等 / 运行时加载由 batchmode 测试证明：
UNITY="$(python3 scripts/unity_env.py --editor)"
"$UNITY" -batchmode -nographics -projectPath /tmp/unity-skill-editor \
  -executeMethod DSH.SkillEditor.SkillEditorBatchTests.Run -logFile /tmp/equivalence.log
```

- 功能：技能列表、ID/名称/冷却/`animClip`/`animEnd`/`cancelableFrom`、阶段（名称、开始/结束时间、时长）、
  事件（`playAnim`/`hitbox`/`vfx`/`move`/自定义）、命中半径与伤害、新建/复制/删除；
- 保存前校验：必填非空、阶段时间单调不重叠、事件时刻不越界、`animEnd ∈ [0,1]`、冷却非负——
  校验失败**拒绝保存**并高亮字段；
- 运行时一致性：每次载入/保存调用运行时 `SkillBook.AddJson` 实际加载，并逐字段提示差异；
- 编辑器代码全部 `#if UNITY_EDITOR` 且必须放 `Assets/Editor/`，不污染零依赖运行时；
- 细节与已知限制见 [`editor/README.md`](editor/README.md)，证据 `evidence/equivalence_test.log`。

## Multiplayer sync / 多人同步（v2.12）

引擎无关的权威同步层，**不依赖 Unity 网络栈**：服务端裁决（移动/施放/冷却/命中/伤害/死亡），
客户端只发意图（移动 / 施放 / 受击确认），本地立即表现、收到校正后回滚未确认事件；固定 30Hz、
状态全整数、同输入 → 同状态哈希。传输层通过 `ITransport` 可插拔（内存实现 + 丢包/乱序故障注入已测）。

```bash
python3 scripts/run_tests.py --only MultiplayerSelfTest   # 六场景 86 条断言
```

覆盖场景（`tests/MultiplayerSelfTest.cs`）：

| 场景 | 验证内容 |
|---|---|
| 同时命中 | 两客户端同 tick 打同一目标：服务端只结算 2 次、总伤害正确、无重复结算 |
| 冷却越权 | 冷却中施放 → `CastRejected(Cooldown)` → 客户端回滚预测、无伤害 |
| 乱序丢包 | 20% 丢包 + 20% 乱序 → 最终状态收敛、伤害对账、协议零错误 |
| 打断同步 | A 施放中被打断 → 两端都收到中断、冷却从打断时刻起算、该次施放 0 伤害 |
| 确定性 | 同输入跑两遍：终态哈希与整条轨迹一致；4 客户端 30 秒一次跑通并收敛 |
| 掉线重连 | 服务端移除实体并广播；重连全量快照恢复一致，可继续施放 |

**范围**：玩法验证级同步，不是商用网络架构。**未做**：Unity Netcode/Mirror 适配（只留 `ITransport` 接口与接入清单）、
延迟补偿、服务端反作弊、带宽优化（每 tick 全量快照）、远端插值、真实网络环境实测。详见 `docs/multiplayer.md`。

## Scope / 范围

| In scope | Out of scope |
|---|---|
| 设计、审查、生成、验收行为树 | 美术资源（见 `natural-language-game-art`） |
| 节点契约与数据链审查 | 跨工程打包（见 `monster-complete-migration`） |
| 最小运行时与测试、**Unity 技能编辑器**、**引擎无关的多人同步层** | 行为树编辑器 UI |
| 引擎无关的树格式 | 替代具体项目的技能/伤害系统 |
| 服务端权威 / 客户端预测 / 确定性仿真验证 | Unity Netcode 适配、延迟补偿、反作弊（见 `docs/multiplayer.md` 未做清单） |

## Requirements / 环境

- **无商业插件依赖**：运行时只用标准库
- 运行/测试：.NET/Mono（Unity 自带即可）
- Python 3.9+（仅脚本；Windows 用 `python`，macOS / Linux 用 `python3`）
- Unity 路径不写死：`python scripts/unity_env.py` 自动探测，或用 `UNITY_EDITOR_PATH` / `UNITY_HUB_EDITORS` 指定
- 技能编辑器（可选）：需要 Unity 2022.3+ 编辑器；运行时本身不需要 Unity
- Behavior Designer 仅附录映射，不是前提

## What is verified / 验证状态

| 项 | 状态 |
|---|---|
| 文档自洽（内部链接） | ✅ 0 断链 |
| 无公司内部术语 | ✅ `scripts/check_banned_terms.py` |
| 运行时自测 | ✅ **213/213**（八套：行为树/技能/打断/巡逻/多技能/animEnd/编辑器产物加载/多人同步） |
| **Unity 技能编辑器编译** | ✅ Unity 2022.3.62f3c1 batchmode，**0 error**（`evidence/unity_skill_editor_compile.log`） |
| **编辑器产物 ↔ 手写 JSON 等价** | ✅ 逐 token 等价 + 逐字节一致；44/44 断言通过（`evidence/equivalence_test.log`） |
| **编辑器产物运行时加载** | ✅ `run_tests.py` 新增 14 条断言，SkillBook 真实加载/施放/冷却全部通过 |
| **多人同步六场景** | ✅ **86/86**（`tests/MultiplayerSelfTest.cs`；服务端权威/预测回滚/乱序丢包/打断/重连） |
| **多人同步确定性** | ✅ 同输入跑两遍终态哈希与整条轨迹一致；4 客户端 30 秒一次跑通且全部收敛（`evidence/multiplayer_determinism.log`） |
| **多人同步乱序丢包** | ✅ 20% 丢包 + 20% 乱序：丢 174 / 乱 144 帧后收敛，两端哈希 = 服务端（`evidence/multiplayer_chaos.log`）|
| demo 整树 | ✅ `trees/demo.json` 跑通，日志 `cast:melee_01,hit` |
| 技能运行时 | ✅ **12/12** 自测（阶段推进、事件时刻、可取消、打断、重入） |
| 打断与黑板 | ✅ **8/8** 自测（Guard 中断复位、ReactiveSelector 抢占、黑板读写/$引用） |
| Unity 打断实跑 | ✅ 日志：`chasing` → 清目标 → 立刻 `fallback-patrol`（未等 5s） |
| **真实动画判定帧对齐** | ✅ 骨骼速度峰值定位 1.05s，实测偏差 ≤ 1 帧（`evidence/unity_anim_align.log`） |
| **完整游戏流程（构建播放器）** | ✅ 巡逻 → 选敌 → 追击 3.7m → 技能三连 → 目标死亡 → 回巡逻（`evidence/unity_full_flow.log`） |
| 巡逻 / 位移 / 可视化 | ✅ **9/9** 自测 + 播放器全链路（巡逻→选敌→冲锋 3m→命中 34→回巡逻） |
| Unity 技能链路 | ✅ 播放器日志：前摇→判定（命中25）→收招→结束 0.90s |
| 行为评测（skill 层） | ✅ 8/8（`evals/results.json`，单评判者） |
| Unity 适配层编译 | ✅ Unity 2022.3 新工程，0 error |
| **Unity 场景实跑** | ✅ 播放器：追击 4m、命中 3 次、hp 100→0（日志 `[BT] select/hit`）|
| **多怪同屏 30s** | ✅ 8 怪环 + 中心目标；56 次施放 / 48 次命中；0 异常/0 NaN/0 堆叠（`evidence/unity_swarm.log`）|
| **animEnd 动画覆盖** | ✅ `animEnd=0.4` 时切回 Idle 的 Combo 归一化 0.395（目标 0.400，±0.05 内）|

运行时是纯逻辑（213 条自测），Unity 适配层（`unity/`）已在真实播放器里跑通追击→命中、多技能冷却、8 怪同屏 30s 与 animEnd 动画覆盖。技能 JSON 可以在 Unity 里用 `editor/` 的技能编辑器可视化编辑，产物与手写 JSON 完全等价。

多人同步层同样是纯逻辑：服务端/客户端/传输都在进程内跑，86 条断言 + 确定性探针钉住六场景；**不是 Unity 网络实测**，范围与未做清单见 `docs/multiplayer.md`。

## Evidence policy / 证据规则

- 允许：官方文档、自己写的可重复测试用例
- 禁止：摘录或引用 Behavior Designer 源码（商业资产）
- 未知保持"待确认"，读一遍不算验证

## License / 许可

- 代码与运行时：**MIT**（`LICENSE`）
- 文档与契约：**CC BY 4.0**（`LICENSE-docs`）

Behavior Designer 不在本仓库内，受其自身许可约束。

## Repository layout / 目录

```
SKILL.md                 入口：双模式、证据规则、流程
runtime/                 树 JSON 格式 + 节点 + 构建器 + 驱动
trees/                   示例树
runtime/Net/             多人同步层（零依赖：协议/服务端权威/客户端预测/确定性仿真）
tests/                   213 条自测（mcs/mono，无需 Unity；含编辑器产物加载/多人同步）
editor/                  Unity 技能编辑器（可选，仅编辑器程序集；见 editor/README.md）
references/              节点契约方法、数据链审查、验收矩阵
docs/                    分工、缺口分析、证据映射、BD 映射、验证清单、多人同步（multiplayer.md）
appendix/bd-sample/      Behavior Designer 版示例（历史，仅对照）
scripts/                 校验、评测台账、术语扫描、清单生成
evals/                   8 条 skill 行为评测
assets/                  交付模板、制作单示例
cases/                   抽象后的反例库
```

## Next / 下一步

- 多人同步若要进真实项目：先写 Unity `ITransport` 适配（Netcode/Mirror），再做延迟补偿与带宽优化，见 `docs/multiplayer.md`；
- `Patrol`（巡逻）与仇恨可视化尚未内置，见 `runtime/README.md` 的"未内置"说明；
- 技能多阶段（前摇/判定/收招）目前是一次 `CastSkill`，需要时再扩展。
