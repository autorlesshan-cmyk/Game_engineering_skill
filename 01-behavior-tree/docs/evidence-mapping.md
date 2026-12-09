# 简历主张 ↔ 仓库证据

> 用途：面试时每说一句，都能打开一个东西。**做不到的条目，要么补证据，要么从简历里撤掉。**

| 简历原句 | 仓库里对应什么 | 面试官怎么验 | 当前状态 |
|---|---|---|---|
| 怪物"想法→可玩验证"从 18–26 天压到 1 天 | 本包的方法 + `docs/behavior-tree-example.md` 的树设计 + 制作单 → 规格 → 生成链路 | 看链路是否闭环，追问每一步耗时 | ⚠️ 链路在，**耗时对照实验未做** |
| 单个怪物技能组最快 30 分钟实现 | `assets/recipe.example.json` + `scripts/apply_recipe.py`（校验→规格） | 现场跑一遍脚本，看规格产出 | ✅ 脚本可跑 |
| 5 大模块 17 个通用行为模块，配置效率 +30% | `references/bd-nodes/`（67 条契约）+ `appendix/bd-sample/Assets/AI/CustomTasks/`（10 个节点） | 翻契约深度，问某个节点的中断语义 | ⚠️ 契约是 desk-check，未实测 |
| 设计"行为树 + 美术"双 Skill 工作流 | `docs/skill-routing.md`（四份分工）+ behavior 与 art 的交接规则 | 问"什么时候该交给美术" | ✅ 文档在 |
| 建立验收机制（反例/盲测） | `references/producer-consumer.md` + `cases/index.md` + `assets/verification-report.md` | 让他看 C2 案例，问怎么区分两种原因 | ✅ 文档在 |
| 熟悉行业实际在用的行为树方案（BD） | `references/bd-nodes/` + `appendix/bd-sample/` + `docs/gap-analysis.md` | 问"BD 有没有仇恨系统" | ✅ 有明确结论 |

## 待补的两件（都需要 Unity）

1. **耗时对照实验**：同一只怪，手工流程 vs 本流程，各环节计时。N=1 就写 N=1，只证明量级差。
2. **节点实测**：把 `references/bd-nodes/` 里的 `desk-check` 逐条换成测试用例编号。

## 说话纪律

- 没做过对照实验，就说"在项目里是 18–26 天压到 1 天，公开仓库里我还没重做这个实验"。
- 节点契约没实测，就说"契约是设计假设，验证方法写在 recon.md"。
- **简历不能有仓库证不了的话**——证不了的，要么补，要么删。
