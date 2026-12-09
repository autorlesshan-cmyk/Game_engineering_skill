# 判定帧与动画对齐（真实资产验证）

这是本 skill 从"能跑"到"能信"的关键一步：**技能的判定时刻必须来自动画数据，不能拍脑袋。**

## 方法

```
1. Blender 逐帧采样手部骨骼位置 → 算速度
2. 取局部速度峰值（触达帧）
3. 换算成秒 / 归一化进度
4. 写进技能 JSON 的 phase 时长
5. Unity 实跑，在 hitbox 触发瞬间记录 animator.normalizedTime
6. 对比：期望值 vs 实测值
```

## 实测数据（2026-12-05，真实资产）

| 项 | 值 |
|---|---|
| 动画 | `Combo_Attack_02_All` |
| 长度 | 256 帧 / 4.25 秒 @60fps |
| 检测骨骼 | `ik_hand_root` |
| 速度峰值 | 第 64 帧 / 1.05 秒 / 归一化 **0.247** |
| 技能配置 | 前摇 **1.05s** + 判定 0.15s + 收招 0.5s |

**验证结果**：

```
[BT] hit 1  animNorm=0.242  len=4.25
[BT] hit 1  animNorm=0.247  len=4.25
```

期望 0.247，实测 0.242 / 0.247 —— **归一化误差 ≤ 0.005（约 21ms / 1.3 帧 @60fps）**。

## 四个必须知道的坑

### 1. 动画播错了不会报错

`anim.Play("attack")` 如果状态名不存在，**Unity 静默失败**，动画继续播上一个状态。
排查方式：打印 `state.length`——如果长度和预期剪辑不符，就是播错了。

本次踩坑：控制器状态名是剪辑名（`Combo_Attack_02_All`），`Play("attack")` 找不到，
结果按 10 秒的 Idle 算归一化，所有数字都对不上。

### 2. 批处理改资源不刷新

`-batchmode` 下写完 JSON 直接构建，`TextAsset` 仍是旧内容。
必须 `AssetDatabase.Refresh()` + `ImportAsset(..., ForceUpdate)`。

### 3. `GetComponent` 不能用 `??`

Unity 的"假 null"让 `??` 失效，`archer.GetComponent<Animator>() ?? AddComponent<Animator>()` 会抛
`MissingComponentException`。改成显式 `if (x == null)`。

### 4. `Play` 同一个状态不会重置相位

`anim.Play("idle")` 对**已经在播**的 Idle 不会重启，动画继续沿着旧相位走。
多技能连续施放时，上一发带过来的 Idle 相位会被当成新技能的起播相位：
技能 B 前摇 0.5s，期望命中在 Idle 的 0.050，实测却随施放次数从 0.100 漂到 0.370。
显式传起播时间即可：`anim.Play(clip, 0, 0f)`。

## 配置建议

- 判定帧**不要早于**速度峰值的 90%：手还没挥到位就判定；
- 收招要么覆盖动画剩余部分，要么用 `animEnd` 明确只使用前一段；不要既不覆盖也不声明，导致硬切；
- 若动画是连招，取**第一个**有效峰值（本次第 64 帧，忽略起手 0.08s 的抖动）。

## 多技能各自绑定动画（2026-12-07，v2）

单技能只回答"这一招的判定点对不对"。多技能 + 冷却还要回答：
**每次命中时，判定的到底是哪个技能的哪段动画？**
如果 A 在冷却、回退到 B，却仍拿 A 的动画长度算归一化，数字会全错，而且不会报错。

### 造数与绑定

| 技能 | 前摇 | 判定 | 收招 | 总时长 | 冷却 | `animClip` | 剪辑长度 |
|---|---|---|---|---|---|---|---|
| `skill_a` | 1.05s | 0.15s | 0.5s | 1.70s | 3.0s | `Combo_Attack_02_All` | 4.250s |
| `skill_b` | 0.5s | 0.1s | 0.3s | 0.90s | 0 | `Idle` | 10.000s |

树：`CastBestSkill([skill_a, skill_b])`；技能定义见 `skills/skill_a.json`、`skills/skill_b.json`。
`playAnim` 事件仍传 Animator 状态名（`attack` / `idle`），`animClip` 绑定的是剪辑 asset 名。
**两个名字必须分开**：状态名给 `Play()`，剪辑名给长度校验。

