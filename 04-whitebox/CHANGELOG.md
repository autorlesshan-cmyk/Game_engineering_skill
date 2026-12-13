# 变更记录

## 2.5.0 — 视觉证据（图纸 ↔ 建成，可直接目检）

数值 / 日志 / 哈希之外，补一套"用眼睛核对"的证据：每个案例三张 PNG + 一份报告，
全部由脚本从数据源按同一标定坐标系生成，可一条命令重跑，且生成后立即做机器校验。

**新增**
- `scripts/render_plan_overlay.py`：视觉证据生成器（一条命令出全部案例）
  - `overlay-<case>.png`：图纸矢量线稿（半透明蓝）叠加白模墙体俯视投影（实墙橙 / 窗青绿）；
    250mm 内找不到对应的图纸线或白模墙**标黄**（不美化）；
  - `interfaces-<case>.png`：按 `measured.json` 给每个接口着色
    绿=可通行 / 红=阻挡 / 黄=与 plan 预期不一致 / 灰=缺测，色条=洞口宽度，标注=接口 ID；
  - `walkthrough-<case>.png`：走访轨迹叠加平面图 + 到达点/卡点 + 楼梯上下行；
  - `visual-report-<case>.md`：三张图 + 每个接口一行结论 + 对位量测 + 数据源 sha256；
  - 机器校验：Pillow 读回后断言宽度≥1600px、高度≥1000px、≥50KB、各颜色像素下限、
    接口标注数=接口总数、无缺测等；任何一项失败 `exit 1`；日志
    `examples/<case>/evidence/visual_<case>.log` / `.json`。
- `scripts/plan_vector.py`：视觉证据几何层（不画图）
  - **PDF 矢量线稿提取**（纯标准库：对象索引 + FlateDecode + 内容流操作符解释，
    正确处理 row-vector 矩阵、CTM、可选内容图层、线宽、贝塞尔门弧）；
  - **SVG 线稿提取**（ElementTree + path 变换；实墙条/轻质墙/细线/门弧，按楼层拆图）；
  - 白模几何读取（多层 `plan.json` / 单层 `spec.py` 的 WALLS 按洞口切分）；
  - 实测结果读取（单层平铺数组 / 多层 `{"floors":[...]}` 两种格式）；
  - 走访读取（单层 Unity 逐帧 path；多层 `spec.expand_route()` 134 站）；
  - 图纸↔白模**双向最近距离量测**（p50/p95/max、≤250mm 比例、窗线匹配、未匹配白模墙 ID）。
- `examples/*/visual.json`：每案例的视觉证据配置（标定值、图层、走访源、裁剪边距）。
  标定值与 `spec.py` 交叉核对，不一致直接拒绝出图——**不允许手工拖动对齐**。
- 两个案例的视觉证据产物：`examples/real-rooms-5f/visual/`（1800px 宽，单层）、
  `examples/schmidt-2f/visual/`（3000px 宽，1F/2F 双面板）。

**结果（`python3 scripts/render_plan_overlay.py --all`，机器校验 64/64 PASS）**
- 单层 5F：图纸 611 条矢量线稿叠 60 段白模墙；图纸墙线↔白模墙 p50 **0.2mm** / p95 1789mm
  （标黄处为公共电梯井、管井、图面符号等白模未建图元）；22 接口着色 绿16/红6/黄0/灰0；
  走访 1472 点 15/15 房间。
- 多层 1F/2F：图纸↔白模 p50 **0.6 / 0.0mm**；34 接口着色 绿19/红15/黄0/灰0；
  134 站连续走访 15/15 空间、楼梯上行 2.31s / 下行 2.33s（逐帧轨迹未保存，图中为计划折线）。

**修改**
- `README.md`：新增"视觉证据（v2.5.0）"章节（三张图怎么读、生成命令、机器校验、两个案例结果、
  已知边界），验证状态表加行，目录补新脚本与 `visual/` 目录。
- `SKILL.md`：§4 新增"视觉证据（可复现图）"要求（一条命令、标定交叉核对、机器校验、不替代实测）；
  描述/metadata/compatibility 更新到 2.5.0（视觉图需要 Pillow）。
- `assets/acceptance-template.md`：交付单新增"视觉证据"检查项。

**未做 / 已知边界**
- 未做 Unity 俯视真渲染（`Camera → RenderTexture → PNG` 可选增强本次省略），全套图为纯几何投影；
- 单层图纸源为私有户型 PDF，未随包提交（`visual.json` 指向本机路径，可用 `WB_HAPPY_PDF` 覆盖；
  缺文件时叠加图降级并如实提示）；
- 多层走访图使用 `spec.expand_route()` 计划折线（JSON 未存逐帧点），与实测 `route_points=134` 一致。

## 2.4.0 — 多层（两层 + 楼梯）端到端

**新增**
- `examples/schmidt-2f/`：从 **Wikimedia Commons 的 CC BY-SA 4.0 矢量多层户型图**
  （Schmidt-Lademann House 1958，一层/二层两张平面 + UP/D 楼梯）解析出两层数据，
  生成 `plan.json`（多层结构，34 条接口：门 14 / 窗 15 / 开放边 4 / 楼梯 1、15 个空间），
  在 Unity 里建两层白模（161 个碰撞盒：楼板/墙/窗/门洞过梁/楼梯/拦板），
  逐层双向胶囊实测（33/33 双方向符合预期，18 pass / 15 block）+
  **楼梯上行/下行 CharacterController 实走**（上行 2.31s 脚底 0.14→2.75m，下行 2.33s 2.75→0.24m）+
  两层连续走访（134 路点 / 168.8m / 15 空间全部到达 / 0 卡点）。
  `check_interfaces.py` 对账退出码 **0**（34 条接口含楼梯）。
