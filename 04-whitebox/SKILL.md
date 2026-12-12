---
name: plan-to-playable-whitebox
description: Turn a building floor plan (or a set of level plans) into a walkable Unity whitebox, then prove it matches the drawing. Use when the user gives a plan, a floor-plan screenshot or asks to build rooms, fix missing doors or seams, or make multi-floor stairs walkable. Covers scale calibration (including drawings with no dimension annotations), freezing the expected opening list before building, multi-floor registration and stair holes, shared-wall ownership, stair math, two-way passability tests (plus separate stair up/down), and a plan-vs-measured reconciliation that accepts multi-floor plan.json. Do NOT use for: final art (use natural-language-game-art), monster AI (use monster-behavior-design), or buildings without any dimension reference.
compatibility: 需要 Unity（推荐 2022.3）+ ProBuilder（免费包）；脚本只用 Python 标准库。没有任何工程或公司路径依赖——默认值（层高、墙厚）都可替换。
metadata:
  version: "2.4.0"
  status: "single-floor and multi-floor (2 storeys + stair, up/down) tested end-to-end in Unity batchmode; example data from a CC BY-SA 4.0 Wikimedia SVG"
---

# 图纸转可玩建筑白模

交付目标三样：**一份可重建蓝图**、**一张能直接 Play 的独立场景**、**一份带证据的核查结果**。

---

## 0. 模式门禁

| 模式 | 触发 | 允许 | 禁止 |
|---|---|---|---|
| **读图模式**（默认） | "看看这张图能不能做"、"估一下工作量" | 标定、追线、出接口清单与蓝图草案 | 建场景、改工程、声称已可走 |
| **装配模式** | 明确说"做出来 / 建白模 / 修漏门" | 在独立输出路径建场景、测量、返工 | 改用户既有场景、覆盖参考版、强关编辑器 |

**没有明确装配指令，只出蓝图与清单。**

---

## 1. 从图上建立真值清单

1. **归档**每张图：来源、楼层、尺寸标注、朝向、裁切范围。
2. **逐图定标**：用横、纵两条尺寸链分别换算 毫米/像素，再取另一段已标尺寸交叉核对。
   - 未知尺寸按默认值或试排处理，**标出依据，不假称实测**；
   - 一张图一个标定，不同图不能共用比例。
3. **逐层追线**：沿外轮廓、房间周界、楼层上下接口走一遍，每段标明是
   `实墙 / 窗 / 门 / 开放边界 / 临空栏杆 / 待核`。
   - 楼板、梯井、挑空**分别闭合**；
   - 功能分区边界**不自动变成墙**；
   - 两翼之间的室外通道要查两侧立面。
4. **生成前冻结接口清单**：逐个编号，记录楼层、连接哪两侧、图号与像素范围、期望 `通行 / 阻挡 / 待核`。
   - 一个房间允许多个门；
   - **不得读取待生成场景来补造"真值"**；
   - 导出原图叠线图自查漏项。

> 这一步的产物是"图纸声称的事实"，它必须独立于"我们建出来的东西"。

**多层（≥2 层）补充规则**（v2.4 起，见 `references/multi-floor-source.md`）：

- 先确认图纸是否**同一张图上下/并排排了两层**：两层共用横向坐标时可按图元直接对齐，
  纵向偏移用公共外墙/楼梯井/尺寸链求出；**不要**假设两张图比例相同，先各自定标再交叉核对。
- 楼层配准优先用**楼梯井**和**外墙拐角**（它们两层都有）；配准后写进数据源注释。
- 图上**没有尺寸标注**时：用标准件交叉标定（外墙/内墙厚度、门弧半径、踏步进深、洁具符号），
  ≥3 类互相吻合才取数，并记录每类的图元值、常规值、反推比例与不确定性。**不要假称"按尺寸标注实测"。**
- 楼梯在两层图上通常分别画 `UP` / `D` 两段剖切：它们一般是**同一部梯**，不要当两部梯建模。
- 接口清单按 `floors[{level, interfaces[]}]` 冻结；楼梯单独登记一条 `kind:"stair"`，
  在实测里 `forward=上行、reverse=下行`。

> 示例：`examples/schmidt-2f/`（Wikimedia Commons CC BY-SA 4.0 的 1958 两层住宅矢量图，
> 34 条接口 + 1 条楼梯接口，`check_interfaces.py` 退出码 0）。

---

## 2. 从蓝图推导构件

统一单位、原点、正方向；多层用公共轴网对齐；**净高与层高分开**。

**顺序不能反**：

```
先定共享墙归属 → 算接触面 → 统一扣除所有门窗 → 最后拆件
```

要点：

