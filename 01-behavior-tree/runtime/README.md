# 最小行为树运行时

零依赖：只用 `System.*`，不依赖 Unity、不依赖任何商业插件。Unity 项目里可直接用，命令行也能跑。

```
runtime/BtTypes.cs     节点状态、宿主接口 IBtAgent、上下文
runtime/BtJson.cs      极简 JSON 解析（无第三方库）
runtime/BtNodes.cs     组合/装饰/叶子节点（含多技能节点 CastBestSkill）
runtime/BtBuilder.cs   JSON → 节点树；BtRunner 驱动
runtime/SkillTypes.cs  技能定义、阶段/事件、宿主与状态查询接口
runtime/SkillRuntime.cs 技能推进器 SkillRuntime + 多技能簿 SkillBook（冷却记账）
runtime/Net/           多人同步层（零依赖）：协议/服务端权威/客户端预测/确定性仿真
trees/demo.json        示例树
tests/                 八套自测（共 213 条，mcs 编译、mono 直接跑；含多人同步 86 条）
（技能可视化编辑器在包根 editor/，见 editor/README.md；不属于 runtime）
```

## 树格式

```json
{
  "name": "demo",
  "root": {
    "type": "Selector",
    "children": [
      { "type": "Sequence", "children": [
        { "type": "IsTargetValid" },
        { "type": "MoveToTarget", "args": { "stopDistance": 2.0 } },
        { "type": "CastSkill", "args": { "skill": "melee_01" } }
      ]},
      { "type": "Wait", "args": { "seconds": 0.5 } }
    ]
  }
}
```

## 节点清单

| 类别 | 节点 |
|---|---|
| 组合 | `Sequence` `Selector` `Parallel` `ReactiveSelector`（每帧重评，可抢占） |
| 装饰 | `Inverter` `Repeater`（`times`） `Guard`（2 子节点：条件 + 主体，条件失效即中断） |
| 基础 | `Wait`（`seconds`） `Log`（`text`） `HasTarget` `IsTargetValid` |
| 黑板 | `SetBlackboard`（`key`/`value`） `CheckBlackboard`（`key`/`expected`） `AddBlackboard`（`key`/`delta`） |
| 战斗 | `SelectTarget` `MoveToTarget`（`stopDistance`） `CastSkill`（`skill`） `CastBestSkill`（`skills` 数组） `HitBox`（`radius`/`forwardOffset`/`damage`/`maxTargets`） `EnterStun`（`seconds`） `Die` `ReturnToSpawn`（`arriveDistance`） |
| 移动 | `Patrol`（`arriveDistance`，持续 Running，由适配层持有路径点） |

未知节点类型**直接抛异常**，不静默跳过——这是刻意的：树的错误应该在加载时暴露，而不是运行时表现为"某条分支永远不执行"。

## 宿主接口

运行时只认 `IBtAgent`（存活、目标槽、选敌、移动、施法、命中、硬直、死亡、回出生点、日志）。引擎适配层实现它即可：

- Unity：`GameObject` + `NavMeshAgent` + 项目的技能/伤害系统；
- 命令行测试：一个 `FakeAgent` 就够（见 `tests/BtSelfTest.cs`）。

## 跑自测

```bash
# 推荐：跨平台封装（自动探测 Unity 自带的 mono）
python3 scripts/run_tests.py        # macOS / Linux
python  scripts\run_tests.py       # Windows

# 手动方式（macOS / Linux 用 python3，Windows 用 python 并调用 mcs.bat / mono.exe）
MONO="$(python3 scripts/unity_env.py --mono)"
for t in BtSelfTest SkillSelfTest ReactiveSelfTest TodoSelfTest MultiSkillSelfTest AnimEndSelfTest EditorArtifactSelfTest MultiplayerSelfTest; do
  "$MONO/mcs" -out:/tmp/$t.exe runtime/*.cs runtime/Net/*.cs tests/$t.cs && "$MONO/mono" /tmp/$t.exe
done
```

八套共 213 条断言：行为树 30、技能 12、条件打断/黑板 8、巡逻/位移 9、多技能/冷却 34、animEnd 20、
编辑器产物加载 14、多人同步 86。每套最后一行 `ALL PASS` 即通过（老的四套 59 条必须保持全绿）。

## 多人同步（runtime/Net，v2.12）

