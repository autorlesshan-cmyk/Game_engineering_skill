# 示例工程（骨架）

这里是一个 **Unity 2022.3 + Behavior Designer 1.6.6** 的最小示例骨架，用来演示"契约 → 节点 → 测试"的链路。

## 前置

- Unity 2022.3 LTS
- Behavior Designer 1.6.6（**需自备商业许可**，仓库不分发）

## 目录

```
Assets/AI/Core/          Contracts.cs（目标/受击/硬直/施法接口）、ThreatTable.cs（仇恨数据）
Assets/AI/CustomTasks/   BD 自定义节点（10 个）
Assets/Tests/PlayMode/   ThreatTable 的数据层测试（不依赖 BD）
```

## 装配步骤

1. 新建 2022.3 工程，导入 Behavior Designer。
2. 把 `Assets/` 整个拷进去。
3. **程序集说明**：Behavior Designer 1.6.6 **没有 asmdef**，所以自定义节点不带 asmdef，直接编进 `Assembly-CSharp`。
   - 已在 Unity 2022.3.62f3c1 + BD 1.6.6 实测编译通过（0 error），见 `docs/verification-checklist.md`。
   - 若你的工程整体使用 asmdef，需要给 `Assets/AI/CustomTasks` 加一个引用 BD 程序集的 asmdef。
   - **注意**：BD 的 `BehaviorDesigner.Runtime.dll` 在 `.meta` 里 **Editor 平台默认禁用**。带着 asmdef 时 asmdef 引不到它（实测 69 个编译错误）；这是本包不带 asmdef 的原因。
4. 给测试替身挂 `FakeTarget` 或在项目里实现 `ITargetable`。
5. 打开 Test Runner → PlayMode → 跑 `ThreatTableTests`（3 条，数据层）。
6. 跑节点逻辑冒烟（不需要场景）：
   ```bash
   Unity -batchmode -quit -projectPath <工程> -executeMethod NodeSmoke.Run -logFile -
   ```
   日志里出现 `NODETEST ... PASS` 即通过；本包在 2022.3.62f3c1 上实测 5/5。

## 还缺什么（本骨架不包含）

| 缺口 | 为什么不做 | 怎么补 |
|---|---|---|
| 示例场景与怪物 Prefab | 场景依赖具体资源，不适合跨项目分发 | 新建空场景，放一个胶囊体 + NavMeshAgent + BehaviorTree + ThreatTable |
| 行为树资产（.asset） | BD 的树是二进制/ScriptableObject，需在编辑器里搭 | 按 `docs/behavior-tree-example.md` 的描述手动搭 5 个节点 |
| 技能系统实现 | 本项目没有技能编辑器（P3 才做） | 实现 `ISkillCaster` 即可复用 `CastSkill` |
| 伤害/硬直实现 | 属于项目战斗系统 | 实现 `IHittable` / `IStunnable` |

## 注意

- 这些节点**只补 BD 缺的能力**，移动/寻路/动画请直接用 BD 自带节点（见 `docs/gap-analysis.md`）。
- 自定义节点没有任何 `FindObjectOfType` 之类的全局查找，全部通过宿主组件获取，便于测试与复用。
