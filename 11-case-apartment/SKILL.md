---
name: case-monster-apartment
description: An end-to-end worked case that turns a real apartment floor plan into a Unity whitebox, puts 8 behavior-tree-driven monsters and one moving player-proxy inside it, runs a headless 60-second simulation that must really walk through doorways (no teleporting, no wall clipping), and produces metrics plus four machine-verified Pillow diagrams. Use when the user asks for an end-to-end case that connects plan → whitebox → monster AI → data/visualisation, or asks how to prove that the three separate skills actually work together. Do NOT use as a general-purpose level builder, a monster AI design skill, or an engine-agnostic benchmark; it deliberately depends on the two upstream packages plan-to-playable-whitebox-v2 and behavior-skill-v2.
compatibility: macOS + Unity 2022.3（batchmode，StandaloneOSX 播放器）+ Python 3（出图需要 Pillow；scripts/pybootstrap.py 会在当前解释器缺 Pillow 时自动找本机带 Pillow 的 python 重跑）。本包不复制上游代码：白盒几何数据与行为树运行时都通过符号链接进入临时 Unity 工程；上游包路径可用 CASE_WHITEBOX_DIR / CASE_BT_DIR 覆盖。
metadata:
  version: "1.0.0"
  status: "end-to-end verified on 2026-12-13 (Unity 2022.3.62f3c1 batchmode): compile 0 error; 8 monsters × 60s, wall penetration 0, physics overlap 0, stuck 0; monsters crossed 12 distinct passable interfaces (8 door-kind + 4 open); four PNGs generated and machine-checked"
---

# 幸福里 5-2002：从真实图纸到 8 怪 60 秒的端到端案例

这个 skill 不是新的生产能力，而是一条**被验证过能串起来的链**：

```
真实图纸（白盒包 plan.json / WbRoomsData.cs）
   ↓ 建空间（Unity 里铺 15 个房间的墙/门/窗，白盒口径）
   ↓ 放怪（行为树包 runtime + skill_a，8 只怪巡逻/追击/施放/回巡逻）
   ↓ 跑 60 秒（目标替身按预设路线走，怪物必须真的穿过门洞）
   ↓ 收数据（metrics.json / tracks.json / 四张图 / 机器校验）
```

它的价值在于**每一步都有独立可检查的证据**，而且复用两个上游包而不是重写：
白盒包提供几何与接口真值，行为树包提供树运行时与技能运行时，本包只补
"白盒几何上的导航/移动 + 案例宿主 + 运行数据/可视化"。

---

## 0. 什么时候用

| 该用 | 不该用 |
|---|---|
| 用户要"把图纸 → 白模 → 怪物 AI → 数据出图 串成一个案例" | 用户只要建白模（用 plan-to-playable-whitebox） |
| 要证明两个 skill 能协同、要一份能复跑的端到端验收 | 用户要设计怪物 AI/节点契约（用 monster-behavior-design） |
| 要一个"真实图纸 + 行为树 + 数据图"的演示/面试作品 | 用户要真实渲染、动画、商业品质关卡 |

## 1. 前置条件

- Unity 2022.3（`scripts/run_case.py` 复用白盒包 `scripts/unity_env.py` 探测，也可 `UNITY_EDITOR_PATH` 指定）；
- Python 3；四张图需要 Pillow（缺了会由 `scripts/pybootstrap.py` 自动切到本机带 Pillow 的 python，可用 `CASE_PYTHON` 指定）；
- 上游两个包与本包在 `01-代码/` 下同级（或用 `CASE_WHITEBOX_DIR` / `CASE_BT_DIR` 指过去）；
- 第一次跑会在 `/tmp/case-apartment-work` 建临时 Unity 工程；可用 `--work` 换目录。

## 2. 一键跑 + 每步验收

```bash
cd case-monster-apartment
python3 scripts/run_case.py
```

| 步骤 | 命令内动作 | 验收（机器可查） |
|---|---|---|
| 0 预检 | Python 用白盒数据建同口径网格，检查 8 出生点、巡逻点、玩家路线可达、玩家路线≥10 门洞 | `evidence/preflight.json` 无 problems |
| 1 装配 | 链接上游 `runtime/`、`WbRoomsData.cs`、`skill_a.json`；从 `plan.json` 生成接口 C#，从 `config/case.json` 生成参数 C# | `evidence/project-manifest.json`（含源文件 sha256） |
| 2 编译 | `Unity -batchmode -executeMethod ApartmentBuild.Run` 打 headless 播放器 | `BUILD RESULT: Succeeded errors=0`，日志 0 个 `error CS` |
| 3 仿真 | 播放器跑 60s：8 怪 + 1 目标，逐帧校验、0.1s 采样，写 `run-raw.json` | `evidence/player-run-report.json` |
| 4 汇总 | 生成 `metrics.json`、`tracks.json`、四张 PNG | 四图存在且尺寸正确 |
| 5 校验 | Pillow 读回 PNG 断言尺寸/大小/颜色；硬指标逐条判定 | `output/verify-report.json.all_pass = true` |

退出码 0 才代表全部硬指标通过；不通过会在 `failures` 里写"实际值 vs 期望值"。

