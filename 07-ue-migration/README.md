# ue-migration-skill

**UE 交付迁移**：把一套 UE 交付单元（行为树资产 + C++ 模块 + 配置）从一个工程搬到另一个工程，并在目标上证明它真的跑起来。Unity 版方法（`monster-complete-migration-v2`）的 UE 落地方案。

> 核心结论先行：UE 的资产是**二进制** `.uasset/.umap`（不能 grep），引用检查的唯一权威来源是 **Asset Registry**；
> 代码依赖不是"程序集名"，是**模块**（`.uproject` + `Build.cs` + 注册入口）；**Cook 已实测**（v1.1.0）：
> 内容坏/包无法加载 → cook 硬失败并点名文件；缺失依赖 → cook 只打 `LogCook: Display`、退出码仍 0；
> 缺 `+DirectoriesToAlwaysCook` → cook 成功但资产不进包。所以"文件拷全了、哈希一致、BUILD SUCCESSFUL"
> 都远不等于"迁移完成"。

## 目录

```
SKILL.md                         UE 版迁移方法：四基线、依赖清单、阻断顺序、七层闸门
scripts/install_ue.py            安装器：预检（asset/module/redirector/cook-config 四类拒绝）→ 备份 → 幂等安装 → 回滚
scripts/deps_report.py           资产依赖报告（Asset Registry，引擎内运行，支持指定资产路径）
scripts/verify_ue.py             端到端验收（断言全写死，机器可判；含 cook 成功/失败路径）
scripts/ue_env.py                UnrealEditor-Cmd 探测（不写死引擎路径）
scripts/ue_place_runner.py       把运行期验收 runner 放进目标关卡
scripts/make_manifest.py         从源工程采集 payload + 清单快照（含 cook_requires）
install/manifest.json            受管文件（sha256）+ asset_requires + module_requires + cook_requires（真实快照）
install/manifest.example.json    清单模板
install/payload/                 受管文件副本（与目标相对路径一致）
references/case-real-migration.md 真实 A→B 迁移案例（含三类拒绝原文、Cook 实测、剩余风险）
evidence/                        全部运行日志（verify_ue.log/verify_ue_cook.log + 各阶段原始日志）
```

## 四类依赖拒绝（写入前拒绝）

| 类别 | 检查什么 | 拒绝信号 |
|---|---|---|
| **asset** | 目标里行为树引用的 .uasset/.umap（黑板资产）是否还在 | `REFUSE[asset] <资产路径>` |
| **module** | .uproject 声明 / Build.cs 及其依赖模块 / 注册入口 / BT 任务类 | `REFUSE[module] <模块名/文件>` |
| **redirector** | 目标 Content 里指向缺失目标的悬空 Redirector | `REFUSE[redirector] <路径> -> <目标>` |
| **cook-config** | cook 前置配置（`DefaultGame.ini` 的 `+DirectoriesToAlwaysCook` 等 `cook_requires`） | `REFUSE[cook-config] <配置文件>` |

预检失败 → 退出码 3，目标文件零改动（不创建备份目录）。预检是**文件级**的（无需引擎、可秒级跑）；
权威引用解析在引擎内由 `deps_report.py`（Asset Registry `get_dependencies`）完成；
cook 与打包产物由 `verify_ue.py` 的 cook 阶段实测。

## 怎么跑

```bash
# 0. 生成/更新迁移包快照（从源工程采集 payload + manifest）
python3 scripts/make_manifest.py --source ~/Documents/ue-cpp

# 1. 预检（对目标工程，只读）
python3 scripts/install_ue.py preflight --target ~/Documents/ue-mig-cook/success

# 2. 安装（预检 → 备份 → 幂等覆盖 → 不变式校验）
python3 scripts/install_ue.py install --target ~/Documents/ue-mig-cook/success \
  --backup-dir /tmp/backup-1

# 3. 回滚（按安装前备份恢复，哈希校验）
python3 scripts/install_ue.py rollback --target ~/Documents/ue-mig-cook/success \
  --backup-dir /tmp/backup-1

# 4. 依赖报告（引擎内，Asset Registry）
DSH_ASSET=/Game/AI/BT_MonsterFull DSH_DEPS_OUT=/tmp/deps.json \
  "/Users/Shared/Epic Games/UE_5.8/Engine/Binaries/Mac/UnrealEditor-Cmd" \
  UETasks.uproject -run=pythonscript -script=scripts/deps_report.py \
  -nullrhi -unattended -nosplash -stdout

# 5. Cook（目标上真实打包；cook+stage+pak，-build/-archive 可省）
"/Users/Shared/Epic Games/UE_5.8/Engine/Build/BatchFiles/RunUAT.sh" BuildCookRun \
  -project=~/Documents/ue-mig-cook/success/UETasks.uproject -noP4 \
  -platform=Mac -clientconfig=Development \
  -cook -stage -pak -map=/Game/Maps/TestMap -utf8output

# 6. 端到端验收（断言全写死，输出 evidence/verify_ue.log）
python3 scripts/verify_ue.py

# cook 专项（四个 cook 阶段，输出 evidence/verify_ue_cook.log）
python3 scripts/verify_ue.py \
  --only cook-precheck,cook-success,cook-missing-asset,cook-corrupt-asset \
  --log evidence/verify_ue_cook.log
```