本工程两个 FBX 的 take 内部都叫 `Take 001`，按名字查会串。构建时复制成
`Idle.anim`（10.000s）和 `Combo_Attack_02_All.anim`（4.250s），控制器状态
`idle` / `attack` 分别绑定，运行时才能区分"这一击播的是 4.25s 还是 10s"。

### 验证方法

在每个 hitbox 触发点打印一行（字段含义如下）：

```
[BT] hit 1 skill=skill_a clip=Combo_Attack_02_All stateLen=4.250 clipLen=4.250
     bindLen=4.250 animNorm=0.242 skillElapsed=1.050 expectNorm=0.247
     normErr=-0.005 lenMatch=True clipMatch=True
```

- `stateLen`：`GetCurrentAnimatorStateInfo(0).length`，实际在播状态的时长；
- `clipLen`：`GetCurrentAnimatorClipInfo(0)[0].clip.length`，实际在播剪辑的时长；
- `bindLen`：技能 `animClip` 在当前 `runtimeAnimatorController.animationClips` 里查到的长度；
- `expectNorm`：`skillElapsed / bindLen`；`normErr = animNorm - expectNorm`；
- `lenMatch`：`|stateLen - bindLen| <= 0.001`；`clipMatch`：实际剪辑名 == 绑定剪辑名。

判据：每次命中 `lenMatch` 与 `clipMatch` 必须为 `true`，且 `normErr` 控制在 2 帧内。
若 A 的命中出现 `stateLen=10.000`，就是拿了 Idle 的长度，直接判失败。

### 实测数值

| 项 | 期望 | 第 1 轮（`Play(clip)`） | 第 2 轮（`Play(clip,0,0f)`，最终） |
|---|---|---|---|
| A 命中 `animNorm` | 1.05 / 4.25 = **0.247** | 0.242 / 0.247 / 0.247 | 0.242 / 0.247 / 0.247 |
| A `normErr` | 0 | -0.005 / 0 / 0 | -0.005 / 0 / 0 |
| B 命中 `animNorm` | 0.5 / 10 = **0.050** | 0.100 / 0.190 / 0.280 / 0.370（第二循环重复同一序列） | 0.050 ×8 |
| B `normErr` | 0 | +0.050 → +0.320 | 0 |
| 长度校验 | `stateLen == bindLen` | A 4.250、B 10.000，全部 `true` | 同左 |

A 的 -0.005 归一化 ≈ 21ms（60fps 约 1.3 帧）；B 的 8 次命中误差均为 0。
**全部 11 次命中**的 `lenMatch` / `clipMatch` 都是 `true`：A 从未按 Idle 的 10s 计算，
B 也从未按 Combo 的 4.25s 计算。

### 第 1 轮发现的问题：B 的相位漂移

`Animator.Play("idle")` 对**已经在播**的 Idle 不会重启。B 的收招和下一发 B 都调
`Play("idle")`，Idle 相位一路累加：

- 期望：B 在 0.50s 命中 → Idle 归一化 `0.050`；
- 实测：`0.100 → 0.190 → 0.280 → 0.370`，每次多 0.09（正好是 B 总时长 0.90s / 10s）；
- 最坏偏差：`+0.320` 归一化 = 10s Idle 的 **3.2s**。命中点落在 Idle 的任意帧，而不是 0.05。

这不是时长填错，是"同一个状态被复用但没有重置相位"。它不会报错，只会让表现和判定对不上。
**如实记录：没有通过改时长或改判定点来掩盖。**

### 第 2 轮的修复与复测

只改播放方式：`anim.Play(clip, 0, 0f)`，每次 `playAnim` 显式从 0 起播。
**没有改任何技能时长、冷却、判定事件或动画资产。**
复测：B 的命中归一化回到 `0.050`（8 次全部命中，误差 0），A 保持 `0.247`，见
`evidence/unity_multiskill_anim.log` 的两轮原始日志。

### 覆盖范围（不是命中错位）

