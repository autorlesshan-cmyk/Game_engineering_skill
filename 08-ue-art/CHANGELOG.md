# Changelog

## v1.0.0 — 2026-12-12

首个 UE 版发布。方法与 Unity 版美术 skill（natural-language-game-art-v2）对齐，
UE 侧三件事（Socket 挂点 / 可见性时序 / Data Validation）全部在真实工程真跑取证。

### 新增

- `SKILL.md`：UE 版完整技能（制作单 → 结构审计 → 五段采样 → UE 接入 → L1–L5）；
- `scripts/check_recipe.py`：制作单校验（**从 Unity 包复用，引擎无关，原样未改**）；
- `scripts/blender_env.py`：Blender 探测（复用，原样未改）；
- `scripts/blender_fbx_audit.py`：FBX 结构审计（复用，原样未改）；
- `scripts/blender_five_segment.py`：五段动作采样（复用，原样未改）；
- `scripts/ue_validate.py`：UE 资产校验（引擎内 Python：逐资产验证器统计 + 官方
  EditorValidatorSubsystem Data Validation + 静态网格/骨骼结构统计）；
- `scripts/verify_ue_art.py`：证据断言（机器可判，全 PASS 退出码 0）；
- `assets/recipe.example.json`：制作单模板（弓手，真实审计数据：94 骨骼 / 45190 三角面）；
- `references/case-real-asset.md`：真实验证案例；
- `evidence/`：编译日志、`-game` 运行日志（Socket/可见性）、Data Validation 报告、
  FBX 审计、五段采样 JSON/PNG、制作单校验输出、verify 断言日志。

### UE 工程侧（`~/Documents/ue-cpp`，随本包证据一并交付）

- `Source/UETasks/Public/Art/ArtWiring.h` + `Private/Art/ArtWiring.cpp`：接线层
  （`CaptureAndHide` / `ApplyVisibility` / `AttachToSocket` / `PoolReset`），对应 Unity `ArtWiring.cs`；
- `Source/UETasks/Public/Test/ArtWiringProbe.h` + `Private/Test/ArtWiringProbe.cpp`：运行期探针
  （`-artprobe` 触发：Socket 挂点跟随 + 可见性时序逐帧统计）；
- `Source/UETasksEditor/`：编辑器专用模块——
  `UArtAssetValidator`（命名前缀 / 悬空硬软引用 / 行为树黑板）与
  `UArtAssetTools`（幂等创建 `/Game/AI/SM_TestCube` + `Sock_Prop` Socket）；
- `TestGameMode.cpp`：`-artprobe` 命令行开关；`UETasks.uproject`：新增 Editor 模块。

### 真跑结果（详见 evidence/ 与 case 文档）

- UETasks + UETasksEditor 双目标编译 0 error；
- Socket 挂点：旋转父组件两次（俯仰 +90/+180），子物体世界坐标与
  `GetSocketTransform` 误差 < 1e-3 cm，位移符合预期；
- 可见性时序：就绪前可见帧数 = 0、只显现一次、二次 Apply 被拒、显现后不再隐藏；
- Data Validation：`校验 N 个资产、X 通过/Y 警告`（含真实命名警告）；
- `verify_ue_art.py` 全 PASS。

### 已知边界（如实声明）

- UE 侧骨骼动画对齐待真实骨骼 FBX（本工程无骨骼 FBX；五段采样用 Unity 包 archer FBX
  演示脚本复用能力）；
- `PoolReset` 已实现但未在本轮 `-game` 证据里断言。
