# 验证清单：哪些已验、哪些待人工

> 本包区分"文本自洽"与"运行时已验证"。**没有任何一条运行时结论可以靠读文档得出。**
> 状态更新规则：只在真正执行过后才改成"通过"，未执行就写"待验证"。

## 环境基线

| 项 | 要求 | 当前状态 |
|---|---|---|
| Unity | 2022.3 LTS | 本机已装 2022.3.62f3c1 |
| Behavior Designer | 1.6.6（商业许可需自备） | 本机有 .unitypackage，未导入工程 |
| 示例工程 | 本包 `appendix/bd-sample/` | ✅ 已在 /tmp/dsh-bd-test 装配并编译 |

## 已验证（本次交付，可复跑）

| 项 | 验证方式 | 状态 |
|---|---|---|
| 脚本语法 | `python3 -m py_compile scripts/*.py` | ✅ 通过 |
| 制作单校验 | `python3 scripts/lint_recipe.py assets/recipe.example.json` | ✅ 通过（0 错误） |
| 版本握手 | `python3 scripts/version_gate.py assets/recipe.example.json` | ✅ 通过（2.12.0 匹配） |
| 生成三模式 | `scripts/apply_recipe.py --mode skip/create/update` | ✅ 行为符合预期（skip 不覆盖、create 拒绝、update 留 .bak） |
| 事务化写入 | 临时目录 + `os.replace` | ✅ 代码路径已跑通 |
| 术语扫描 | `python3 scripts/check_banned_terms.py .` | ✅ 无命中 |
| 单一描述源 | `python3 scripts/skill_manifest.py --write` | ✅ skill.json 由 frontmatter 生成 |
| 布局常量单一真源 | 文档只写原则，数值在 `scripts/layout_defaults.json` | ✅ 人工核对 |
| **行为评测（8 条）** | 独立子代理会话执行 + 主 agent 对照判定 | ✅ **8/8 通过**（单评判者，见 evals/results.json） |
| **自定义节点编译** | Unity 2022.3.62f3c1 批量模式 + BD 1.6.6 导入后编译 | ✅ **0 error**（2026-12-01） |
| **数据层 PlayMode 测试** | `-runTests -testPlatform PlayMode` | ✅ **3/3 通过**（ThreatTableTests） |
| **节点逻辑运行时测试** | `-executeMethod NodeSmoke.Run`（真实 Unity 运行时） | ✅ **9/9 通过**（选敌/保持/清空/校验/解锁/施法/硬直/命中/死亡） |

## 最小运行时（本次新增）

| 项 | 方式 | 结果 |
|---|---|---|
| 编译（零依赖） | `mcs runtime/*.cs tests/BtSelfTest.cs` | ✅ 无错误 |
| 自测 | 八套 `mcs` + `mono` | ✅ **213/213 通过**（127 + 多人同步 86 条） |
| 覆盖 | 组合 3 类、装饰 2 类、基础 4 个、战斗/目标 7 个、中断传播、重入复用、非法输入、demo 整树 | — |
| 多人同步 | `python3 scripts/run_tests.py --only MultiplayerSelfTest` | ✅ **86/86**（六场景 + 协议 + 换算） |
| 多人同步确定性 | `mono /tmp/net_probe.exe determinism` | ✅ 同输入两遍哈希轨迹一致；4 客户端 30s 收敛（`evidence/multiplayer_determinism.log`） |
| 多人同步乱序丢包 | `mono /tmp/net_probe.exe chaos` | ✅ 20% 丢包 + 20% 乱序后收敛（`evidence/multiplayer_chaos.log`） |

## 多人同步（v2.12 新增）

