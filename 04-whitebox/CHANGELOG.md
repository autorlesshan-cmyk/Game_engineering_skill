# 变更记录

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
