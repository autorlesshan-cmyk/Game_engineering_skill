# 缺口分析：BD 已有什么、缺什么

> 规则（D2）：一个自定义节点必须同时满足两条证据才立项——**① BD 没有；② 项目必需**。
> 本表是立项依据，不是承诺清单。标"待确认"的项，要等目标工程勘察后再定。

## 一、BD 1.6.6 的覆盖情况

- **原语极全**：约 490 个 Unity API 包装（动画、物理、Transform、AudioSource、NavMeshAgent 等）。
- **控制流齐全**：Sequence / Selector / Parallel / Priority / Utility / Random + 装饰器。
- **事件与引用**：SendEvent / HasReceivedEvent / BehaviorTreeReference / Start·Stop·Restart。
- **没有战斗系统**：没有仇恨、威胁、锁定、命中判定、受击、Buff、死亡处理。这些必须由项目自己实现。

## 二、缺口映射

| 能力 | BD 现有 | 缺口 | 自定义节点候选 | 必要性 | 状态 |
|---|---|---|---|---|---|
| 感知：距离 | 有（Unity 包装 + 距离比较） | 无 | — | — | 不需要 |
| 感知：视野锥 | 无直接节点 | 角度 + 遮挡 | `IsInViewCone` | 潜行/巡逻型 AI 常用 | 待确认 |
| 感知：视线遮挡 | 无 | Raycast 组合 | `HasLineOfSight` | 同上 | 待确认 |
| 感知：受击感知 | 无 | 事件 + 记录攻击者 | `OnDamaged` | 战斗 AI 必需 | 立项 |
| 目标：选敌 | 无 | 候选集 + 排序 | `SelectTargetByThreat` | 战斗 AI 基石 | 立项 |
| 目标：仇恨/威胁表 | 无 | 数据 + 衰减 | `ThreatTable`（SharedVariable 组件） | 同上 | 立项 |
| 目标：锁定/解除 | 无 | 锁定身份 + 解除条件 | `LockTarget` / `IsTargetLocked` | 多目标需求必需 | 立项 |
| 目标：有效性校验 | 无 | 死亡/不可选/离线 | `IsTargetValid` | 断链高发点 | 立项 |
| 移动：巡逻 | 有（Patrol 动作） | 无 | — | — | 不需要 |
| 移动：追击 | 有（Navigate/Seek 组合） | 无 | — | — | 不需要 |
| 移动：脱战返回 | 无 | 脱战计时 + 回出生点 | `ReturnToSpawn` | 开放场景必需 | 立项 |
| 移动：寻路失败处理 | 无 | 失败重试/放弃 | `OnPathFailed` | 待工程确认 | 待确认 |
| 战斗：技能释放 | 无 | 阶段推进 + 事件 | `CastSkill` | 战斗 AI 必需 | 立项 |
| 战斗：命中判定 | 无 | 形状 + 时机 | `HitBox` | 同上 | 立项 |
| 战斗：伤害结算 | 无 | 调用项目伤害接口 | `ApplyDamage` | 依赖项目接口 | 待确认 |
| 战斗：受击硬直 | 无 | 状态 + 打断 | `EnterHitStun` | 同上 | 立项 |
| 战斗：死亡处理 | 无 | 停止树 + 播放死亡 | `OnDeath` | 同上 | 立项 |
| 状态：Buff 管理 | 无 | 增删查 + 计时 | `BuffController` | 依项目而定 | 待确认 |
| 状态：技能冷却 | 部分（无专门节点） | 冷却记录 | `SkillCooldown` | 常见需求 | 立项 |
| 召唤/生成 | 有（Instantiate 包装） | 无 | — | — | 不需要 |
| 调试：仇恨可视化 | 无 | Gizmo | `ThreatDebugDraw` | 排错效率 | 立项 |

## 三、立项清单（第一版）

按上表"立项"项，第一版做 **10 个节点**：

1. `SelectTargetByThreat`
2. `ThreatTable`（共享数据，不是 Task）
3. `LockTarget`
4. `IsTargetValid`
5. `CastSkill`
6. `HitBox`
7. `EnterHitStun`
8. `OnDeath`
9. `ReturnToSpawn`
10. `ThreatDebugDraw`

外加 2 个待确认后可能追加：`IsInViewCone`、`HasLineOfSight`。

**数量结论**：实际落地约 **10–12 个**，远少于早期估的 17–26——因为 BD 的原语覆盖了大量移动/生成/事件能力，真实缺口集中在战斗与目标管理。

## 四、不做的节点（避免重复造轮子）

> 已实现节点的测试证据：见 [custom-node-evidence.md](custom-node-evidence.md)。


> 每个关键缺口"为什么 BD 做不到"，见 [gap-rationale.md](gap-rationale.md)。


移动、寻路、动画参数设置、物体实例化、音频播放——BD 已有，且语义直观。**重复实现只会增加维护负担**。
