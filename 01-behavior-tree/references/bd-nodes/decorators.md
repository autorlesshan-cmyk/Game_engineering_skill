# 装饰节点契约（Behavior Designer 1.6.6）

> 证据状态：**desk-check**，未逐个实测。实测后请把证据改成测试用例编号。
> 不摘录插件源码，不引用行号。

| 节点 | 输入 / 前置 | 写入 / 副作用 | 返回与更新 | 退出 / 中断清理 | 证据 |
|---|---|---|---|---|---|
| **Inverter** | 单个子节点 | 无 | 子节点 Success → Failure；Failure → Success；Running → Running | 子节点中断时按子节点自身规则清理 | desk-check，待实测 |
| **ReturnSuccess** | 单个子节点 | 无 | 无论子节点返回什么，都返回 Success（Running 仍为 Running） | 子节点 Running 时仍中断子节点 | desk-check，待实测 |
| **ReturnFailure** | 单个子节点 | 无 | 无论子节点返回什么，都返回 Failure | 同上 | desk-check，待实测 |
| **Repeater** | 子节点 + `repeatForever` / `endOnFailure` | 重复计数 | 按次数重复执行子节点；`repeatForever` 时持续重复；`endOnFailure` 时子节点失败即结束并返回 Failure | 次数用尽或失败后停止；中断时清理当前子节点 | desk-check，待实测 |
| **UntilSuccess** | 单个子节点 | 无 | 反复执行子节点直到 Success；期间返回 Running | 中断时停止重复 | desk-check，待实测 |
| **UntilFailure** | 单个子节点 | 无 | 反复执行子节点直到 Failure | 同上 | desk-check，待实测 |
| **Interrupt** | 单个子节点 + 中断条件 | 无 | 条件满足时中断子节点并返回其当前状态 | 中断后子节点需复位；这是"残留状态"的常见来源 | desk-check，待实测 |
| **ConditionalEvaluator** | 子节点 + 条件任务 + `reevaluate` | 无 | `reevaluate` 为真时每 Tick 重新评估条件；条件不满足则不执行子节点 | 条件从不满足变为满足时是否重新进入，需实测 | desk-check，待实测 |
| **TaskGuard** | 子节点 + `maxTaskAccessCount` / `waitUntilTaskAvailable` | 访问计数 | 限制同一子节点被并行任务同时访问的次数；超出时 Running 或等待 | 计数何时归还，需实测 | desk-check，待实测 |

## 使用提示

- **ReturnSuccess 不是"结束 Running"**：它只改返回值，Running 期间依旧中断子节点。很多"看起来该结束却没结束"的问题出在这里。
- **Repeater + Abort** 的组合最容易被误用：重复中的子节点被中断后，计数是否重置要单独确认。
- **ConditionalEvaluator** 与树的 Abort Type 是两套机制，二选一比叠着用更可预测。
