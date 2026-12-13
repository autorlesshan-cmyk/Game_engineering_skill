# 视觉证据报告 · Schmidt-Lademann House（1958）· 两层 / 34 接口 + 楼梯

- 生成时间：2026-12-13 11:56:31
- 生成脚本：`scripts/render_plan_overlay.py`（v2.5.0，一条命令可重跑）
- 案例目录：`examples/schmidt-2f/`
- 结论：三张图均由脚本从 `plan.json` / `spec.py` / `measured.json` / 图纸矢量源按同一标定坐标系生成，**不是手工截图**；对不上的位置一律画成黄色，不做美化。

## 0. 三张图
### 图纸 ↔ 建成墙体 对位

![overlay-schmidt-2f.png](overlay-schmidt-2f.png)

蓝色半透明 = 图纸矢量线稿；橙色 = 白模墙体俯视投影；青色 = 白模窗；**黄色 = 250mm 内找不到对应**（图纸线或白模墙）。门洞在白模里是留空 + 两端门垛短线，图纸上是门弧/门线。墙线落在橙色墙体内、门洞两侧对得上，即说明墙位/洞口一致。

### 接口实测判定

![interfaces-schmidt-2f.png](interfaces-schmidt-2f.png)

每个接口画一条与洞口同宽的色条：**绿=实测双向可通行，红=实测双向阻挡，黄=实测与图纸预期不一致（或单向不符），灰=缺测**。标注是接口 ID（省略楼层前缀），可直接对照报告 §3 的逐条结论。

### 走访轨迹与覆盖

![walkthrough-schmidt-2f.png](walkthrough-schmidt-2f.png)

路线叠在平面图上：单层为 Unity CharacterController 逐帧路径（RUN A 蓝 / RUN B 粉）；多层为 spec.expand_route() 展开的 134 站连续路线（紫），楼梯处标注上/下行用时。绿点=到达房间（附落点误差），红点/红底=未到达，✕=卡点事件。

## 1. 图纸 ↔ 白模 对位量测

量测口径：把图纸墙线按标定反算到世界毫米，与白模墙体矩形做双向最近距离采样（容差 **250 mm**；`图纸→白模` 用图纸墙线，`白模→图纸` 用图纸全部线，因为图纸把窗/栏杆/楼梯画成细线）。图纸会画出白模范围外的内容（公共电梯井、管井、下层屋面、场地线等），也会画白模未建的户内管井/设备符号，所以 `图纸→白模` 只统计白模包围盒 +600mm 内的采样点，标黄不代表墙位错，而是“图纸有、白模没有”。

| 层 | 图纸墙线采样 | →白模 p50 | →白模 p95 | →白模 ≤250mm | 白模实墙→图纸 p50 | →图纸 p95 |
|---|---|---|---|---|---|---|
| 1F | 1111 | 0.6mm | 2028.4mm | 85.5% | 2.2mm | 227.5mm |
| 2F | 624 | 0.0mm | 557.2mm | 86.2% | 33.0mm | 76.2mm |

- 1F 窗：398 个窗边采样点到图纸细线的 p95 = 165.2mm （≤250mm 占 100.0%，未匹配窗 0 个）
- 1F 图纸上找不到对应线的白模墙（1 段）：1F-WALL-FP2（多为 spec.py 里按图补充/推断的墙，或图纸画在家具层的隔断，属已知差异）
- 2F 窗：454 个窗边采样点到图纸细线的 p95 = 28.6mm （≤250mm 占 100.0%，未匹配窗 0 个）

## 2. 接口判定（逐条）

