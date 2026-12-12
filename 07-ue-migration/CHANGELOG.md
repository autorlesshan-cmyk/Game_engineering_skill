# Changelog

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
