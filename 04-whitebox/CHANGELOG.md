## 2.3.1 — 双平台兼容修复与探测脚本

# 变更记录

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
