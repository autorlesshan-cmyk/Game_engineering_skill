# 验收映射：任务书硬指标 → 本案例怎么验、证据在哪

所有判定只看**机器可复现的数据**；不通过就记不通过，不改判定标准。

| # | 任务书硬指标 | 本案例判定口径 | 数据字段（output/metrics.json） | 证据文件 |
|---|---|---|---|---|
| 1 | Unity batchmode 编译 0 error、案例可一键重跑 | `ApartmentBuild.Run` 退出码 0、`BUILD RESULT: Succeeded errors=0`、日志里 `error CS` 计数 0；`python3 scripts/run_case.py` 从预检到出图一条命令 | —（构建报告） | `evidence/unity-build.log`、`evidence/unity-build-report.json` |
| 2a | 穿墙次数 = 0 | 每帧对 8 怪 + 玩家做两种独立检测：①白盒盒体解析圆-矩形穿透深度 >5mm 记一帧；②`Physics.OverlapCapsuleNonAlloc` 命中的非楼板碰撞体记一帧。两者都必须为 0 | `global.wall_penetration_frames`、`global.physics_overlap_frames`、`global.max_penetration_m` | `evidence/run-raw.json`、`output/tracks.json` |
| 2b | 卡死次数 = 0（或如实记录并解释） | "有移动意图且非施法中，连续 1s 内位移 <6cm"记一次卡死事件（怪物与玩家同口径）；事件、时长、坐标都写盘点 | `stuck.events`、`stuck.seconds`、`stuck.per_agent`、`player_stuck` | `output/timeline.png`（✖ 标记）、`evidence/player-run.log` |
| 3 | 怪物至少穿过 10 个不同门洞 | 每次位置更新跨过 22 条接口里 passable 接口的中心线、且跨线点落在洞宽内 → 记一次穿越；按**不同接口**去重。同时给出更严格的 door-kind 子集数量（D01–D10 + K03 共 11 条中的实际穿越数；本次为 8） | `door_summary.distinct_by_monsters`、`distinct_by_monsters_list`、`distinct_door_kind_by_monsters`、`per_door[*]` | `output/map-coverage.png`、`output/tracks.json` |
| 4 | `output/metrics.json` 含全部指标 | `space / run / global / stuck / door_summary / casts_hits / rooms / agents / player / checks` 十组；`verify.py` 逐字段检查 | 整个文件 | `output/verify-report.json` |
| 5 | 四张图由脚本生成 + 机器校验 | `plot_case.py` Pillow 自绘；`verify.py` **重新读回 PNG** 断言：格式、尺寸（画布常量独立重算）、文件大小、颜色多样性、精确颜色像素（8 怪色/门色/热力色/施放/命中/状态色）、四图互不相同 | `output/verify-report.json.png.*` | `output/*.png`、`output/verify-report.json` |
| 6 | README 有 500 字以内的案例叙述 | `README.md` 的「案例叙述（≤500 字）」一节；包含"证明了什么 / 数据是什么 / 哪里不足" | — | `README.md` |
| 7 | tag `v1.0.0`；`game-engineering-skill` 跑 `./sync.sh --push` | 本包独立 git 仓库，commit + `v1.0.0` tag（不 push）；父仓库 `skills.tsv` 增加一行后同步提交 | — | 汇报里的 commit/tag、父仓库提交 |

## 图 4 的机器断言（verify_pngs）

| 图 | 尺寸断言 | 颜色断言（读回像素里必须精确出现） |
|---|---|---|
| `map-spawn.png` | 1175×1685 PNG | 8 个怪物色、玩家路线黑、玩家起点绿 |
| `map-tracks.png` | 1175×1685 PNG | 8 个怪物色（每条轨迹的颜色）、玩家轨迹灰 |
| `map-coverage.png` | 1175×1685 PNG | 门洞绿、开放边青、按 metrics 访问次数重算出的热力颜色 |
| `timeline.png` | 1680×1020 PNG | 施放三角红、命中蓝；每个实际出现过的状态条颜色 |

> 颜色断言用的是"图中必须存在该精确 RGB"，不是"看起来像"。画布尺寸在 `verify.py` 里独立重算，不信任绘图函数的返回值。

## 复跑命令

```bash
cd ~/Desktop/游戏技能集/01-代码/case-monster-apartment

# 全链路（预检 → 建 Unity 工程 → 编译 → 60s 仿真 → 汇总出图 → 机器校验）
python3 scripts/run_case.py

# 只重做 metrics/图/校验（复用上次播放器产物）
python3 scripts/run_case.py --reuse-raw

# 只重跑 60s（复用已编译播放器）
python3 scripts/run_case.py --skip-build
```

退出码：0 = 全部硬指标通过；1 = 有硬指标未通过（明细在 `output/verify-report.json` 的 `failures`）；2 = 环境/预检问题。

## 不造假的边界

- Unity `-batchmode -nographics` 下没有真实渲染，所以四张图**不是引擎截图**，而是 Pillow 读官方数据 + 运行数据自绘；README 已写明。
- 没有烘焙 NavMesh（batchmode 下不依赖它）：怪物移动用白盒盒体生成的可行走网格 + A*，每帧再做解析碰撞钳制；穿墙校验用**独立于移动路径**的解析穿透 + Unity 物理胶囊两条口径。
- 怪物之间、怪物与玩家之间没有物理碰撞（不做推挤/避让），只做位置与校验；这会影响"贴身站位"的真实度，不影响穿门/穿墙指标。
- 本案例只跑 1 局 60s，不是多 seed 统计；单局数据不能外推成"AI 稳定"。
