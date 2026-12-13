# plan-to-playable-whitebox

Turn a building floor plan into a **walkable Unity whitebox**, then prove it matches the drawing.

把建筑平面图变成**可走访的 Unity 白模**，并证明它和图纸一致。

---

## 核心思路

大部分"按图搭白模"的问题不在建模，而在两件事：

1. **真值和成品混在一起**——一边建一边"看着补"，最后没人能说清哪扇门是图上有的；
2. **只测一个方向**——门能从客厅走到走廊，不代表能从走廊走回来（门槛、封墙、碰撞层）。

这个 skill 用两条硬规则解决：

```
生成前冻结接口清单（独立于场景）
        ↓
按图推导构件（共墙唯一覆盖者 → 统一扣洞 → 拆件）
        ↓
在场景里双向实测 + 证据文件
        ↓
脚本对账：漏测 / 额外 / 双向不符 / 缺落脚面 / 待核
```

## 能做什么

| 输入 | 输出 |
|---|---|
| 户型图 / 楼层图（带或不带尺寸） | 标定依据、接口清单、空间蓝图 |
| 同一张图的多层版本 | 楼层配准、共用轴网、层间接口、楼梯推算、双层白模 |
| 已有白模场景 | 对账报告：哪些接口没测、哪些不符 |

## 用法

```bash
# 对账：原图清单 vs 实测清单（单层平铺 / 多层嵌套都支持）
python scripts/check_interfaces.py examples/plan/interfaces.json examples/measured/interfaces.json
# 多层（两层 + 楼梯）：plan.json 直接是 {"floors":[{level, rooms, walls, interfaces}]}
python3 scripts/check_interfaces.py examples/schmidt-2f/plan.json examples/schmidt-2f/measured.json
# → 对账通过（exit 0）或列出待处理项（exit 1）

# 脚本自测（11 个场景，含多层嵌套；Windows 用 python）
python3 scripts/selftest.py

# Unity 路径不写死：探测本机安装（macOS / Windows / Linux）
python3 scripts/unity_env.py            # 人类可读
python3 scripts/unity_env.py --editor   # 只输出编辑器路径
```

## 验证状态（如实标注）

| 项 | 状态 |
|---|---|
| 对账脚本 | ✅ 8/8 自测（通过/漏测/额外/双向不符/缺落脚面/待核/无证据/非法输入） |
| 示例对账 | ✅ `examples/` 跑通 |
| 空间规则 | ✅ 已通用化（默认值可替换） |
| 真实图纸标定 | ✅ 幸福里 5-2002：横向链 14860、纵向链 12995，**两条链都闭合** |
| **整层装配 + 对账** | ✅ **10/10 接口双向通过**（14860×12995，外墙 4 + 主隔墙 6，门洞 0.9~1.2m、过梁 2.1~2.8m），`check_interfaces.py` 对账通过（`examples/floor-5f-map/`；原 8 接口参考实现 `examples/floor-5f/` 复跑仍 8/8） |
| **真实 15 房间装配 + 对账** | ✅ **22/22 接口双向通过**（门 11 / 窗 6 / 开放边 5；pass 16、block 6、unknown 0），15 个房间全部按图建成，实墙反向自检 10/10，`check_interfaces.py` 退出码 **0**（`examples/real-rooms-5f/`） |
| **三项待核（U01/U02/U03）** | ✅ 已按 PDF 矢量取证：K02 厨房西侧无土建墙（pass，FF2 柜体线不建墙）、K03 洗手区/公卫漏读 FF2 隔断+750 门（改判 door pass）、D09 主卫隔断实际在 x=5608~5727（推拉门 pass，原推断墙偏西 506mm）；证据 `examples/real-rooms-5f/evidence/unknowns_resolution.md` + 3 张矢量叠图 |
| **多层（两层 + 楼梯）** | ✅ **34 条接口全部通过（33 条胶囊双向 + 楼梯上行/下行实走）+ 15/15 空间连续走访**：Wikimedia Commons CC BY-SA 4.0 的 1958 两层住宅矢量图（Schmidt-Lademann House，`references/multi-floor-source.md`），1F/2F 共 34 条接口（门 7+7、开放边 3+1、窗 8+7、楼梯 1），`check_interfaces.py` 退出码 **0**；楼梯 12 级 ×225mm：上行 2.31s（脚底 0.14→2.75m）、下行 2.33s（2.75→0.24m），全程不传送；134 路点 168.8m 走访 15 空间 0 卡点（证据 `examples/schmidt-2f/evidence/`） |
| **Play 连续走访** | ✅ **15/15 房间步行到达**（CharacterController r=0.30 / h=1.80 / 脚底 y=0.10；RUN A 59 站点 175.4m / 152.0s，RUN B 入户→主卧→入户 38.0s，卡住 **0** 次；16 条可通行接口全部走过，最紧 5F-D06 与 5F-K03 均 750mm、体表净距 36mm，靠 skin 0.08 贴框通过）；证据 `examples/real-rooms-5f/evidence/walkthrough.log` + `walkthrough_path.png` |
| 尺寸链 vs 图面核对 | ⚠️ 右段纵向链有 3 条线（8160/8270/9855）与图面墙体差 105~310mm，模型以图面实测线为准并在 `examples/real-rooms-5f/rooms.md` §5 记录 |
| **视觉证据（v2.5）** | ✅ 两个案例各出 3 张可目检 PNG（`overlay` / `interfaces` / `walkthrough`）+ `visual-report-<case>.md`；机器校验 **64/64 项 PASS**（Pillow 解码/尺寸/颜色/大小断言）；图纸墙线↔白模墙 p50 = **0.2mm**（5F）/ **0.6mm、0.0mm**（1F/2F），标黄处逐条列入报告；**未做 Unity 俯视真渲染**（如实省略） |
| 行为评测 | ⏳ 6 条用例已定义，见 `evals/` |

