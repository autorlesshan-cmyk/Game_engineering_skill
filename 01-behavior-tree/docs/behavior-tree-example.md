# 示例树：五个节点说明什么

> 这是**设计说明**，不是可导入的资产。行为树资产需在 Unity 里按此搭建（见 `appendix/bd-sample/README.md`）。

## 需求

一只近战怪：15 米感知，未满仇恨追当前最高威胁目标，满值后锁定该目标直到其失效；进入 2 米后攻击。

## 树结构

```
Selector
├── Sequence  [死亡守卫]
│   ├── IsAlive（BD 自带条件或项目条件）
│   └── OnDeath                  ← 自定义
└── Selector
    ├── Sequence  [战斗]
    │   ├── IsTargetValid        ← 自定义
    │   ├── SelectTargetByThreat ← 自定义
    │   ├── LockTarget           ← 自定义
    │   └── Sequence [攻击]
    │       ├── MoveToTarget（BD 自带）
    │       ├── CastSkill        ← 自定义
    │       └── HitBox           ← 自定义
    └── Patrol（BD 自带）
```

## 每个节点为什么在这里

| 节点 | 解决什么 | 如果不加会怎样 |
|---|---|---|
| `OnDeath` | 停树、禁碰撞、通知死亡 | 尸体继续追人、重复触发死亡奖励 |
| `IsTargetValid` | 目标死亡/消失时提前失败 | 攻击空引用，或对着尸体打 |
| `SelectTargetByThreat` | 把仇恨表转成"当前目标槽" | 有仇恨但没目标，站着不动 |
| `LockTarget` | 满值后不再横跳 | 两个目标来回切换，攻击永远打不完 |
| `CastSkill` / `HitBox` | 施法与判定分离 | 判定时机和动画对不上 |

## 三条必须画出来的数据链

1. **仇恨**：受击 → `ThreatTable.Add` → `SelectTargetByThreat` 读最高值 → 写 `currentTarget`。
2. **目标有效性**：`IsTargetValid` 读 `currentTarget` → 失效则失败 → 上层回落到巡逻。
3. **锁定**：`LockTarget` 写 `isLocked` → 选敌读 `isLocked` 决定是否保持。

任何一条断了，表现都是"树能跑，但行为不对"。

## 验收（对应 docs/verification-checklist.md）

- V2：玩家进入 15 米 → 追；进入 2 米 → 攻击命中。
- V3：判定前侧移 → 不命中。
- V4：第二个目标仇恨反超 → 未满值时切换；满值后保持。
- V5：攻击中打断 → 再进入无残留。
