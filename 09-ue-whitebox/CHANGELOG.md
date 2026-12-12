# 变更记录

## v1.1.0 — 2026-12-13

从**单层**扩到**多层**：复用 Unity 孪生包同一份 Schmidt-Lademann 两层图纸数据（`spec.py` / `plan.json`），
在 UE 建两层白盒、逐层双向实测、楼梯真实上下行、两层走访，并与 Unity 结果逐接口对照。

**新增**

- `examples/schmidt-2f/`：多层案例产物——`plan.json`（与 Unity 包逐字节一致，sha256 `967e4558…`）、
  `measured.json`（34 接口）、`evidence/`（逐接口证据 + 楼梯轨迹 + 走访日志）、
  `ue_multifloor_meta.json`（由 spec.py 推导的实墙取样 / 134 站路线 / 楼梯参数 / 房间表）。
- `scripts/build_multifloor.py`：只读 `spec.py` 建 `/Game/Maps/WbMulti2F`（独立关卡）：
  1F 6 块 + 2F 7 块楼板（主楼板按梯井差集拆 4 块）、161 个盒体（含墙/门过梁/窗/玻璃/栏杆）、
  12 级可见踏步（无碰撞）+ 12 块随梯拦板 + 1 条 0.96m 宽 46.97° 斜坡碰撞代理；可重复执行
  （已存在则删资产重建，绝不写旧地图），建关自检踏步碰撞 12/12 已关。
- `scripts/measure_multifloor.py`：两层实测驱动（启动 UE `-game -wbmprobe` → 收日志 → 对账透传退出码）。
- C++（工程模块 `UETasks`，`Wb/WbMulti.*`）：
  - `AWbMultiProbeRunner`：按 `plan.json.floors[]` 逐层双向胶囊扫掠（探测高度=该层地面+0.9m）+ 落脚面
    （带楼层标高门槛）+ 12 道实墙反向自检；楼梯接口交给实走；
  - `AWbStairCharacter`（真实 ACharacter+CharacterMovement）：楼梯上下行实走，默认 `MaxWalkableFloorAngle=44°`
    在 46.97° 坡上失败 → 调 50° + `bUseFlatBaseForFloorChecks=true` 后通过，脚底轨迹全程采样；
  - 两层走访改用真实 `ACharacter + CharacterMovementComponent` 逐帧 `AddMovementInput` 驱动，134 站连续走完，
    无传送；下楼梯到梯口后做"落平确认"（下一腿脚底回到 ≤0.10m）。
- `scripts/check_interfaces.py` 升级为**同时支持单层平铺与多层嵌套两种格式**（与 Unity 包同一文件逐字节一致）。
- `scripts/verify_ue_whitebox.py` 扩展：新增多层建关/34 接口/楼梯轨迹/两层走访/文档与 v1.1.0 tag 断言。
- `references/case-same-plan.md` 新增 §8 多层小节：34 接口逐条对照表（Unity vs UE 全一致）+ 楼梯/走访对照
  + 不一致项解释。`SKILL.md` 新增 §6 多层白盒（构件口径 / 逐层实测 / 楼梯 / 走访 / 命令）。

**实测结果（UE 5.8.4，UnrealEditor-Cmd，`-game -nullrhi`）**

- 编译 0 error；`/Game/Maps/WbMulti2F`：2 层 / 161 盒体 / 150 碰撞 / 15 房间标签 / 12 级踏步（碰撞已关）+ 1 斜坡代理。
- 逐层双向实测：**1F 19 + 2F 15 = 34 接口**；扫掠 18 pass / 15 block，楼梯 1 条由实走计入；
  `check_interfaces.py` 对账 **exit 0**；与 Unity measured.json **34/34 逐条一致**；实墙自检 12/12 block。
- 楼梯：默认 44° 上行 FAIL（8s 内只到 22mm）；调 50° 后**上行 PASS 2.56s / 2.98m、下行 PASS 2.54s / 2.99m**
  （Unity 2.31s/2.76m、2.33s/2.75m；UE 两端各多 0.3m 落平段）。
