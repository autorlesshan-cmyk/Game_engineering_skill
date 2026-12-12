---
name: monster-behavior-design
description: Design, review, generate and verify monster AI behavior trees. Trees are plain JSON and run on a bundled zero-dependency runtime, so no commercial plugin is required. Use when the user describes monster AI, aggro, target selection, patrol, chase, skills, buffs, wants a runnable tree, or says "the tree is built but the behavior is wrong". Also use for node contracts and acceptance matrices. Do NOT use for: art assets (use natural-language-game-art), packaging a monster for another project (use monster-complete-migration), or tuning unrelated gameplay numbers.
compatibility: 无外部依赖。运行时只依赖 .NET/Mono 标准库，Unity 2022.3 或任何 .NET 环境均可；不需要 Behavior Designer。Behavior Designer 的映射见 docs/bd-mapping.md（附录，非地基）。
metadata:
  version: "2.12.0"
  status: "runtime self-tests green (213/213, 8 suites); engine-agnostic multiplayer sync layer (server-authoritative + client prediction/rollback + deterministic 30Hz sim) verified by 6 scenarios/86 assertions; Unity skill editor compiles (0 error) and its JSON is proven equivalent to hand-written JSON; Unity multi-skill + 8-monster 30s + animEnd e2e verified"
---

# 怪物行为与行为树设计

把自然语言需求变成可检查的行为设计、节点契约和验收矩阵；在获得明确授权时，再落实为可运行的行为树资源。

本 skill 不绑定任何一家公司的节点库，也不绑定任何商业插件。它教的是**方法**：如何建立节点契约、如何审查生产者到消费者的数据链、如何用可重复的用例验收。

树本身是可执行资产：JSON 文本 + 自带最小运行时（`runtime/`）。因此"需求 → 树 → 跑起来"可以全自动，并且每一步都能自测。

---

## 0. 模式门禁（先读这一节）

本 skill 有两种模式，**默认是设计模式**。

| 模式 | 触发 | 允许 | 禁止 |
|---|---|---|---|
| **设计模式**（默认） | 讨论、要方案、要审查、说"先给思路"、"看看这个设计行不行" | 输出状态表、契约、数据链、验收矩阵、缺口说明 | 写任何文件、生成资源、修改工程、安装工具 |
| **制作模式** | 用户明确说"做出来 / 生成 / 绑定 / 落地 / 改工程" | 生成行为树资源、绑定、运行验收 | 越权写入、跨工程同步、强制结束进程、改动未授权目录 |

规则：

1. **没有本次对话中的显式制作指令，一律按设计模式执行。**
2. 模式只能由用户升级，AI 不得自行从设计切到制作。
3. 制作模式下也只写最小范围：目标资源目录、`Assets/Editor/` 下的生成器、以及输出报告。其余路径只读。
4. 不确定是否越权时，停下来问，不要先做再解释。

---

## 1. 澄清需求（两种模式都做）

从用户描述中分离三类信息：

- **明确要求**：用户说了的（触发距离、目标规则、阶段数量）。
- **可采用默认值**：行业惯例，使用时标注"默认"。
- **会改变玩法的歧义**：只问这一类。

典型歧义（必须问清，不能替用户决定）：

- "每 5 秒攻击"是每 5 秒**尝试**，还是从上次**命中**后计时？
- "锁定目标"是锁定后不再切换，还是仅降低切换概率？
- "满值"是多少？谁触发？多人同时满值怎么裁决？
- 目标死亡 / 不可选 / 断线时，锁定是否解除？

**只读设计**可以直接在回复中给出；**制作任务**才落文件。

---

## 2. 查证节点（建立本次契约）

节点能力来自目标工程，不来自记忆。Behavior Designer 1.6.6 自带约 540 个 Task，其中绝大多数是 Unity API 封装，语义直观；真正需要契约的是**控制流节点 + 条件节点 + 战斗相关动作**。

对本次要用的每个关键节点，记录五字段：

| 节点类型/用途 | 输入与前置 | 写入/副作用 | 返回与更新 | 退出/中断清理 | 证据 |
|---|---|---|---|---|---|
| 真实类型名 | 字段、依赖组件 | 写了哪个目标槽/黑板键 | Success/Failure/Running 的含义与时机 | 完成、中断、重入、死亡时的清理 | 文档链接 / 实测用例 |

规则：

