# 多人同步：服务端权威 + 客户端预测回滚 + 确定性仿真

> 版本：v2.12.0 ｜ 自测：`tests/MultiplayerSelfTest.cs` **86 条断言**（全套八套 **213 条**）
> 证据：`evidence/multiplayer_selftest.log`、`evidence/multiplayer_determinism.log`、`evidence/multiplayer_chaos.log`
> 代码：`runtime/Net/`（零外部依赖；不依赖 Unity、不依赖任何网络栈）

---

## 0. 先读这一节：这是「玩法验证级」同步，不是商用网络架构

本包补上了此前明确标注「未做」的多人同步。做的范围是：

| 做了 | 在哪 |
|---|---|
| 引擎无关的权威同步层（服务端裁决、客户端预测、回滚重放） | `runtime/Net/` |
| 固定 30Hz tick + 整数状态 + 状态哈希的确定性仿真 | `AuthoritativeServer` / `DeterminismTest` |
| 可插拔传输接口 `ITransport` + 进程内实现 + 丢包/乱序故障注入 | `ITransport.cs` |
| 六个验收场景（同时命中 / 冷却越权 / 乱序丢包 / 打断 / 确定性 / 掉线重连） | `tests/MultiplayerSelfTest.cs` |

**明确没做**（不要在项目里当作已有能力使用）：

- **Unity Netcode / Mirror / Photon 的真实适配**：只留了 `ITransport` 接口与接入说明，**没有**任何 Unity 网络组件代码，也没在 Unity 播放器里跑过；
- **延迟补偿（lag compensation）/ 命中回溯**：服务端按自己收到的时刻判定，不为高延迟玩家回溯历史位置；
- **服务端反作弊**：客户端受击确认只用于停止重传，不做校验；服务端信任传输连接身份，但**不**验证客户端上报内容的合理性（它本来也不上报结果）；没有校验和/防重放之外的防护；
- **带宽优化**：每 tick 发**全量**快照，无增量、无压缩、无兴趣管理/剔除；技能响应缓存与伤害事件都只做了简单的条数上限；
- **远端实体插值/外推**：远端玩家与 NPC 直接使用最新快照值（会有 1 tick 级的跳变）；
- **真实网络环境验证**：没有测过 RTT/抖动/真实丢包；丢包乱序是**进程内确定性模型**；
- **匹配/大厅/鉴权/服务器部署/断线持久化**：重连只是「按登记出生点重建满血实体 + 全量快照」，不做存档恢复；
- **物理/寻路/碰撞同步**：位置是服务端整数积分，不含碰撞、地形、NavMesh；
- **多目标 AoE**：技能 JSON 里的 `maxTargets` 会被解析，但 v1 一次施放只结算 `CastRequest.TargetId` 一个目标。

这些都是刻意的取舍：**固定 tick 与确定性优先于「看起来流畅」**。它适合用来验证玩法规则（伤害归属、冷却、打断、重连）在多人下是否成立，不适合直接上线。

---

## 1. 设计目标 → 实现 → 证据

| 目标 | 实现 | 证据 |
|---|---|---|
| 服务端权威 | `AuthoritativeServer`：移动积分、施放校验、冷却、命中、伤害、死亡、硬直全部由服务端裁决；客户端只能发意图 | 场景 1/2/4；`evidence/multiplayer_selftest.log` |
| 客户端预测 + 回滚 | `ClientPredictor`：本地立即表现、未确认事件队列、收到快照后权威覆盖 + 未确认输入重放、拒绝/打断时撤销预测 | 场景 1（预测可见）/ 2（拒绝回滚）/ 4（打断回滚） |
| 确定性 | 固定 30Hz、整数 tick、整数毫米、无浮点状态、排序遍历、自带 RNG；FNV-1a 64 状态哈希 | 场景 5；`evidence/multiplayer_determinism.log` |
| 可插拔传输 | `ITransport`（Send/Poll）+ `InMemoryTransportBus` + `TransportFaults` 故障注入 | 场景 3；`evidence/multiplayer_chaos.log` |
| 保留 Unity 接口 | 传输层是唯一需要引擎适配的地方；核心逻辑零依赖（`mcs` 直接编译） | 本文件 §7；`runtime/README.md` |

---

## 2. 架构