## 3. 空间怎么来、怎么走

- **空间真值**：只读白盒包 `examples/real-rooms-5f/` 的 `WbRoomsData.cs`（72 个盒体、15 房间）与 `plan.json`（22 条接口）；
- **建墙**：案例 `ApartmentSpatial.BuildGeometry` 是白盒 `WbRooms.BuildGeometry` 同口径的 25 行移植（原方法是 private 且 `Start()` 自跑并退出，不能直接调用组件）；用 `ApartmentNavProbe` 在真实 Unity 里抽查房间中心/门洞中心/跨房间路径；
- **导航**：不烘焙 NavMesh。用白盒盒体生成"半径感知"的 50mm 可行走网格（胶囊半径 0.30 + 余量），A* 出路径，每帧再做解析圆-矩形碰撞钳制；
- **为什么**：上游 8 怪测试在无 NavMesh 时用 NavMeshAgent 回退成 transform 直线移动，会穿墙；本案例要在 batchmode 下真穿门洞，所以自己实现导航。白盒包只证明"接口能走通"，不提供寻路。

## 4. 行为怎么来

- 树：`ReactiveSelector[ Guard(SelectTarget, Sequence[MoveToTarget, Selector[CastBestSkill, Wait]]), Sequence[ReturnToSpawn, Patrol] ]`；
- 运行时：行为树包 `runtime/` 原样链接进 Unity 工程；技能用上游 `skills/skill_a.json`（冷却 3s、前摇 1.05s、判定 0.15s）；
- 宿主：案例 `ApartmentAgent` 只实现 `IBtAgent / ISkillHost / ISkillStateSource / ISkillMotionHost`，不复制运行时；
- **坑（已踩）**：`CastBestSkill` 在冷却中返回 Failure，若直接放在 Sequence 里会把追到一半的怪踢回巡逻；用 `Selector[CastBestSkill, Wait(0.4)]` 兜住冷却期。详见 `references/behavior-tree-mapping.md`。

## 5. 数据与图的口径

| 指标 | 定义 | 字段 |
|---|---|---|
| 穿墙 | 每帧两种独立检测：白盒盒体解析穿透 >5mm；Unity 物理胶囊重叠非楼板碰撞体 | `global.wall_penetration_frames` / `physics_overlap_frames` |
| 卡死 | 有移动意图且非施法中，连续 1s 位移 <6cm | `stuck.events` |
| 门洞 | 位置更新跨过 passable 接口中心线且跨线点落在洞宽内，按不同接口去重 | `door_summary` |
| 房间访问 | 进入 15 个房间矩形（小面积优先，未命名空间=过道） | `rooms` |
| 帧 | `targetFrameRate=60` 的 headless 空转帧率，**不代表真实渲染性能** | `run.fps_*` / `max_frame_ms` |

四张图：`map-spawn`（出生点+按 A* 规划的玩家路线）、`map-tracks`（0.1s 采样轨迹）、`map-coverage`（房间热力+门洞通过次数）、`timeline`（每只怪的施放/命中/未命中/卡住/状态）。

## 6. 复用边界（重要）

- 白盒：**只读** `WbRoomsData.cs` + `plan.json`；不改白盒包；
- 行为树：`runtime/` 与 `skill_a.json` 用符号链接，**零改动**；
- 本包独有：导航（网格/A*）、移动钳制、案例宿主、运行器、出图/校验脚本；
- 因此上游改数据/改运行时时，本案例重跑会自动跟随；本包不复制两份各自演化。

## 7. 已知不足（如实）

- batchmode `-nographics` 没有渲染：四张图是 Pillow 自绘，不是引擎截图；没有动画/美术；
- 没有烘焙 NavMesh，导航是解析网格（可解释、可复现，但不是 NavMesh 的品质）；
- 怪物之间/怪物与玩家之间没有物理推挤与避让（会重叠站位）；`Die/EnterStun` 是空实现；
- 只跑 1 局 60s，不是多 seed 统计；
- 12 个不同可通行接口是"怪物去过"的接口（door-kind 8 + 开放边 4）；更严格的 door-kind 子集是 8 个，D01/D02/D06 等尽端/侧门在本次配置下只有玩家穿过（没有为凑数改判定或挪怪），原因写在 README 的"不足"里。

## 8. 文件地图

```
README.md / SKILL.md            案例说明（含 500 字叙述）
config/case.json                怪物数、时长、出生点、巡逻点、玩家路线、AI 参数
scripts/run_case.py             一键链路（预检→装配→编译→仿真→汇总→校验）
scripts/case_model.py           读上游数据 + Python 同口径网格（预检/出图）
scripts/plot_case.py            四张图 + metrics/tracks 汇总
scripts/verify.py               硬指标判定 + PNG 回读断言
scripts/pybootstrap.py          Pillow 解释器引导
unity/case_scripts/             空间/导航/移动/怪物宿主/玩家替身/运行器
unity/editor/                   场景装配 + 打包 + 导航探针
unity/Resources/                案例树 JSON
references/                     白盒映射 / 行为树映射 / 验收映射
output/                         metrics.json、tracks.json、四张图、verify-report.json
evidence/                       Unity 编译/播放器/预检/校验原始日志
```
