# 条件节点契约（Behavior Designer 1.6.6）

> 证据状态：**desk-check**，未逐个实测。不摘录源码，不引用行号。

| 节点 | 输入 / 前置 | 写入 / 副作用 | 返回与更新 | 退出 / 中断清理 | 证据 |
|---|---|---|---|---|---|
| **HasEnteredCollision** | 目标 tag、Collider | 写入 `collidedGameObject` | 发生过进入碰撞 → Success，否则 Failure（事件型条件，**不是持续状态**） | 事件消费后是否复位需实测 | desk-check，待实测 |
| **HasExitedCollision** | 同上 | 写入 `collidedGameObject` | 发生过退出碰撞 → Success | 同上 | desk-check，待实测 |
| **HasEnteredTrigger** | 目标 tag、Trigger | 写入 `otherGameObject` | 发生过进入触发 → Success | 同上 | desk-check，待实测 |
| **HasExitedTrigger** | 同上 | 写入 `otherGameObject` | 发生过退出触发 → Success | 同上 | desk-check，待实测 |
| **HasEnteredCollision2D / HasExitedCollision2D** | 2D 版本 | 同上 | 同上 | 同上 | desk-check，待实测 |
| **HasEnteredTrigger2D / HasExitedTrigger2D** | 2D 版本 | 同上 | 同上 | 同上 | desk-check，待实测 |
| **RandomProbability** | 概率、可选 seed | 随机数状态 | 按概率返回 Success / Failure | seed 固定时可复现 | desk-check，待实测 |
| **HasReceivedEvent** | 事件名、最多 3 个存储变量 | 写入参数变量 | 收到事件 → Success，否则 Failure | 事件是否只消费一次需实测 | desk-check，待实测 |
| **CompareFieldValue** | 目标、组件名、字段名、比较值 | 无 | 相等 → Success，否则 Failure | 无 | desk-check，待实测 |
| **ComparePropertyValue** | 目标、组件名、属性名、比较值 | 无 | 同上 | 无 | desk-check，待实测 |

## 事件型条件的陷阱

碰撞/触发/事件这几类条件**报告的是"发生过"，不是"正在发生"**。

- 用它做"进入范围就攻击"时，要确认事件是否被消费、多久复位；
- 用它做持续状态判断（"当前是否在范围内"）时，应该用距离比较而不是进入事件；
- 这是"追到一半突然不动""命中判定时有时无"的常见根因。