```
                 ┌──────────────── 服务端（权威） ────────────────┐
客户端 0         │  AuthoritativeServer                         │
 ClientPredictor │   Step(): 收包 → 移动 → 技能/命中 → tick++    │
   │  意图/请求   │           → 广播事件 + 全量快照 + Ack         │
   ├────────────► │                                              │
   │             │  状态：整数 tick / 整数毫米 / hp / 冷却 / 施放 │
   │◄────────────┤       / 硬直 / 死亡                          │
   │ 快照/事件/Ack└──────────────────────────────────────────────┘
   │
   ├── ITransport ── 进程内总线（可靠有序）或故障注入（丢包/乱序）
   │
客户端 1 … N（同一套 ClientPredictor）
```

分层：

| 层 | 文件 | 职责 | 依赖 |
|---|---|---|---|
| 传输 | `runtime/Net/ITransport.cs` | 字节收发、可靠有序基线、故障注入、确定性 RNG | 仅 `System.*` |
| 协议 | `runtime/Net/NetMessages.cs` | 二进制编解码、快照、规范化与状态哈希 | 仅 `System.*` |
| 权威 | `runtime/Net/AuthoritativeServer.cs` | 技能规格换算、tick 仿真、校验、广播 | 传输 + 协议 |
| 预测 | `runtime/Net/ClientPredictor.cs` | 本地预测、未确认队列、回滚重放、显示层 | 传输 + 协议 |
| 确定性 | `runtime/Net/DeterminismTest.cs` | 测试台、脚本化输入、确定性探针与证据报告 | 以上全部 |

**一个刻意的架构约定**：行为树只跑在权威侧（服务端），客户端不跑行为树（两份 AI 状态对不上）。本包**不提供**「行为树 ↔ 同步层」的胶水代码：net 自测直接用 `CastRequest` 驱动；把 `CastSkill` 节点接到服务端施放上属于接入方的职责（见 §7.2）。

---

## 3. 固定 tick 与确定性数值

- tick 率固定 **30Hz**（`NetConfig.TickRate = 30`）。不支持可变 tick；要改必须重算所有技能换算表。
- 服务端 tick 语义：`Tick` = 已完成 tick 数。`Step()` 处理第 `Tick` 个 tick 的输入与仿真，然后 `Tick++`，广播的快照标号就是新的 `Tick`。
- **状态里没有浮点数**：位置是整数毫米、时间/冷却/硬直是整数 tick、伤害是整数。
- 移动：每个 tick `pos += dir × 100mm`（3m/s），方向量化到 `-1/0/1`（八方向，斜向不归一化，所以斜走快 √2 倍——v1 简化，文档明示）。
- 技能规格从**与单机同一份技能 JSON** 换算（`NetSkillSpec.FromDefinition` → `SkillParser`）：

| 换算项 | 规则 | 例子（net_strike） |
|---|---|---|
| 阶段时长 | `floor(秒 × 30 + 0.5)`，阶段至少 1 tick | 0.4/0.2/0.3 → 12/6/9，总 27 tick |
| 命中时刻 | `hitbox` 事件的（阶段起点 + `at`）换算；没有 `hitbox` 事件时按「判定在阶段 60%」回落 | 12 tick（0.4s） |
| 冷却 | `floor(cooldown × 30 + 0.5)`，从**施放结束/被打断**时刻起算 | 2.0s → 60 tick |
| 施放/命中射程 | `radius + forwardOffset` / `radius`，整数毫米 | 2500 / 2000 mm |

> 说明：单机运行时 `SkillBook` 的冷却语义（从施放结束起算、打断也进冷却、重复施放不叠加）在服务端被原样保留；`runtime/Net` 不直接复用 `SkillBook` 的 float 时钟，而是把同一份技能数据换算成整数 tick 后独立仿真，避免浮点累计误差破坏确定性。

---

## 4. 消息与线上格式

### 4.1 帧格式

```
[magic 'D' (0x44)] [protocolVersion=1] [msgType] [body...]
```

- 全部小端；字符串 = `bool 有值` + `ushort 长度` + UTF-8。
- 解码严格：magic/版本/类型/长度不对、数据截断、尾随字节 → `NetProtocolException`，服务端记 `ProtocolErrors` 并丢弃该帧（不会崩溃）。
- 协议版本不匹配的 `JoinRequest` 会被拒绝（没有版本协商）。

### 4.2 消息表