- `examples/schmidt-2f/parse_svg.py`：纯标准库 SVG 解析（实墙条/轻质墙/细线/门弧/文字），
  产出 `parsed.json` / `parse_report.md` / `parse_overlay.svg`。
- `examples/schmidt-2f/build_data.py`：`spec.py`（唯一数据源）→ `plan.json` / `WbMultiData.cs` /
  `model_plan.svg` / `rooms.md`。
- `examples/schmidt-2f/validate_model.py`：Unity 之前的纯 Python 2D 预检
  （接口通道、路线穿墙/踩空、楼梯高差），本案例 314 项全过。
- `examples/schmidt-2f/WbMulti.cs` + `BuildWbMulti.cs`：编辑期铺场景 + headless 播放器里
  做逐接口双向实测、实墙反向自检、连续走访、上下楼计时，输出多层 `measured.json` 与证据。
- `references/multi-floor-source.md`：图纸来源 URL、许可（CC BY-SA 4.0）、下载日期、sha256、
  选图/排除候选、无尺寸标注时的 6 类标准件交叉标定依据。

**修改**
- `scripts/check_interfaces.py`：输入除单层平铺数组外，也接受
  `{"floors":[{level, rooms, walls, interfaces}]}` 多层结构，按 (level,id) 展平对账（旧格式不变）。
- `scripts/selftest.py`：新增 3 个多层用例（嵌套通过/漏一层/双向不符），共 11/11 通过。
- `SKILL.md`：新增"多层补充规则"（楼层配准、无标注标定、UP/D 同一梯、梯井留洞、上下行分开测）；
  §4 对账与验收补充多层/楼梯要求；版本 2.4.0。
- `README.md`：验证状态与目录补多层；对账命令补多层示例。

**未做**
- UE 侧多层（`ue-whitebox-skill` 的 `build_floor.py` 仍是单层；本次只做 Unity 侧，UE 后续跟进）。

## 2.3.1 — 双平台兼容修复与探测脚本


## 2.3.0 — Unity 路径跨平台探测

- 新增 `scripts/unity_env.py`：纯标准库探测 Unity 编辑器与 Mono（`UNITY_EDITOR_PATH` /
  `UNITY_HUB_EDITORS` → macOS / Windows / Linux 常见位置），支持 `--json` / `--editor` / `--mono`。
- `README.md` 与 `examples/real-rooms-5f/` 的复现命令改为
  `U="$(python3 scripts/unity_env.py --editor)"`，不再写死 `/Applications/Unity/...`；
  播放器路径标注为 macOS 示例，Windows 换 `.exe`。

## 2.2.0 — 三个待核接口取证闭环

# 变更记录

## 未发布 — 三项待核取证

**修复**
- `examples/real-rooms-5f` 的 U01/U02/U03 三项待核按 PDF 矢量内容流取证：
  - `5F-K02` 厨房西侧：土建层无墙，只有 `FF2-活动家具`/`FF1-橱柜家具` 柜体线；按“功能边界不自动变墙”判 pass。
  - `5F-K03` 洗手区/公卫：漏读 `FF2-活动家具` 隔断 x=12632.4~12754.4 + 750 门；由 `open` 改判 `door`（pass），探测点移到门洞中心。
  - `5F-D09` 主卫/衣帽间：隔断实际在 x=5607.7~5727.1（z=19796.9~20882.0 推拉门），原推断墙 x=5102~5220 偏西 506 mm；已按图面移动。
- 连带纠正 `5F-D04` 门洞为 x=12686.9~13437.2（750）。
- `plan.json` 仍 22 条、`unknown 0`；重新构建后 22/22 双向实测，`check_interfaces.py` 退出码 0；Play 走访重跑 15/15、0 卡点。
- 新增 `examples/real-rooms-5f/evidence/unknowns_resolution.md` 与 3 张矢量叠图。


## 2.1.0 — Play 连续走访

- 新增 `WbWalkthrough` 连续走访证据（15/15 到达、0 卡点）。

## 2.0.0 — 去公司化重写

**保留**
- 图面标定（横纵双链 + 第二尺寸链交叉核对）
- 生成前冻结接口清单
- 共墙唯一覆盖者 → 统一扣洞 → 拆件的顺序
- 楼梯推算与头顶净空检查
- 双向实测、落脚面、证据文件
- 对账脚本（原本就已通用）

**替换**
- 公司工程路径 / 装配器 / 标准件库 / 户型说明卡 → 通用流程与可替换默认值
- Unity 特定路径 → `references/unity-assembly.md` 的通用步骤

**新增**
- 模式门禁（读图模式 / 装配模式）
- `scripts/selftest.py`：8 个场景的脚本自测
- `examples/`：可跑通的原图/实测/证据样例
- 6 条行为评测

**未做**
- 没有真实图纸与 Unity 工程，因此不声称"已完成场景装配"

## 1.0.0 — 内部版

公司项目专用（固定层高/墙厚、内部装配器、标准件库）。仅存档。
