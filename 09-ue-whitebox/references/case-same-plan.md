# 案例：同一张图纸、两个引擎 —— 幸福里 5-2002（五层）整层白盒

> 图纸：`~/Desktop/游戏技能集/05-素材/幸福里5-2002(2)(2).pdf`（矢量 PDF，AutoCAD 出图）
> Unity 孪生包：`~/Desktop/游戏技能集/01-代码/plan-to-playable-whitebox-v2/examples/real-rooms-5f/`（skills.tsv #04）
> 本包（UE）：`~/Desktop/游戏技能集/01-代码/ue-whitebox-skill/`（skills.tsv #09）
> 结论先行：**两引擎用同一份冻结清单、同一份对账脚本、同一份坐标数据，22 接口双向实测逐条一致，
> 对账各自 exit 0；走访均 15/15 房间、0 卡死，模拟用时相差 <1%。**
>
> **v1.1.0 起**：本文 §8 增加**多层（Schmidt-Lademann 两层）**对照案例——34 接口逐条一致、楼梯
> CharacterMovement 上下行、两层 15/15 空间走访；单层部分（§1–§7）保持不变。

## 1. 共享了什么（同一份的边界）

| 共享物 | 位置 | 一致性保证 |
|---|---|---|
| 图纸标定与追线结论 | Unity 包 `rooms.md` §1/§5 | 直接引用，不重做 |
| 墙/房间/接口坐标（毫米） | Unity 包 `spec.py`（rooms.md §7 指明的唯一数据源） | UE 的 `build_floor.py` **只读 `import spec`**，不复制不重抄 |
| 冻结接口清单 | 本包 `plan.json` = Unity 包 `plan.json` | sha256 `19a44c48…` 逐字节一致 |
| 对账脚本 | 本包 `scripts/check_interfaces.py` = Unity 包同文件 | 引擎无关，逐字节一致 |

## 2. 两引擎的建法对照

| 项 | Unity | UE（本包） |
|---|---|---|
| 版本 | Unity 2022.3（批次模式） | UE 5.8.4（UnrealEditor-Cmd） |
| 建墙方式 | `GameObject.CreatePrimitive(Cube)` | **编辑器放置 `/Engine/BasicShapes/Cube` 的 StaticMeshActor 立方体** |
| Geometry Script | 不适用 | **探测失败，未使用**（见 §6：插件启用后模块已加载，但 UE 5.8 Python 的 `unreal` 模块不暴露 `GeometryScriptLibrary`，见 `evidence/geometry_script_probe_*.json`） |
| 单位 | 毫米→米，原点平移（x−7.43, z−11.6435） | 毫米→厘米（UE 默认 1uu=1cm），直接用图纸原点 |
| 墙块拆段 | `build.py`：门洞→两侧墙+过梁；窗→窗下墙+玻璃+过梁 | `build_floor.py` 同规则（玻璃厚 60、过梁 2100–2800、窗台 0–900） |
| 墙块数 | 72（rooms.md §5b） | **72**（31 段墙展开，6 玻璃 + 15 过梁 + 6 窗下墙） |
| 楼板 | 5 块拼 L 形 + 入户门外走道 | 同（5 块，顶面 Z=0） |
| 角色 | CharacterController r=0.30 h=1.80 skin=0.08 | 胶囊 r=0.30 h=1.80（无 skin，UE 胶囊无该概念） |
| 实测方式 | `Physics.CapsuleCast` 双向 ±0.65m + Raycast 落脚面 | `SweepSingleByChannel(ECC_Pawn)` 双向 ±0.65m + LineTrace 落脚面（参数同） |
| 走访 | 固定步长 0.02s 手推 CC.Move | 固定步长 0.02s 手推胶囊（SafeMoveUpdatedComponent + SlideAlongSurface），帧率无关 |

## 3. 22 接口逐条对照（Unity measured.json vs UE measured.json）