| ID | 层 | 类型 | 连接 | 图纸预期 | 实测（正向/反向） | 结论 | 证据 |
|---|---|---|---|---|---|---|---|
| 1F-D01 | 1F | door | 门厅 ↔ 室外 | pass | pass/pass | 绿·可通行 | `evidence/1F-D01.txt` |
| 1F-D02 | 1F | door | 厨房 ↔ 洗衣房 | pass | pass/pass | 绿·可通行 | `evidence/1F-D02.txt` |
| 1F-D03 | 1F | door | 洗衣房 ↔ 门厅 | pass | pass/pass | 绿·可通行 | `evidence/1F-D03.txt` |
| 1F-D04 | 1F | door | 门厅 ↔ 卫生间 | pass | pass/pass | 绿·可通行 | `evidence/1F-D04.txt` |
| 1F-D05 | 1F | door | 门厅 ↔ 卧室 | pass | pass/pass | 绿·可通行 | `evidence/1F-D05.txt` |
| 1F-D06 | 1F | door | 门厅 ↔ 车棚（室外） | pass | pass/pass | 绿·可通行 | `evidence/1F-D06.txt` |
| 1F-D07 | 1F | door | 洗衣房 ↔ 室外 | pass | pass/pass | 绿·可通行 | `evidence/1F-D07.txt` |
| 1F-K01 | 1F | open | 厨房 ↔ 客厅/餐厅 | pass | pass/pass | 绿·可通行 | `evidence/1F-K01.txt` |
| 1F-K02 | 1F | open | 客厅/餐厅 ↔ 门厅 | pass | pass/pass | 绿·可通行 | `evidence/1F-K02.txt` |
| 1F-K03 | 1F | open | 客厅/餐厅 ↔ 室外 | pass | pass/pass | 绿·可通行 | `evidence/1F-K03.txt` |
| 1F-W01 | 1F | win | 厨房 ↔ 室外 | block | block/block | 红·阻挡 | `evidence/1F-W01.txt` |
| 1F-W02 | 1F | win | 洗衣房 ↔ 室外 | block | block/block | 红·阻挡 | `evidence/1F-W02.txt` |
| 1F-W03 | 1F | win | 卫生间 ↔ 室外 | block | block/block | 红·阻挡 | `evidence/1F-W03.txt` |
| 1F-W04 | 1F | win | 卧室 ↔ 室外 | block | block/block | 红·阻挡 | `evidence/1F-W04.txt` |
| 1F-W05 | 1F | win | 卧室 ↔ 室外 | block | block/block | 红·阻挡 | `evidence/1F-W05.txt` |
| 1F-W06 | 1F | win | 客厅/餐厅 ↔ 室外 | block | block/block | 红·阻挡 | `evidence/1F-W06.txt` |
| 1F-W07 | 1F | win | 客厅/餐厅 ↔ 室外 | block | block/block | 红·阻挡 | `evidence/1F-W07.txt` |
| 1F-W08 | 1F | win | 门厅 ↔ 室外 | block | block/block | 红·阻挡 | `evidence/1F-W08.txt` |
| 1F-S01 | 1F | stair | 门厅 ↔ 二层过道 | pass | pass/pass | 绿·可通行 | `evidence/1F-S01.txt` |
| 2F-D01 | 2F | door | 凉廊卧室 ↔ 过道 | pass | pass/pass | 绿·可通行 | `evidence/2F-D01.txt` |
| 2F-D02 | 2F | door | 浴室 ↔ 过道 | pass | pass/pass | 绿·可通行 | `evidence/2F-D02.txt` |
| 2F-D03 | 2F | door | 过道 ↔ 卫生间 | pass | pass/pass | 绿·可通行 | `evidence/2F-D03.txt` |
| 2F-D04 | 2F | door | 过道 ↔ 东北卧室 | pass | pass/pass | 绿·可通行 | `evidence/2F-D04.txt` |
| 2F-D05 | 2F | door | 过道 ↔ 东南卧室 | pass | pass/pass | 绿·可通行 | `evidence/2F-D05.txt` |
| 2F-D06 | 2F | door | 书房 ↔ 阳台（室外） | pass | pass/pass | 绿·可通行 | `evidence/2F-D06.txt` |
| 2F-D07 | 2F | door | 东南卧室 ↔ 阳台（室外） | pass | pass/pass | 绿·可通行 | `evidence/2F-D07.txt` |
| 2F-K01 | 2F | open | 过道 ↔ 书房 | pass | pass/pass | 绿·可通行 | `evidence/2F-K01.txt` |
| 2F-W01 | 2F | win | 凉廊卧室 ↔ 室外 | block | block/block | 红·阻挡 | `evidence/2F-W01.txt` |
| 2F-W02 | 2F | win | 浴室 ↔ 室外 | block | block/block | 红·阻挡 | `evidence/2F-W02.txt` |
| 2F-W03 | 2F | win | 卫生间 ↔ 室外 | block | block/block | 红·阻挡 | `evidence/2F-W03.txt` |
| 2F-W04 | 2F | win | 东北卧室 ↔ 室外 | block | block/block | 红·阻挡 | `evidence/2F-W04.txt` |
| 2F-W05 | 2F | win | 凉廊卧室 ↔ 室外 | block | block/block | 红·阻挡 | `evidence/2F-W05.txt` |
| 2F-W06 | 2F | win | 东南卧室 ↔ 室外 | block | block/block | 红·阻挡 | `evidence/2F-W06.txt` |
| 2F-W07 | 2F | win | 书房 ↔ 阳台（室外） | block | block/block | 红·阻挡 | `evidence/2F-W07.txt` |