| 项 | 方式 | 结果 |
|---|---|---|
| 传输 | `runtime/Net/ITransport.cs` + 进程内总线（无 Unity / 无网络栈） | ✅ 自测覆盖 |
| 权威/预测 | `AuthoritativeServer` / `ClientPredictor` | ✅ 86 条断言，六场景全 PASS |
| 确定性 | FNV-1a 64 状态哈希；同输入两遍 | ✅ 终态与整条轨迹一致（4 客户端 30s 同） |
| **Unity 真实网络适配** | 需实现 `ITransport` 并接 Netcode/Mirror | ⚠️ **未做**，只有接口与接入清单 |
| **延迟补偿 / 反作弊 / 带宽优化** | — | ⚠️ **未做**，见 `docs/multiplayer.md` 未做清单 |

> 结论口径：多人同步是**玩法验证级**；不要用「有同步层」推断「可以上线联机」。

## Unity 接入（本次新增）

| 项 | 方式 | 结果 |
|---|---|---|
| 适配层编译 | Unity 2022.3 新工程导入 `runtime/` + `unity/` | ✅ 0 error |
| 场景实跑 | 编辑器脚本建场景 → 构建 macOS 播放器 → 运行 | ✅ **通过** |
| 观测日志 | `[BT] tree loaded` → `select Dummy threat=49.8` → `hit 1` ×3 → `hp=0` | ✅ 追击 + 命中全链路 |

播放器输出：`NODETEST RT: hp=0 moved=4.00 status=Running` —— 怪从 z=0 移动到 z≈2（`stopDistance 2.0`），三次命中把 100 血打到 0。

## 技能运行时（本次新增）

| 项 | 方式 | 结果 |
|---|---|---|
| 技能自测 | `mcs runtime/*.cs tests/SkillSelfTest.cs && mono` | ✅ **12/12** |
| 覆盖 | 阶段推进、事件时刻、命中在判定阶段、可取消点、打断、重入、非法输入 | — |
| Unity 实跑 | 播放器日志：`前摇→anim attack→vfx→判定→hit 25→收招→anim idle→end 0.90s` | ✅ |

## 打断与黑板（本次新增）

| 项 | 方式 | 结果 |
|---|---|---|
| 自测 | `mcs runtime/*.cs tests/ReactiveSelfTest.cs && mono` | ✅ **8/8** |
| 覆盖 | Guard 中断+复位、ReactiveSelector 抢占、黑板写读/自增/`$引用`、子节点数校验 | — |
| Unity 实跑 | 日志：有目标 → `chasing`；清目标 → 立即 `fallback-patrol`（未等 5s） | ✅ |

## 巡逻与技能位移（本次新增）

| 项 | 方式 | 结果 |
|---|---|---|
| 自测 | `mcs runtime/*.cs tests/TodoSelfTest.cs && mono` | ✅ **9/9** |
| 覆盖 | Patrol 持续 Running/调用宿主、move 在冲刺阶段触发、打断即停、无 move 不触发 | — |
| Unity 实跑 | 日志：巡逻 → 选敌 → 前摇 → 冲刺（dash 3m）→ 判定（34 伤害）→ 目标丢失 → 回巡逻 | ✅ |
| 仇恨可视化 | `OnDrawGizmos` 画仇恨线与当前目标 | ✅ 编译通过（Scene 视图生效，未截图） |

## 真实资产验证（2026-12-05）

| 项 | 方式 | 结果 |
|---|---|---|
| 资源导入 | 39,194 面 / 94 骨骼 / 505 动作 | ✅ 无错误 |
| 判定帧定位 | Blender 骨骼速度峰值 | ✅ 第 64 帧 / 1.05s / 0.247 |
| 动画-技能对齐 | Unity 播放器实测 `normalizedTime` | ✅ 0.242 / 0.247，误差 ≤ 1 帧 |

详见 `docs/animation-alignment.md`。

## 完整游戏流程（2026-12-05，构建播放器）

| 环节 | 证据 |
|---|---|
| 巡逻 | `patrol reached 1` |
| 发现目标 | `select Dummy threat=50` |
| 追击 | 位置 `(-0.7,0,0.3)` → `(-0.3,0,3.5)`，移动 3.7m |
| 技能三连 | 三次 `hit 1 animNorm=0.247`，hp 30→20→10→0 |
| 目标死亡 | `target lost` |
| 回巡逻 | `patrol reached 0 / 1` |

