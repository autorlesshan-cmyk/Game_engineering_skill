---
name: ue-whitebox
description: Turn a building floor plan (or a set of level plans) into a walkable Unreal Engine whitebox, then prove it matches the drawing. Use when the user gives a plan, a floor-plan screenshot, or asks to build rooms in UE, fix missing doors or seams, or make multi-floor stairs walkable. Covers scale calibration, freezing the expected opening list before building, shared-wall ownership, stair math, two-way passability tests, and a plan-vs-measured reconciliation (engine-agnostic script shared with the Unity twin package).
compatibility: 需要 Unreal Engine（本包在 UE 5.8 + PythonScriptPlugin 上实测）；建墙走 Geometry Script（需启用 GeometryScripting 插件）或退化为编辑器放置立方体；对账脚本只用 Python 标准库。
metadata:
  version: "1.1.0"
  status: "method tested end-to-end on UE 5.8: 单层 5F（70 墙块 / 22 接口 / 15 房间）+ 两层 Schmidt-Lademann（161 盒体 / 34 接口 / 楼梯 CharacterMovement 上下行 / 15 空间走访）"
---

# UE 关卡白盒（图纸 → 可走白模）

交付目标三样：**一份可重建蓝图**、**一张能直接运行的 UE 关卡**、**一份带证据的核查结果**。
与 Unity 版孪生包 `plan-to-playable-whitebox`（skills.tsv #04）共用同一张图纸、同一份冻结接口清单
`plan.json`、同一个引擎无关对账脚本 `check_interfaces.py`——两引擎实测可逐接口对照
（见 `references/case-same-plan.md`）。

两个已验案例：**单层**幸福里 5-2002（`/Game/Maps/Wb5F`，22 接口 / 15 房间）与
**两层** Schmidt-Lademann 住宅 1958（`/Game/Maps/WbMulti2F`，34 接口 / 2 层 15 空间 / 楼梯上下行）。
多层扩展见 §6。

## 0. 模式门禁

| 模式 | 触发 | 允许 | 禁止 |
|---|---|---|---|
| **读图模式**（默认） | "看看这张图能不能做"、"估一下工作量" | 标定、追线、出接口清单与蓝图草案 | 建关卡、改工程、声称已可走 |
| **装配模式** | 明确说"做出来 / 建白模 / 修漏门" | 在独立输出路径建关卡、测量、返工 | 改用户既有场景、覆盖参考版、强关编辑器 |

**没有明确装配指令，只出蓝图与清单。**

## 1. 从图上建立真值清单（引擎无关）

与 Unity 版同源，四条铁律：

1. **逐图定标**：用横、纵两条尺寸链分别换算 毫米/单位，再取另一段已标尺寸交叉核对；
   未知尺寸按默认值并**标出依据**（本案例层高 2800 为图上未标默认值）；一张图一个标定。
2. **逐层追线**：沿外轮廓、房间周界、楼层上下接口走一遍，每段标明
   `实墙 / 窗 / 门 / 开放边界 / 临空栏杆 / 待核`；功能分区边界**不自动变成墙**。
3. **生成前冻结接口清单**：逐个编号，记录楼层、连接哪两侧、图号与像素范围、期望
   `通行 / 阻挡 / 待核`；导出 `plan.json`（字段：`probe.axis/line/at/width/height/radius/clearance`，
   毫米）。**不得读取待生成场景来补造"真值"**。
4. 待核项用 `expect:"unknown"` 登记，对账脚本会判不通过，逼你先取证后建模。

> 本案例直接复用 Unity 包 `examples/real-rooms-5f/plan.json`（sha256 逐字节一致，见
> `references/case-same-plan.md`）：22 条接口（10 门 + 5 开放边 + 6 窗 + 1 门型 K03），
> 期望 16 pass / 6 block，unknown 0。

## 2. 从蓝图推导构件

统一单位、原点、正方向；多层用公共轴网对齐；**净高与层高分开**。
先定共享墙归属 → 算接触面 → 统一扣除所有门窗 → 最后拆件：

- **门宽是洞口宽**，不是墙轴距；门顶封墙（过梁）、门槛两侧的落脚面同属一个接口；
- **窗台与临空栏杆保留阻挡**（不是"开个洞"就算窗）；窗带 900–2100 做玻璃体（保留碰撞），
  0–900 为窗下墙，2100–2800 为过梁；