| id | 消息 | 方向 | 字段 | 语义 / 可靠性 |
|---|---|---|---|---|
| 1 | `ClientIntent` | C→S | `ClientId, Seq, Tick, MoveX(sbyte), MoveY(sbyte)` | 每 tick 一条移动意图；丢了不重传（下一 tick 带新方向） |
| 2 | `CastRequest` | C→S | `ClientId, Seq, Tick, SkillId, TargetId` | 施放意图；**未收到 Accepted/Rejected 前每 tick 重传同一 seq** |
| 3 | `CastAccepted` | S→C | `ClientId, Seq, SkillId, StartTick, HitTick, TotalTicks, CooldownTicks` | 服务端接受施放；`HitTick` 是服务端时间轴的命中 tick |
| 4 | `CastRejected` | S→C | `ClientId, Seq, SkillId, Tick, Reason` | 拒绝原因：`UnknownSkill/Dead/NotJoined/Stunned/Busy/Cooldown/InvalidTarget/Range` |
| 5 | `DamageEvent` | S→C | `EventId, Tick, SourceEntityId, TargetEntityId, Amount, HpAfter, SkillId` | 服务端裁决的伤害；`EventId` 单调递增，客户端用 `HitConfirm` 确认 |
| 6 | `StateSnapshot` | S→C | `Tick, ServerSeq, entities[]`（见下） | **每 tick 全量**权威快照；按 `Tick` 丢弃旧快照（乱序安全） |
| 7 | `Ack` | S→C | `ClientId, Seq, ServerTick` | 服务端已处理到的客户端请求 seq；客户端据此裁剪输入历史 |
| 8 | `JoinRequest` | C→S | `ClientId, ProtocolVersion, LastSnapshotTick` | 加入/重连；`LastSnapshotTick` 仅日志用（v1 一律全量快照） |
| 9 | `JoinAccepted` | S→C | `ClientId, EntityId, Snapshot` | 加入成功 + 全量快照（重连恢复入口） |
| 10 | `PlayerJoined` | S→C | `ClientId, EntityId, Tick` | 有玩家加入（含重连） |
| 11 | `PlayerLeft` | S→C | `ClientId, EntityId, Tick` | 玩家掉线/被移除 |
| 12 | `StunEvent` | S→C | `Tick, EntityId, SourceEntityId, DurationTicks, StunUntilTick, InterruptedCast` | 服务端硬直裁决 |
| 13 | `CastInterrupted` | S→C | `Tick, EntityId, SkillId, CastStartTick, InterruptTick, CooldownEndTick` | 施放被打断；冷却从 `InterruptTick` 起算，`CooldownEndTick` 是权威结果 |
| 14 | `HitConfirm` | C→S | `ClientId, Seq, DamageEventId` | 受击确认：让服务端停止重发该伤害事件；**不参与任何权威计算** |

### 4.3 快照里的实体

| 字段 | 含义 |
|---|---|
| `EntityId / IsPlayer / ClientId` | 身份（NPC 的 `ClientId = -1`） |
| `X, Y` | 整数毫米坐标 |
| `Hp, MaxHp, Alive` | 血量与存活（死亡由服务端裁决，快照里 `Alive=false`） |
| `StunUntilTick` | 硬直结束 tick |
| `CastSkillId, CastStartTick, CastHitTick` | 当前施放（空闲为 null/0） |
| `LastProcessedSeq` | 该玩家已处理到的客户端 seq 上界；**客户端回滚重放的起点** |
| `Cooldowns[] {SkillId, EndTick}` | 每技能冷却结束 tick（规范化时按技能 id 序数排序） |

### 4.4 seq / 去重 / 重传规则

- 每个客户端一个单调递增的 `Seq` 空间，移动意图、施放请求、受击确认共用。
- 服务端按 `(ClientId, Seq)` 缓存施放响应（上限 `MaxCachedCastResponses=512`）：客户端重传同一 seq → **重发缓存结果，不重复结算**。
- 服务端对移动意图只接受 `Seq > LastProcessedSeq`（乱序到达的旧意图丢弃）。
- 快照按 `Tick` 单调；客户端只接受更新的快照。
- 伤害事件重传直到客户端 `HitConfirm`；客户端按 `EventId` 去重，重复事件也会再确认一次（上一次确认可能丢在路上）。
- 客户端本地未确认输入历史上限 `ClientHistoryLimit=240` tick；单条施放请求最多重传 `MaxCastResends=240` 次后记超时。

---

## 5. 服务端权威

### 5.1 权威边界