- **门宽是洞口宽**，不是墙轴距；门顶封墙、门槛两侧的落脚面同属一个接口；
- **窗台与临空栏杆保留阻挡**（不是"开个洞"就算窗）；
- T 角：贯通墙连续通过，支墙止于其近侧面；L 角：指定唯一覆盖者；
- 核对墙顶、楼板底面、层间边带；
- **楼梯**：按总升高推级数与踏步进深，检查休息平台、落点、转身空间、头顶净空；
- 楼板不可跨过梯井，也不可把下行坡口封住；
- 多层建模顺序：**先按层高定楼梯（总升高 → 级数 × 踏步高，跑长 = 级数-1 × 踏步进深）**，
  再在 2F 楼板上按梯段 XZ 范围**留洞**（洞宽≥梯宽、洞长≥跑长），最后把梯段踏步做成实体方块；
- 楼梯两侧：靠墙侧用墙、临空侧用 1m 高实体拦板（白盒不做细栏杆）；
- 台阶高差必须 ≤ CharacterController 的 `stepOffset`（本包默认 0.3m，踏步高 0.225m 可走）。

**标准件优先**：先按类型 + 三维尺寸 + 接口组合标准件，确有缺口才做补充件；新规格只做一次，不因估读误差固化，也不为了凑整移动图面明确的墙端。

---

## 3. 在 Unity 里装配

- 用编辑器 API / ProBuilder 在**独立输出路径**建场景，保护未保存工作与参考版；
- 保存后**重新打开**，用实际源件路径或 GUID 核实复用、位置、材质；
- 材质要适配当前渲染管线并持久化；
- 接入可操控角色与相机，出生点写进蓝图；检查角色视觉身高、控制器、碰撞层矩阵；
- 换图时**优先换数据**；要扩展生成器，就明确新增支持哪些构件或规则。

细节见 `references/unity-assembly.md`。

---

## 4. 自检、返工、交付

**测量**（在场景里，不在图纸上）：

- 按冻结清单逐项测实际位置；
- 双向角色胶囊扫掠：**每个接口正反各测一次**；
- 多层：**每层分别测**（探测高度 = 该层地面 + 0.9m），窗/门/开放边不跨层混测；
- 楼梯**单独测**：真实 CharacterController 从 1F 走到 2F（上行）、再从 2F 走回 1F（下行），
  记录脚底高度变化、用时、水平距离、卡点；不使用传送；
- 测脚下地面（射线命中地板 ≠ 角色真的着地）；
- 对"禁止穿过"的墙、窗、栏杆也测阻挡；
- 发现清单外的额外通道同样登记。

**对账**：

```bash
python scripts/check_interfaces.py examples/plan/interfaces.json examples/measured/interfaces.json
# 多层：plan.json 直接就是 {"floors":[{level, rooms[], walls[], interfaces[]}]}，实测同结构
python scripts/check_interfaces.py examples/schmidt-2f/plan.json examples/schmidt-2f/measured.json
```

它检查：漏测 / 额外接口 / 无证据文件 / 双向不符 / 缺落脚面 / 待核项。
**多层**：输入可以是单层平铺数组（旧格式），也可以是 `{"floors":[{level, interfaces:[...]}]}`；
按 (level,id) 展平后同样规则对账。楼梯接口同样要求正反两个方向（上行/下行）、落脚面、证据文件。
**它不代替 Unity 测量，也检测不了漏读的原图标记。**

**走访**（Play 模式）：从出生点连续走，不传送绕开门槛；多层要连续上楼、平台转身、下楼。

**目视**：同朝向分层俯视对照原图，再看斜视、人眼高度的门口、楼梯与接缝。

**交付要分开写**：`实测通过` / `未验证` / `待用户终验`。

---

## 5. 边界

- 只有区域名称或大地图缩略图 → 明确说明哪些建筑无法可靠复原，不要猜造。
- "能走通"不代表隔墙完整；"重建输出一致"不等于"还原正确"。
- 整体美术交给 `natural-language-game-art`，换装后要复查动线。

---

## 参考

- `references/space-rules.md`：标定、接口定义、共墙、楼梯的通用规则与默认值。
- `references/unity-assembly.md`：ProBuilder 装配流程与坐标系约定。
- `references/multi-floor-source.md`：多层图纸来源/许可/下载校验 + 无尺寸标注时的标准件标定依据。
- `assets/acceptance-template.md`：交付单模板。
- `examples/real-rooms-5f/`：单层真实图纸 15 房间 22 接口全通过。
- `examples/schmidt-2f/`：**多层**（两层 + 楼梯）矢量图 → plan.json（34 接口）→ Unity 双层白模 →
  逐层双向实测 + 楼梯上下行 + 连续走访，证据在 `examples/schmidt-2f/evidence/`。
- `scripts/check_interfaces.py`：对账脚本（支持单层/多层）；`scripts/selftest.py`：脚本自测；
  `scripts/unity_env.py`：跨平台探测 Unity 编辑器与 Mono。
