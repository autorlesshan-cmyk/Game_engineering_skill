# 变更记录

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