| 内容 | 谁决定 | 说明 |
|---|---|---|
| 移动方向 | 客户端（意图） | 服务端按整数步长积分、硬直时忽略、死亡后清零 |
| 施放/技能/目标 | 客户端（请求） | 服务端校验技能存在、状态、冷却、目标、射程后裁决 |
| 冷却 | **服务端** | 客户端只能读快照里的冷却；客户端本地门禁只是「别发明显无效的请求」 |
| 命中 | **服务端** | `HitTick` 时按命中半径判定，目标已死/超距则 miss |
| 伤害/死亡 | **服务端** | 伤害事件 + 快照 `Hp/Alive` 才是事实 |
| 硬直/打断 | **服务端** | 客户端不能直接请求硬直；服务端游戏逻辑调 `ApplyStun`（测试/适配层） |
| 客户端身份 | **传输层连接** | 服务端用 `packet.Source` 作为客户端 id，不信任消息里自称的 `ClientId` |

### 5.2 一个服务端 tick 的顺序（固定，确定性来源）

```
ProcessInbound()    // 按总线 FIFO 处理：意图 / 施放 / 受击确认 / 加入
ApplyMovement()     // 按 EntityId 升序：硬直或死亡跳过，pos += dir × 100mm
AdvanceCasts()      // 按 EntityId 升序：到 HitTick 结算命中；到总时长结束 → 进冷却
Tick++              // 时钟前进
Broadcast()         // ① 本 tick 事件（按产生顺序）② 未确认伤害重传
                    // ③ 全量快照  ④ Ack（每客户端）
```

施放响应（Accepted/Rejected）在处理请求时立即单发（早于本 tick 广播），顺序固定。

### 5.3 施放校验顺序与拒绝原因

```
Dead → Stunned → Busy(施放中) → UnknownSkill → Cooldown → InvalidTarget → Range
```

- 冷却判断：`CooldownEnd(skillId) > Tick` 才拒绝；`CooldownTicks = 0` 的技能永不进冷却表。
- 目标必须存在、存活、不是自己；距离按整数毫米平方比较（无开方，无浮点）。
- 被拒绝的请求**不改变任何权威状态**，但会推进该客户端的 `LastProcessedSeq`（它确实被处理过了）。

### 5.4 冷却与打断语义（与单机一致）

| 事件 | 冷却起算 |
|---|---|
| 正常结束 | `StartTick + TotalTicks` |
| 被硬直打断 | `InterruptTick`（打断瞬间） |
| 死亡打断 | 清空施放，**不**进冷却（人已死） |
| 重复施放/被拒绝 | 不重置、不叠加冷却 |

场景 4 就是钉住这条：A 在 `net_heavy`（51 tick，命中在 30 tick）的第 6 tick 被打断，服务端记录 `CooldownEndTick = 6 + 90 = 96`，且该次施放全场 0 伤害。

### 5.5 命中/伤害/死亡

- 命中判定时刻 = 施放开始 + `HitOffsetTicks`；此时再查一次命中半径。
- 伤害 = `min(skill.Damage, target.Hp)`，血量夹到 0；`hp <= 0` → `Alive=false`（服务端裁决死亡）。
- 一次施放最多产生**一个**伤害事件（单体目标；`maxTargets` v1 不生效）。
- 目标已死 → 后续命中直接 miss（不再产生事件、不出现负血、不重复结算）。
- 死亡：清空施放与移动方向，实体保留在快照里（`Alive=false, Hp=0`），v1 无复活。

### 5.6 快照与事件

- 每 tick 对每个已加入客户端发：本 tick 事件 → 未确认伤害重传 → 全量快照 → Ack。
- 快照实体按 `EntityId` 升序，冷却按技能 id 序数排序（支持确定性哈希，见 §8）。
- 重连/首次加入额外发 `JoinAccepted`（内含当时全量快照）。

---

## 6. 客户端预测与回滚

### 6.1 预测什么、不预测什么

| 内容 | 客户端 |
|---|---|
| 自己的移动 | **预测**：立即按输入移动；快照到达后用 `LastProcessedSeq` 重放未确认输入 |
| 自己的施放/动画/命中表现 | **预测**：`RequestCast` 本地立即进入施放，按本地 tick 预估命中时刻 |
| 伤害显示 | **预测显示**：命中时刻先扣本地显示血量（覆盖层），服务端数据覆盖后以服务端为准 |
| 冷却 | **不预测**：本地冷却读数取自最新快照；本地门禁只拦明显无效请求 |
| 远端实体位置/血量/施放 | **不预测**：直接使用快照（无插值） |
| 伤害/死亡/硬直结果 | **不预测**：只做显示层覆盖，权威结果永远来自事件/快照 |

### 6.2 客户端一个 tick 的顺序

```
_tick++ → DrainPackets() → (未加入则重发 JoinRequest) → 发 ClientIntent
       → 重传未应答的 CastRequest → 推进本地预测（命中时刻叠加显示层伤害）
```