- T 角：贯通墙连续通过，支墙止于其近侧面；L 角：指定唯一覆盖者；
- 楼板按翼/缝分块拼合（本案例 5 块拼 L 形 + 入户门外走道，保证门洞两侧都有落脚面）；
- **楼梯**：按总升高推级数与踏步进深，检查休息平台、落点、转身空间、头顶净空（本案例无楼梯）。

拆段规则（与 Unity 侧 `build.py` 完全一致，保证两引擎墙块一一对应）：

```
门洞 (lo,hi) → [start..lo]×[0..H] + 过梁 [lo..hi]×[2100..H]
窗洞 (lo,hi) → 窗下墙 [lo..hi]×[0..900] + 玻璃 [lo..hi]×[900..2100]（厚 60）+ 过梁 [lo..hi]×[2100..H]
```

## 3. 在 UE 里装配

### 3.1 先探测 Geometry Script（必做，不要假设）

```python
import unreal
[ n for n in dir(unreal) if "GeometryScript" in n ]   # 看 GeometryScriptLibrary 在不在
```

- 在 UE 5.8 上，`unreal.GeometryScriptLibrary` **默认不暴露**：GeometryScripting 插件未启用时
  `dir(unreal)` 里只有 `GeometryScript*` 命名结构体（344 个名字），没有库类；
- 在工程 `.uproject` 启用 `GeometryScripting` 插件后（引擎安装包自带预编译二进制，无需编译引擎）
  → `unreal.GeometryScriptLibrary` / `unreal.EditorDynamicMeshLibrary` 可用。
- **可用就 Geometry Script 建墙**（`append_box` 动态网格 → `copy_to_static_mesh` 烘焙资产 →
  `StaticMeshEditorSubsystem.add_simple_collisions` 生成碰撞 → 放 StaticMeshActor）；
- **不可用就退化为"编辑器放置 StaticMeshActor 立方体"**（`/Engine/BasicShapes/Cube` 缩放），
  与 Unity 侧用 `GameObject.CreatePrimitive(Cube)` 相同。本包 `build_floor.py` 两种路径都实现，
  运行时会记录实际走哪条路（`evidence/build_floor.json` 的 `build_method` 字段），
  **不要口头声称用了几何脚本，用日志证明**。

### 3.2 数据：复用同一份坐标

- 唯一数据源是 Unity 包 `examples/real-rooms-5f/spec.py`（`rooms.md` §7 指明）：
  31 段墙（毫米，含门洞/窗带）、15 房间、22 接口。`build_floor.py` 只读 `import spec`，
  **不复制、不重抄坐标**——两引擎建出来的是同一份数字。
- 单位换算：毫米 ÷10 → 厘米；UE 默认 1uu=1cm，1cm=1uu。图纸 X→UE X、图纸 Z→UE Y、图纸标高→UE Z。
- 本案例不沿用 Unity 的"原点平移"（Unity 把原点移到楼板中心），UE 直接放图纸原点（X 0..1486cm、
  Y −99.5..2229.2cm），探测/走访坐标全部由毫米 ÷10 得出。

### 3.3 生成与保存

```bash
UE="/Users/Shared/Epic Games/UE_5.8/Engine/Binaries/Mac/UnrealEditor-Cmd"
"$UE" ~/Documents/ue-cpp/UETasks.uproject -unattended -nosplash -nullrhi -stdout \
    -ExecCmds="py /abs/path/ue-whitebox-skill/scripts/build_floor.py,quit"
```

注意 `-ExecCmds` 用**逗号**分隔命令（不是分号）。脚本流程：新建 `/Game/Maps/Wb5F` →
楼板 5 块 → 70 墙块 → 15 房间空标签 → 放置 `AWbProbeRunner` → 保存关卡 →
写 `evidence/build_floor.log/.json` → `quit_editor`。独立关卡，不动既有 TestMap。

## 4. 双向实测（C++ probe，`-game` 模式）

实测必须在**场景里**，不在图纸上。UETasks 模块里两个类：

- `AWbProbeRunner`（对应 Unity `WbRooms.cs`）：命令行 `-wbprobe` 触发。
  读**同一份** `plan.json`（路径由 `WB_UE_PLAN` 指定），对每个接口做：
  - 双向胶囊扫掠：胶囊 r=0.30m、半高 0.30m、中心高 0.90m，起止 = 墙中心线 ±0.65m，
    `SweepSingleByChannel(ECC_Pawn)` 正反各一次，命中 → `block`；
  - 落脚面：接口中心从 2m 高向下打 4m，任何命中 → `floor:true`（与 Unity 同款判定）；
  - 每接口一条 `evidence/5F-*.txt`；另做 10 道实墙反向自检（必须全部 block，
    证明 pass 不是因为没有碰撞体）。
