# 从本运行时映射到 Behavior Designer

本仓库的树是 JSON 文本；BD 的树是编辑器序列化资产。方法通用，映射如下。

| 本运行时 | Behavior Designer | 注意 |
|---|---|---|
| `Sequence` | Sequence | 中断语义不同：BD 由 AbortType 决定，本运行时在父节点失败时整体 Reset |
| `Selector` | Selector / PrioritySelector | BD 有优先级变体，本运行时目前只有基础版 |
| `Parallel` | Parallel / ParallelSelector / ParallelComplete | 本运行时是"全部成功才成功"，BD 有多种策略 |
| `Inverter` | Inverter | 一致 |
| `Repeater` | Repeater | BD 有 `repeatForever` / `endOnFailure`，本运行时只有次数 |
| `Wait` | Wait | BD 的 Wait 可随机区间 |
| `SelectTarget` | 无（BD 不自带战斗语义） | 需要自己写 Task，见 `references/bd-nodes/` |
| `IsTargetValid` / `HitBox` / `EnterStun` / `Die` | 无 | 同上 |
| `IBtAgent` 接口 | 自定义 Task 直接拿 Owner/GameObject | 适配层职责不同 |

## 结论

**方法可迁移，资产不可迁移。** 在本仓库里验证过的"契约 + 数据链 + 验收矩阵"可以直接套到 BD 项目；但树要重搭，运行时要换成 BD 的 Task 实现。

这也是本仓库把 BD 降为附录的原因：BD 的资产格式无法自动生成，而方法本身与引擎无关。
