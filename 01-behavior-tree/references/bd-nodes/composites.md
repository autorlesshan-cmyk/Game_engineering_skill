# 组合节点契约（Behavior Designer 1.6.6）

> 证据状态说明：本页为 **desk-check**——依据公开使用方式与 1.6.6 的行为核对整理，**未在工程中逐个实测**。
> 每条在实测前只能作为"设计假设"，实测后请把证据改成测试用例编号。
> 不摘录插件源码，不引用行号（见 SKILL.md 证据规则）。

| 节点 | 输入 / 前置 | 写入 / 副作用 | 返回与更新 | 退出 / 中断清理 | 证据 |
|---|---|---|---|---|---|
| **Sequence** | 子节点列表（顺序执行） | 无（由子节点各自写） | 依次执行；某子节点 Failure → 立即 Failure；全部 Success → Success；子节点 Running → Running | Abort 触发时中断当前子节点；已完成的子节点不重跑（下一 Tick 从当前子节点继续） | desk-check，待实测 |
| **Selector** | 子节点列表（按优先级） | 无 | 依次尝试；某子节点 Success → 立即 Success；全部 Failure → Failure；Running → Running | 高优先级子节点返回 Success 后，低优先级不再执行；Abort 时中断当前 | desk-check，待实测 |
| **PrioritySelector** | 子节点列表 + 优先级 | 无 | 按优先级顺序，低优先级先"探针"再执行高优先级（用于打断低优先级） | 低优先级分支可能被中途打断，注意 Running 清理 | desk-check，待实测 |
| **UtilitySelector** | 子节点 + 效用评分 | 无 | 每 Tick 重新评分，选最高分执行；Running 时可能改选 | 切换分支时旧分支被中断，需清理 | desk-check，待实测 |
| **SelectorEvaluator** | 子节点列表 | 无 | 每 Tick 重新评估子节点条件（用于条件变化后的重选） | 条件变化导致分支切换时，旧分支中断 | desk-check，待实测 |
| **RandomSelector** | 子节点 + 可选 seed | 随机数状态 | 随机顺序尝试，首个 Success → Success | seed 固定时顺序可复现（调试用） | desk-check，待实测 |
| **RandomSequence** | 子节点 + 可选 seed | 随机数状态 | 随机顺序执行，任一 Failure → Failure | 同上 | desk-check，待实测 |
| **Parallel** | 子节点列表 | 子节点并行写各自的槽 | 所有子节点都 Success → Success；任一 Failure → Failure；有 Running → Running | 一个分支失败时其他分支是否被中断需实测确认 | desk-check，待实测 |
| **ParallelSelector** | 子节点列表 | 同上 | 并行执行，**任一** Success → Success；全部 Failure → Failure | 首个成功后的其余分支是否停止需实测 | desk-check，待实测 |
| **ParallelComplete** | 子节点列表 | 同上 | **任一**子节点完成即返回其结果（Success 或 Failure） | 其余分支的清理需实测 | desk-check，待实测 |

## 选型提示

- 需要"按顺序做完"→ Sequence；需要"满足一个就够"→ Selector。
- 需要"条件变化能立刻打断"→ 配 Abort Type 或 SelectorEvaluator，不要只靠 Sequence。
- 并行节点的清理行为是"树对但行为不对"的高发点，**选之前先确认中断语义**。
