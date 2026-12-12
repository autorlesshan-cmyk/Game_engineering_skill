# ue-migration-skill

**UE 交付迁移**：把一套 UE 交付单元（行为树资产 + C++ 模块 + 配置）从一个工程搬到另一个工程，并在目标上证明它真的跑起来。Unity 版方法（`monster-complete-migration-v2`）的 UE 落地方案。

> 核心结论先行：UE 的资产是**二进制** `.uasset/.umap`（不能 grep），引用检查的唯一权威来源是 **Asset Registry**；
> 代码依赖不是"程序集名"，是**模块**（`.uproject` + `Build.cs` + 注册入口）；引用断裂在 **cook 时**才报错——
> 所以"文件拷全了、哈希一致"远不等于"迁移完成"。

## 目录

```
SKILL.md                         UE 版迁移方法：四基线、依赖清单、阻断顺序、七层闸门
scripts/install_ue.py            安装器：预检（asset/module/redirector 三类拒绝）→ 备份 → 幂等安装 → 回滚
scripts/deps_report.py           资产依赖报告（Asset Registry，引擎内运行，支持指定资产路径）
scripts/verify_ue.py             端到端验收（断言全写死，机器可判）
scripts/ue_env.py                UnrealEditor-Cmd 探测（不写死引擎路径）
scripts/ue_place_runner.py       把运行期验收 runner 放进目标关卡
scripts/make_manifest.py         从源工程采集 payload + 清单快照
install/manifest.json            受管文件（sha256）+ asset_requires + module_requires（真实快照）
install/manifest.example.json    清单模板
install/payload/                 受管文件副本（与目标相对路径一致）
references/case-real-migration.md 真实 A→B 迁移案例（含三类拒绝原文与剩余风险）
evidence/                        全部运行日志（verify_ue.log + 各阶段原始日志）
```

## 三类依赖拒绝（写入前拒绝）

| 类别 | 检查什么 | 拒绝信号 |
|---|---|---|
| **asset** | 目标里行为树引用的 .uasset/.umap（黑板资产）是否还在 | `REFUSE[asset] <资产路径>` |
| **module** | .uproject 声明 / Build.cs 及其依赖模块 / 注册入口 / BT 任务类 | `REFUSE[module] <模块名/文件>` |
| **redirector** | 目标 Content 里指向缺失目标的悬空 Redirector | `REFUSE[redirector] <路径> -> <目标>` |

预检失败 → 退出码 3，目标文件零改动（不创建备份目录）。预检是**文件级**的（无需引擎、可秒级跑）；
权威引用解析在引擎内由 `deps_report.py`（Asset Registry `get_dependencies`）完成。

## 怎么跑

```bash
# 0. 生成/更新迁移包快照（从源工程采集 payload + manifest）
python3 scripts/make_manifest.py --source ~/Documents/ue-cpp

# 1. 预检（对目标工程，只读）
python3 scripts/install_ue.py preflight --target /tmp/ue-mig-b

# 2. 安装（预检 → 备份 → 幂等覆盖 → 不变式校验）
python3 scripts/install_ue.py install --target /tmp/ue-mig-b --backup-dir /tmp/backup-1

# 3. 回滚（按安装前备份恢复，哈希校验）
python3 scripts/install_ue.py rollback --target /tmp/ue-mig-b --backup-dir /tmp/backup-1

# 4. 依赖报告（引擎内，Asset Registry）
DSH_ASSET=/Game/AI/BT_MonsterFull DSH_DEPS_OUT=/tmp/deps.json \
  "/Users/Shared/Epic Games/UE_5.8/Engine/Binaries/Mac/UnrealEditor-Cmd" \
  UETasks.uproject -run=pythonscript -script=scripts/deps_report.py \
  -nullrhi -unattended -nosplash -stdout

# 5. 端到端验收（A → B 全流程，断言全写死，输出 evidence/verify_ue.log）
python3 scripts/verify_ue.py
```

## 端到端验收做了什么（evidence/verify_ue.log）

1. 源工程 `~/Documents/ue-cpp` → 目标 `/tmp/ue-mig-b`（rsync，删 Library/Intermediate/Saved）；
2. 删黑板资产 → 预检 `REFUSE[asset]`，拒绝且零改动；删 Build.cs / 移除 AIModule 依赖 → `REFUSE[module]`；
   编辑器构造真实 ObjectRedirector（地图引用 → 改名留重定向器 → 删目标）→ `REFUSE[redirector]`；
3. 完整安装（written>0）→ 重复安装幂等（written=0）→ 安装后漂移 → 回滚 → 哈希恢复；
4. headless `-game` 跑行为树，日志 `[BT]` / `[TEST]` 判定（RunBehaviorTree=1、skill start、RESULT hits）；
5. `deps_report` 对 `/Game/AI/BT_MonsterFull`：依赖列表 + `independent=true`；删黑板后 `independent=false` 且 missing 命中。

## 已知限制（如实记录）

- **目标在 `/tmp` 不能编译**（macOS UBT PCH 失败）：文件级预检/安装/回滚/`-game` 运行（靠复制的编译产物
  `Binaries/Mac/libUnrealEditor-UETasks.dylib`）可以在 /tmp 副本上做；**Build 编译与 Cook 必须在常规路径**。
  本次验收未在 /tmp 上重新编译，`-game` 使用的是从源工程复制的编译产物——这是刻意保留的未验证项。
- **未跑 Cook**：SKILL.md 把 Cook 列为最强依赖检查（引用断裂在 cook 时报错），本次验收用
  Asset Registry 全解析 + `-game` 实跑替代，Cook 本身未实测（见 case-real-migration.md 剩余风险）。
- UnrealTraceServer 会让 `subprocess` 用 PIPE 收输出时挂死：所有引擎调用一律写临时文件。

## 许可

- 代码与脚本：MIT（见 `LICENSE`）
- 文档：CC BY 4.0（见 `LICENSE-docs`）
