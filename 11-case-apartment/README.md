# case-monster-apartment

**真实图纸 → 白盒空间 → 怪物行为 → 数据与可视化**，一条命令跑完的端到端案例。

用白盒包（`plan-to-playable-whitebox-v2`）里"幸福里 5-2002"这套 15 房间的真实图纸数据建 Unity 白盒，
用行为树包（`behavior-skill-v2`）的运行时驱动 8 只怪，让 1 个"玩家替身"按预设路线在房间里走，
怪物必须**真的穿过门洞**（不传送、不穿墙）去追它，跑 60 秒，采集数据、出四张图、机器校验。

```bash
cd case-monster-apartment
python3 scripts/run_case.py     # 预检 → 建 Unity 工程 → 编译 → 导航探针 → 60s 仿真 → 数据/出图 → 校验
```

退出码 0 = 全部硬指标通过（明细见 `output/verify-report.json`）。

---

## 案例叙述（≤500 字）

这个案例证明：真图白盒、行为树运行时、数据可视化三份独立产物，可以串成一条每步都有机器证据的链，且不重写任何一边。

空间来自真实户型图：22 条冻结接口与 15 个房间矩形，同一份白盒数据在 Unity batchmode 铺成 72 个墙/窗盒体。8 只怪跑同一棵行为树（巡逻→发现→追击→施放→回巡逻），技能用上游 `skill_a`，移动用白盒几何上的 50mm 可行走网格 + A*，每帧解析碰撞钳制；玩家替身走遍 15 个房间。

60 秒实测：3474 帧、平均 57.9 FPS；穿墙 0、物理重叠 0、窗洞穿越 0、卡死 0；怪物穿门洞 114 次、覆盖 12 个不同可通行接口（door-kind 8 + 开放边 4），玩家另穿 26 次、合计 15 个；施放 89 次、命中 41 次。四张图 Pillow 自绘，校验脚本读回 PNG 断言尺寸/大小/颜色。

不足：batchmode 无渲染，图不是引擎截图；无 NavMesh 与物理推挤；只跑 1 局 60s；次卫、厨房西侧、入户只有玩家穿过——严格只数 door-kind 是 8 个、没到 10，未改判定。

---

## 为什么做这个案例

三个包各自都"能跑"：白盒包能按图建 15 房间并双向实测接口；行为树包能 8 怪同屏 30s、有 213 条自测；可视化脚本能出平面图。但缺一个**从图纸一路到数据图**的作品：

- 单独看白盒：不知道"空间真的能支撑玩法吗"；
- 单独看行为树：无 NavMesh 时上游适配层会退化成直线移动，直接穿墙（见上游 `evidence/unity_swarm.log` 里 8 条 NavMesh 报错）；
- 单独看数据图：没有可复现的来源。

本案例补的正是中间那层：**白盒几何上的导航/移动 + 案例宿主 + 运行数据/出图**，并把每一步的验收写成脚本。

## 链路与每步验收

| 步骤 | 动作 | 产物 | 验收 |
|---|---|---|---|
| 0 预检 | Python 用白盒数据建同口径网格，检查 8 出生点/巡逻点/玩家路线可达、玩家路线 ≥10 门洞 | `evidence/preflight.json` | problems 为空 |
| 1 装配 | 链接上游 `runtime/`、`WbRoomsData.cs`、`skill_a.json`；从 `plan.json` 生成接口 C#、从 `config/case.json` 生成参数 C# | `evidence/project-manifest.json` | 源文件 sha256 记录在案 |
| 2 编译 | Unity batchmode：`ApartmentBuild.Run` 打 headless 播放器；`ApartmentNavProbe.Run` 做几何/导航抽查 | `evidence/unity-build.log`、`evidence/nav-probe.log` | `BUILD RESULT: Succeeded errors=0`，0 个 `error CS`，27 条 `[NAV]` |
| 3 仿真 | 无头播放器跑 60s：8 怪 + 1 目标，逐帧校验、0.1s 采样 | `output/run/run-raw.json`、`evidence/player-run.log` | 播放器退出码 0、写出 raw |
| 4 汇总 | `metrics.json`、`tracks.json`、四张 PNG | `output/` | 四图尺寸正确 |
| 5 校验 | Pillow 读回 PNG；硬指标逐条判定 | `output/verify-report.json` | `all_pass=true` |

