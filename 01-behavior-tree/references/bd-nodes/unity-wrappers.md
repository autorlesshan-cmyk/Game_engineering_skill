# 高频 Unity 包装节点（Behavior Designer 1.6.6）

> BD 自带约 490 个 Unity API 包装 Task。本页只收录**怪物 AI 最常用的 22 个**，便于查字段与返回，不追求覆盖。
> 证据状态：**desk-check**（语义由 API 直接给出，仍未逐个实测）。不摘录源码。

| 节点路径 | 输入 / 前置 | 写入 / 副作用 | 返回与更新 | 退出 / 中断清理 | 证据 |
|---|---|---|---|---|---|
| `Animator/SetTrigger` | 目标可选、参数名 | 触发一次 Trigger | Success；Animator 缺失 → Failure | 无 | desk-check |
| `Animator/SetBoolParameter` | 目标、参数名、值 | 改 Animator 参数 | Success / 缺失 Failure | 无 | desk-check |
| `Animator/SetFloatParameter` | 同上 | 同上 | 同上 | 无 | desk-check |
| `Animator/CrossFade` | 状态名、时长 | 切换动画状态 | Success | 无 | desk-check |
| `Animator/Play` | 状态名、层、归一化时间 | 播放状态 | Success | 无 | desk-check |
| `Animator/WaitForState` | 状态名、层 | 无 | 进入该状态前 Running，进入后 Success | 中断时停止等待 | desk-check |
| `NavMeshAgent/SetDestination` | 目标点 | 设置寻路目标 | Success / 无 Agent Failure | 无 | desk-check |
| `NavMeshAgent/SetSpeed` | 速度 | 改移动速度 | 同上 | 无 | desk-check |
| `NavMeshAgent/SetStoppingDistance` | 距离 | 改停止距离 | 同上 | 无 | desk-check |
| `NavMeshAgent/Stop` | — | 停止移动 | 同上 | 无 | desk-check |
| `NavMeshAgent/Resume` | — | 恢复移动 | 同上 | 无 | desk-check |
| `Transform/SetPosition` | 目标、位置 | 直接改坐标 | Success | 无（注意：会绕过寻路） | desk-check |
| `Transform/LookAt` | 目标、看向对象 | 立即转向 | Success | 无 | desk-check |
| `Transform/Translate` | 目标、方向 | 逐帧位移 | Success | 无 | desk-check |
| `GameObject/SetActive` | 目标、布尔 | 显隐 | Success | 无 | desk-check |
| `GameObject/Instantiate` | 预制体、位置、旋转 | 生成实例 | Success | 无 | desk-check |
| `GameObject/Destroy` | 目标 | 销毁 | Success | 无 | desk-check |
| `AudioSource/Play` | 目标、音频片段 | 播放 | Success / 无源 Failure | 无 | desk-check |
| `ParticleSystem/Play` | 目标 | 播放粒子 | Success | 无 | desk-check |
| `Math/RandomInt` | 范围 | 写入随机值 | Success | 无 | desk-check |
| `SharedVariables/CompareSharedObject` | 两个变量 | 无 | 相等 Success，否则 Failure | 无 | desk-check |
| `Physics/CheckCollision` 类（如存在） | 目标、层、半径 | 可能写入命中对象 | 命中 Success，否则 Failure | 无 | desk-check，待核字段 |

## 使用提醒

- `Transform/SetPosition` 与 `Translate` 会**绕过 NavMesh**，用它们做位移容易出现穿墙、卡地形。
- Animator 类节点只改参数/状态，**不保证动画事件已触发**；判定时机应单独由 `HitBox` 这类节点控制。
- 包装节点的"目标为空时使用自身"是 BD 的惯例，但个别节点要求显式指定，用前先看 Inspector 提示。
