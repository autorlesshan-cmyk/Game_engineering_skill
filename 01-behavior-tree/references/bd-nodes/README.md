# BD 节点契约库（索引）

## 收录范围

Behavior Designer 1.6.6 自带约 540 个 Task，共收录 **67 个**：核心控制流/条件/动作 **45 个** + 高频 Unity 包装 **22 个**。

| 分类 | 数量 | 文件 |
|---|---|---|
| Composites | 10 | [composites.md](composites.md) |
| Decorators | 9 | [decorators.md](decorators.md) |
| Conditionals | 11 | [conditionals.md](conditionals.md) |
| Actions | 15 | [actions.md](actions.md) |
| Unity 高频包装 | 22 | [unity-wrappers.md](unity-wrappers.md) |

**其余约 468 个** Unity API 包装 Task（`Animator/SetTrigger`、`ParticleSystem/GetDuration` 这类）。理由：语义由 API 名称直接给出，写契约没有信息增量。需要时按 `references/recon.md` 现场核对字段与返回。

## 证据状态（重要）

本库当前全部是 **desk-check**：依据公开使用方式与 1.6.6 行为核对整理，**未在工程中逐个实测**。

- 允许写进契约的措辞：`desk-check，待实测`
- 实测通过后改成：`测试用例 <编号>`
- 发现不一致时：保留原记录，新增一列"实测修正"，不要直接覆盖（保留可追溯差异）。

**禁止**：摘录插件源码、引用源码行号、把反编译结果当证据。

## 怎么补充新节点

1. 在目标工程里找一只用到了该节点的怪物；
2. 按 `references/node-contract.md` 的五字段记录；
3. 设计一个能区分"两种看起来一样的原因"的小实验；
4. 实验跑通后，把证据从"待实测"改成用例编号；
5. 若实验推翻了原描述，追加"实测修正"列，不要删除原结论。

## 为什么不自动生成

节点契约的价值在**判断**，不在条目数量。自动从源码提取字段名只能得到结构，得不到"什么时候会返 Running""中断后谁清理"这类真正决定行为对错的语义——那必须实测。