- `AWbWalkerPawn`（对应 Unity `WbWalkthrough.cs`）：实测后由 runner 生成，
  0.60×1.80 胶囊**连续实走**（固定步长 0.02s 手动推胶囊 + 重力 + 沿法线滑动，
  语义与 CharacterController.Move 一致），从入户门外出发按 15 房间代表点 + 门洞中心
  路线走访，全程不传送；卡住才左右微调，记录到达/卡点/逐门净距，最后正面撞实墙自检。

运行与对账（`scripts/measure_interfaces.py` 封装，或手动）：

```bash
"$UE" ~/Documents/ue-cpp/UETasks.uproject /Game/Maps/Wb5F -game -nullrhi \
    -unattended -nosplash -stdout -wbprobe        # WB_UE_OUT/WB_UE_PLAN 环境变量指定输出
python scripts/check_interfaces.py plan.json measured.json   # 退出码 0 = 通过
```

## 5. 自检、返工、交付

- **对账**：`check_interfaces.py` 检查漏测/额外接口/无证据文件/双向不符/缺落脚面/待核项。
  它**不代替 UE 测量，也检测不了漏读的原图标记**。
- **走访**：Play 模式连续走，不传送绕开门槛；多层要连续上楼、平台转身、下楼。
- **目视**：同朝向分层俯视对照原图，再看斜视、人眼高度的门口与接缝（nullrhi 跑不到就如实写"未目视"）。
- **交付要分开写**：`实测通过` / `未验证` / `待用户终验`。
- 一键验证：`python scripts/verify_ue_whitebox.py`，全 PASS 才可宣称完成。v1.1.0 起同时验收单层与两层
  （多层：34 接口、楼梯 CharacterMovement 轨迹、15/15 空间、134 站、对账 exit 0）。

## 6. 多层白盒（两层 + 楼梯，v1.1.0）

数据仍只读复用一个 `spec.py`（本案例复用 Unity 包 `examples/schmidt-2f/spec.py`，毫米/图元坐标，
`build_data.py` 由它生成多层 `plan.json`），并另生成一份 C++ 运行时用的
`examples/schmidt-2f/ue_multifloor_meta.json`（实墙取样 / 走向路线 / 楼梯参数 / 房间表，全部由 spec 推导）。

### 6.1 构件口径（与 Unity 侧同构）

| 构件 | 做法 |
|---|---|
| 楼板 | 逐层放盒体，顶面 = 该层标高；**2F 主楼板按梯井矩形做轴对齐差集**（一块拆成 4 块），1F 6 块 + 2F 7 块 |
| 墙/门/窗 | 与单层同规则：门洞→过梁、窗→窗下墙+玻璃(60)+过梁；另处理图上 `rail`（1m 高栏杆） |
| 楼梯可见几何 | **照图建 12 级踏步**（225 升 / 229.09 进深 / 960 宽），踏步**不参与碰撞** |
| 楼梯碰撞 | **一条 0.96m 宽、0.2m 厚的斜坡代理**（坡角 atan(2700/2520)=46.97°，坡长 3.693m），与 Unity 同做法；梯段西侧 12 块随梯拦板有碰撞 |
| 建法 | 与单层相同：编辑器放置 `/Engine/BasicShapes/Cube` 的 StaticMeshActor（本机 GeometryScript 不可用，`build_method=cubes`） |

**坑（已修，如实记录）**：`spawn_actor` 当帧对踏步调用 `set_collision_enabled(NO_COLLISION)` 会被
OnRegister 按 StaticMesh 资产重新初始化覆盖——必须在全部 Actor 注册后再做第二遍
`set_collision_enabled` + `set_actor_enable_collision(False)`，并在建关脚本里自检
（`stair_steps_collision_disabled_verified=12`）。

### 6.2 逐层双向实测

- 探针按 `plan.json.floors[]` 逐层做，**探测高度 = 该层地面 + 0.90m**（2F 为 2700+900mm），
  其余参数与单层/Unity 完全一致（胶囊 r=0.30、半高 0.30、起止=墙中心线 ±0.65m）；