- 两层走访：**15/15 空间、28/28 房间站、0 卡死、0 微调**；134 站 CharacterMovement 实走
  124.12s / 144.36m / 1437 轨迹点；楼梯上行 2.30s/2.76m、下行 2.29s/2.76m+落平确认。
- `verify_ue_whitebox.py` 扩展后全 PASS（新增多层/楼梯断言）。

**如实记录的坑与限制**

- 建关时在 `spawn_actor` 当帧关踏步碰撞会被 OnRegister 覆盖，必须等全部 Actor 注册后做第二遍并自检；
- `LevelEditorSubsystem.new_level` 在目标地图已存在时会失败并返回 false（首次复跑曾把构件写进 TestMap，
  已从迁移测试副本恢复 TestMap 并改为"删资产重建 + 立即校验当前关卡包名"）；
- UE 默认 `MaxWalkableFloorAngle=44°` < 本梯坡角 46.97°，必须调参；调参前后轨迹都在证据里；
- 胶囊/CharacterController 在坡底边上会停在脚底 0.4–0.45m 处（Unity 同现象 0.24m），需"落平确认"；
- 仍为 `-nullrhi` 无目视；未验证 cook/打包与 Windows。

## v1.0.0 — 2026-12-12

首个完整版：UE 版"关卡白盒"方法与幸福里 5-2002 五层整层实测。

**新增**

- `SKILL.md`：图面标定 → 接口冻结 → 建墙 → 双向实测 → 对账 的 UE 方法（Geometry Script 探测、单位换算、
  C++ probe 与走访的语义约定、边界与未验证项口径）。
- `scripts/check_interfaces.py`：引擎无关对账脚本（从 Unity 孪生包逐字节复用）。
- `scripts/build_floor.py`：只读复用 Unity 包 `spec.py`（rooms.md §7 唯一数据源）的毫米坐标，
  用与 Unity `build.py` 相同的拆段规则展开 31 段墙 → 72 墙块（门洞/过梁/窗台/玻璃），
  在 UE 编辑器建成 `/Game/Maps/Wb5F`（72 墙块 + 5 楼板 + 15 房间标签 + C++ probe 放置）；
  GeometryScript 可用时自动走动态网格路径，不可用自动退化为 StaticMeshActor 立方体并记录在案。
- `scripts/measure_interfaces.py`：实测驱动（启动 UE `-game -wbprobe` → 等待退出 → 对账透传退出码）。
- `scripts/verify_ue_whitebox.py`：一键验收，全部检查写 `evidence/verify_ue_whitebox.log`。
- `references/case-same-plan.md`：同一张图纸、两个引擎的对照案例——
  22 接口逐条对照表（Unity vs UE measured.json 全一致）+ 5 项毫米级差异及解释 + Geometry Script 探测记录。
- C++ probe（工程模块 `UETasks`，类 `AWbProbeRunner` / `AWbWalkerPawn`）：
  双向 capsule 扫掠（r=0.30/半高 0.30/中心高 0.90，±0.65m）+ 落脚面射线 + 10 道实墙反向自检；
  固定步长 0.02s 手推胶囊连续走访（重力 + SlideAlongSurface 滑动 + 卡住微调），帧率无关。

**实测结果（UE 5.8.4，UnrealEditor-Cmd）**

- 编译 0 error；`/Game/Maps/Wb5F` 墙体数 72（≥60）。
- 22 接口双向实测 + `check_interfaces.py` 对账 **exit 0**；与 Unity measured.json **22/22 一致**。
- 走访 **15/15 房间、0 卡死**（误差 0.097–0.119m；153.42s / 175.58m；Unity 152.02s / 175.43m）；
  实墙自检 10/10、碰撞自检 PASS。
- `verify_ue_whitebox.py` 全 PASS。

**如实记录的限制**

- Geometry Script：UE 5.8 Python 未暴露 `unreal.GeometryScriptLibrary`（插件启用后模块已加载仍未暴露，
  探测证据见 `evidence/geometry_script_probe_*.json`），建墙用立方体放置替代。
- 全部实测在 `-nullrhi` 下完成，未做目视走查；未验证 Windows、打包（cook）路径与多层楼梯。
