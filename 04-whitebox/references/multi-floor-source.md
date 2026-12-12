# 多层图纸来源、许可与标定依据

> 对应示例：`examples/schmidt-2f/`（两层白盒 + 楼梯上下行实测）
> 记录日期：2026-12-13

## 1. 选中的图纸

| 项 | 内容 |
|---|---|
| 文件 | `Schmidt-Lademann house floor plan.svg` |
| 作者 | Frank-Peter Schmidt-Lademann（上传者 `User:Schmila`） |
| 来源页 | <https://commons.wikimedia.org/wiki/File:Schmidt-Lademann_house_floor_plan.svg> |
| 原始文件 | <https://upload.wikimedia.org/wikipedia/commons/2/26/Schmidt-Lademann_house_floor_plan.svg> |
| 许可 | **CC BY-SA 4.0**（署名 + 以相同方式共享） |
| 下载日期 | 2026-12-13 |
| sha256 | `82497a13ca3b69a9026a53a1b6fc5dd76e03672f722e075f95d70ec5ee28ffeb`（473,955 bytes） |
| 图面内容 | 一张 SVG 里上下排布 **GROUND FLOOR PLAN（一层）** 与 **FIRST FLOOR PLAN（二层）** 两张平面；楼梯在两张图上分别以 `UP` / `D` 箭头标出 |
| 建筑 | Iwan Iwanoff 1958 年设计的 Schmidt-Lademann House（澳大利亚珀斯 Floreat）；图纸据 1959 年 5 月 *Architecture and Arts* 登载的草图重绘，并据照片与业主记忆修正 |

### 许可合规

- 原 SVG 随包保存于 `examples/schmidt-2f/source/`，未修改（sha256 与上表一致）。
- 由该图解析出的数据（`spec.py` / `plan.json` / `rooms.md` / 叠图）属于**衍生作品**，
  按 CC BY-SA 4.0 提供；引用时请保留：作者、来源页、许可、是否修改。
- 脚本（`parse_svg.py` / `build_data.py` / `WbMulti.cs` 等）是独立实现，仍按包内 MIT 许可。
- 本包文档按 CC BY 4.0（见 `LICENSE-docs`）。

## 2. 为什么这张图满足"多层 + 矢量 + 可公开使用"

1. **多层（≥2 层，含楼梯）**：同一个矢量文件里包含 1F/2F 两张平面，楼梯在两张图上都能读到：
   1F 图 UP 箭头（x≈525.5~557.5，y≈519~618），2F 图 D 箭头（同 x，y≈163~220），
   两图纵向相差 371 图元，换算后是同一部直跑梯（跑长 2520mm）。
2. **矢量**：`parse_svg.py` 统计 —— 347 条 `<path>`，其中黑色实心墙条 38 个、
   粗描边内墙 25 段、细线（窗带/门弧/踏步）237 段；**平面几何全部是 path 线段**，
   没有整张栅格化的底图。13 个内嵌 `<image>` 里只有 2 张石材纹理（壁炉/烧烤台）和
   11 个洁具/指北针小图标，墙体、门窗、楼梯均可用 path 坐标解析。
3. **许可允许使用**：CC BY-SA 4.0 明确允许复制、发布、修改与商业使用（署名 + 相同方式共享）。

## 3. 排除的候选（如实记录）

按"多层 + 矢量 + 许可清晰"筛过一批 Commons 候选，未采用的原因如下：

| 候选 | 许可 | 不采用原因 |
|---|---|---|
| `File:Little White House floor plan.svg` | Public domain | 单层，无楼梯（不满足多层） |
| `File:Rathaus Dortmund Grundriss Erdgeschoss ab1899.svg` | 公有领域（作者 1899 年前去世） | 只有底层一张平面 |
| `File:Château de Chenonceau Plan.svg` | CC BY-SA 2.0 de | 城堡单层平面，无二层图与楼梯标注 |
| `File:Floor plans of Buda Castle en.svg` | 需逐文件核对 | 多张平面拼版，尺度与标注不统一，解析成本高 |
| OpenStreetMap `indoor` 数据 | ODbL | 是矢量标签数据而非按比例平面图，墙体/门洞几何普遍缺失，无法做"图纸 vs 实测"对账 |
| CubiCasa5K / R2V / Structured3D 等开源户型数据集 | 多为非商业/研究许可，或栅格图 | 许可不允许或不是可解析矢量 |

> 结论：**找到并使用了合规的多层矢量图**，不需要自绘冒充。

## 4. 标定依据（图纸无尺寸标注）

`plan.json.calibration` 与本文件同源。该 SVG 没有尺寸标注、比例尺或尺寸链，因此**不假称实测**，
改用 6 类"标准件"交叉标定（每个都给出图元实测值与 1958 年澳洲住宅常规值）：

| 标准件 | 图元值 | 常规值 | 反推 mm/图元 |
|---|---|---|---|
| 外墙实心黑条厚 | 6.4~6.6 | 双砖墙 200mm 量级 | 30.3~31.3 |
| 内墙粗描边等效厚 | 3.36 | 单砖 4" 101mm | 30.0 |
| 内门弧半径 | 28.2~29.3 | 2'10" 门 870mm 量级 | 29.7~30.9 |
| 外门/推拉门弧半径 | 34.7~38.4 | 3'6" 门 1050~1150mm | 29.9~30.3 |
| 楼梯踏步进深 | 8.14 | 10" 踏步 254mm | 31.2 |
| 洁具符号（坐便深/浴缸长） | 22.08 / 54.4 | 680mm / 1650mm 量级 | 30.8 / 30.3 |

六类互相吻合在 ±5% 内 → **取 K = 30 mm/图元**（不确定性 ±1.5 mm/图元，约 ±5%）。
由此得到：户型上层外轮廓约 12.6m × 9.0m、梯宽 960mm、层高取 2700mm（图上未标；
与图面梯段 2520mm / 11 个踏步 × 229mm 相容：12 级 × 225 = 2700）。

## 5. 复现

```bash
# 1) 原图归档校验
shasum -a 256 examples/schmidt-2f/source/schmidt-lademann-house-floor-plan.svg
# 2) 重新解析（抽墙条/内墙/细线/门弧/文字）
python examples/schmidt-2f/parse_svg.py
# 3) 重新生成 plan.json / WbMultiData.cs / model_plan.svg / rooms.md
python examples/schmidt-2f/build_data.py
# 4) 2D 预检
python examples/schmidt-2f/validate_model.py
# 5) 对账
python scripts/check_interfaces.py examples/schmidt-2f/plan.json examples/schmidt-2f/measured.json
```
