# 三个"静默失败"（都真实踩过）

这三个 bug 的共同点：**不报错、不崩，行为却是错的**。它们比崩溃更难查，因为日志一片正常。

## 1. `anim.Play(状态名)` 找不到状态时静默失败

```csharp
anim.Play("attack");   // 状态名不存在 → 什么都不发生，动画继续播上一个状态
```

**现象**：技能里配了 1.05s 前摇，命中时 `normalizedTime = 0.105`，怎么算都不对。

**真相**：控制器里的状态名是剪辑名（`Combo_Attack_02_All`），`Play("attack")` 找不到，
动画一直在播 10 秒的 Idle → `1.05 / 10 = 0.105`，数字完全吻合。

**查法**：打印 `state.length`——和预期剪辑长度不符就是播错了。

**修法**：建控制器时显式改状态名，或让技能配置用真实状态名。

## 2. 没有 NavMesh 时 `SetDestination` 失败但不报错

```csharp
if (_nav != null && _nav.isOnNavMesh)
{
    _nav.SetDestination(target);      // 没烘焙 NavMesh → 返回 false，但没人看
    return _nav.remainingDistance <= stop;   // 永远 false → 永远"在移动"
}
```

**现象**：选到目标后再也不动，日志里既没有报错也没有移动。

**修法**：把返回值纳入判断，失败就落回直线移动。

```csharp
if (_nav != null && _nav.isOnNavMesh && _nav.SetDestination(target)) { ... }
// 否则：transform.MoveTowards(...)
```

## 3. Unity 的"假 null"让 `??` 失效

```csharp
var anim = go.GetComponent<Animator>() ?? go.AddComponent<Animator>();
// GetComponent 返回的是"伪 null"，?? 不会触发 → 得到一个缺失引用 → 访问即抛异常
```

**现象**：`MissingComponentException: There is no 'Animator' attached...`，但代码看起来明明做了兜底。

**修法**：显式 `if (x == null)`。

---

## 共同的教训

**引擎里大量 API 用返回值表达失败，而不是异常。**

所以这份 skill 的验收不只查"有没有报错"，而查**"该发生的事有没有发生"**：
命中时动画进度是多少、位置变了没有、日志对得上不。

这也解释了为什么"结构校验 7/7"不够——它发现不了上面任何一个。
