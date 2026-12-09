# 动作节点契约（Behavior Designer 1.6.6）

> 证据状态：**desk-check**，未逐个实测。不摘录源码，不引用行号。
> 说明：BD 另有约 490 个 Unity API 包装动作（SetTrigger、GetDuration 之类），语义直观，本表不收录——需要时按 `references/recon.md` 现场核对字段即可。

| 节点 | 输入 / 前置 | 写入 / 副作用 | 返回与更新 | 退出 / 中断清理 | 证据 |
|---|---|---|---|---|---|
| **Wait** | 时长、可选随机范围 | 计时器 | 计时未到 Running，到时 Success | 中断时计时器是否重置需实测 | desk-check，待实测 |
| **Idle** | 无 | 无 | 永远 Running | 中断即结束 | desk-check，待实测 |
| **Log** | 文本、`logError`、`logTime` | 输出日志 | 写日志后 Success | 无 | desk-check，待实测 |
| **SendEvent** | 目标 GameObject、事件名、组号、最多 3 个参数 | 向目标树发事件 | 发送后 Success | 无 | desk-check，待实测 |
| **PerformInterruption** | 被中断的任务列表、`interruptSuccess` | 中断指定任务 | 按 `interruptSuccess` 返回 Success 或 Failure | 被中断任务的状态由各自规则清理 | desk-check，待实测 |
| **StartBehaviorTree** | 目标、组号、`synchronizeVariables` | 启动另一棵树 | 默认返回 Success；`synchronizeVariables` 为真时可能等待并返回 Running | 目标树的生命周期不由本节点管理 | desk-check，待实测 |
| **StopBehaviorTree** | 目标、组号、暂停或禁用 | 停止/暂停目标树 | 执行后 Success | 目标树内节点是否收到中断需实测 | desk-check，待实测 |
| **RestartBehaviorTree** | 目标、组号 | 重启目标树 | 执行后 Success | 目标树状态被重置 | desk-check，待实测 |
| **BehaviorTreeReference** | 外部行为资产引用 | 执行引用的子树 | 返回子树的结果 | 子树中断按子树规则 | desk-check，待实测 |
| **InvokeMethod** | 目标、组件名、方法名、最多 3 参数 | 反射调用 | 调用成功 Success，找不到方法 Failure | 无 | desk-check，待实测 |
| **GetFieldValue / GetPropertyValue** | 目标、组件名、字段/属性名 | 写入输出变量 | 读取成功 Success，失败 Failure | 无 | desk-check，待实测 |
| **SetFieldValue / SetPropertyValue** | 目标、组件名、字段/属性名、值 | 修改目标组件字段 | 写入成功 Success，失败 Failure | 无回滚 | desk-check，待实测 |

## 反射类节点的注意点

- 组件名、字段名是**字符串**，改名或重构后不会编译报错，只会在运行时 Failure。
- 失败时**不会回滚已写入的值**；批量写字段前先备份。
- 性能上每次调用都有反射开销，热路径不要逐帧调用。