### 6.3 收到快照时的回滚重放

```
1. 旧快照（Tick 更小）→ 丢弃
2. 权威状态覆盖本地状态
3. 丢弃已被快照覆盖的预测命中（ServerHitTick < snapshot.Tick）
4. 显示位置 = 权威位置 + 重放 seq > LastProcessedSeq 的未确认移动输入
5. 若显示位置与上一 tick 不同 → RollbackCount++/MoveCorrectionCount++（记录校正次数）
```

### 6.4 服务端拒绝 → 回滚

- `RequestCast` 先做本地预测（立即进入施放表现），并发 `CastRequest`。
- 收到 `CastRejected`：标记该次预测作废、删除对应预测伤害覆盖、`CastRollbackCount++` / `RollbackCount++`、清空挂起施放。
- 显示血量 = 权威血量 −（仍有效且未被快照覆盖的预测伤害）；所以回滚后显示会立刻回到权威值。
- 测试用一个 `bypassLocalCooldown=true` 入口模拟「客户端本地状态陈旧、乐观发出冷却中的施放」——这不是后门，而是唯一能稳定复现「服务端拒绝 → 客户端回滚」路径的办法；正常路径下本地门禁会先拦下明显无效的施放（场景 2 同时验证这两种路径）。

### 6.5 被打断 → 回滚

- `CastInterrupted` 到达且实体是自己：找到对应施放记录 → 删除预测伤害 → 清空挂起施放 → 记一次 `CastRollbackCount`。
- 即使预测命中还没到时刻、显示层还没叠加伤害，也算一次回滚（本地那次乐观施放的结局被服务端推翻）。
- 冷却以服务端快照/事件里的 `CooldownEndTick` 为准；客户端不自行计时。

### 6.6 显示层 vs 权威层

测试断言分开读两个 API，避免「UI 看起来对」冒充「状态对」：

| API | 含义 |
|---|---|
| `DisplayPosition(id)` / `DisplayHp(id)` | 玩家实际看到的值 = 权威值 + 未确认预测 |
| `AuthoritativeEntity(id)` / `LastSnapshotHash` | 最近一次服务端快照（权威） |

---

## 7. 传输层与 Unity 适配骨架

### 7.1 `ITransport`

```csharp
public interface ITransport
{
    void Send(int destination, byte[] payload);  // 目标不存在/断开时静默丢弃
    bool Poll(out TransportPacket packet);       // 一次取一帧
}
```

- 进程内实现 `InMemoryTransportBus`：每端点一条 FIFO，**可靠有序**（契约见接口注释）。
- `TransportFaults`：测试用的故障注入（丢包率 / 乱序率 / 延迟范围），种子固定、可复现；它**故意破坏**可靠有序契约，用来证明协议不依赖传输层可靠。
- 协议本身对乱序/丢包安全：seq 去重、快照按 tick 单调、施放请求重传、伤害事件重传 + 受击确认、旧帧丢弃。
- 端点 id：客户端 `0..N-1`，服务端 `-1`；`Send` 失败不抛异常，只计 `Undeliverable`。

### 7.2 Unity 适配要做的事（**本次没有实现，只留骨架/说明**）

真实接入时只需要写一个 `ITransport` 实现，其余代码全部复用：

| 步骤 | 做法 |
|---|---|
| 1. 传输 | Unity Netcode `NetworkTransport` / Mirror `NetworkClient.Send` / 自建 TCP/UDP；**控制面建议可靠有序**，快照可用不可靠通道 |
| 2. 端点映射 | `NetworkConnection` ↔ 整数客户端 id；服务端把 `packet.Source` 映射回连接 |
| 3. 驱动 | 服务端/客户端 `Update()` 里按固定累加器跑 30Hz：`acc += dt; while (acc >= 1/30f) { Step(); acc -= 1/30f; }`（**客户端本地 tick 与服务器 tick 不需要对齐**，预测只依赖快照里的 tick） |
| 4. 连接事件 | 断开时调 `server.DisconnectClient(clientId)`；重连走 `JoinRequest` → `JoinAccepted` 全量快照 |
| 5. 表现 | 读 `ClientPredictor.DisplayPosition/DisplayHp/ActiveCastSkill` 驱动 Animator/血条；**不要**读权威快照直接画本地玩家（会抖） |
| 6. 失败处理 | 解码异常丢弃并计数；连续超时/断线交给引擎重连 |
| 7. 行为树接入 | 服务端跑树的 `CastSkill/CastBestSkill` 结果 → `AuthoritativeServer` 的施放入口（**本包未写这层胶水**，net 自测直接用 `CastRequest` 驱动） |