> **Play 连续走访是怎么做的**：`WbWalkthrough` 场景 = 5 楼板 + 72 墙块 + 1 个 CharacterController（不是胶囊扫掠）。
> 路线由“15 个房间中心 + 22 条已冻结接口中 16 条可通行接口（11 门 + 5 开放边）的门洞中心”组成，段内直线、卡住才左右微调、全程不传送；
> 先逐间走完 15 间，再单独做 入户→主卧→入户。同一角色还做了撞实墙自检（直线 1.55m 只走 0.89m），
> 证明“走通”不是“没碰撞”。逐腿/逐房间/卡点见 `walkthrough.log`，2D 轨迹见 `walkthrough_path.png`，
> 汇总见 `rooms.md` §9。

## 视觉证据（v2.5.0）

数值/日志/哈希之外，补一套**能直接用眼睛核对**的证据：每个案例三张 PNG，全部由脚本按同一标定坐标系
从 `plan.json` / `spec.py` / `measured.json` / 图纸矢量源投影生成，不是手工截图。

| 图 | 内容 | 一眼看什么 |
|---|---|---|
| `overlay-<case>.png` | 图纸矢量线稿（蓝，半透明）叠加建成墙体俯视投影（橙；窗=青绿） | 墙位/门洞对不对得上；**黄色 = 250mm 内找不到对应**（图纸有、白模没有，或反过来） |
| `interfaces-<case>.png` | 接口按实测结果上色：**绿=可通行 / 红=阻挡 / 黄=与图纸不一致 / 灰=缺测**；色条长度=洞口宽度，标注=接口 ID | 哪个门/窗判错了，一条一条对 |
| `walkthrough-<case>.png` | 走访轨迹叠加平面图（单层=Unity 逐帧路径；多层=展开后的连续路线）+ 房间到达点/卡点 | 路线覆盖、卡点、楼梯上下行 |

生成（需要 Pillow；一条命令跑全部案例）：

```bash
# 全部带 visual.json 的案例
python3 scripts/render_plan_overlay.py --all
# 或单案例
python3 scripts/render_plan_overlay.py --case examples/real-rooms-5f
```

产物：
- 图 + 报告：`examples/<case>/visual/{overlay,interfaces,walkthrough}-<case>.png`、
  `examples/<case>/visual/visual-report-<case>.md`（图 + 每个接口一行结论）；
- 机器校验日志：`examples/<case>/evidence/visual_<case>.log` + `visual_<case>.json`。
  生成后立即用 Pillow 读回 PNG 断言：宽度 ≥1600px、高度 ≥1000px、文件大小 ≥50KB、
  图纸/墙体/接口/轨迹颜色像素下限、接口标注数=接口总数、无缺测接口等；任何一项失败 `exit 1`。

