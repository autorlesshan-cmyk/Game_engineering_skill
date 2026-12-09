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
| **测试** | 113 条自测：全部节点 + 中断传播 + 重入复用 + 非法输入 + 多技能冷却 + animEnd |
| **附录** | 如果目标项目用 Behavior Designer，`docs/bd-mapping.md` 给出映射 |

它**不是**：另一个行为树编辑器、BD 替代品、或一套开箱即用的游戏逻辑。

## Quick start / 快速开始

```bash
# macOS / Linux
python3 scripts/run_tests.py   # 期望：六套 ALL PASS，共 113 条

# Windows（PowerShell / cmd）
python scripts\run_tests.py
```

手动方式（脚本就是下面两条命令的封装；macOS / Linux 用 `python3`，Windows 用 `python`）：

```bash
MONO="$(python3 scripts/unity_env.py --mono)"       # Windows: $Mono = python scripts\unity_env.py --mono
for t in BtSelfTest SkillSelfTest ReactiveSelfTest TodoSelfTest MultiSkillSelfTest AnimEndSelfTest; do
  "$MONO/mcs" -out:/tmp/$t.exe runtime/*.cs tests/$t.cs && "$MONO/mono" /tmp/$t.exe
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

## Scope / 范围

| In scope | Out of scope |
|---|---|
| 设计、审查、生成、验收行为树 | 美术资源（见 `natural-language-game-art`） |
| 节点契约与数据链审查 | 跨工程打包（见 `monster-complete-migration`） |
| 最小运行时与测试 | 行为树编辑器 UI |
| 引擎无关的树格式 | 替代具体项目的技能/伤害系统 |

## Requirements / 环境

- **无商业插件依赖**：运行时只用标准库
- 运行/测试：.NET/Mono（Unity 自带即可）
- Python 3.9+（仅脚本；Windows 用 `python`，macOS / Linux 用 `python3`）
- Unity 路径不写死：`python scripts/unity_env.py` 自动探测，或用 `UNITY_EDITOR_PATH` / `UNITY_HUB_EDITORS` 指定
- Behavior Designer 仅附录映射，不是前提

## What is verified / 验证状态

| 项 | 状态 |
|---|---|
| 文档自洽（内部链接） | ✅ 0 断链 |
| 无公司内部术语 | ✅ `scripts/check_banned_terms.py` |
| 运行时自测 | ✅ **113/113**（六套：行为树/技能/打断/巡逻/多技能/animEnd） |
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

运行时是纯逻辑（113 条自测），Unity 适配层（`unity/`）已在真实播放器里跑通追击→命中、多技能冷却、8 怪同屏 30s 与 animEnd 动画覆盖。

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
tests/                   113 条自测（mcs/mono，无需 Unity）
references/              节点契约方法、数据链审查、验收矩阵
docs/                    分工、缺口分析、证据映射、BD 映射、验证清单
appendix/bd-sample/      Behavior Designer 版示例（历史，仅对照）
scripts/                 校验、评测台账、术语扫描、清单生成
evals/                   8 条 skill 行为评测
assets/                  交付模板、制作单示例
cases/                   抽象后的反例库
```

## Next / 下一步

- `Patrol`（巡逻）与仇恨可视化尚未内置，见 `runtime/README.md` 的"未内置"说明；
- 技能多阶段（前摇/判定/收招）目前是一次 `CastSkill`，需要时再扩展。
