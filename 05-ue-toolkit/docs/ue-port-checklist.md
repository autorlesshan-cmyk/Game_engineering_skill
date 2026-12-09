# UE 移植清单（待周六 Unity 实测后填写）

> 原则：**先在一个引擎里把真问题撞出来，再去另一个引擎复现解法。**
> 这份清单在周六 Unity 端跑通真实资产后逐条填，不提前猜。

## 一、周六要拿到的数据

| 数据 | 来源 | 用来填哪一条 |
|---|---|---|
| 判定帧在第几帧/第几秒 | Unity 动画事件日志 | UE 的 `HitBox` 触发时机 |
| 命中窗口长度 | 同上 | UE `BTTask_HitBox` 的持续时间/是否拆成"开启-关闭" |
| 前摇/收招时长 | 技能 JSON + 实测 | UE 是否需要"蓄力"任务 |
| 受击/死亡切换点 | 播放器日志 | `BTTask_EnterStun` / `BTTask_Die` 的触发条件 |
| 可见性首帧是否闪现 | 首帧截图 | UE 的 spawn 延迟与 `SetActorHiddenInGame` |

## 二、需要据此调整的 UE 实现

| 编号 | 项目 | 当前状态 | 待定 |
|---|---|---|---|
| U1 | `HitBox` 是"瞬时"还是"持续窗口" | 瞬时（一次 Overlap） | 若判定有多帧，需要改成开始/结束两个任务或带时长 |
| U2 | 判定帧与动画同步 | v1.6.0：任务内部计时（可测动画时钟 `AnimLength`/`AnimEnd`） | 真实动画资产接入后是否换 AnimNotify |
| U3 | 前摇 | 用 `Wait` 近似 | 是否需要独立 `BTTask_Windup` |
| U4 | 受击打断技能 | ✅ v1.7.0：`ReactiveSelector`+`Guard(bStunned)` 抢占正在执行的 `CastSkill`（Aborted + EnterStun，冷却从打断时刻起算） | 其它打断来源（`StopTree`/Pawn 死亡/外部 Abort）与真实受击动画未验 |
| U5 | 死亡 | ✅ v1.7.0 运行期：`StopTree` + 销毁 Pawn + `[BT] Die self=... remaining_ai=N` | 是否应改为播放死亡动画后销毁未定；AIController 回收未做 |
| U6 | 追击 | ✅ `BTTask_MoveToTarget`（无 NavMesh 走直线退化） | 有 NavMesh 时补路径分支实测 |
| U7 | 回脱 | ✅ `BTTask_ReturnToSpawn`（树初始化时缓存出生点） | 仇恨清零仍属适配层 |

## 三、UE 侧已知的坑（已踩过，移植时注意）

1. `wait_time` 是 `ValueOrBBKey_Float` 结构体，必须 `import_text("(DefaultValue=1.5)")`；
2. 黑板键类型要 `load_class("/Script/AIModule.BlackboardKeyType_*")`，改完必须 `modify()` + `post_edit_change()`；
3. 球形判定会重复返回同一 Actor（多碰撞组件）→ 必须按 Actor 去重；
4. 判定会打到玩家自己的 Pawn → 必须加目标类过滤；
5. 日志在 `~/Library/Logs/<Project>/<Project>.log`，不在 stdout；
6. 工程不要放 `/tmp`，UBA 会把 PCH 写失败。

## 四、验收标准（和 Unity 侧对齐）

| 层 | Unity 已验证 | UE 待验证 |
|---|---|---|
| 结构 | 树 JSON ↔ 资产一致 | ✅ 已有（23/23 节点，parity 13/13、runtime 11/11；animEnd 树 10/10） |
| 动作 | 五段采样 | ⚠️ 部分：UE 用可测动画时钟验证判定/收招时序，无真实 FBX 动画资产（见 `docs/acceptance-matrix.md` L3） |
| 命中 | 播放器日志 hits=1 | ✅ 已有（HitBox / CastSkill / CastBestSkill） |
| 生命周期 | 对象池复位 | ✅ v1.7.0 已验 4 项：Die / EnterStun 打断 / 多 AI 冷却隔离 / destroy+同位置重建（UE 等价语义）；v1.8.0 多 AI 扩到 **8 AI / 30s**（59 施放 / 59 命中 / 0 异常 / 0 NaN / 0 重叠，机器校验 91/91），见 `docs/acceptance-matrix.md` L4 |
| 打包 | 未做 | ✅ v1.6.0 已尝试 macOS 打包（结果见 `docs/acceptance-matrix.md` L5） |