**明确没做**：上述 1–7 的 Unity 代码、场景/预制体、`Update` 驱动组件、NetworkManager 配置、真实网络延迟测量。`runtime/Net` 里没有一行 `UnityEngine`。

### 7.3 为什么传输层可插拔

`ITransport` 只有两个方法，且协议不依赖底层可靠有序——所以：

- 自测：`InMemoryTransportBus`（毫秒级、可注入故障、完全确定）；
- Unity：任意可靠有序 channel（最省事）或不可靠 UDP（协议也能收敛，但重传/快照开销更大）；
- 回放/录像：把字节帧序列喂给同一个 `Poll()` 即可重放。

---

## 8. 确定性

### 8.1 确定性从哪来

1. 固定 30Hz tick，时间全部整数 tick；
2. 位置/血量/伤害全整数，状态无浮点；
3. 仿真顺序固定：移动/施放结算按 `EntityId` 升序；广播按客户端 id 升序；事件按产生顺序；
4. 哈希前规范化：实体按 `EntityId`、冷却按技能 id 序数排序——**不依赖 `Dictionary` 迭代顺序**；
5. 故障注入/脚本输入用自带的 xorshift64*（`DeterministicRng`），不用 `System.Random`（不同 Mono/.NET 版本不保证一致）；
6. 不读 wall clock、不读 `Time.deltaTime`、不用 `DateTime`。

### 8.2 状态哈希定义

```
StateHash = FNV-1a 64 ( NetCodec.Encode( 规范化快照 ) )
规范化快照 = 实体按 EntityId 升序、每个实体的 Cooldowns 按 SkillId 序数升序
```

- 哈希覆盖：`Tick`、`ServerSeq`、每个实体全部字段（位置/血量/存活/硬直/施放/冷却/`LastProcessedSeq`）；
- 输出固定 16 位十六进制（`NetSnapshot.Hex`）；
- 哈希**不是**密码学哈希，只用于「相同输入是否得到相同状态」的验证。

### 8.3 已验证

| 验证 | 结果 |
|---|---|
| 同输入脚本 + 同种子跑两遍：终态哈希 | **相同** `2c5da52a9296e8a4` |
| 同输入跑两遍：整条哈希轨迹（每 30 tick 采样，共 11 点） | **逐点相同** |
| 同输入跑两遍：伤害/施放事件计数 | **相同** |
| 换输入种子 | 哈希不同（`187c7121d2b58c2a`），说明测试不是「恒等通过」 |
| 4 客户端 × 30 秒（900 tick） | 一次跑通；4 个客户端最终哈希都等于服务端 `f9b7b1957208977d`；69 次接受施放 / 43 个伤害事件 / 955 总伤害 |
| 乱序丢包（20% 丢包 + 20% 乱序，种子 99） | 丢 397 帧 / 乱 288 帧后收敛，两客户端哈希都等于服务端 |

证据：`evidence/multiplayer_determinism.log`、`evidence/multiplayer_chaos.log`。

### 8.4 确定性的边界

- 确定性是**同一份输入 + 同一份二进制**的确定性；跨编译器/跨平台理论上靠整数运算保证，但本包只在 macOS + Unity 自带 Mono 上实测过（Windows 未跑本套件）。
- 技能 JSON → tick 的换算是启动时一次性做的（同一个常量 30Hz），不参与每 tick 仿真。
- 哈希包含 `ServerSeq`（广播次数）与 `LastProcessedSeq`（客户端请求进度），所以「输入序列不同」一定会反映到哈希上，这正是想要的。

---

## 9. 六个验收场景（每个都有断言）

| # | 场景 | 断言数 | 关键点 |
|---|---|---|---|
| 1 | 两客户端同时打同一目标 | 12 | 服务端裁决伤害总量 25×2=50；两次同时命中只结算 2 次；再各打一次累计 100 → 目标死亡；全程无重复结算；客户端预测可见 |
| 2 | 冷却越权 → `CastRejected(cooldown)` → 回滚 | 11 | 越权请求确实发出；服务端返回 Cooldown；客户端回滚预测施放且无伤害；回滚后显示血量回权威值；本地门禁也拦截普通冷请求；冷却后重试成功 |
| 3 | 20% 丢包 + 20% 乱序 → 收敛 | 8 | 故障确实发生（丢 174 / 乱 144）；90 tick flush 后两端哈希一致；伤害总量对账一致；未确认伤害清零；协议零错误；逐实体一致 |
| 4 | A 施放中被打断 | 13 | 服务端清施放；双方客户端都收到 `CastInterrupted`；冷却从打断 tick 起算（6+90=96）；无伤害；A 回滚预测；双方看到同一冷却；冷却中重试被拒 |
| 5 | 确定性 | 10 | 同输入两次终态/轨迹/计数一致；换种子不同；4 客户端 30 秒一次跑通且收敛；协议零错误 |
| 6 | 掉线重连 | 11 | 服务端移除实体并广播 `PlayerLeft`；在线客户端同步实体减少；重连后 `JoinAccepted` 全量快照 → 客户端哈希 = 服务端哈希；实体满血回出生点；在线客户端收到 `PlayerJoined`；重连后可继续施放 |