## 本次运行的数据

数据来源：`output/metrics.json`（由播放器 `output/run/run-raw.json` 汇总），环境 Unity 2022.3.62f3c1 / macOS arm64 / batchmode `-nographics` / targetFrameRate=60。

| 指标 | 值 |
|---|---|
| 仿真 | 60.01 s / 3474 帧 / 平均 57.9 FPS / 最低 1s 窗口 56.1 FPS / 最大帧 33.3 ms |
| 穿墙 | 解析点内检测 **0 帧**（最大穿透 0.000 m）＋ Unity 物理胶囊重叠 **0 帧**；窗洞穿越 **0** |
| 卡死 | **0 次** / 0.0 s（怪物与玩家同口径） |
| 门洞 | 怪物 **114 次**，覆盖 **12 个不同可通行接口**（door-kind 8 + open 4）；玩家 26 次；合计 15 个接口 |
| 战斗 | 施放 **89** 次 / 命中 **41** 次 / 未命中 48 次 |
| 房间 | 15/15 房间均有访问；怪物轨迹合计 544 m；玩家走完 57 个路点、107 m |
| 导航 | 50mm 网格 334×510，可行走 129145 格；白盒盒体 72 个，碰撞体 77 个 |

### 四张图

| 图 | 内容 |
|---|---|
| ![map-spawn](output/map-spawn.png) | **map-spawn.png**：平面图 + 8 只怪出生点 + 玩家路线（按 A* 规划，穿门洞） |
| ![map-tracks](output/map-tracks.png) | **map-tracks.png**：所有怪物 0.1s 采样轨迹叠加平面图，按怪物着色 |
| ![map-coverage](output/map-coverage.png) | **map-coverage.png**：15 房间访问热力图 + 每个门洞的怪物/玩家通过次数 |
| ![timeline](output/timeline.png) | **timeline.png**：60s 时间轴，每只怪的 施放▲ / 命中● / 未命中× / 卡住✖ / 状态条 |

四张图都由 `scripts/plot_case.py`（Pillow）从 `plan.json + WbRoomsData.cs + config/case.json + run-raw.json` 自绘，
风格对齐白盒包的 `examples/real-rooms-5f/visual/`。**它们不是引擎截图**：batchmode + nullrhi 不渲染，这一点在验收映射里写明。

## 空间怎么来的（复用，不复制）

- 几何/接口只读白盒包：`WbRoomsData.cs`（72 盒体、15 房间）与 `plan.json`（22 条接口）通过**符号链接**进临时 Unity 工程；
- 建墙循环是白盒 `WbRooms.BuildGeometry` 的同口径移植（原方法是 private 且 `Start()` 自跑后 `Quit`，不能直接复用组件）；用 `ApartmentNavProbe` 在真实 Unity 里抽查房间中心、门洞中心、曾被卡住的门框点与 4 条跨房间路径；
- 导航不用 NavMesh：白盒盒体 → 半径感知 50mm 网格 → A* → 每帧解析圆-矩形钳制；穿墙校验走**独立于移动路径**的两条口径（解析穿透 + Unity 物理胶囊）；
- 详见 `references/whitebox-mapping.md`。

## 行为怎么来的（复用，不复制）

- 行为树运行时 `behavior-skill-v2/runtime/` **整目录**符号链接进工程，零改动；技能用上游 `skills/skill_a.json`；
- 树：`ReactiveSelector[ Guard(SelectTarget, Sequence[MoveToTarget, Selector[CastBestSkill, Wait]]), Sequence[ReturnToSpawn, Patrol] ]`；
- 案例只实现运行时的宿主接口（`IBtAgent / ISkillHost / ISkillStateSource / ISkillMotionHost`）；
- 一个真实的坑：`CastBestSkill` 冷却中返回 Failure，若直接放 Sequence 会把追到一半的怪踢回巡逻；用 `Selector[CastBestSkill, Wait(0.4)]` 兜住冷却期；
- 与上游 Unity 8 怪适配层的差异、以及 `animEnd/Net` 等未验证项见 `references/behavior-tree-mapping.md`。