- 落脚面判定带楼层门槛：射线命中点与该层标高差 < 350mm 才算（防止 2F 接口误吃 1F 地面）；
- 楼梯接口 `1F-S01` **不做扫掠**，由真实角色上下行实测（见 6.3）；
- 实墙反向自检 12 道（两层各 6 道，来自 spec.SOLID_SAMPLES），必须 12/12 block。

### 6.3 楼梯上下行（不许传送）

用真实 `ACharacter + UCharacterMovementComponent`（`bRunPhysicsWithNoController=true`，无 PlayerController
场景仍由 CMC 推进物理），每帧 `AddMovementInput` 朝目标点水平方向，记录脚底高度（胶囊中心 − 半高）：

1. 先用 **UE 默认参数** 跑上行：`MaxWalkableFloorAngle=44°`（默认）→ 本梯坡角 46.97° 被判不可走，
   在坡底打滑/被挡，**FAIL**（如实记录，见 `evidence/1F-S01.txt` 试验1 轨迹）；
2. 按预案调参：`SetWalkableFloorAngle(50°)` + `bUseFlatBaseForFloorChecks=true`，
   `MaxStepHeight` 保持 45cm（斜坡代理无台阶，不需要放大）→ 上行/下行均 PASS；
3. 上下行两端各留 0.3m 落平段（水平 3.06m，实测 2.98/2.99m），避免停在坡底边；
4. 脚底轨迹至少取 3 个中间采样，全部原始样本写入证据。

### 6.4 两层走访

走访同样用真实 `ACharacter + CMC`（不是固定步长手推胶囊）：从入户室外出发，按冻结路线 134 站
（门洞已展开为 approach→门洞→approach）连续走完 1F→2F→1F，全程只 `AddMovementInput`、**无传送**。
到达判定 = 水平误差 ≤0.12m **且** 楼层一致（|脚底−目标层标高| < 1m，防止在 1F 地面从 2F 房间正下方
"假到达"）。楼梯口容差 0.10m；下楼梯到梯口时脚底约 0.45m（胶囊停在坡口，Unity 同现象 0.24m），
由下一腿走出梯段后脚底回到 ≤0.10m 做"落平确认"。

发现并修掉的坑（如实）：
- 走访用的容器 Pawn 若保留胶囊碰撞会站在出生点，把走回室外的角色挡在 0.60m 外 → 改成
  `SetCollisionEnabled(NoCollision)`，角色另用专用 ACharacter；
- 真实角色在门口/坡口的阻挡诊断要先 `AddIgnoredActor(自身角色)`，否则命中的是自身胶囊。

### 6.5 命令

```bash
UE="/Users/Shared/Epic Games/UE_5.8/Engine/Binaries/Mac/UnrealEditor-Cmd"; PJ=~/Documents/ue-cpp/UETasks.uproject
# 建两层关卡（可重复执行：已存在则删资产重建，绝不写 TestMap/Wb5F）
WB_UE_OUT="$PWD/examples/schmidt-2f" "$UE" "$PJ" /Game/Maps/TestMap -unattended -nosplash -nullrhi -stdout \
    -ExecCmds="py $PWD/scripts/build_multifloor.py,quit"
# 逐层实测 + 楼梯上下行 + 两层走访 + 对账
python3 scripts/measure_multifloor.py
python3 scripts/check_interfaces.py examples/schmidt-2f/plan.json examples/schmidt-2f/measured.json   # exit 0
```

## 7. 边界

- 只有区域名称或大地图缩略图 → 明确说明哪些建筑无法可靠复原，不要猜造。
- "能走通"不代表隔墙完整；"重建输出一致"不等于"还原正确"。
- 白盒不含家具；若图面把通高柜体当隔断，按"功能边界不自动变墙"判开放，并在案例里写明口径
  （本案例 5F-K02 即此情形，两引擎口径一致）。

## 参考

- `references/case-same-plan.md`：同一张图纸、两个引擎的对照案例（单层 22 接口 + **两层 34 接口/楼梯/走访**
  Unity vs UE 对照表 + 不一致项解释）。
- `scripts/check_interfaces.py`：引擎无关对账脚本（与 Unity 包同文件）。
- Unity 孪生包 `~/Desktop/游戏技能集/01-代码/plan-to-playable-whitebox-v2/`：标定/追线/取证过程与 rooms.md 全记录。
