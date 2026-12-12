# 案例：同一张图纸、两个引擎 —— 幸福里 5-2002（五层）整层白盒

> 图纸：`~/Desktop/幸福里5-2002(2)(2).pdf`（矢量 PDF，AutoCAD 出图）
> Unity 孪生包：`~/Desktop/plan-to-playable-whitebox-v2/examples/real-rooms-5f/`（skills.tsv #04）
> 本包（UE）：`~/Desktop/ue-whitebox-skill/`（skills.tsv #09）
> 结论先行：**两引擎用同一份冻结清单、同一份对账脚本、同一份坐标数据，22 接口双向实测逐条一致，
> 对账各自 exit 0；走访均 15/15 房间、0 卡死，模拟用时相差 <1%。**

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
