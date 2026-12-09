# 契约验证计划（为什么改为人工清单）

## 结论

**45 条 BD 内置节点契约无法在本次自动化中完成实测。** 原因是"行为树资产只能由编辑器序列化产生"，而程序化建树的 5 条路径全部失败（见下表）。

## 尝试记录

| # | 方案 | 结果 |
|---|---|---|
| 1 | 批量模式 `EditorApplication.isPlaying = true` | `EditorApplication.update` 在 batchmode 不推进 |
| 2 | 运行时 `new BehaviorSource()` + `RootTask` + `EnableBehavior()` | `BehaviorManager.PushTask` NRE（缺 NodeData/索引） |
| 3 | `ExternalBehavior.Init()` 后 `BehaviorSource.Save()` | `Init()` 直接 NRE（实例尚未成为资产） |
| 4 | 先 `CreateAsset` 再加载再 `Init()` | `Init()` 抛 `ArgumentNullException` |
| 5 | 用编辑器 API `GraphDesigner.AddNode()` + `Save()` | `AddNode` 成功、`Save()` NRE；改用 `BehaviorSource.Save()` 不报错但 `HasSerialized=false`（未真正写入） |

`GraphDesigner.AddNode(BehaviorSource, Type, Vector2)` 是唯一可用的入口，但它依赖编辑器图状态，脱离窗口无法完成序列化。

## 因此：人工清单

45 条内置节点按"能不能离线判"分三类：

| 类别 | 条数 | 处理 |
|---|---|---|
| 纯语义可判（Inverter / ReturnSuccess / ReturnFailure / Log / Wait / RandomProbability 等） | 约 10 | 保持 desk-check，标注"文档级" |
| 需要真实树才能判（Sequence / Selector / Parallel 系列 / PrioritySelector / UtilitySelector / Interrupt / Repeater / Until* / ConditionalEvaluator） | 约 15 | **必须人工在编辑器搭最小树验证** |
| Unity API 包装（22 条） | 22 | 语义由 API 决定，标注"API 文档级"，不逐条跑 |

## 人工验证的最小模板

每个待验节点只需一棵三节点树：

```
Sequence (或被测节点)
├── Log "start"
└── Wait 1s
```

观察：进入/退出日志、中断后的清理、重入时计时是否重置。记录到 `references/bd-nodes/*.md` 的"实测修正"列。

## 这件事的价值

把"我没能自动化"写清楚，比给一份假装通过的契约表有用——面试时被问"你怎么验的"，你能说清楚哪部分是读出来的、哪部分是跑出来的、哪部分还没验。
