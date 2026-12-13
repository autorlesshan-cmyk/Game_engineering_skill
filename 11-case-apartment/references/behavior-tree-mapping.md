# 与行为树包（behavior-skill-v2）的对应关系

## 1. 复用清单

| 行为树包里的东西 | 案例怎么用 | 是否复制 |
|---|---|---|
| `runtime/`（BtTypes / BtJson / BtNodes / BtBuilder / BtReactive / BtBlackboard / SkillTypes / SkillRuntime + `Net/`） | **整目录符号链接**进 Unity 工程 `Assets/Vendor/BehaviorRuntime`，编译成案例工程的一部分；案例代码 `using DSH.BT;` 直接用 `BtRunner / SkillBook / SkillParser` | 否（链接，零改动） |
| `skills/skill_a.json`（快斩 A，冷却 3.0s、前摇 1.05s、判定 0.15s、收招 0.5s） | 单文件符号链接进 `Assets/Case/Resources/Skills/skill_a.json`；8 只怪共用这一本技能簿 | 否（链接，零改动） |
| 上游"8 怪同屏 30s"测试的驱动方式 | 只借用**思路**：树 JSON → `BtRunner` 每帧 Tick → 宿主实现 `IBtAgent`。案例重写宿主（见 §3），因为上游宿主依赖 NavMeshAgent，无 NavMesh 时退化成直线移动会穿墙 | 不复制代码 |
| `unity/BtUnityAgent.cs`、`BtRunnerBehaviour.cs` | **未使用**。它们要求 `NavMeshAgent` + Animator + prefab；案例是 batchmode 无渲染、无美术资源、要真穿门洞，故另写宿主 | 否 |

## 2. 树（案例新增）

`unity/Resources/Trees/apartment_hunt.json`：

```
ReactiveSelector
├─ Guard
│  ├─ SelectTarget                     （条件：看得见/听得见目标，或还在追最后已知位置）
│  └─ Sequence
│     ├─ MoveToTarget stopDistance=1.0 （走 NavGrid 路径；到 1m 内返回 Success）
│     └─ Selector
│        ├─ CastBestSkill [skill_a]    （冷却中返回 Failure）
│        └─ Wait 0.4s                  （冷却期占位，避免整个分支失败）
└─ Sequence
   ├─ ReturnToSpawn 0.8m
   └─ Patrol 0.6m                      （在出生房间的 2 个巡逻点之间来回）
```

设计要点：

- 用 `ReactiveSelector`：高优先级"追击"分支每帧重评，目标一丢立刻复位、回退到"回出生点 → 巡逻"；
- `Guard` 的条件 `SelectTarget` 每帧执行：宿主在"视野/听觉/追击超时"三个规则下返回目标或 null；
- 冷却期用 `Selector[CastBestSkill, Wait]`：`CastBestSkill` 全部技能冷却时返回 Failure，`Wait(0.4)` 让分支保持 Running，**不会**把追到一半的怪物踢回巡逻（上游 `CastSkill` 单技能节点直接 Failure，会触发这个坑）；
- `Patrol` 节点按上游约定"永远 Running"，由适配层实现 `PatrolStep()` 推进巡逻点。

## 3. 宿主适配：案例实现了什么

`unity/case_scripts/ApartmentAgent.cs` 实现上游定义的全部可选接口（只实现接口，不改运行时）：

| 上游接口 | 案例实现 |
|---|---|
| `IBtAgent`（存活/目标/选敌/移动/施法/命中/硬直/死亡/巡逻/回出生点/日志） | 目标=玩家替身；选敌=视野(14m+LOS)或听觉(5m)，追最后已知位置，丢失 6s / 追击超时 20s 放弃并 2s 内不再选敌；移动=白盒网格 A* + 解析碰撞钳制（**不是 NavMesh、不是直线穿墙**） |
| `ISkillHost`（技能阶段/事件回调） | `hitbox` 事件做真实命中判定（半径 2.0m、前向偏移 1.0m），记录施放/命中/未命中事件；`playAnim/vfx` 在无渲染环境记录但不出图 |
| `ISkillStateSource`（冷却查询） | 转发 `SkillBook`，供 `CastBestSkill` 区分"没配技能"与"冷却中" |
| `ISkillMotionHost`（技能位移） | 实现；`skill_a` 不带 move 事件，当前未触发 |

与上游 Unity 适配层（`BtUnityAgent`）的差异：

| 项 | 上游 BtUnityAgent | 案例 ApartmentAgent |
|---|---|---|
| 移动 | `NavMeshAgent`；无 NavMesh 时回退 transform 直线（会穿墙，见上游 `evidence/unity_swarm.log` 的 8 条 "Failed to create agent"） | 白盒几何可行走网格 + A*；每帧解析碰撞钳制，独立穿墙校验 |
| 场景 | 需要 prefab / Animator / 动画剪辑 | 无渲染、无美术，纯几何 + 数值 |
| 多人 / Net | 未用 | 未用（`Net/` 编译进工程但不引用） |
| 目标 | 写死的 Dummy | 按路线移动的玩家替身（走门洞，不传送） |
| 计数 | Cast/Hit/AnimDefer/AnimSwitch | Cast/Hit/Miss/Stuck/Path/Door/Room/State 秒数 |

## 4. 可复现证据

- 播放器日志（`evidence/player-run.log`）里每只怪都有
  `[CASE] agent M1 spawn=(4048,4481)mm skills=1 tree=Resources:Trees/apartment_hunt`，
  对应上游 `BtRunnerBehaviour` 的 `tree loaded from Resources` / `skills loaded from Resources` 约定；
- 行为事件写进 `output/tracks.json`（`cast_start / hit / miss / state / detect / lose_target`），
  时间轴图直接消费这些事件；
- 运行结束后 `metrics.json → agents[*].state_seconds` 给出每只怪在 巡逻/追击/搜索/施法/回出生点 各状态停留的秒数。

## 5. 如实说明的边界

- 单目标（1 个玩家替身），没有多目标仇恨表、没有死亡/复活/硬直的实际效果（`Die/EnterStun` 是空实现，上游技能里也没有控制效果）；
- 没有 Animator，因此上游的 `animEnd` 延迟切回、动画对齐等能力在本案例**未被验证**（那是上游 8 怪测试的范围）；
- `Net/` 多人层编译进工程但未参与本案例。
