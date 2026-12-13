# 视觉证据报告 · 幸福里 5-2002（五层）· 15 房间 / 22 接口

- 生成时间：2026-12-13 11:56:30
- 生成脚本：`scripts/render_plan_overlay.py`（v2.5.0，一条命令可重跑）
- 案例目录：`examples/real-rooms-5f/`
- 结论：三张图均由脚本从 `plan.json` / `spec.py` / `measured.json` / 图纸矢量源按同一标定坐标系生成，**不是手工截图**；对不上的位置一律画成黄色，不做美化。

## 0. 三张图
### 图纸 ↔ 建成墙体 对位

![overlay-real-rooms-5f.png](overlay-real-rooms-5f.png)

蓝色半透明 = 图纸矢量线稿；橙色 = 白模墙体俯视投影；青色 = 白模窗；**黄色 = 250mm 内找不到对应**（图纸线或白模墙）。门洞在白模里是留空 + 两端门垛短线，图纸上是门弧/门线。墙线落在橙色墙体内、门洞两侧对得上，即说明墙位/洞口一致。

### 接口实测判定

![interfaces-real-rooms-5f.png](interfaces-real-rooms-5f.png)

每个接口画一条与洞口同宽的色条：**绿=实测双向可通行，红=实测双向阻挡，黄=实测与图纸预期不一致（或单向不符），灰=缺测**。标注是接口 ID（省略楼层前缀），可直接对照报告 §3 的逐条结论。

### 走访轨迹与覆盖

![walkthrough-real-rooms-5f.png](walkthrough-real-rooms-5f.png)

路线叠在平面图上：单层为 Unity CharacterController 逐帧路径（RUN A 蓝 / RUN B 粉）；多层为 spec.expand_route() 展开的 134 站连续路线（紫），楼梯处标注上/下行用时。绿点=到达房间（附落点误差），红点/红底=未到达，✕=卡点事件。

## 1. 图纸 ↔ 白模 对位量测

量测口径：把图纸墙线按标定反算到世界毫米，与白模墙体矩形做双向最近距离采样（容差 **250 mm**；`图纸→白模` 用图纸墙线，`白模→图纸` 用图纸全部线，因为图纸把窗/栏杆/楼梯画成细线）。图纸会画出白模范围外的内容（公共电梯井、管井、下层屋面、场地线等），也会画白模未建的户内管井/设备符号，所以 `图纸→白模` 只统计白模包围盒 +600mm 内的采样点，标黄不代表墙位错，而是“图纸有、白模没有”。

| 层 | 图纸墙线采样 | →白模 p50 | →白模 p95 | →白模 ≤250mm | 白模实墙→图纸 p50 | →图纸 p95 |
|---|---|---|---|---|---|---|
| 5F | 7127 | 0.2mm | 1789.2mm | 83.4% | 0.4mm | 83.2mm |

- 5F 窗：290 个窗边采样点到图纸细线的 p95 = 40.6mm （≤250mm 占 100.0%，未匹配窗 0 个）
- 5F 图纸上找不到对应线的白模墙（1 段）：INT-mbathE（多为 spec.py 里按图补充/推断的墙，或图纸画在家具层的隔断，属已知差异）

## 2. 接口判定（逐条）