另有两组基础断言：协议编解码/异常 17 条、技能规格换算 4 条。**合计 86 条**。

复现：

```bash
python3 scripts/run_tests.py                     # 八套 213 条全绿
python3 scripts/run_tests.py --only MultiplayerSelfTest   # 只跑多人同步 86 条
```

### 场景 1 的 tick 时间线（示例，具体 tick 取决于加入时序）

```
tick 4   两客户端同 tick 发 CastRequest(net_strike)
tick 4   服务端接受两次：StartTick=4，HitTick=16，Total=27
tick 16  命中结算：按实体 id 顺序产生 2 个 DamageEvent（hp 100→75→50），无重复
tick 31  两次施放结束 → 冷却到 tick 91
tick 91+ 再次施放两次 → tick 103 命中 → hp 50→25→0，Alive=false
```

场景 4：

```
tick 3   A 施放 net_heavy（总 51、命中 30）；客户端同 tick 本地预测
tick 6   服务端 ApplyStun(A, 15 tick)
         → CastInterrupted：InterruptTick=6，CooldownEndTick=96
         → StunEvent；A 的施放清空；该次施放 0 伤害
tick 6+  A 客户端收到打断 → 回滚预测施放；双方快照一致显示 A 冷却中
```

---

## 10. 测试与证据

| 文件 | 内容 |
|---|---|
| `tests/MultiplayerSelfTest.cs` | 86 条断言，覆盖上表六场景 + 协议 + 换算 |
| `runtime/Net/DeterminismTest.cs` | 确定性测试台 `DeterministicBench` + 探针 `DeterminismProbe` |
| `scripts/NetProbe.cs` | 生成证据日志的探针（不参与 run_tests 编译） |
| `evidence/multiplayer_selftest.log` | 自测原始输出（86 PASS） |
| `evidence/multiplayer_determinism.log` | 同输入两遍 / 换种子 / 4 客户端 30s 原始输出 |
| `evidence/multiplayer_chaos.log` | 丢包乱序收敛原始输出 |

如何复现证据：

```bash
MONO="$(python3 scripts/unity_env.py --mono)"
# 自测
"$MONO/mcs" -out:/tmp/MultiplayerSelfTest.exe runtime/*.cs runtime/Net/*.cs tests/MultiplayerSelfTest.cs
"$MONO/mono" /tmp/MultiplayerSelfTest.exe
# 确定性 / 乱序丢包探针
"$MONO/mcs" -out:/tmp/net_probe.exe runtime/*.cs runtime/Net/*.cs scripts/NetProbe.cs
"$MONO/mono" /tmp/net_probe.exe determinism
"$MONO/mono" /tmp/net_probe.exe chaos
```

---

## 11. 未做清单（不要误解为已有）

| 未做 | 影响 / 说明 |
|---|---|
| Unity Netcode / Mirror / Photon 适配 | 只有 `ITransport` 接口与 §7.2 的接入清单，没写 Unity 代码、没跑播放器 |
| 延迟补偿 / 命中回溯 | 高延迟玩家按服务端当前状态判定，可能出现「明明打到了却没中」 |
| 服务端反作弊 | 不校验客户端上报；受击确认只用于停止重传。客户端本来也不上报结果，但协议没有防篡改/校验和 |
| 带宽优化 | 每 tick 全量快照；无增量、压缩、兴趣管理、可见性剔除。4 客户端够用，大规模不可用 |
| 远端插值/外推 | 远端实体直接跳快照值；30Hz 快照下会有可见抖动 |
| 多目标/扇形命中 | 只有单体目标；`maxTargets` 字段被解析但未使用 |
| 物理/寻路/碰撞 | 位置是整数直线积分，无碰撞体、地形、NavMesh |
| 匹配/大厅/鉴权/部署/持久化 | 全部没有；重连是「按登记出生点重建满血实体」 |
| 真实网络环境测试 | 没有 RTT/抖动/真实丢包数据；故障注入是进程内确定性模型 |
| Windows 实测 | 本套件只在 macOS + Unity 2022.3 自带 Mono 上跑过；`run_tests.py` 本身是跨平台的 |
| 服务端权威的动画/表现 | 服务端只裁决逻辑；客户端表现由适配层读预测/快照驱动 |
| 观战/回放/录像 | 协议字节可重放，但没有做回放工具 |