冻结清单期望：pass 16（10 门 + 5 开放边 + 1 门型 K03）、block 6（窗）。
两引擎的 `forward/reverse/floor` **22/22 完全一致**：

| 编号 | 类型 | 期望 | Unity 正/反 | UE 正/反 | 落脚面 | 一致 | 逐门净距 Unity/UE（mm） |
|---|---|---|---|---|---|---|---|
| 5F-D01 | door | pass | pass/pass | pass/pass | ✓/✓ | ✓ | 430 / 430 |
| 5F-D02 | door | pass | pass/pass | pass/pass | ✓/✓ | ✓ | 46 / 46 |
| 5F-D03 | door | pass | pass/pass | pass/pass | ✓/✓ | ✓ | 82 / 76 |
| 5F-D04 | door | pass | pass/pass | pass/pass | ✓/✓ | ✓ | 74 / 74 |
| 5F-D05 | door | pass | pass/pass | pass/pass | ✓/✓ | ✓ | 89 / 87 |
| 5F-D06 | door | pass | pass/pass | pass/pass | ✓/✓ | ✓ | 36 / 38 |
| 5F-D07 | door | pass | pass/pass | pass/pass | ✓/✓ | ✓ | 82 / 87 |
| 5F-D08 | door | pass | pass/pass | pass/pass | ✓/✓ | ✓ | 284 / 285 |
| 5F-D09 | door | pass | pass/pass | pass/pass | ✓/✓ | ✓ | 228 / 228 |
| 5F-D10 | door | pass | pass/pass | pass/pass | ✓/✓ | ✓ | 480 / 480 |
| 5F-K01 | open | pass | pass/pass | pass/pass | ✓/✓ | ✓ | 862 / 864 |
| 5F-K02 | open | pass | pass/pass | pass/pass | ✓/✓ | ✓ | 430 / 430 |
| 5F-K03 | door | pass | pass/pass | pass/pass | ✓/✓ | ✓ | 36 / 34 |
| 5F-K04 | open | pass | pass/pass | pass/pass | ✓/✓ | ✓ | 3144 / 3132 |
| 5F-K05 | open | pass | pass/pass | pass/pass | ✓/✓ | ✓ | 836 / 836 |
| 5F-K06 | open | pass | pass/pass | pass/pass | ✓/✓ | ✓ | 412 / 415 |
| 5F-W01 | win | block | block/block | block/block | ✓/✓ | ✓ | 窗：按 block 设计，未走 |
| 5F-W02 | win | block | block/block | block/block | ✓/✓ | ✓ | 同上 |
| 5F-W03 | win | block | block/block | block/block | ✓/✓ | ✓ | 同上 |
| 5F-W04 | win | block | block/block | block/block | ✓/✓ | ✓ | 同上 |
| 5F-W05 | win | block | block/block | block/block | ✓/✓ | ✓ | 同上 |
| 5F-W06 | win | block | block/block | block/block | ✓/✓ | ✓ | 同上 |

对账：Unity `check_interfaces.py plan.json measured.json` → exit 0；UE 同脚本同清单 → **exit 0**。

## 4. 走访对照

| 项 | Unity（2026-12-08 重跑） | UE（本包） |
|---|---|---|
| 到达 | 15/15（误差 0.10–0.12m，阈值 1.0m） | **15/15（误差 0.097–0.119m）** |
| 卡住 | 0 次，左右微调 0 次 | **0 次，微调 0 次** |
| RUN A 用时 | 152.02s | **153.42s**（+0.92%） |
| 路径长度 | 175.43m | **175.58m**（+0.09%） |
| 轨迹点 | 1472 | **1472** |
| 往返 | 入户→主卧 19.30s / 主卧→入户 18.74s | 单程（含在 RUN B）出入各 131.53s/150.42s 内到达、err 0.11/0.12m |
| 碰撞自检 | 停 x=9835mm（期望，skin 0.08） | **停 x=9913mm（期望 9915，无 skin）**，判定 PASS |

