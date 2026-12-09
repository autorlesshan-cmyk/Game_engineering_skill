# BD 节点测试骨架（模板）

> 未随包提供可编译的节点级测试：节点继承 BD 的 `Task`，在 Unity 里加载需要真实的 `BehaviorTree` 组件与 `SharedVariable` 绑定。
> 直接在仓库外写出这段代码只能"看起来像测试"。所以这里给模板 + 判定标准，实测后把结果写回 `docs/verification-checklist.md` 的 V7。

## 最小冒烟模式

一个节点一条，只验证"契约里写的那件事"：

```csharp
using System.Collections;
using NUnit.Framework;
using UnityEngine;
using UnityEngine.TestTools;
using BehaviorDesigner.Runtime;
using DSH.AI.BD;

public class SelectTargetByThreatTests
{
    private GameObject _go;
    private ThreatTable _table;

    [SetUp]
    public void SetUp()
    {
        _go = new GameObject("monster");
        _table = _go.AddComponent<ThreatTable>();
        _table.decayPerSecond = 0f;
        _go.AddComponent<BehaviorTree>();          // 需要 BD 运行时
    }

    [TearDown]
    public void TearDown() => Object.DestroyImmediate(_go);

    [UnityTest]
    public IEnumerator PicksHighestThreat()
    {
        var a = MakeTarget("a", threat: 10);
        var b = MakeTarget("b", threat: 50);

        var task = new SelectTargetByThreat
        {
            currentTarget = new SharedGameObject(),
        };

        // 注意：在真实工程里应通过 BehaviorTree 挂载执行，
        // 直接 new Task 只能验证纯逻辑分支，不能验证调度。
        var status = task.OnUpdate();

        Assert.AreEqual(TaskStatus.Success, status);
        Assert.AreEqual(b, task.currentTarget.Value);
        yield return null;
    }

    private GameObject MakeTarget(string name, float threat) { /* 建目标并写入仇恨表 */ return null; }
}
```

## 判定标准

| 节点类别 | 必须验证 |
|---|---|
| 选择/锁定类 | 首次选中、切换、目标失效后解除 |
| 战斗类 | 命中/未命中、重复触发、中断后残留 |
| 状态类 | 进入、持续、退出、复用后复位 |
| 调试类 | 不影响运行结果（只画线） |

## 写回规则

- 跑通 → 在节点契约表把证据改成 `测试用例 <类名.方法名>`；
- 跑不通 → 保留 `desk-check`，追加"实测修正"列，不要删原结论；
- 只在 Unity 里跑过才算，`OnUpdate()` 直接调用不算调度验证（这一点写进结论里）。