## 端到端验收做了什么（evidence/verify_ue.log，126 断言全 PASS）

1. 源工程 `~/Documents/ue-cpp` → 目标 `/tmp/ue-mig-b`（rsync，删 Library/Intermediate/Saved）；
2. 删黑板资产 → 预检 `REFUSE[asset]`，拒绝且零改动；删 Build.cs / 移除 AIModule 依赖 → `REFUSE[module]`；
   编辑器构造真实 ObjectRedirector（地图引用 → 改名留重定向器 → 删目标）→ `REFUSE[redirector]`；
3. 完整安装（written>0）→ 重复安装幂等（written=0）→ 安装后漂移 → 回滚 → 哈希恢复；
4. headless `-game` 跑行为树，日志 `[BT]` / `[TEST]` 判定（RunBehaviorTree=1、skill start、RESULT hits）；
5. `deps_report` 对 `/Game/AI/BT_MonsterFull`：依赖列表 + `independent=true`；删黑板后 `independent=false` 且 missing 命中；
6. **Cook 实测**（v1.1.0 新增，46 断言，`evidence/verify_ue_cook.log`）：
   - `cook-precheck`：RunUAT/UnrealPak 工具探测；`+DirectoriesToAlwaysCook` 缺失 → 预检 `REFUSE[cook-config]`；
   - `cook-success`：干净目标 `-cook -stage -pak` → BUILD SUCCESSFUL、pak/IoStore 生成、pack 列表含 `BT_MonsterFull`；
   - `cook-missing-asset`：删黑板后直接 cook → 日志点名缺失依赖（UE 5.8 退出码 0，`BUILD SUCCESSFUL` ≠ 依赖闭合）；
   - `cook-corrupt-asset`：黑板内容损坏（文件存在、预检放行）→ cook 硬失败 exit 25 并点名文件。

## Cook 实测结论（UE 5.8 macOS，详证见 references/case-real-migration.md）

| 场景 | 操作 | 实测结果 | 证据 |
|---|---|---|---|
| 成功路径 | clean target，`-cook -stage -pak` | 约 44–50 秒，526 packages，BUILD SUCCESSFUL，staged 1.3G，pack 列表 31 个 `BT_*` 全在 | `evidence/ue_cook_success.log`、`evidence/ue_cook_pak_list.txt` |
| 失败路径 A | 删掉被引用黑板资产 | cook **退出码 0**，但日志 `has a dependency on package ... which does not exist`；产物里树在、黑板不在 | `evidence/ue_cook_missing_asset.log` |
| 失败路径 B | 黑板资产内容损坏（截断，文件仍在） | 文件级预检 rc=0 放行；cook **硬失败 exit 25**，错误点名资产路径 | `evidence/ue_cook_corrupt_asset.log` |
| 前置配置 | 缺 `+DirectoriesToAlwaysCook` | 安装预检 `REFUSE[cook-config]`；历史踩坑：cook 成功但 AI 资产不进 pak、运行期 `BT asset not found` | `evidence/cook_precheck_missing_config.log` |

## 已知限制（如实记录）

- **Cook 用复制来的编译产物**：目标从源工程 rsync 而来，`Binaries/` 直接复用，`-cook -stage -pak`
  未跑 `-build`；"目标从源码可编译"未在目标上重测（/tmp 编译 PCH 失败，Cook 在常规路径做）。
- **Cook 通过 ≠ 依赖闭合**：UE 5.8 对缺失依赖只打 Display 日志、退出码 0，必须扫
  `has a dependency on package ... which does not exist`；对内容损坏才硬失败。判定 cook 要同时看
  退出码、日志关键字、pack 列表。
- **打包后运行未验收**：staged `UETasks.app` 已生成但未启动；"打包产物里跑行为树"仍是单独一层。
- **目标工程是副本**：B 从 A rsync 而来，不是异构工程；只验证了 Mac 平台（UE 5.8 + nullrhi）。
- UnrealTraceServer 会让 `subprocess` 用 PIPE 收输出时挂死：所有引擎调用一律写临时文件。

## 许可

- 代码与脚本：MIT（见 `LICENSE`）
- 文档：CC BY 4.0（见 `LICENSE-docs`）