## 一键复跑 / 机器校验

```bash
python3 scripts/run_case.py              # 全链路（会编译 Unity 播放器；首次约 2 分钟）
python3 scripts/run_case.py --reuse-raw  # 复用上次播放器产物，只重做 metrics/四图/校验（约 1 秒）
python3 scripts/run_case.py --skip-build # 复用已编译播放器，只重跑 60s 仿真
```

- 缺 Pillow 时 `scripts/pybootstrap.py` 会自动找本机带 Pillow 的 python 重跑同一命令（也可 `CASE_PYTHON=...` 指定）；
- 上游包路径可用 `CASE_WHITEBOX_DIR` / `CASE_BT_DIR` 覆盖；
- 临时 Unity 工程默认在 `/tmp/case-apartment-work`（可用 `--work` 改）；包里不存 `Library/`。
- 机器校验：`output/verify-report.json`；人类可读版：`evidence/verify.log`。

## 目录

```
README.md / SKILL.md            说明（本文件是案例说明；SKILL.md 是 skill 入口）
config/case.json                怪物数、时长、出生点、巡逻点、玩家路线、AI 参数
scripts/run_case.py             一键链路
scripts/case_model.py           读上游数据 + Python 同口径网格（预检/出图共用）
scripts/plot_case.py            metrics/tracks 汇总 + 四张图
scripts/verify.py               硬指标判定 + PNG 回读断言
scripts/pybootstrap.py          Pillow 解释器引导
unity/case_scripts/             空间(ApartmentSpatial)/导航(ApartmentNav)/移动(Base)/怪物宿主/玩家替身/运行器
unity/editor/                   场景装配 + 打包(ApartmentBuild) + 导航探针(ApartmentNavProbe)
unity/Resources/Trees/          案例行为树 JSON
references/                     白盒映射 / 行为树映射 / 验收映射
output/                         metrics.json、tracks.json、四张图、verify-report.json、run/run-raw.json
evidence/                       Unity 编译/播放器/导航探针/预检/校验原始日志
```

## 不足与未做项（如实）

1. **不是渲染**：`-batchmode -nographics` 下没有画面；四张图是 Pillow 自绘，不是引擎截图。没有动画、没有美术资源。
2. **没有烘焙 NavMesh**：导航是解析网格 + A* + 碰撞钳制。可复现、可解释，但不是 NavMesh 品质（没有 off-mesh link、没有流场/避让）。
3. **没有物理推挤**：怪物之间、怪物与玩家之间不碰撞，会重叠站位；`Die/EnterStun` 是空实现，技能没有控制效果。
4. **单局数据**：只跑 1 局 60s，不是多 seed 统计；行为在帧时序上有非确定性（同类配置重跑，门洞覆盖会在 11–12 个之间波动）。
5. **door-kind 覆盖不足**：怪物覆盖 12 个可通行接口里有 8 个是 door-kind；次卫(D06)、厨房西侧(D02)、入户(D01) 在本次配置下只有玩家穿过。原因是这些是尽端/侧门房间，怪物在门口/墙边已进入攻击距离或被目标甩开，没有进去。**没有为了让数字好看去改判定或挪怪**。
6. **FPS 不代表渲染性能**：60 是 `Application.targetFrameRate` 上限，空场景空转的头显帧率只说明仿真本身的开销（~57 FPS、最大帧 ~33.3ms 来自 A* 重寻路与启动抖动）。
7. **未做**：多人同步（`runtime/Net` 编译进去但未使用）、动画对齐（`animEnd`）、技能编辑器、技能数值平衡、真正的玩家输入。

## 环境

- Unity 2022.3.62f3c1（batchmode；打包目标 StandaloneOSX）
- macOS（本案例在 macOS arm64 上验证；`ApartmentBuild` 目前固定打 `StandaloneOSX`，要跨平台需改 `BuildTarget`）
- Python 3 + Pillow（出图/校验）；Unity 探测复用白盒包 `scripts/unity_env.py`
- 上游两个包需与本包同级放在 `01-代码/` 下（或用环境变量指过去）