## 5. 不一致项（如实列出 + 解释）

**粗粒度结论（forward/reverse/floor）没有不一致项：22/22 相同。** 细粒度差异全部是"角色表皮参数与滑动算法的毫米级差异"，与图纸几何无关：

1. **逐门净距差 2–12mm**（D03 76 vs 82、D06 38 vs 36、D07 87 vs 82、K01 864 vs 862、
   K03 34 vs 36、K04 3132 vs 3144、K06 415 vs 412）。
   解释：Unity CharacterController 有 skin=0.08（等效体宽 760mm），UE 胶囊无 skin（体宽 600mm）；
   两引擎的贴墙滑动算法不同（CC.Move vs SlideAlongSurface+TwoWallAdjust），
   到门洞中心的侧偏差几个毫米属正常。两者都 >0 且都走通，结论一致。
2. **实墙自检停止点**：Unity 停在 x=9835mm，UE 停在 x=9913mm。差 78mm ≈ skin 宽度 80mm，
   正是"CC 的 skin 计入阻挡距离、UE 胶囊没有 skin"的预期差异；两引擎都判 PASS。
3. **阻挡物名称不同**：Unity 证据写 GameObjects 名（如 `INT-W-r_B`），UE 证据写
   引擎内部 actor 名（如 `StaticMeshActor_18`）——UE 的 `GetName()` 是内部名；
   UE 侧通过标签（`EXT-N-mid_L` 等）与 actor 名一一对应，不影响判定。
4. **UE 实测胶囊贴地高度**：走动时胶囊底部悬停约 0.44cm（重力修正步长 4cm/步被楼板截断，
   未做二次下压）。对 0..210cm 门洞与 0..900cm 窗下墙的判定无影响；若要严格贴地可加一步
   向下的收尾 sweep，本次未做。