## 多怪同屏 × 30s（2026-12-07，v2.9）

| 项 | 方式 | 结果 |
|---|---|---|
| 场景 | `BuildSwarm` 生成 8 只 `9CG_Archer` prefab + 中心目标 | ✅ `agents=8` |
| 树 | `ReactiveSelector[Guard(SelectTarget, Sequence[MoveToTarget, CastBestSkill]), Patrol]` | ✅ 8 个 `tree loaded` |
| 运行 | 无头播放器 30s | ✅ t=30.00 自行退出，墙钟 31.084s |
| 帧时间 | 每秒 `Time.deltaTime` / `frameCount` / 平均 / 最差 | ✅ 总平均 **0.21ms**（4702fps）；总最差 **20.00ms**（启动首帧），稳态最差 **5.10ms** |
| 施放 / 命中 | 8 只怪累计计数 | ✅ **56 施放 / 48 命中**（8 次施放刚开始、尚未到 1.05s 判定帧） |
| 空引用 / 异常 | 全日志扫描 + 探针 `Application.logMessageReceived` | ✅ **0** |
| NaN 位置 | 每帧检查 8 只怪位置 | ✅ **0 帧** |
| 堆叠 | 每帧两两距离 < 0.5m | ✅ **0 帧**，最小距离 1.377m（理论站位 2×1.8×sin(π/8)） |
| 引擎提示 | 场景未烘焙 NavMesh | 8 条 `Failed to create agent because there is no valid NavMesh`；适配层按设计走 transform 直线移动，8 只都到达并命中 |
| 证据 | `evidence/unity_swarm.log` | ✅ 原始日志摘录（仅过滤引擎启动/Shader/内存行） |

## animEnd 动画覆盖（2026-12-07，v2.9）

| 项 | 方式 | 结果 |
|---|---|---|
| 字段解析 | `SkillParser.Parse` | ✅ 默认 1.0；越界/NaN 报错；`animEnd×clipLen` 换算 |
| 纯逻辑自测 | `tests/AnimEndSelfTest.cs` | ✅ **20/20** |
| 单怪端到端 | `BuildAnimEnd` + `skill_a.animEnd=0.4` | ✅ 1.200s 的 idle 请求挂起（归一化 0.282），1.700s 切回（**0.395**，目标 0.400，容差 ±0.05） |
| 多怪复测 | 8 只怪各 6 次切回 | ✅ `lastSwitchNorm` 全部 **0.400** |
| 多技能回归 | `BuildMultiSkill` + 12s 播放器 | ✅ A/B 命中 `lenMatch` / `clipMatch` 全 `true`，`ANIM MISMATCH` 0；A 第二次切回 0.400 |
| 证据 | `evidence/unity_animend.log` | ✅ 原始日志摘录 |

## 技能编辑器（2026-12-13，v2.11）