**两个案例的结果**（`python3 scripts/render_plan_overlay.py --all`，64/64 项机器校验 PASS）：

| 案例 | 图尺寸 | 图纸墙线↔白模墙 p50 | 接口着色 | 走访 |
|---|---|---|---|---|
| `real-rooms-5f` | 1800×2898 | 0.2mm（p95 1789mm；标黄处是公共电梯井/管井/图纸符号等白模未建图元） | 22 条：绿 16 / 红 6 / 黄 0 / 灰 0 | Unity 逐帧 1472 点，15/15 房间 |
| `schmidt-2f` | 3000×1385（双层面板） | 1F 0.6mm / 2F 0.0mm | 34 条：绿 19 / 红 15 / 黄 0 / 灰 0 | 134 站、15/15 空间，楼梯上行 2.31s / 下行 2.33s |

对齐方式：图纸按 `spec.py` 的标定原点与比例直接映射到世界毫米，**不做任何手工平移/缩放/拖图**；
脚本启动时把 `visual.json` 的标定值与 `spec.py` 交叉核对，不一致直接拒绝出图。
对不上的位置不会"美化掉"：图纸线/白模墙在 250mm 内找不到对应就标黄，并在
`visual-report-<case>.md` §1 列明（如单层 `INT-mbathE` 主卫隔断在图纸上属家具层、
多层 `1F-WALL-FP2` 壁炉在原图是位图填充）。

**已知边界（如实标注）**：
- **未做 Unity 俯视真渲染**（`Camera → RenderTexture → PNG` 的可选增强本次省略），全套图为纯几何投影；
- 单层图纸源是私有户型 PDF，未随包提交：`visual.json` 指向本机路径（可用 `WB_HAPPY_PDF` 覆盖），
  缺文件时叠加图降级为只画白模并如实提示；多层图纸 SVG 随包提交。该 PDF 为 AutoCAD 导出、
  页面 `/Rotate=270`（仅显示方向），脚本按 **PDF 内容流坐标**提取，与 `spec.py` 标定同一坐标系；
- 叠加图证明的是**墙/洞口几何位置**一致；"门能不能过"仍以 `measured.json` 双向实测为准
  （接口图 + 报告逐条表）；它也不检测"漏读的原图标记"；
- 多层走访轨迹用 `spec.expand_route()` 的 134 站计划折线（JSON 未存逐帧点；与实测 `route_points=134`
  一致、逐腿 `ok=Y`、卡点 0）。

## 目录

```
SKILL.md                    入口：模式门禁、标定、接口冻结、构件推导、装配、验收
references/space-rules.md   单位/默认值/标定/接口/共墙/楼梯
references/unity-assembly.md ProBuilder 装配与测量
references/multi-floor-source.md 多层图纸来源/许可 + 无尺寸标注的标准件标定
assets/acceptance-template.md 交付单模板
scripts/check_interfaces.py 对账脚本
scripts/render_plan_overlay.py 视觉证据：图纸↔白模叠加 / 接口着色 / 走访三张图（Pillow）
scripts/plan_vector.py      视觉证据几何层：PDF/SVG 矢量线稿解析 + 白模/实测读取 + 对位量测
scripts/selftest.py         脚本自测
scripts/unity_env.py        跨平台探测 Unity / Mono（Windows / macOS / Linux）
examples/                   可跑通的样例（原图/实测/证据）
  real-rooms-5f/            ★ 单层真实图纸 15 房间：spec.py 单一数据源 → 白盒 → 22 接口实测 → 对账 0 → 连续走访 15/15
  schmidt-2f/               ★ 多层真实图纸（1958 两层住宅，CC BY-SA 4.0）：parse_svg.py 解析 → spec.py →
                              plan.json（34 接口）→ Unity 双层白模 → 逐层双向实测 + 楼梯上下行 + 连续走访
  real-rooms-5f/visual/     ★ 视觉证据三张图 + visual-report-real-rooms-5f.md（单层，1800px 宽）
  schmidt-2f/visual/        ★ 视觉证据三张图 + visual-report-schmidt-2f.md（双层，3000px 宽）
evals/                      6 条行为评测
```

## 许可

- 文档：CC BY 4.0（`LICENSE-docs`）
- 脚本：MIT（`LICENSE`）