---

## 12. 已知限制与风险

1. **全量快照带宽**：实体数 × 每 tick × 客户端数。v1 是验证级实现，实体多时带宽线性增长。
2. **施放响应缓存**有 512 条上限（按 seq 淘汰最旧）。极端长时间连续施放可能把旧 seq 淘汰；此时客户端重传会「缓存未命中」→ 服务端重新校验一次。因为施放还要过死亡/硬直/忙碌/冷却/目标/射程校验，最坏结果是一次重复响应或一次被拦下的重复请求，**不会**对同一段伤害重复结算（伤害只在命中 tick 由服务端结算一次）。
3. **移动斜向快 √2**：八方向不归一化，纯整数实现。
4. **1 tick 模拟延迟**：测试台顺序是「客户端先发、服务端后处理」，等价于固定 1 tick 单程延迟；没有模拟真实 RTT 分布。
5. **快照直出无插值**：远端位置 30Hz 跳变，接 UI/Animator 前需要适配层插值（未做）。
6. **客户端预测命中覆盖层**：预测伤害只用于显示；如果服务端拒绝/打断，覆盖层会被撤销——这是设计目标，不是 bug。
7. **状态哈希含 `ServerSeq`**：对「同一输入重跑」友好，但不是「跨版本状态兼容」的持久化哈希。
8. **死亡不复活、无 respawn**：`Kill` 后实体留在快照里；重连只重建玩家实体。
9. **服务端钩子**：`ApplyStun`/`Kill` 是给服务端游戏逻辑（或测试）调用的权威接口，没有通过客户端消息暴露——正式接入时由服务端战斗系统调用。

---

## 13. 与现有运行时 / 行为树的关系

- **技能数据同源**：`NetSkillSpec.FromJson` 内部走 `SkillParser.Parse`，与单机 `SkillBook` 读的是**同一份** `skills/*.json`。命令/冷却/阶段/事件语义不另起一套。
- **行为树只跑权威侧**：本包的约定是服务端用既有运行时跑树，树里 `CastSkill/CastBestSkill` 产生施放，同步层负责把结果广播给客户端。**这层胶水本次没有写**：net 自测直接用 `CastRequest` 驱动；接入方需要把行为树节点的施放请求映射成服务端 `AuthoritativeServer` 的施放入口（见 §7.2）。本次没有改行为树节点，也没有做「客户端跑树」。
- **零依赖**：`runtime/Net` 只使用 `System.*`；Unity 工程里把 `runtime/` 整个目录拷进去即可（含 `Net/` 子目录），不会引入任何网络包。

---

## 14. 本次新增/修改文件

| 文件 | 说明 |
|---|---|
| `runtime/Net/ITransport.cs` | `ITransport`、`InMemoryTransportBus`、`TransportFaults`、`DeterministicRng` |
| `runtime/Net/NetMessages.cs` | 14 种消息、二进制编解码、快照、规范化、FNV-1a 状态哈希 |
| `runtime/Net/AuthoritativeServer.cs` | 技能规换算 + 服务端权威 tick 仿真 |
| `runtime/Net/ClientPredictor.cs` | 客户端预测 / 未确认队列 / 回滚重放 / 显示层 |
| `runtime/Net/DeterminismTest.cs` | 确定性测试台 + 探针报告内容 |
| `tests/MultiplayerSelfTest.cs` | 86 条断言，六场景 + 协议 + 换算 |
| `scripts/NetProbe.cs` | 证据日志探针（不属于运行时） |
| `scripts/run_tests.py` | 递归编译 `runtime/Net`、新增第八套、期望 213 条 |
| `docs/multiplayer.md` | 本文件 |
| `evidence/multiplayer_*.log` | 三份证据日志 |

---

## 15. 状态一句话

**服务端权威 + 预测回滚 + 确定性仿真三件事在进程内已经闭环并有 86 条断言钉住；但它仍是玩法验证级实现，Unity Netcode 适配、延迟补偿、反作弊、带宽优化是下一步，不在本次范围。**