| 项 | 方式 | 结果 |
|---|---|---|
| 编辑器编译 | Unity 2022.3.62f3c1 `-batchmode -executeMethod SkillEditorCompileProbe.Run` | ✅ **0 error**；`Assembly-CSharp-Editor` 7 个源文件；证据 `evidence/unity_skill_editor_compile.log` |
| 编辑器 ↔ 手写 JSON 等价 | `SkillEditorBatchTests.Run`：从零生成 vs 手写基准 | ✅ 除格式空白外逐 token 等价，规范化 SHA256 一致，**逐字节相同**（786 bytes） |
| 逐字段比对 | 模型 ID/属性/阶段/事件/args | ✅ 0 diff |
| 运行时语义一致 | 运行时 `SkillParser` 分别解析两份文本 | ✅ 0 diff |
| 幂等（载入→保存） | `melee_01` / `skill_a` / `skill_b` / `editor_sword_dance` 逐文件 | ✅ 4/4 逐 token 等价、回读字段无变化 |
| 校验门禁 | 空 ID / animEnd 越界 / 时长为 0 / 负冷却 / 事件越界 / 零阶段 / 空名称 | ✅ 全部拦截；非法模型 `SaveFile` 拒绝写盘 |
| 保存回读 | `SaveFile` → 文件 token 等价 → `LoadFile` 字段一致 | ✅ |
| 运行时真实加载 | `SkillBook.AddJson` → `TryCast` → 事件 / 冷却 | ✅ 施放正常结束、hitbox 触发、冷却 1.4s（t=2.0s 时） |
| 运行时一致性 | 所有现有技能逐字段对比 `SkillParser.Parse` | ✅ 4/4 |
| 汇总 | `SkillEditorBatchTests` 44 条断言 | ✅ **ALL PASS (44/44)**，证据 `evidence/equivalence_test.log` |
| `run_tests.py` | 新增 `EditorArtifactSelfTest` 14 条 / `MultiplayerSelfTest` 86 条 | ✅ **213/213**（八套） |
| 编辑器 UI 手动点选 | 需要人在 Unity 里点按钮 | ⏳ **未自动化**（batchmode 无 GUI；UI 只做编译验证与代码审查） |

## 三个静默失败

见 `docs/silent-failures.md`：`anim.Play` 状态名、`SetDestination` 返回 false、Unity 假 null。

## 节点契约的证据等级

| 类别 | 条数 | 证据等级 | 说明 |
|---|---|---|---|
| 自定义节点（DSH） | 10 | **实测**（9/9，外加编译） | 见 NodeSmoke |
| BD 纯语义节点 | ~10 | 文档级 desk-check | 语义直观，未逐条跑 |
| BD 组合/装饰/条件 | ~15 | desk-check，**待人工** | 必须真实树才能判，见 [contract-verification-plan.md](contract-verification-plan.md) |
| Unity API 包装 | 22 | API 文档级 | 语义由 API 决定 |

程序化建树的 5 条路径全部失败，因此不再假装能自动覆盖——原因与记录在计划文件里。

## 待人工验证（必须在 Unity 里做）

| # | 验证项 | 怎么做 | 通过标准 |
|---|---|---|---|
| V1 | 示例工程能打开并进入 Play | 用 2022.3 打开 `appendix/bd-sample/`，导入 BD | 无报错，场景可运行 |
| V2 | 基础追击闭环 | 玩家进入感知范围 | 怪物追击并在范围内攻击 |
| V3 | 判定前侧移可躲避 | 在判定帧前移出半径 | 不产生命中 |
| V4 | 目标切换 | 构造第二个更高威胁目标 | 按需求切换或保持 |
| V5 | 中断后状态清理 | 攻击中打断，再进入 | 无残留目标 / 动画状态 |
| V6 | 对象池复用 | 销毁后再次生成 | 第二个实体行为正常 |
| V7 | 整棵树调度 | 搭场景后点 Play | **部分通过**：编辑器 Play 日志确认 BD 调度执行到自定义节点（`[DSH] SelectTargetByThreat` 打出）；目标的选中/保持/失效由 `NodeSmoke` 9/9 覆盖。播放器构建中 BD 未把行为注册进 BehaviorManager（探针实测 trees=0），已定位为 BD 启动前提问题，非节点问题 |
| V8 | `ReturnToSpawn` | 需要带 NavMesh 的场景 | 到达出生点返回 Success |
| V9 | 技能编辑器手动流程 | 打开 `Tools → DSH → 技能编辑器`，新建技能 → 改字段 → 故意填错 → 校验阻止保存 → 修正后保存 | 错误字段红字高亮、不可保存；保存后重新打开内容一致 |
| V10 | 技能编辑器运行时提示 | 选中 `skills/skill_a.json`，看底部「运行时 SkillBook 加载 OK」 | 显示 id/阶段数/总时长/cooldown/animEnd，无字段差异 |

## 不做的事（明确声明）

- 不声称"已通过实机验收"。
- 不把官方文档转述当成实测结果。
- 不在没有 BD 许可的环境里声称生产模式可用。