- A 总时长 1.70s，用 `animEnd=0.4` 明确只用 Combo 的前 40%。修复后收招不再在 1.20s
  硬切（0.282），而是播到 1.70s / 归一化 **0.400** 再切回 Idle；剩余 3.05s 不属于该技能。
  命中仍发生在 1.05s / 0.247，未受影响。
- B 总时长 0.90s << Idle 10.0s：技能只覆盖 Idle 的 **9.0%**。命中点 0.050 成立；
  B 的主剪辑和待机都是 Idle，不存在"切错"，覆盖比例是设计取舍。
- 这两条不是靠调技能时长"掩盖"：A 用显式 `animEnd` 声明使用区间，B 如实记录覆盖比例。

### animEnd：只使用剪辑的一段（2026-12-07，v2.9）

**问题**：A 总时长 1.70s，收招阶段从 1.20s 开始，`playAnim idle` 一触发就 `Play(idle)`。
此时 Combo 只播到 `1.20 / 4.25 = 0.282`，后面 3.05s 动画被硬切掉。

**字段**：技能 JSON 新增可选 `animEnd`（0~1，默认 1.0），表示该技能只使用绑定动画的这一段比例。
`animEnd<1` 时，收招的 `playAnim` 不立即执行，而是挂起；到
`animEnd × clipLen` 秒（本技能 `0.4 × 4.250 = 1.700s`）才切回，切回前先记录
Animator 的真实 `normalizedTime`。`anim.Play(clip, 0, startNorm)` 的 `startNorm` 固定为 0，
`animEnd` 只限制终点，不改命中判定。

**实测**（单怪场景 `Assets/Scenes/AnimEnd.unity`，`skill_a.animEnd=0.4`）：

```
[BT] animEnd defer skill=skill_a clip=idle elapsed=1.200s animNorm=0.282 animEnd=0.400 due=1.700s bindLen=4.250s
[BT] animEnd switch skill=skill_a clip=idle from=Combo_Attack_02_All elapsed=1.700s animNorm=0.395 target=0.400 bindLen=4.250s reason=skill-end
[ANIMEND] t=2.00 anim=Idle norm=0.030 skillRunning=False casts=1 defers=1 switches=1 lastSwitchNorm=0.395
```

| 项 | 期望 | 实测 | 偏差 |
|---|---|---|---|
| 收招事件时刻 | — | 1.200s / 归一化 **0.282** | 原硬切点 |
| 实际切回 Idle 时刻 | 1.700s | 1.700s | 0 |
| 切回时 Combo 归一化进度 | **0.400** | **0.395** | -0.005（≈21ms / 1.3 帧 @60fps） |

0.395 在 0.400 ± 0.05 内；`defers=1` 证明 1.20s 的请求确实被挂起，而不是碰巧晚触发。
8 怪同屏 30s 的复测中，8 只怪各 6 次切回，`lastSwitchNorm` 全部为 **0.400**（`evidence/unity_swarm.log`）。

**自测**：`tests/AnimEndSelfTest.cs` 20 条，覆盖字段默认值/越界、`animEnd×clipLen` 换算、
1.20s 处闸门挂起、1.70s 到点、切回进度 0.400 ± 0.05、技能短于窗口时的立即切回分支。

### 复现

- 多技能历史两轮：构建 `-executeMethod BuildMultiSkill.Build`，运行 `/tmp/archer-player.app/Contents/MacOS/archer-unity`；
  对照 `evidence/unity_multiskill_anim.log`（第 1 轮修复前、第 2 轮最终代码）。
- animEnd：构建 `-executeMethod BuildAnimEnd.Build`，运行 `/tmp/archer-animend.app/Contents/MacOS/archer-unity`；
  对照 `evidence/unity_animend.log`；多技能回归对照 `evidence/unity_multiskill_regress.log`。
- 多怪同屏：构建 `-executeMethod BuildSwarm.Build`，运行 `/tmp/archer-swarm.app/Contents/MacOS/archer-unity`；
  对照 `evidence/unity_swarm.log`。

### 若 A 真按 Idle 长度算，会错多少（反事实）

`1.05 / 10.000 = 0.105`，而实测触达帧是 `0.247`，差 **0.142 归一化 ≈ 0.60s 动画**。
本节的 `lenMatch`（4.250 vs 10.000）会在命中的第一行就变 `false`——这就是要加长度校验的原因。