5. **测量数据文件编码**：UE 的 evidence/*.txt 带 UTF-8 BOM，measured.json/walkthrough.json 无 BOM；
   `check_interfaces.py` 用 utf-8-sig 读取，两个引擎的产物都兼容。

## 6. Geometry Script 探测记录（如实）

| 步骤 | 结果 |
|---|---|
| 插件未启用 | `dir(unreal)` 含 `GeometryScript*` 名字 275–344 个，但 `has_GeometryScriptLibrary=False`（`evidence/geometry_script_probe_1_plugin_disabled.json`） |
| 启用工程插件 `GeometryScripting`（引擎自带预编译二进制） | 日志确认 `Mounting Engine plugin GeometryScripting`、`GeometryScriptingCore/GeometryScriptingEditor` 两个模块加载；**但 `unreal.GeometryScriptLibrary` / `unreal.EditorDynamicMeshLibrary` 仍不暴露**（`evidence/geometry_script_probe_2_plugin_enabled.json`） |
| 结论 | **UE 5.8 本安装包（5.8.4-58902052）的 Python 绑定不含 GeometryScript 库类** → 按预案退化为"编辑器放置 StaticMeshActor 立方体"，与 Unity 用 Primitive 同构；`evidence/build_floor.json` 的 `build_method=cubes` 记录在案 |

## 7. 证据一览

| 文件 | 内容 |
|---|---|
| `measured.json` | UE 22 接口双向实测（与 Unity 同 schema） |
| `evidence/5F-*.txt`（22 个） | 每接口的双向扫掠记录（参数、命中物、距离） |
| `evidence/5F-SOLID-selftest.txt` | 10 道实墙反向自检 10/10 block |
| `evidence/walkthrough.log` / `.json` / `_path.png` | 连续走访：15/15、0 卡死、1472 轨迹点、路径图 |
| `evidence/build_floor.log` / `.json` | 建墙记录：31 段墙→72 墙块、方法=cubes、GeometryScript 探测结论 |
| `evidence/geometry_script_probe_*.json` | 两次探测原始结果 |
| `evidence/compile.log` | UETasksEditor 编译 0 error |
| `evidence/ue_game_stdout.log` | 实测运行的引擎 stdout |
| `evidence/verify_ue_whitebox.log` | 一键验收全 PASS |

## 8. 多层扩展：Schmidt-Lademann 住宅 1958（两层，v1.1.0）

> 图：**Schmidt-Lademann house floor plan**（Frank-Peter Schmidt-Lademann，CC BY-SA 4.0，
> [Wikimedia Commons](https://commons.wikimedia.org/wiki/File:Schmidt-Lademann_house_floor_plan.svg)，
> 1958 年 Iwan Iwanoff 设计；矢量 SVG，含 1F/2F 两张平面与 UP/D 楼梯箭头）
> Unity 孪生包：`~/Desktop/游戏技能集/01-代码/plan-to-playable-whitebox-v2/examples/schmidt-2f/`（v2.4.0）
> 本包（UE）：`examples/schmidt-2f/`（v1.1.0）
> 结论先行：两引擎用**同一份** `spec.py`（唯一数据源）与 `plan.json`（sha256 `967e4558…` 逐字节一致）、
> **同一个** `check_interfaces.py`（多层版逐字节一致）；**34 接口双向实测逐条一致**（18 pass + 15 block +
> 楼梯 1 条由实走计），对账各自 **exit 0**；楼梯用真实 UE `CharacterMovement` 上下行（默认 44° 不可走 →
> 调 50° 通过）；两层 **15/15 空间连续走访、0 卡死**；差异集中在"默认可走坡角、胶囊落地差、到点容差"三类。

### 8.1 共享了什么（同一份的边界）

| 共享物 | 位置 | 一致性保证 |
|---|---|---|
| 图纸标定与追线结论 | Unity 包 `examples/schmidt-2f/spec.py` / `rooms.md` | UE 的 `build_multifloor.py` **只读 `import spec`**，不重抄坐标 |
| 构件几何 | `spec.py` 的 `WALLS/SLABS/STAIR/ROOMS/INTERFACES/SOLID_SAMPLES/TOUR` | UE 按其规则展开出 161 盒体 + 1 斜坡代理；**161/150 碰撞数与 Unity 相同** |
| 冻结接口清单 | 本包 `examples/schmidt-2f/plan.json` = Unity 包同文件 | sha256 `967e4558…` 逐字节一致 |
| 对账脚本 | 本包 `scripts/check_interfaces.py` = Unity 包同文件 | 支持单层平铺 + 多层嵌套两种格式，逐字节一致 |
| 走访路线 | `spec.expand_route()` 展开 134 站（门洞→approach→门洞→approach） | 两引擎同一份 134 站坐标 |

### 8.2 两引擎的建法对照

| 项 | Unity | UE（本包） |
|---|---|---|
| 版本 | Unity 2022.3（批处理播放器） | UE 5.8.4（UnrealEditor-Cmd） |
| 关卡 | `Assets/Scenes/WbMulti.unity` | `/Game/Maps/WbMulti2F`（新关卡，不动 Wb5F/TestMap） |
| 建法 | `GameObject.CreatePrimitive(Cube)` | 编辑器放置 `/Engine/BasicShapes/Cube` 的 StaticMeshActor（`build_method=cubes`） |
| 楼板 | 1F 6 块 + 2F 4 块（2F 主楼板按梯井差集拆开） | 同：1F 6 块 + 2F 7 块（2F 主楼板差集拆 4 块） |
| 楼梯可见几何 | 12 级踏步（**移除 BoxCollider**） | 12 级踏步（**关闭碰撞**：`CollisionEnabled=NoCollision` + actor 级关闭，建关脚本自检 12/12） |
| 楼梯碰撞 | 1 条 0.96m 宽斜坡板（坡角 47.0°，厚 0.2m） | 1 条 0.96m 宽斜坡代理（坡角 46.97°，厚 0.2m），与 Unity 同做法 |
| 随梯拦板 | 12 块 1m 高（有碰撞） | 同 |
| 单位 | 毫米→米，原点平移 | 毫米→厘米（1uu=1cm），直接用图纸原点 |
| 探针 | `Physics.CapsuleCast` 双向 ±0.65m + Raycast 落脚面 | `SweepSingleByChannel(ECC_Pawn)` 双向 ±0.65m + LineTrace 落脚面（参数同，**高度=该层地面+0.9m**） |
| 角色 | CharacterController r=0.30 h=1.80 skin=0.08 | v1.1.0：真实 `ACharacter + UCharacterMovementComponent`（r=0.30 h=1.80） |

### 8.3 34 接口逐条对照（Unity measured.json vs UE measured.json）

接口分布：1F 19（7 门 + 3 开放边 + 8 窗 + 1 楼梯）、2F 15（7 门 + 1 开放边 + 7 窗）。
冻结期望：**非楼梯 18 pass + 15 block + 楼梯 1 pass**。两引擎 `forward/reverse/floor` **34/34 完全一致**：

| 编号 | 类型 | 期望 | Unity 正/反 | UE 正/反 | 落脚面 U/E | 一致 |
|---|---|---|---|---|---|---|
| 1F-D01 | door | pass | pass/pass | pass/pass | ✓/✓ | ✓ |
| 1F-D02 | door | pass | pass/pass | pass/pass | ✓/✓ | ✓ |
| 1F-D03 | door | pass | pass/pass | pass/pass | ✓/✓ | ✓ |
| 1F-D04 | door | pass | pass/pass | pass/pass | ✓/✓ | ✓ |
| 1F-D05 | door | pass | pass/pass | pass/pass | ✓/✓ | ✓ |
| 1F-D06 | door | pass | pass/pass | pass/pass | ✓/✓ | ✓ |
| 1F-D07 | door | pass | pass/pass | pass/pass | ✓/✓ | ✓ |
| 1F-K01 | open | pass | pass/pass | pass/pass | ✓/✓ | ✓ |
| 1F-K02 | open | pass | pass/pass | pass/pass | ✓/✓ | ✓ |
| 1F-K03 | open | pass | pass/pass | pass/pass | ✓/✓ | ✓ |
| 1F-W01 | win | block | block/block | block/block | ✓/✓ | ✓ |
| 1F-W02 | win | block | block/block | block/block | ✓/✓ | ✓ |
| 1F-W03 | win | block | block/block | block/block | ✓/✓ | ✓ |
| 1F-W04 | win | block | block/block | block/block | ✓/✓ | ✓ |
| 1F-W05 | win | block | block/block | block/block | ✓/✓ | ✓ |
| 1F-W06 | win | block | block/block | block/block | ✓/✓ | ✓ |
| 1F-W07 | win | block | block/block | block/block | ✓/✓ | ✓ |
| 1F-W08 | win | block | block/block | block/block | ✓/✓ | ✓ |
| 1F-S01 | stair | pass | pass/pass | pass/pass | ✓/✓ | ✓ |
| 2F-D01 | door | pass | pass/pass | pass/pass | ✓/✓ | ✓ |
| 2F-D02 | door | pass | pass/pass | pass/pass | ✓/✓ | ✓ |
| 2F-D03 | door | pass | pass/pass | pass/pass | ✓/✓ | ✓ |
| 2F-D04 | door | pass | pass/pass | pass/pass | ✓/✓ | ✓ |
| 2F-D05 | door | pass | pass/pass | pass/pass | ✓/✓ | ✓ |
| 2F-D06 | door | pass | pass/pass | pass/pass | ✓/✓ | ✓ |
| 2F-D07 | door | pass | pass/pass | pass/pass | ✓/✓ | ✓ |
| 2F-K01 | open | pass | pass/pass | pass/pass | ✓/✓ | ✓ |
| 2F-W01 | win | block | block/block | block/block | ✓/✓ | ✓ |
| 2F-W02 | win | block | block/block | block/block | ✓/✓ | ✓ |
| 2F-W03 | win | block | block/block | block/block | ✓/✓ | ✓ |
| 2F-W04 | win | block | block/block | block/block | ✓/✓ | ✓ |
| 2F-W05 | win | block | block/block | block/block | ✓/✓ | ✓ |
| 2F-W06 | win | block | block/block | block/block | ✓/✓ | ✓ |
| 2F-W07 | win | block | block/block | block/block | ✓/✓ | ✓ |


对账：Unity `check_interfaces.py examples/schmidt-2f/plan.json examples/schmidt-2f/measured.json` → **exit 0**；
UE 同一份脚本同清单 → **exit 0**。实墙反向自检：Unity 12/12 block；**UE 12/12 block**（两层各 6 道）。

### 8.4 楼梯上下行对照（关键）

几何：X 15765~16725mm（宽 960）、Z 1860→4380mm（跑长 2520）、12 级 × 225mm = 2700mm，踏步进深 229.09mm；
斜坡代理坡角 `atan(2700/2520)=46.97°`、坡长 3693mm。

| 项 | Unity（CharacterController） | UE（ACharacter + CharacterMovement） |
|---|---|---|
| 可走坡角 | `slopeLimit=55°`（显式设置） | **UE 默认 `MaxWalkableFloorAngle=44°` → 46.97° 判不可走（试验1 FAIL：8s 内只到 22mm）**；调 `50°` + `bUseFlatBaseForFloorChecks=true`（试验2/3） |
| 上行 | pass 2.31s / 2.76m（走访腿，脚底 0.14→2.75m） | 专项实走 **pass 2.56s / 2.98m**（两端各留 0.3m 落平段）；走访腿 **2.30s / 2.76m**（脚底 0.23→2.72m） |
| 下行 | pass 2.33s / 2.75m（到梯口脚底 0.24m，下一腿落平 0.05m） | 专项实走 **pass 2.54s / 2.99m**；走访腿 **2.29s / 2.76m**（到梯口脚底 0.45m，下一腿落平 **0.02m**） |
| 脚底轨迹 | 逐腿记录（无逐帧轨迹文件） | `evidence/1F-S01.txt` 含默认参数/调参后三组全部采样（每 0.1s），连续爬升/下降 |
| 参数坑记录 | — | 默认 44° 失败轨迹 + 修法（调 WalkableFloorAngle / bUseFlatBaseForFloorChecks / MaxStepHeight 说明）全部写进证据 |

### 8.5 走访对照（134 站 / 两层 15 空间）

| 项 | Unity | UE（v1.1.0） |
|---|---|---|
| 驱动 | `CharacterController.Move` 固定步长 0.02s | 真实 `ACharacter + CMC` 逐帧 `AddMovementInput`（无传送，`teleports=0`） |
| 路线站数 | 134 | **134**（同一份 `spec.expand_route()`） |
| 房间站到达 | 28/28 | **28/28** |
| 去重空间到达 | 15/15 | **15/15**（1F 7 + 2F 8，含楼梯到达） |
| 卡住/微调 | 0 / 0 | **0 / 0** |
| 模拟用时 | 日志累计约 127.9s | **124.12s** |
| 路程 | 168.8m | **144.36m**（口径差异见 §8.6） |
| 楼梯（走访内） | 上 2.31s/2.76m，下 2.33s/2.75m | 上 **2.30s/2.76m**，下 **2.29s/2.76m** + 落平确认 |
| 实墙自检 | 12/12 | **12/12** |

### 8.6 不一致项（如实列出 + 解释）

1. **默认可走坡角**：Unity 侧一开始就显式 `slopeLimit=55`；UE 默认 `MaxWalkableFloorAngle=44° < 46.97°`，
   默认参数下楼梯**上不去**（试验1 真实 FAIL，脚底 22mm 原地打滑）。修法：`SetWalkableFloorAngle(50°)` +
   `bUseFlatBaseForFloorChecks=true`，调参后上下行均 PASS。**这是两引擎楼梯行为的最大差异，已作为多层小节的核心坑记录。**
2. **胶囊落地差**：UE CMC 平地静止时脚底约 **+0.022m**（`bUseFlatBaseForFloorChecks` 的 floor 检查留隙），
   Unity CharacterController 有 skin=0.08 → 脚底约 +0.05m。因此 UE 楼梯口脚底 0.45m vs Unity 0.24m；
   两者都表现为"胶囊停在坡口"，下一腿落平后分别为 0.02m / 0.05m，结论一致（下行成功）。
3. **到点容差**：Unity `arrive_tol=0.22m`（楼梯口 0.06m），UE 用 0.12m（楼梯口 0.10m——CMC 在坡口中心压不到
   6cm 内）。容差不同导致逐腿用时/总用时的毫秒级至秒级差异，不影响到达与楼梯判定。
4. **路程累计口径**：同一 134 站路线，Unity 累计 168.8m、UE 144.36m。Unity 按每 0.02s 步进位移累计（含转向
   圆弧与加速），UE 按 10cm 折线采样累计；两者到达点位与顺序一致，属**统计口径差异**，不是几何差异。
5. **角色实现**：Unity 用 CharacterController.Move；UE v1.1.0 走访改用真实 `ACharacter+CMC`（楼梯专项也是它），
   单层的固定步长手推胶囊只在单层案例保留。
6. **证据命名**：Unity 证据写 GameObject 名（如 `1F-WIN-N1_S`）；UE 写引擎 actor 内名（如 `StaticMeshActor_76`），
   通过标签与位置一一对应，不影响判定。
7. **踏步碰撞实现**：Unity 直接 `DestroyImmediate(BoxCollider)`；UE 的 `set_collision_enabled` 在 spawn 当帧会被
   OnRegister 覆盖，需全部 Actor 注册后二次关闭并自检（`stair_steps_collision_disabled_verified=12`）。

### 8.7 证据一览（本包 `examples/schmidt-2f/`）

| 文件 | 内容 |
|---|---|
| `plan.json` | 34 接口冻结清单（与 Unity 包逐字节一致） |
| `measured.json` | UE 34 接口双向实测（与 Unity 同 schema，1F 19 + 2F 15） |
| `evidence/1F-*.txt`（19）/ `evidence/2F-*.txt`（15） | 每接口的双向扫掠记录（参数、命中物、距离、落脚面） |
| `evidence/1F-S01.txt` | 楼梯：默认 44° 失败 + 调 50° 上行/下行 PASS + 全部脚底轨迹采样 |
| `evidence/MULTIFLOOR-solid-selftest.txt` | 12 道实墙反向自检 12/12 block |
| `evidence/build_multifloor.log/.json` | 建关记录：2 层 / 161 盒体 / 150 碰撞 / 12 踏步关碰撞自检 / 斜坡代理 46.97° |
| `evidence/ue_multifloor_walkthrough.log/.json/.csv` | 两层 134 站走访：15/15 空间、0 卡死、楼梯腿计时、轨迹 CSV |
| `evidence/ue_multifloor_probe.log`、`ue_multifloor_stair.log`、`ue_multifloor_summary.log` | 实测/楼梯/汇总日志 |
| `evidence/ue_multifloor_engine.log`、`ue_game_stdout.log` | 引擎 `[WBMULTI]` 日志与 -game stdout |
| 根 `evidence/ue_multifloor_*.log` | 上述关键日志的副本（验收要求） |