- **证据只认两类**：官方文档 + 可重复的实测用例。Behavior Designer 是商业资产，**不得摘录其源码或引用行号**。
- 同名不等于同义。两个工程都叫 `Sequence`，但中断策略可能不同；同名不等于可以直接照搬。
- 读不到源码不阻碍设计，但不能虚构语义；未知项写成"待确认"，并给出验证方法。
- **契约表填齐不等于语义已验证**。没跑过的，写"未执行"。

---

## 3. 设计行为闭环（核心步骤）

先用状态表描述主链，再谈节点组合：

```
起始状态 → 条件 → 目标从哪来 → 动作与判定 → 成功/失败/中断后去哪
```

必须逐段核对**生产者 → 消费者**：

```
感知事件 → 目标数据 → 候选选择 → 当前目标槽 → 距离判断 → 移动/技能请求 → 命中与退出
```

每一环都要回答：**下一个消费者读的，是不是上一个生产者写的那份数据？**

高频断链（不一定出现在每个项目，但都要查）：

- 候选列表有人写，当前目标槽没人写（"能感知，但永远站着"）。
- 当前目标槽有两个（例如 `Target` 与 `HatredTarget`），首次选择和切换走不同写入路径（"首次正常，换目标后行为不对"）。
- 长期 Running 的节点阻塞了后续条件重评估（"CD 好了也不出招"）。
- 技能冷却写了两份账（黑板一份、技能系统一份），两边对不上。多技能用 `CastBestSkill` + `SkillBook`，只留一份。
- 中断后旧状态没清理（"第二次生成才出问题"）。

设计输出必须包含：

1. 状态表（含首次进入、持续、失效、退出）；
2. 目标槽的写入/切换/清理三条路径；
3. 多人场景下的裁决规则（同值、反超、锁定后变化）；服务端权威/客户端预测的落地见 `docs/multiplayer.md`；
4. 明确列出的未知项与验证方法。

---

## 4. 制作与绑定（仅制作模式）

前置：已获得明确授权。（不再需要 Behavior Designer——树是 JSON，运行时在 `runtime/`。）

1. **查重**：目标树文件是否已存在；冲突时按 `create / update / skip` 处理，**默认 skip**。
2. **生成**：把需求写成树 JSON（格式见 `runtime/README.md`）；涉及技能的，同时写 `skills/<id>.json`（阶段 + 事件 + 可取消点 + 可选 `cooldown` 秒数；绑定长动画时用可选 `animEnd`（0~1）声明只使用剪辑的哪一段）。多技能优先用 `CastBestSkill`：`skills` 按优先级排序，节点自动跳过冷却中的技能；冷却由 `SkillBook` 记账（从施放结束起算，打断也计一次），不要用黑板手搓计时。先写临时文件 → 校验（`BtBuilder.Build` / `SkillParser.Parse` 能解析）→ 原子替换。
   - 需要可视化编辑技能表时，用 `editor/` 里的 Unity 技能编辑器（`Tools → DSH → 技能编辑器`）：
     保存的 `skills/<id>.json` 与手写 JSON **完全等价**（同一份内容除格式空白外逐 token 一致；
     手写文件载入→不改动→保存保持幂等）；保存前强制校验，运行时用 `SkillBook.AddJson` 做一致性提示。
     安装与限制见 `editor/README.md`，证据 `evidence/unity_skill_editor_compile.log` / `evidence/equivalence_test.log`。
3. **跑通**：用 `tests/BtSelfTest.cs` 的方式跑一遍最小断言；节点行为不对就改树，不要改运行时来迁就树。
4. **多人**：行为树**只跑权威侧**（服务端）。需要多人同步时，用 `runtime/Net/` 的服务端权威层 + 客户端预测层：客户端只发移动/施放/受击确认意图，伤害/冷却/命中/死亡由服务端裁决，客户端本地表现并回滚。固定 30Hz、整数状态、可复现状态哈希；传输层通过 `ITransport` 可插拔（内存实现已测；Unity 适配只留接口，未实现）。范围限制见 `docs/multiplayer.md` 的「未做清单」——这是玩法验证级同步，不是商用网络架构。
5. **打断**：需要"条件一变就切"的地方用 `Guard` / `ReactiveSelector`，不要靠普通 `Selector` 等子节点自己结束。
6. **黑板**：节点间要传状态（阶段、计数）用 `SetBlackboard` / `CheckBlackboard` / `$key` 引用，不要靠全局变量；冷却不要自己记，交给 `SkillBook`。
7. **不猜**：未知节点类型必须报错（`BtBuilder` 已强制）；不要新增"看起来能用"的节点类型而不写测试。