合计 **34** 条：可通行 19、阻挡 15、与图纸不一致 0、缺测 0。

## 3. 走访

- `source` = spec.expand_route()（与实测 route_points=134 一致；逐腿实测距离见 log）
- `route_points` = 134
- `planned_length_m` = 151.51
- `planned_length_excl_stair_m` = 145.99
- `measured_length_m` = 168.82
- `rooms_reached` = 15
- `rooms_total` = 15
- `stair_up_ok` = True
- `stair_down_ok` = True
- `stair_up_time_s` = 2.31
- `stair_down_time_s` = 2.33
- `stair_up_length_m` = 2.76
- `stair_down_length_m` = 2.75
- `stuck` = 0
- `nudges` = 0
- 说明：多层案例没有保存逐帧轨迹点（JSON 中只有 `route_points=134` 与逐腿日志），本图用 `spec.expand_route()` 的 134 站几何折线；Unity 实走逐腿 `ok=Y`、卡点 0，逐腿距离见 `evidence/multifloor_walkthrough.log`。

## 4. 数据源 / 可复现

| 数据 | 路径 | SHA256（前 16 位） |
|---|---|---|
| 图纸接口清单 | `examples/schmidt-2f/plan.json` | `967e45585d866ca8` |
| 实测结果 | `examples/schmidt-2f/measured.json` | `f3293bec636e1873` |
| 图纸矢量源 | `examples/schmidt-2f/source/schmidt-lademann-house-floor-plan.svg` | `82497a13ca3b69a9` |

复现命令：

```bash
python3 scripts/render_plan_overlay.py --case examples/schmidt-2f
```

图像机器校验：**32/32 项 PASS**（Pillow 解码 + 宽度≥1600px + 高度≥1000px + 文件大小≥50KB + 像素颜色/标注数量断言，明细见 `evidence/visual_schmidt-2f.log`）。

标定交叉核对：

- ✅ mm_per_unit == spec.K（30.0 vs 30.0）
- ✅ floor_refs[1F] == spec.Z0_G（680.0 vs 680.0）
- ✅ floor_refs[2F] == spec.Z0_F（309.0 vs 309.0）

## 5. 未验证 / 局限（如实标注）

- **未做 Unity 真实渲染出的俯视图**：本套图是纯几何投影（零渲染依赖，最稳）。可选增强项 `render-<case>.png`（RenderTexture 俯视）本次未做，不做伪装。
- 图纸源为私有户型图 PDF，未随包提交（`visual.json` 指向本机路径，可用 `WB_HAPPY_PDF` 环境变量覆盖）；换机器缺少该文件时叠加图会降级并如实提示。
- 叠加图证明的是**墙/洞口几何位置**一致；门是否真的能过，以 `measured.json` 的双向实测（接口图 + §2 表）为准。
- 单层走访轨迹为 Unity 写出的 1472 个路径点；多层走访轨迹为计划折线，不是逐帧采样（原因见 §3）。
- 图纸中的位图填充（如单层壁炉石材）、以及白模范围外的公共电梯井/场地线不会进入白模，叠加图上按规则标黄或裁掉，属如实呈现，不是对齐失败。