引擎无关的多人同步层：服务端权威裁决 + 客户端预测回滚 + 固定 30Hz 确定性仿真，零依赖、不依赖 Unity 网络栈。
单机用法完全不受影响：不引用 `DSH.BT.Net` 即可；Unity 会把整个 `runtime/` 编进程序集，多出的体积很小且无副作用。

| 文件 | 职责 |
|---|---|
| `Net/ITransport.cs` | 传输接口 + 进程内总线 + 丢包/乱序故障注入 + 确定性 RNG |
| `Net/NetMessages.cs` | 14 种消息的二进制编解码、全量快照、规范化、FNV-1a 状态哈希 |
| `Net/AuthoritativeServer.cs` | 技能 JSON → 整数 tick、tick 仿真、施放/冷却/命中/伤害/死亡/硬直裁决 |
| `Net/ClientPredictor.cs` | 本地预测、未确认队列、快照校正后回滚重放、显示层 |
| `Net/DeterminismTest.cs` | 确定性测试台 + 探针（同输入两遍、4 客户端 30 秒） |

设计/消息格式/边界/未做清单见包根 `docs/multiplayer.md`；证据 `evidence/multiplayer_*.log`。

## 打包后加载（Resources）

真实项目不会把树 JSON 拖在场景组件上，而是把树与技能当普通配置资产放在
`Assets/Resources/`，运行时按名字加载。Unity 适配层提供两个入口：

| 组件 | 字段 | 含义 |
|---|---|---|
| `BtRunnerBehaviour` | `treeResourcePath` | 树路径，如 `Trees/swarm_ring` |
| `BtUnityAgent` | `skillResourcePaths` | 技能路径数组，如 `Skills/skill_a`、`Skills/skill_b` |

**路径约定**：相对 `Assets/Resources`，不带 `Resources/` 前缀，不带 `.json` / `.txt` 后缀。

```
Assets/Resources/Trees/swarm_ring.json  ->  treeResourcePath = "Trees/swarm_ring"
Assets/Resources/Skills/skill_a.json    ->  skillResourcePaths = ["Skills/skill_a", ...]
```

为容错也接受 `Resources/Trees/swarm_ring.json`、`Assets/Resources/Trees/swarm_ring.json`
这类写法，内部归一化后再交给 `Resources.Load<TextAsset>`。

**回退顺序**（前面的失败才走后面，且失败一定留日志）：

| 内容 | 顺序 |
|---|---|
| 树 | 1. `treeResourcePath` → `Resources.Load<TextAsset>`；2. `treeJson`（TextAsset 引用）；3. `treeJsonText`（内联字符串） |
| 技能 | 1. `skillResourcePaths` 逐个加载；2. 仅当**全部失败**（或未配置）才读 `skillJson` / `skillJsonList` |

加载成功的关键日志（不受 `logDecisions` 开关影响）：

```
[BT] tree loaded from Resources: Trees/swarm_ring
[BT] skills loaded from Resources: 2
```

资源缺失会先打 `[BT] tree resource not found: ...` / `[BT] skill resource not found: ...`
的 `LogError`，再走回退；只配路径、打包后读不到资源时能直接从日志定位，不会表现为
"树静默不跑"。

`Resources.Load` 只读打包进播放器的 Resources 资产，不读工程 `Assets/`。验证打包行为时
应把播放器放到工程外的干净目录运行。本包的打包实测见 `evidence/unity_packaged.log`
（8 怪 + 1 目标，场景只配 Resources 路径；30s 长跑：8/8 只怪都打出
`tree loaded from Resources` 与 `skills loaded from Resources: 2`，
合计 `casts=56 hits=48`，0 异常 / 0 NaN / 0 资源缺失日志）。

## 与 Behavior Designer 的关系

BD 的树只能由它的编辑器序列化产生，无法用脚本生成——这是本次改造的起点。
本运行时把"树"变成文本，于是"需求 → 树 → 跑起来"可以全自动。BD 项目里的映射见 `docs/bd-mapping.md`（待写）。

## 未内置的节点（如实说明）

| 缺口 | 原因 | 替代 |
|---|---|---|
| `Patrol`（巡逻） | 依赖具体工程的路径点数据 | 用 `MoveToTarget` + 目标槽，或适配层实现 |
| `ThreatDebugDraw`（仇恨可视化） | 引擎相关（Gizmo/Debug.DrawLine） | 适配层实现；运行时只提供 `IBtAgent.Log` |
| 仇恨表数据 | 属于游戏状态，不属于树 | 适配层实现 `IBtAgent.SelectTarget()`，内部可用现成的 `ThreatTable` |

