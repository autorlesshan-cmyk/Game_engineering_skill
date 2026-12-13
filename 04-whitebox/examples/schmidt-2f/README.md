# Schmidt-Lademann House 1958 —— 两层白盒（多层示例）

> 这是 `plan-to-playable-whitebox` 的**多层**（两层 + 楼梯）端到端案例：
> 网上找的矢量户型图 → 解析成多层 `plan.json` → Unity 双层白模 →
> 逐层双向实测 + 楼梯上行/下行 + 两层连续走访 → 对账 exit 0。
>
> 单层案例见 `../real-rooms-5f/`（幸福里 5-2002，15 房间 22 接口）。

## 1. 图纸来源与许可

| 项 | 内容 |
|---|---|
| 图 | Schmidt-Lademann house floor plan（1958，Iwan Iwanoff 设计，西澳 Floreat） |
| 作者 | Frank-Peter Schmidt-Lademann |
| 来源 | <https://commons.wikimedia.org/wiki/File:Schmidt-Lademann_house_floor_plan.svg> |
| 许可 | **CC BY-SA 4.0**（署名 + 相同方式共享） |
| 下载 | 2026-12-13 |
| sha256 | `82497a13ca3b69a9026a53a1b6fc5dd76e03672f722e075f95d70ec5ee28ffeb` |
| 原图归档 | `source/schmidt-lademann-house-floor-plan.svg`（未修改） |

选图过程、排除的候选、许可细节：`../../references/multi-floor-source.md`。
派生数据（`spec.py` / `plan.json` / `rooms.md`）按 CC BY-SA 4.0 提供；脚本按包内 MIT。

## 2. 这张图为什么能做多层

- 同一个 SVG 里上下排布 **GROUND FLOOR PLAN（1F）** 与 **FIRST FLOOR PLAN（2F）** 两张平面；
- 楼梯在 1F 图以 `UP` 箭头 + 踏步画出（x≈525.5~557.5，y≈519~618），
  在 2F 图以 `D` 箭头 + 踏步画出（同 x，y≈163~220）；两图共用横向坐标，纵向相差 371 图元；
- 平面几何全部是 `<path>` 线段：`parse_svg.py` 统计 347 条 path → 实心墙条 38、粗描边内墙 25、
  细线 237 段（窗带/门弧/踏步）、文字 46 块；没有整张栅格化底图。

## 3. 解析与标定

```bash
python examples/schmidt-2f/parse_svg.py     # -> parsed.json / parse_report.md / parse_overlay.svg
python examples/schmidt-2f/build_data.py    # spec.py -> plan.json / WbMultiData.cs / model_plan.svg / rooms.md
python examples/schmidt-2f/validate_model.py  # Unity 之前的 2D 预检 -> evidence/multifloor_precheck.*
```

- 图纸**无尺寸标注**：用 6 类标准件交叉标定（外墙/内墙厚、内门弧、外门弧、踏步进深、洁具符号），
  取 **K = 30 mm / 图元**（±5%），依据见 `../../references/multi-floor-source.md` §4；
- 层高图上未标，取 **2700 mm**（与图面梯段 2520mm / 11 踏步 × 229mm、12 级 × 225mm 相容）；
- 门洞上沿 2100、窗台 900、窗顶 2100、楼板 200，均与单层案例一致；
- 两层数据都从 `spec.py` 一个文件出：`WALLS{1F,2F}` / `ROOMS{1F,2F}` / `INTERFACES{1F,2F}` / `SLABS` / `STAIR` / `TOUR`。

## 4. 数据规模

| 项 | 1F | 2F | 合计 |
|---|---|---|---|
| 空间（房间/室外） | 7 | 8 | **15** |
| 接口（门/窗/开放边） | 7 / 8 / 3 | 7 / 7 / 1 | **34**（+楼梯 1） |
| 墙段构件 | 51 | 45 | 96 |
| 碰撞盒（楼板/墙/窗/过梁/楼梯/拦板） | — | — | **161** |

多层 `plan.json` 结构：`{name, units, axes, source, calibration, simplifications, floors:[{level, elevation, name, rooms[], walls[], interfaces[]}], stair}`。
接口探测字段沿用单层案例：`probe:{axis, cx, cz, dx, dz, width, height, radius, clearance, base}`（毫米）。

楼梯（唯一一条 `kind:"stair"` 接口 `1F-S01`）：

```
位置 X 15765~16725（宽 960mm），Z 1860（1F 起步）→ 4380（2F 到顶），跑长 2520mm
12 级 × 225mm 升 = 2700mm；踏步进深 229mm；1F 图 UP / 2F 图 D 是同一部直跑梯的两段剖切
```

## 5. Unity 实测与走访（结果见 `evidence/`）

- `BuildWbMulti.cs`：编辑器批处理把 161 个盒体铺进场景，打 headless 播放器；
- `WbMulti.cs`：播放器里做 ①逐接口双向胶囊扫掠（每层探测高度 = 该层地面 + 0.9m）
  ②实墙反向自检 ③CharacterController 沿冻结路线连续走访两层（不传送）④楼梯上行/下行单独记时；
- 证据：
  - `evidence/multifloor_measure.log`：逐接口正/反向 + 落脚面 + 命中碰撞体
  - `evidence/multifloor_walkthrough.log/.json`：逐腿距离/用时/卡点、15 个空间到达、楼梯上下行
  - `evidence/<接口id>.txt`：每个接口一份探测记录（对账脚本按此查证据文件）
  - `evidence/MULTIFLOOR-solid-selftest.txt`：12 处实墙必须 block
  - `evidence/multifloor_precheck.log/.json`：Unity 之前的 2D 预检（314 项）
  - `measured.json`：多层实测汇总，`check_interfaces.py` 的输入

