# 手动验证 V7：整树调度（约 10 分钟）

> 为什么必须手动：Behavior Designer 的行为树资产只能在编辑器界面里创建/编辑（序列化依赖其 Editor DLL 的私有 API）。
> 这一步验证的是"整棵树真的会被 BehaviorManager 跑起来"，与节点逻辑测试（`NodeSmoke`）互补。

## 前置

- Unity 2022.3 LTS
- Behavior Designer 1.6.6 已导入
- 已按 `appendix/bd-sample/README.md` 把 `Assets/AI` 拷入工程，且编译 0 error

## 步骤

### 1. 建场景

1. `File → New Scene`（Basic 或 Empty 均可），保存为 `Assets/Scenes/AISmoke.unity`。
2. 新建一个 Empty GameObject，命名 `Monster`，位置 `(0,0,0)`。
3. 给 `Monster` 添加组件：
   - `NavMeshAgent`
   - `ThreatTable`（脚本）
   - `Behavior Tree`（BD 组件）

### 2. 建目标

1. 新建 Cube，命名 `Player`，位置 `(0,0,3)`。
2. 给它添加 `FakeTarget`（脚本，在 `Assets/Tests/PlayMode/ThreatTableTests.cs` 里，或自己写一个实现 `ITargetable` 的组件）。

### 3. 触发仇恨

`ThreatTable` 需要一个入口把目标写进仇恨表。最简单的做法：新建脚本 `TouchThreat.cs` 挂在 `Monster` 上：

```csharp
using UnityEngine;
using DSH.AI;

public class TouchThreat : MonoBehaviour
{
    public GameObject target;
    public float amount = 50f;
    void Start() => GetComponent<ThreatTable>().Add(target, amount);
}
```

把 `Player` 拖到 `target` 字段。

### 4. 搭行为树

1. 选中 `Monster`，在 Inspector 里点 `Behavior Tree` 的 `Open Behavior Designer`。
2. 右键空白处 → `Add Task` → 找到 `DSH/目标` 分类下的 `Select Target By Threat`。
3. 选中该节点，在 Inspector 里把 `Current Target` 勾上新变量（名称随意，例如 `currentTarget`）。
4. 保存（Behavior Designer 窗口左上角 Save）。

### 5. 验证

1. 点 Play。
2. 打开 `Monster` 的 Behavior Tree 窗口，看 `Select Target By Threat` 节点是否变绿/执行过。
3. 在 Console 或 Inspector 里检查 `currentTarget` 是否等于 `Player`。

**通过标准**：进入 Play 后 1 秒内，`currentTarget` 被写成 `Player`。

## 记录结果

把结果写回 `docs/verification-checklist.md` 的 V7：

- 通过 → 改成 `✅ 通过（日期 / Unity 版本 / BD 版本）`
- 失败 → 保留 `❌`，写清现象与日志，不要改成"通过"

## 常见失败

| 现象 | 原因 |
|---|---|
| 节点不执行 | 行为树没 Save，或 `Behavior Tree` 组件的 `Start When Enabled` 未勾选 |
| currentTarget 为空 | `ThreatTable` 没被写入（`TouchThreat` 没挂或 target 没拖） |
| 编译报错 | `Assets/AI/CustomTasks` 下有残留 asmdef；BD 没有 asmdef，节点应编进 `Assembly-CSharp` |


## 自动化尝试记录（结论：必须手动）

试过三条路，全部失败，记录在此以便他人不再重复：

| 尝试 | 做法 | 结果 |
|---|---|---|
| 1. 批量模式进 Play | `-executeMethod` + `EditorApplication.isPlaying = true` | 日志只有 "starting"，`EditorApplication.update` 在 batchmode 不推进 |
| 2. 运行时手工构造树 | `new BehaviorSource()` + `RootTask` + `EnableBehavior()` | BD 的 `BehaviorManager.PushTask` 抛 NRE —— 手工构造的节点缺 NodeData/索引，必须由编辑器序列化产生 |
| 3. 用 `ExternalBehavior` + `BehaviorSource.Save()` 生成资产 | `Init()` 后 `Save(root, null, [])` | 仍在初始化阶段抛 NRE（内部 API 依赖编辑器上下文） |

**能确认的**：把工程构建成播放器后，BD 的 `BehaviorManager.Tick` 确实会运行（栈里可见），说明"运行时调度"本身没问题；问题只在"树资产的构造方式"。

**结论**：V7 只能在 Behavior Designer 编辑器窗口里搭一棵树，再点 Play。本页上面的步骤就是为此准备的。


## 播放器构建补充（实测观察）

用用户的场景构建 macOS 播放器后运行：场景里的 `BehaviorTree` 组件**没有**自动启动 BD 调度（日志里完全没有 BD 记录），而同一场景在编辑器里 Play 时是正常执行的。

这不是本包的节点问题，而是 BD 在最小工程里构建/启动的前提没满足（常见原因：缺 `BehaviorManager` 预置体、托管代码剥离、或启动顺序）。**上真机前请在播放器里单独验一次**，并通过 `link.xml` 或关闭 Managed Stripping 保留 BD 与自定义 Task 的反射实例化。

这一步没有在本包内解决，记录在此以免误以为"编辑器能跑就一定能打包"。


## 播放器探针结果（已定位）

在播放器里加探针读 BD 内部状态，结果：

| 观测项 | 值 |
|---|---|
| `BehaviorTree` 组件存在 / enabled / startWhenEnabled | True / True / True |
| 内嵌 BehaviorSource / RootTask / HasSerialized | True / True / True |
| `BehaviorManager.instance` / `IsPlaying` | True / True |
| **已注册的行为树数量** | **0** |

结论：场景与树数据都正常，**是 BD 没有把这个 Behavior 注册进 BehaviorManager**（`trees=0`），所以节点一次都没跑。这属于 BD 在最小工程里的启动前提问题，与本包节点无关。

下一步排查方向（留待需要上真机时）：BD 是否要求场景中存在特定的 Behavior Manager 载体、或 `Behavior.Start()` 依赖某个仅编辑器存在的初始化钩子。