这三项都在"适配层职责"里，不放进运行时——运行时要保持引擎无关。


## 技能（Skill）

技能是"在动画的某个时刻做事"。格式见 `skills/melee_01.json`：

```json
{
  "id": "melee_01",
  "cancelableFrom": 0.65,
  "phases": [
    { "name": "前摇", "duration": 0.4, "events": [
        { "type": "playAnim", "at": 0.0, "args": { "clip": "attack" } },
        { "type": "vfx",      "at": 0.15, "args": { "id": "windup_glow" } } ] },
    { "name": "判定", "duration": 0.2, "events": [
        { "type": "hitbox", "at": 0.0, "args": { "radius": 2.0, "damage": 25 } } ] },
    { "name": "收招", "duration": 0.3, "events": [
        { "type": "playAnim", "at": 0.0, "args": { "clip": "idle" } } ] }
  ]
}
```

技能字段：

| 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|
| `id` | string | 是 | 技能 id，`CastSkill` / `CastBestSkill` 用它引用；同一本 `SkillBook` 内唯一 |
| `name` | string | 否 | 展示名，缺省为 `skill` |
| `cooldown` | number | 否 | 冷却秒数（≥0，缺省 0＝无冷却）。从**本次施放结束**起算，见下节 |
| `animClip` | string | 否 | 绑定的动画剪辑 asset 名，用于校验"命中时到底在播哪段动画"；与 `playAnim` 的状态名分开，详见 `docs/animation-alignment.md` |
| `animEnd` | number | 否 | 该技能占用动画剪辑的比例，取值 [0,1]，缺省 `1.0`＝整段；`<1` 时收招切回 Idle 被推迟到动画进度 `animEnd`，避免技能短于剪辑时被硬切 |
| `cancelableFrom` | number | 否 | 相对技能开始的可取消秒数；缺省 `-1`＝不可取消 |
| `phases` | array | 是 | 阶段列表，至少一个；每个阶段 `name` + `duration`（>0）+ 可选 `events` |

事件字段：`type`（必填）、`at`（相对本阶段起点）、`args`（按事件类型解释）。

| 事件 | 作用 |
|---|---|
| `playAnim` | 播动画（`clip`） |
| `vfx` | 播特效（`id`） |
| `hitbox` | 在该时刻做命中判定（`radius` / `forwardOffset` / `damage` / `maxTargets`） |
| `move` | 位移（`distance` / `duration`），宿主实现 `ISkillMotionHost` 才生效；打断即停 |

`SkillRuntime` 与引擎无关：宿主实现 `ISkillHost` 决定"播什么"。

### animEnd：技能只使用剪辑的一段

`animEnd` 是 [0,1] 的比例，默认 `1.0`。它解决"技能总时长短于绑定剪辑"时的硬切：

- 收招阶段的 `playAnim idle` 不再在收招起点立刻执行；
- 声明 `animEnd<1` 时，运行时会挂起这个切回请求，等动画归一化进度到 `animEnd`
  （即 `animEnd × clipLen` 秒）再切回；技能先结束时以技能结束时刻为准，并打
  `animEnd under-run` 警告；
- 命中判定时刻不变（hitbox 仍按阶段时间触发），`anim.Play(clip, 0, startNorm)` 的
  `startNorm` 固定为 0，`animEnd` 只限制终点；
- 关键日志不受 `logDecisions` 开关影响：
  `[BT] animEnd defer ... animNorm=0.282 ... due=1.700s`、
  `[BT] animEnd switch ... animNorm=0.395 target=0.400 ...`；
- 纯逻辑自测 `tests/AnimEndSelfTest.cs`（20 条）；Unity 实测见
  `evidence/unity_animend.log`（0.395 vs 0.400）与 `evidence/unity_swarm.log`
  （8 只怪各 6 次切回，`lastSwitchNorm=0.400`）。

规则：
- `at` 是**相对本阶段起点**的秒数，超出阶段时长会在解析时报错；
- `cancelableFrom` 是相对技能开始的秒数，`-1` 表示不可取消；
- 打断走 `SkillRuntime.Interrupt()`，会回调 `OnSkillEnd(interrupted: true)`；
- 同一份定义可重复施放（`Reset()` 会复位已触发标记）。

## 多技能与冷却