**实测结果（2026-12-13，Unity 2022.3.62f3c1，batchmode + nullrhi）**

| 项 | 结果 |
|---|---|
| 逐接口双向实测 | **33/33** 门/窗/开放边 双方向符合预期（18 pass / 15 block），逐条证据 `evidence/<id>.txt` |
| 楼梯接口（1F-S01） | **上行 pass：脚底 0.14m → 2.75m，2.31s，水平 2.76m；下行 pass：2.75m → 0.24m，2.33s，水平 2.75m**，中途不传送 |
| 实墙反向自检 | 12/12 block |
| 连续走访 | 134 个路点、168.82m、**15/15 个空间到达**（路线中房间点 28 次全部到达，1F 7 + 2F 8），0 卡点、0 微调 |
| 对账 | `check_interfaces.py plan.json measured.json` **exit 0**（34 条接口：33 胶囊 + 楼梯） |

> 数字以 `evidence/` 里的日志为准（每次重跑会刷新）。

## 6. 复现

```bash
bash examples/schmidt-2f/run_unity.sh          # 解析→数据→2D 预检→Unity 建场景→播放器实测→对账
# 或者分步：
python3 examples/schmidt-2f/parse_svg.py
python3 examples/schmidt-2f/build_data.py
python3 examples/schmidt-2f/validate_model.py
# Unity：见 run_unity.sh 第 2~4 步
python3 scripts/check_interfaces.py examples/schmidt-2f/plan.json examples/schmidt-2f/measured.json
```

## 7. 文件清单

| 文件 | 作用 |
|---|---|
| `source/schmidt-lademann-house-floor-plan.svg` | 原始图纸归档（CC BY-SA 4.0） |
| `parse_svg.py` | 纯标准库 SVG 解析：墙条/内墙/细线/门弧/文字 → `parsed.json` |
| `parse_report.md` / `parse_overlay.svg` | 解析摘要（人读）/ 叠色重绘（目视核对） |
| `spec.py` | **唯一数据源**：两层墙/洞/房间/楼梯/走访路线（图元单位，注释标元素 id） |
| `build_data.py` | spec.py → `plan.json` / `WbMultiData.cs` / `model_plan.svg` / `rooms.md` |
| `rooms.md` | 房间表、墙体表、楼梯说明、接口清单、简化项 |
| `model_plan.svg` | 模型平面（墙=黑/窗=蓝/门洞=橙/房间点/楼梯踏步/走访路线） |
| `validate_model.py` | 2D 预检（接口通道、路线穿墙/踩空、楼梯高差） |
| `BuildWbMulti.cs` / `WbMulti.cs` | Unity 编辑期铺场景 / 播放器内实测+走访 |
| `run_unity.sh` | 一键复现 |
| `visual.json` | 视觉证据配置（SVG 标定/图层/走访源；与 spec.py 交叉核对） |
| `visual/` | **视觉证据**：`overlay-schmidt-2f.png`（图纸↔白模）、`interfaces-schmidt-2f.png`（接口着色）、`walkthrough-schmidt-2f.png`（走访）+ `visual-report-schmidt-2f.md` |
| `evidence/` | 全部实测证据（含 `visual_schmidt-2f.log/.json` 机器校验日志） |
| `measured.json` | 多层实测汇总（对账输入） |

## 8. 视觉证据（v2.5.0）

```bash
python3 scripts/render_plan_overlay.py --case examples/schmidt-2f
```

- `visual/overlay-schmidt-2f.png`：图纸 SVG 线稿（蓝，半透明）叠加两层白模墙体投影（橙/窗青绿），
  250mm 内找不到对应标黄；量测 p50 = 1F 0.6mm / 2F 0.0mm；
- `visual/interfaces-schmidt-2f.png`：34 条接口按实测着色（绿19/红15/黄0/灰0），标注接口 ID；
- `visual/walkthrough-schmidt-2f.png`：134 站连续路线 + 15/15 空间到达点 + 楼梯上下行用时；
- 机器校验（Pillow 尺寸/颜色/大小/标注数断言）明细：`evidence/visual_schmidt-2f.log`。

## 9. 简化项（如实标注）

- 西侧凉棚/烧烤台/壁炉只做体块与地坪，不做家具、材质、软装；
- 厨房与餐厅之间的 PASSTHRU 按开放边（图上为柜台线而非墙）；
- 南向大面积玻璃推拉门按窗（阻挡）建模，未做可开启扇；
- 卧室衣柜内部隔板、洁具、橱柜不建；
- 省略二层 x=522~590, y=104~126 的壁柜隔墙（判为柜体隔板），以保持过道/浴室/卧室门连通；
- 楼梯按图面梯段位置与长度建**直跑梯**（12 级）；1F 的 `UP` 与 2F 的 `D` 按同一部梯的两段剖切处理。

## 10. 未验证项

- UE 侧多层**未做**（本次按要求只做 Unity 侧；`ue-whitebox-skill` 仍是单层）；
- 图纸为 1959 年杂志草图的重绘版，尺寸由标准件反推（±5%），不是原设计尺寸；
- 无渲染截图（batchmode + nullrhi 不渲染）；目视核对用 `parse_overlay.svg` / `model_plan.svg`，
  以及 `visual/overlay-schmidt-2f.png`（纯几何投影，不是渲染图）。
