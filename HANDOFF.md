# 交接文档（HANDOFF）

> 给"另一台机器上的 agent"看的：读完这份就能接着干，不需要读聊天记录。
> 每次阶段结束请更新「当前状态」与「下一步」。

## 这个仓库是什么

九份可验证的游戏工程 skill：Unity 四条线（行为树/美术/迁移/白盒）+ UE 四条线（工具/迁移/美术/白盒）+ 实验环境隔离。每份都有方法、可执行脚本、真实证据。

## 硬约定（违反会破坏证据链）

1. **单向同步**：源包 → 仓库快照，不要在快照里直接改内容；
2. **证据不动**：`evidence/`、`runs/`、`trees/` 是运行记录，不手工编辑、不做路径批量替换；
3. **不伪造**：覆盖不了的项写「未验证」，不写成通过；合成数据必须标注「合成」；
4. **分支规则**：Windows 侧只推分支 `windows/ue59`，由 Mac 侧（主）合并到 `main`；
5. **提交前**：包都必须 `git status` 干净、`tag` 对齐版本。

## 环境

| 机器 | 引擎 | 用途 |
|---|---|---|
| Mac（主） | UE 5.8.4、Unity 2022.3.62f3c1 | 开发、跑证据、发布 |
| Windows | UE **5.9**、Unity 2022.3.27f1c1 | 目标验证（UE skill 的真实目标平台） |

Windows 上的目录约定：仓库 clone 到 `D:\game-engineering-skill\`，验收包解压到 `D:\skill-verify-all\`。

## 当前状态（2026-12-13）

| Skill | 版本 | 状态 |
|---|---|---|
| 01 行为树（Unity） | v2.12.0 | 213 断言；双平台已验证（Windows 213/213 ✅） |
| 02 美术 | v2.3.0 | 6 断言；Tripo 生成未跑（账号余额） |
| 03 迁移 | v2.3.0 | 88 断言；Windows 合成工程 88/88 ✅ |
| 04 白盒 | v2.5.0 | 22+34 接口；多层 + 视觉证据已做 |
| 05 UE 工具 | v1.9.0 | macOS 全绿；真实骨骼动画已验 |
| 07 UE 迁移 | v1.1.4 | 126 断言；Cook 三路径已验（macOS） |
| 08 UE 美术 | v1.1.0 | 16 断言；骨骼 Socket 已验 |
| 09 UE 白盒 | v1.1.1 | 单层 22/22 + 多层 34/34 与 Unity 一致 |
| 06 实验隔离 | v1.3.0 | 七道闸门；分发校验 34/34 + 38/38 |
| 11 端到端案例 | v1.0.0 | 8 怪 60s，穿墙 0、卡死 0 |

## 下一步（按优先级）

### 1. 【进行中】让 UE 四条线在 Windows + UE 5.9 上跑通

已知卡点链条（已逐个排除）：

| 已排除 | 结论 |
|---|---|
| .NET 版本 | 已装 .NET 10，UBT 能启动 |
| 引擎完整性 | UE 5.9 安装完整（Build.version / UnrealEditor.modules 都在） |
| **当前卡点** | ~~缺 Windows SDK~~ 已装；现在卡 **5.9 编译期格式串检查**（已修 2 处 + 清单重建，待验证） |

UBT 原话：

```
Platform Win64 is not a valid platform to build. SDK validation failed:
  Sdk: not found. Required version 10.0.22621.0.
```

**已修复**：装上 Windows 11 SDK 10.0.22621.0 后 UBT 正常启动。

**新卡点（2026-12-13 15:03 报告）**：UE 5.9 编译期格式串校验报错

```
WbProbeRunner.cpp(153): error C7595: TCheckedFormatStringPrivate<...,int,unsigned __int64>
```

**已修**：`UE_ARRAY_COUNT` 用 `%d` 打印的两处加 `static_cast<int32>`；迁移清单按新源码重建（v1.1.5）；
UE 白盒验收的 Unity 包参照改为相对定位（打包布局可用），`skills.tsv`/`git tag` 断言在分发副本里跳过。
本地（UE 5.8）编译与 24/24 断言已复验通过。

装完后在 `D:\skill-verify-all\` 双击 `run-all.bat`，UE 部分预计还要处理 **5.8 → 5.9 的 API 差异**（我们的代码按 5.8 写）。

### 2. 待办（不阻塞）

- UE `animEnd` 接 AnimBP/Montage/Notify（现在只验了单节点 `PlayAnimation`）；
- 打包产物迁移（pak）；
- 美术 Tripo 生成（需账号余额）。

## 怎么跑

**Windows（验证）**

```bat
cd D:\skill-verify-all
run-all.bat
```

**Mac（开发 + 发布）**

```bash
cd ~/Desktop/游戏技能集/01-代码/game-engineering-skill
./sync.sh --push      # 把 01-代码 下的源包同步进快照并推送
```

## Windows 侧动手前先做

```bat
git clone https://github.com/autorlesshan-cmyk/Game_engineering_skill.git D:\game-engineering-skill
cd D:\game-engineering-skill
git checkout -b windows/ue59
```

改完 `git add -A && git commit -m "..." && git push -u origin windows/ue59`，Mac 侧合并。
