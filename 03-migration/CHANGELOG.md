## 2.3.1 — 双平台兼容修复与探测脚本

# 变更记录

## 2.4.0 — 内置合成工程（无现成 Unity 工程也能跑 88 条）

**新增**
- `fixtures/minimal-project/`：最小 Unity 工程（`ProjectVersion.txt` = 2022.3.27f1c1、
  `Packages/manifest.json`、`Assets/Scenes/Main.unity`、示例 `Actor.cs`），约 7KB，
  实测 Unity 2022.3.62f3c1 `-batchmode -quit` 退出 0、0 个 `error CS`。
- `fixtures/verify-harness/`：合成验收骨架（3 对象场景、空 AnimatorController、
  3 个 1KB 合法 ASCII FBX 占位、`E2EProbe.cs`、`BuildMultiSkill.cs`、Build Settings）。
- `scripts/verify_install.py`：不设 `MIGRATE_SOURCE` / `MIGRATE_TARGET` 时自动复制
  内置工程到临时目录当源和目标，叠骨架后安装成基线，跑完同样的 88 条断言；
  报告开头显著标注 `数据源：内置最小工程（合成，非真实项目）`。合成模式不覆盖
  `evidence/` 下的真实工程证据日志。显式设置 `MIGRATE_*` 时行为不变。

**配套**
- `skill-verify-kit/verify_all.py`：迁移项不再因"没有目标工程"记跳过，改为实跑并
  在报告里标注「使用内置合成工程（非真实项目）」。
- 文档：`README.md`、`references/case-real-migration.md` 写清"合成工程"与
  "真实工程"两种模式的差别。

## 2.3.0 — Windows / macOS 双平台

**跨平台**
- `scripts/verify_install.py`：`verify_install.sh` 的纯 Python 标准库重写，保留五次实验与全部
  88 条断言，输出格式一致；播放器查找、超时、文件恢复、日志落地都按平台处理。
- `scripts/verify_install.sh` 改为 macOS/Linux 包装（内部调 Python），新增
  `scripts/verify_install.bat` 给 Windows。
- `scripts/unity_env.py`：Unity 编辑器 / Mono 探测（`UNITY_EDITOR_PATH`、`UNITY_HUB_EDITORS`
  → macOS / Windows / Linux 常见位置），`verify_install.py` 不再依赖写死的 Unity 路径。
- `scripts/bootstrap_target.py`：目标重建脚本的跨平台版本；`.sh` 与 `.bat` 为包装。
- 证据日志改为完整跑完后才写回 `evidence/`，早退时不会覆盖历史证据。


## 2.2.0 — 依赖分类检测（脚本程序集 / 资源引用）

**新增**
- `install/manifest.json`：`assembly_requires`（8 个必需类型：`BtUnityAgent`、`BtRunnerBehaviour` 等）
  与 `asset_requires`（4 个目标侧资源路径：控制器、模型/材质载体、两个动画 FBX）。
- `scripts/install_monster.py`：预检新增 `REFUSE[assembly] <类型名>`（扫目标 `Assets/**/*.cs`
  的类型定义，不看 `Library/ScriptAssemblies` 编译缓存）与 `REFUSE[asset] <资源路径>`
  （逐个 `os.path.exists`）。三类依赖失败都在写入前拒绝，不建备份、不改目标文件。
- `scripts/verify_install.sh`：新增 EXP-4（脚本程序集缺失 ×2）与 EXP-5（资源引用缺失 ×2），
  共新增 25 条断言；原有断言全部保留。
- `evidence/install_depclasses.log`：依赖分类专项证据（同一次全量运行）。

**结果**
- 全量实测 `PASS=88 FAIL=0`；三类拒绝信号均实际打印：
  `REFUSE[payload] skill_b.json`、`REFUSE[assembly] BtUnityAgent`、
  `REFUSE[asset] Assets/Archer/Monster.controller`。

## 2.1.0 — 重复安装与回滚实测

- 重复安装（written=0、无重复资产/组件）、回滚（哈希与播放器伤害回到安装前）、
  缺依赖拒绝（payload / dependency / duplicate）三项共 63 条断言全过。
- 证据：`evidence/install_rollback.log`。

## 2.0.0 — 去公司化重写

**保留**
- 四个基线（源工程 / 源归档包 / 目标磁盘 / 运行进程）
- 五种依赖状态、阻断优先级、七层验收闸门、六段输出
- 「复制完整 ≠ 依赖完整」「类型存在 ≠ 注册兼容」「磁盘更新 ≠ 进程重载」三条核心判断

**替换**
- 转表/CSV → 配置构建流程（保留"三层分别核对"的洞察）
- 双端协议 → 降为「联网项目（可选）」章节
- Behavior Designer → 行为数据格式（不再绑定具体插件）
- 内部技能/工具引用 → 通用表述

**新增**
- 模式门禁：核查模式（默认只读）/ 交付模式
- 6 条脱敏案例（`references/lessons.md`），每条含"两种原因 + 区分实验"
- `scripts/lint_manifest.py`：清单字段与状态校验
- 7 条行为评测 + 结果台账

**未做**
- 没有真实目标工程的实跑证据，因此不声称"已完成迁移"

## 1.0.0 — 内部版

公司管线专用（Unity + 自研战斗框架 + 配置转表 + 双端）。仅存档。