---

## 5. 验收（按层，逐条给证据）

验收矩阵见 `references/acceptance-matrix.md`。核心原则：

- **分层记录**：结构/类型 → 资源加载 → 画布 → 运行时行为 → 玩家可感知结果。上层通过不能代替下层。
- **只认实际执行**：没跑过的写"未执行"；没有对象的写"不适用"并说明理由。
- **聚合报告不等于逐条证据**：工具的 `passed` 只代表工具检查通过，不代表游戏里行为正确。
- 每条用例必须可重复：起始条件、操作、预期可观察结果、实际结果。
- **多人同步验收**：用 `tests/MultiplayerSelfTest.cs` 的六场景（同时命中/冷却越权/丢包乱序/打断/确定性/重连）逐条跑断言；状态以服务端哈希为准，不以客户端画面为准。

---

## 6. 交付格式

统一使用 `assets/verification-report.md` 模板，四段：结论 / 变更清单 / 逐层证据表 / 待验证项与回滚方式。

事实、推演、历史案例、待验证项**分开写**，不要混在一段里。

---

## 7. 边界与已知限制

- 本 skill 不含任何公司内部节点研究，也不含第三方资产源码。
- 树的编辑仍以 JSON 为准（没有行为树编辑器 UI）；但**技能表**已提供 Unity 可视化编辑器
  （`editor/`，v2.11 起），不再需要作者手写技能 JSON。编辑器需要 Unity 2022.3+，
  且只支持运行时 schema 内的字段；手写 JSON 仍是完全等价的一等路径。
- 官方文档没写的运行时细节，需要实测；本 skill 不会替你下结论。
- 跨工程迁移、美术资源制作不在本 skill 范围，见 `docs/skill-routing.md`。
- **多人同步**（v2.12 起）：提供的是引擎无关的玩法验证级同步层（服务端权威 + 预测回滚 + 确定性仿真）。
  **未做**：Unity Netcode/Mirror 适配、延迟补偿、服务端反作弊、带宽优化、远端插值、真实网络环境实测；
  重连只是按出生点重建满血实体 + 全量快照。不要把它当成可直接上线的网络架构，详见 `docs/multiplayer.md`。

---

## 参考入口

- `references/node-contract.md`：契约字段、证据规则、常见反例。
- `references/producer-consumer.md`：数据链审查方法。
- `references/acceptance-matrix.md`：按需求生成验收项。
- `references/recon.md`：在陌生工程里建立节点知识的方法。
- `runtime/README.md`：树 JSON 格式与节点清单。
- `editor/README.md`：Unity 技能编辑器（安装、功能、等价性测试与限制）。
- `docs/multiplayer.md`：多人同步的设计、消息格式、权威/预测/回滚边界、**未做清单**（v2.12）。
- `docs/animation-alignment.md`：判定帧如何从动画数据算出来（真实资产验证过）。
- `docs/silent-failures.md`：三个不报错的坑（动画状态名、NavMesh、假 null）。
- `docs/bd-mapping.md`：若目标项目用 Behavior Designer，怎么把方法映射过去。
- `references/canvas-layout.md`：布局原则（数值见工具常量）。
- `evidence/unity_animend.log`：animEnd 实测（切回时 Combo 归一化 0.395/0.400）。
- `evidence/unity_swarm.log`：8 怪同屏 × 30s（帧时间、施放/命中、NaN/堆叠检查）。
- `evidence/unity_skill_editor_compile.log`：技能编辑器 Unity 2022.3 batchmode 编译 0 error。
- `evidence/equivalence_test.log`：编辑器产物 ↔ 手写 JSON 等价 / 幂等 / 运行时加载的 44 条断言。
- `evidence/multiplayer_selftest.log`：多人同步六场景 86 条断言（200+ 行原始输出）。
- `evidence/multiplayer_determinism.log` / `evidence/multiplayer_chaos.log`：同输入两遍哈希一致、4 客户端 30s、丢包乱序收敛。
- `verification/README.md`：上述两组 E2E 的 Unity 脚手架与复现命令（可选，不属于运行时）。
- `assets/verification-report.md`：交付模板。
- `assets/recipe.example.json`：制作单示例。
- `docs/skill-routing.md`：与本套件其他 skill 的分工。
- `docs/verification-checklist.md`：本包哪些结论已验证、哪些待人工验证。