多技能用 `SkillBook`：一本簿子里放多个技能定义，每个技能各自记冷却。它仍然零依赖，
时钟由宿主推进（`SkillBook.Tick(deltaTime)`），所以脱离引擎也能测。

```json
{
  "type": "CastBestSkill",
  "args": { "skills": [ "melee_fast", "melee_heavy" ] }
}
```

`CastBestSkill` 每个施放周期按 `skills` 顺序找第一个"已配置、不在冷却、当前空闲"的技能：

| 情况 | 结果 |
|---|---|
| 首个技能可用 | 施放它，返回 Running 直到收招，然后 Success |
| 首个技能冷却中 | 跳过并写日志，继续试下一个 |
| 全部冷却 / 未配置 | Failure（节点不排队，等不等由上层树决定） |

冷却语义（刻意选择，`tests/MultiSkillSelfTest.cs` 已钉住）：

- **起算点是"施放结束"**，不是开始：`cooldown=1.0` 的 0.4s 技能放完后再过 1.0s 才能再放；
- **正常收招**按技能真实结束时刻记（不是按 Tick 帧尾），大步长推进不会凭空多出冷却；
- **被打断也算一次施放结束**，冷却从打断时刻起算。否则"打断→立刻重放"可以绕过冷却；
- **重复尝试不扣冷却**：冷却中反复 `TryCast` 不会延长冷却；正在施放时 `TryCast` 返回 false 且不记账；
- 不同技能的冷却互相独立；`cooldown` 缺省/0 表示无冷却，可立即连发。

`SkillBook` 主要 API：

| 成员 | 说明 |
|---|---|
| `Add(def)` / `AddJson(json)` | 注册技能（同 id 覆盖） |
| `Tick(dt)` | 推进时钟；有技能在跑同时推进技能，结束时自动记冷却 |
| `TryCast(id)` | 可用才施放；冷却/不存在/正在施放都返回 false |
| `Interrupt()` | 打断当前技能，并按打断时刻记冷却 |
| `IsCoolingDown(id)` / `GetSkillCooldownRemaining(id)` | 区分"冷却中"与"不可用" |
| `CanCast(id)` / `HasSkill(id)` | 综合判断 / 是否已配置 |
| `LastCastEnd(id)` | 上次施放结束时刻（簿内时钟，秒） |

节点要区分失败原因时，代理额外实现 `ISkillStateSource`（`HasSkill` / `IsSkillCoolingDown` /
`GetSkillCooldownRemaining`）。它不是 `IBtAgent` 的必选成员——旧宿主不改也能编译，只是节点只能看到 `false`。


## 打断与黑板

**打断（两个层次）**

| 节点 | 行为 | 用例 |
|---|---|---|
| `Guard` | 条件不满足时**立即中断**子节点并复位 | 追到一半目标消失 → 立刻回退，不等子节点自己失败 |
| `ReactiveSelector` | 每帧从第一个子节点重评，高优先分支可用时**抢占**并复位旧分支 | 巡逻中突然发现敌人 → 立刻转追击 |

对比：普通 `Selector` 会"粘"在 Running 的子节点上直到它返回，期间不会重新评估。

**黑板（节点间共享状态）**

```json
{ "type": "Sequence", "children": [
  { "type": "SetBlackboard", "args": { "key": "phase", "value": 2 } },
  { "type": "AddBlackboard", "args": { "key": "phase", "delta": 1 } },
  { "type": "CheckBlackboard", "args": { "key": "phase", "expected": 3 } },
  { "type": "SetBlackboard", "args": { "key": "copy", "value": "$phase" } }
]}
```

- `$key` 会解析成另一个黑板值（引用传值）；
- 比较数字时带容差（默认 0.001）；
- 黑板随 `BtRunner` 存活，可在节点间传递阶段、冷却、计数。


## 巡逻与位移

**巡逻**：`Patrol` 节点只做一件事——每帧让宿主推进一次（`IBtAgent.PatrolStep`）。
路径点、循环还是往返、每点停留，都由适配层持有，运行时保持引擎无关。

**技能位移**：技能 JSON 里的事件 `{"type":"move","at":0,"args":{"distance":3,"duration":0.3}}`。
宿主实现 `ISkillMotionHost` 后，运行时会在这个时刻调用 `BeginSkillMotion(distance, duration)`；
宿主自己按秒插值位移。**技能被打断时位移立即停止**（`InterruptSkill` 里由宿主清状态）。

冲锋、跳劈、击退都用它——比让动画自带位移更可控、可打断、可测试。
