# 自定义节点：实现与证据

10 个节点，全部在 Unity 2022.3.62f3c1 + Behavior Designer 1.6.6 下**编译通过**，其中 9 个在真实运行时里跑过。

| 节点 | 作用 | 证据 |
|---|---|---|
| `SelectTargetByThreat` | 按仇恨表选敌，写入目标槽 | ✅ NodeSmoke：PicksHighest / KeepsValidCurrent / ClearsInvalid |
| `IsTargetValid` | 目标有效性守卫 | ✅ NodeSmoke：ValidRejectsDead |
| `LockTarget` | 锁定/自动解除 | ✅ NodeSmoke：LockReleasesOnInvalid |
| `CastSkill` | 请求技能系统释放 | ✅ NodeSmoke：CastSkillReturnsSuccess |
| `EnterHitStun` | 进入硬直并等待结束 | ✅ NodeSmoke：EnterHitStunZeroDuration |
| `HitBox` | 球形命中判定与伤害结算 | ✅ NodeSmoke：HitBoxHitsTarget |
| `OnDeath` | 通知死亡、禁碰撞、停树 | ✅ NodeSmoke：OnDeathStopsTree |
| `ThreatTable`（组件） | 仇恨数据、衰减、最高目标 | ✅ ThreatTableTests 3/3 |
| `TargetSlot`（组件） | 无需 SharedVariable 的目标槽 | ✅ 被上述节点测试间接覆盖 |
| `ThreatDebugDraw` | 画目标与仇恨线 | ⚠️ 仅编译通过（纯调试可视化，不参与行为判定） |
| `ReturnToSpawn` | 寻路回出生点 | ⚠️ 仅编译通过（需要带 NavMesh 的场景） |

## 复跑方式

```bash
# 数据层
Unity -batchmode -projectPath <工程> -runTests -testPlatform PlayMode -testResults results.xml

# 节点逻辑（不需要场景）
Unity -batchmode -quit -projectPath <工程> -executeMethod NodeSmoke.Run -logFile -
```

日志里出现 `NODETEST <用例>: PASS` 即通过。

## 未覆盖的两个节点

- `ReturnToSpawn`：测试需要烘焙 NavMesh 的场景，属场景级验证。
- `ThreatDebugDraw`：只画线，不影响行为，编译通过即可。
