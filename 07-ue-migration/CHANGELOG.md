# Changelog

## v1.1.0 — 2026-12-13

补上 v1.0.0 唯一标注"未做（Cook 未实测，用 Asset Registry 全解析替代）"的闸门 7 项：
目标工程真实 Cook（成功路径 + 失败路径），并修正一处过度概括。

### Cook 实测（UE 5.8 macOS，`RunUAT.sh BuildCookRun -cook -stage -pak`）

- **成功路径**：干净目标（rsync + 删 `Library/Intermediate/Saved/Build` + `install_ue.py`
  完整安装）约 44–50 秒 cook 成功，`Packages Cooked: 526`，staged 产物 1.3G，
  pak/IoStore 容器生成；pack 列表（UAT 的 IoStore ResponseFile）含 `BT_MonsterFull`
  及全部 31 个 `BT_*` 资产 → `+DirectoriesToAlwaysCook` 生效。
- **失败路径 A（删掉被引用黑板）**：文件级预检 `REFUSE[asset]`；绕过预检直接 cook 时
  **cook 退出码 0**，但日志 `LogCook: Display: Package /Game/AI/BT_MonsterFull has a
  dependency on package /Game/AI/BT_MonsterFull_BB which does not exist.`，产物里树在、
  黑板不在 → 结论修正：UE 5.8 的 cook 对"缺失依赖"只现形不失败，`BUILD SUCCESSFUL`
  ≠ 依赖闭合。
- **失败路径 B（内容损坏，文件级预检盲区）**：黑板资产截断为 300 字节（存在且非空，
  预检 rc=0）→ cook **硬失败** exit 25，错误 `Requested read ...` /
  `Package is unloadable` / `The file is most likely corrupt` 并点名资产绝对路径
  → cook 是比文件级预检更强的内容/可加载性检查。
- 三次 cook 均设 1200s 硬超时，实际约 50/50/87 秒，记录在
  `evidence/ue_cook_timing.json`。

### 脚本

- `install_ue.py`：新增 `check_cook_requirements` 与 `REFUSE[cook-config]`——manifest 的
  `cook_requires`（如 `DefaultGame.ini` 的 `+DirectoriesToAlwaysCook`）缺失时**安装前拒绝**，
  不让用户跑到 cook 才发现；`PREFLIGHT OK` 输出加 `cook_requires` 计数。
- `make_manifest.py`：生成 manifest 时写入 `cook_requires`（配置层 + 打包层前置）。
- `verify_ue.py`：新增 `cook-precheck` / `cook-success` / `cook-missing-asset` /
  `cook-corrupt-asset` 四个阶段；新增 `--only` 逗号分隔、`--log` 自定义日志、cook 耗时
  JSON；断言 80 → **126（全 PASS）**，cook 专项 46 项。
- `install/manifest.json`、`install/manifest.example.json`：新增 `cook_requires` 段。

### 文档

- `SKILL.md`：第七层闸门"Cook 通过"从设计目标改为**已实测**；修正"引用断裂在 cook 时报错"
  的过度概括（缺失依赖 → Display 不失败；内容坏 → 硬失败；缺 cook 配置 → 成功但缺资产）；
  依赖清单配置/打包两行、拒收表加 cook-config；边界加"BUILD SUCCESSFUL ≠ 依赖闭合"。
- `references/case-real-migration.md`：新增「Cook 实测」章节（设置、命令、耗时、
  成功/失败日志原文、pack 列表、前置配置预检、边界），断言总览与剩余风险更新。
- `README.md`：核心结论、验收流程、证据、已知限制同步 Cook 实测结果。

### 证据（evidence/）

- `ue_cook_success.log` / `ue_cook_pak_list.txt`
- `ue_cook_missing_asset.log` / `ue_cook_missing_asset_preflight.log` /
  `ue_cook_missing_asset_pack_list.txt`
- `ue_cook_corrupt_asset.log` / `ue_cook_corrupt_asset_preflight.log`
- `cook_precheck_missing_config.log` / `cook_precheck_restore.log`
- `ue_cook_timing.json` / `cook_install_*.log` / `cook_setup_*.log`
- `verify_ue_cook.log`（cook 专项 46 断言）/ `verify_ue.log`（全量 126 断言）

### 已知未验证项（v1.1.0 后剩余）

- 目标工程未从源码重新编译（Cook 用复制来的 `Binaries/`，未跑 `-build`）；
- staged 的 `UETasks.app` 未启动运行——"打包后能跑"仍需单独一层验收；
- 目标仍是 rsync 同源副本，非异构工程；Mac 单平台。

## v1.0.0 — 2026-12-12

首个版本：Unity 版「怪物完整迁移」方法（monster-complete-migration-v2）在 UE 5.8 上的完整落地。

### 方法（SKILL.md）

- 四个基线改为 UE 语义：源工程磁盘 / **源归档包（Cooked 资产在 pak 里，与源 Content 不是一回事）** / 目标磁盘（Redirector 悬空） / 运行进程。
- 依赖清单按 UE 四层重写：资产（Asset Registry，`.uasset` 二进制不能 grep）/ 代码模块（`.uproject` + `Build.cs` + 注册入口，不是"程序集名"）/ 配置（`DefaultGame.ini` 的 `+DirectoriesToAlwaysCook`）/ 打包（Cook+Build 是最强依赖检查）。
- 三类拒绝从 Unity 的 payload/assembly/asset 改为 UE 的 **asset / module / redirector**，全部写入前拒绝。
- 七层闸门逐层映射到 UE：闸门 4 = 目标上跑 deps_report 全解析；闸门 5 = headless `-game` 行为树日志；闸门 7 = 三类拒绝 + 幂等安装 + 回滚 + Cook。
- 阻断顺序：模块编译与注册 → 配置与实体创建 → 行为执行 → 资源引用 → 观感与性能。

### 脚本

- `install_ue.py`：预检（payload / asset / module / redirector / dependency）→ 备份 → 幂等安装 → 不变式校验 → 回滚。asset 查目标磁盘二进制资产存在性；module 查目标**源码**结构（不看 Binaries dylib 缓存）；redirector 扫 uasset 字节识别 `ObjectRedirector` 导出类与目标路径。
- `deps_report.py`：Asset Registry `get_dependencies` + 缺失引用 + 悬空 redirector + `independent` 判定；支持 `Content/...` 与 `/Game/...` 两种资产路径写法。
- `verify_ue.py`：A→B 端到端验收，断言全部写死，输出 `evidence/verify_ue.log`。
- `ue_env.py` / `ue_place_runner.py` / `make_manifest.py`：引擎探测、运行期验收 runner 放置、快照采集。

### 证据（evidence/）

- 真实 A→B 迁移在 `/tmp/ue-mig-b`（rsync 自 `~/Documents/ue-cpp`，删 Library/Intermediate/Saved）上实测；
- `REFUSE[asset]` / `REFUSE[module]`（缺 Build.cs 与缺 AIModule 依赖两个构造）/ `REFUSE[redirector]`（编辑器真实 ObjectRedirector）全部写入前拒绝且零改动；
- 安装（written>0）→ 重复安装（written=0）→ 回滚（哈希恢复）→ headless `-game` 行为树 `[BT]` 日志 → deps_report `independent=true/false` 双向判定。

### 已知未验证项

- /tmp 目标上未重新编译（PCH 已知失败），`-game` 用复制来的编译产物；
- Cook 未实测（SKILL.md 已列为闸门 7 内容，见 case-real-migration.md 剩余风险）。