| ID | 层 | 类型 | 连接 | 图纸预期 | 实测（正向/反向） | 结论 | 证据 |
|---|---|---|---|---|---|---|---|
| 5F-D01 | 5F | door | 入户 ↔ 室外公共走廊 | pass | pass/pass | 绿·可通行 | `evidence/5F-D01.txt` |
| 5F-D02 | 5F | door | 厨房 ↔ 餐厅 | pass | pass/pass | 绿·可通行 | `evidence/5F-D02.txt` |
| 5F-D03 | 5F | door | 电竞房 ↔ 过道 | pass | pass/pass | 绿·可通行 | `evidence/5F-D03.txt` |
| 5F-D04 | 5F | door | 电竞房 ↔ 公卫 | pass | pass/pass | 绿·可通行 | `evidence/5F-D04.txt` |
| 5F-D05 | 5F | door | 长辈房 ↔ 洗手区 | pass | pass/pass | 绿·可通行 | `evidence/5F-D05.txt` |
| 5F-D06 | 5F | door | 次卫 ↔ 儿童房 | pass | pass/pass | 绿·可通行 | `evidence/5F-D06.txt` |
| 5F-D07 | 5F | door | 儿童房 ↔ 过道 | pass | pass/pass | 绿·可通行 | `evidence/5F-D07.txt` |
| 5F-D08 | 5F | door | 主卧 ↔ 过道 | pass | pass/pass | 绿·可通行 | `evidence/5F-D08.txt` |
| 5F-D09 | 5F | door | 主卫 ↔ 衣帽间 | pass | pass/pass | 绿·可通行 | `evidence/5F-D09.txt` |
| 5F-D10 | 5F | door | 储物间 ↔ 餐厅 | pass | pass/pass | 绿·可通行 | `evidence/5F-D10.txt` |
| 5F-W01 | 5F | win | 儿童房 ↔ 室外 | block | block/block | 红·阻挡 | `evidence/5F-W01.txt` |
| 5F-W02 | 5F | win | 电竞房 ↔ 室外 | block | block/block | 红·阻挡 | `evidence/5F-W02.txt` |
| 5F-W03 | 5F | win | 公卫 ↔ 室外 | block | block/block | 红·阻挡 | `evidence/5F-W03.txt` |
| 5F-W04 | 5F | win | 长辈房 ↔ 室外 | block | block/block | 红·阻挡 | `evidence/5F-W04.txt` |
| 5F-W05 | 5F | win | 长辈房 ↔ 室外 | block | block/block | 红·阻挡 | `evidence/5F-W05.txt` |
| 5F-W06 | 5F | win | 厨房 ↔ 室外 | block | block/block | 红·阻挡 | `evidence/5F-W06.txt` |
| 5F-K01 | 5F | open | 客厅 ↔ 生活阳台 | pass | pass/pass | 绿·可通行 | `evidence/5F-K01.txt` |
| 5F-K02 | 5F | open | 餐厅 ↔ 厨房 | pass | pass/pass | 绿·可通行 | `evidence/5F-K02.txt` |
| 5F-K03 | 5F | door | 洗手区 ↔ 公卫 | pass | pass/pass | 绿·可通行 | `evidence/5F-K03.txt` |
| 5F-K04 | 5F | open | 客厅 ↔ 餐厅 | pass | pass/pass | 绿·可通行 | `evidence/5F-K04.txt` |
| 5F-K05 | 5F | open | 主卧 ↔ 衣帽间 | pass | pass/pass | 绿·可通行 | `evidence/5F-K05.txt` |
| 5F-K06 | 5F | open | 餐厅 ↔ 入户 | pass | pass/pass | 绿·可通行 | `evidence/5F-K06.txt` |

合计 **22** 条：可通行 16、阻挡 6、与图纸不一致 0、缺测 0。

## 3. 走访

- `source` = Unity CharacterController 实测
- `route_points` = 1472
- `rooms_reached` = 15
- `rooms_total` = 15
- `stuck` = 0
- `nudges` = 0
- `sim_time_s` = 152.016

## 4. 数据源 / 可复现

| 数据 | 路径 | SHA256（前 16 位） |
|---|---|---|
| 图纸接口清单 | `examples/real-rooms-5f/plan.json` | `19a44c48c9f1626c` |
| 实测结果 | `examples/real-rooms-5f/measured.json` | `71339adb4d5e7bde` |
| 图纸矢量源 | `/Users/hanzijian/Desktop/游戏技能集/05-素材/幸福里5-2002(2)(2).pdf` | `291be0a9756df121` |

复现命令：

```bash
python3 scripts/render_plan_overlay.py --case examples/real-rooms-5f
```

图像机器校验：**32/32 项 PASS**（Pillow 解码 + 宽度≥1600px + 高度≥1000px + 文件大小≥50KB + 像素颜色/标注数量断言，明细见 `evidence/visual_real-rooms-5f.log`）。

- PDF 页面 `/Rotate = 270`（仅影响显示方向）。脚本按 **PDF 内容流坐标** 提取线稿，`spec.py` 的标定（S / 原点）也定义在该坐标系下，因此不需要再套页面旋转；这也是原图与白模能严格对齐的原因。

标定交叉核对：

- ✅ pt_per_mm == spec.S（0.0462255 vs 0.0462255）
- ✅ origin[0] == spec.ORIGIN_X_PT（90.1 vs 90.1）
- ✅ origin[1] == spec.ORIGIN_Y_PT（135.0 vs 135.0）

## 5. 未验证 / 局限（如实标注）

- **未做 Unity 真实渲染出的俯视图**：本套图是纯几何投影（零渲染依赖，最稳）。可选增强项 `render-<case>.png`（RenderTexture 俯视）本次未做，不做伪装。
- 图纸源为私有户型图 PDF，未随包提交（`visual.json` 指向本机路径，可用 `WB_HAPPY_PDF` 环境变量覆盖）；换机器缺少该文件时叠加图会降级并如实提示。
- 叠加图证明的是**墙/洞口几何位置**一致；门是否真的能过，以 `measured.json` 的双向实测（接口图 + §2 表）为准。
- 单层走访轨迹为 Unity 写出的 1472 个路径点；多层走访轨迹为计划折线，不是逐帧采样（原因见 §3）。
- 图纸中的位图填充（如单层壁炉石材）、以及白模范围外的公共电梯井/场地线不会进入白模，叠加图上按规则标黄或裁掉，属如实呈现，不是对齐失败。
