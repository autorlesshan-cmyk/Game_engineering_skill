# Windows 侧任务指令（复制粘贴用）

> 使用方式：在 Windows 上的 DSH 里新建会话，把下面代码块中的全文粘贴进去，不要改。
> Mac 侧（主）负责合并分支与发布。

```text
你是这个项目的 Windows 侧执行 agent。任务：让 UE 四条 skill 的验收在 Windows + UE 5.9 上跑通，然后把改动交回来。

## 背景

仓库：https://github.com/autorlesshan-cmyk/Game_engineering_skill
这是一个"可验证的游戏工程 skill"集合：Unity 四条线（行为树/美术/迁移/白盒）+ UE 四条线（工具/迁移/美术/白盒）+ 实验环境隔离。
每份 skill 都要求：有方法、有可执行脚本、有真实证据；不伪造、未验证项必须写"未验证"。

Mac 侧已经全部做完并在 UE 5.8.4 上验证通过；Windows 侧这次要验证 UE 5.9 兼容性。
仓库根目录的 HANDOFF.md 有完整状态，先读它。

## 你的环境

- Windows + UE 5.9（安装路径可能是 D:\unreal engine\Epic Games\UE_5.9）
- Visual Studio 2022 已装（含 MSVC）
- .NET 10 已装
- Unity 2022.3.27f1c1 已装（Unity 侧已验证通过，本次不用管）

## 已知卡点（按顺序排除了两个，当前是第三个）

1. ~~UBT 启动失败~~ → 已装 .NET 10，已解决
2. ~~引擎安装不完整~~ → Build.version / UnrealEditor.modules 都在，完整
3. **当前：缺 Windows SDK 10.0.22621.0**

UBT 原话：
Platform Win64 is not a valid platform to build. SDK validation failed:
  Sdk: not found. Required version 10.0.22621.0.

## 你要做的事

### 第 1 步：环境准备（只做检查，缺什么告诉我）

1. 确认 git 可用；没有就 `winget install --id Git.Git -e`（装完重开终端）
2. 确认 Windows SDK：
   - 检查 `%ProgramFiles(x86)%\Windows Kits\10\Include\` 下有没有 `10.0.22621.0`
   - 没有 → 用 `winget install Microsoft.VisualStudio.2022.BuildTools` 不方便的话，直接告诉我"需要手动装 SDK"，并给出：Visual Studio Installer → 修改 → 单个组件 → 勾选 "Windows 11 SDK (10.0.22621.0)"
   - **不要为了让流程过而伪造**

### 第 2 步：拿到代码

git clone https://github.com/autorlesshan-cmyk/Game_engineering_skill.git D:\game-engineering-skill
cd /d D:\game-engineering-skill
git checkout -b windows/ue59

（仓库是公开的，clone 不需要凭据。推分支需要凭据，见第 5 步的兜底方案。）

### 第 3 步：复现并修 UE 验收

验收包在 `dist/skill-verify-all.zip`（仓库内），解压到 `D:\skill-verify-all\`：
- Unity 部分已验证通过，**不用管**
- 只需让 UE 部分通过：进 `D:\skill-verify-all\ue-verify-kit\`，用 `runtime-win\python.exe verify_all_ue.py`

它会：探测引擎 → 复制 `ue-project` 到临时目录 → 改写 EngineAssociation 5.8→5.9 → 编译 UETasksEditor → 跑四条线（工具链/迁移/美术/白盒）。

**预期接下来会遇到的问题**：我们的 C++ 代码是按 UE 5.8 写的，5.9 可能有 API 改动 → 编译报错。
这属于正常工作量，不是"环境坏了"：
- 逐个修 `ue-project/Source/` 下的 C++，保持行为不变
- 修完把同样的改动同步回 `ue-toolkit/ue-project/Source/`（那里是镜像）
- 每轮都重跑 `verify_all_ue.py`，直到四条线 PASS

### 第 4 步：把结论写清楚

在仓库根写 `windows-ue59-report.md`，包含：
- 环境（UE 版本、SDK 版本、MSVC 版本、.NET 版本）
- 每轮编译错误的根因与修法（文件 + 改了哪一行 + 为什么）
- 四条线最终结果（PASS/FAIL + 关键日志行）
- **未验证项**（如实写，例如"未做 Windows 打包"）

### 第 5 步：交回改动（两种，按能不能推成功选）

A. 能推：
   git add -A
   git commit -m "feat: UE 5.9 Windows 适配"
   git push -u origin windows/ue59
   （若提示需要凭据：生成 SSH key `ssh-keygen -t ed25519 -C "windows"`，
     把 `%USERPROFILE%\.ssh\id_ed25519.pub` 的内容告诉用户，
     让用户贴到 https://github.com/settings/keys 后重试）

B. 推不上去（不要卡住）：
   git diff main...HEAD > D:\ue59-windows.patch
   告诉用户：把 D:\ue59-windows.patch 和 windows-ue59-report.md 发回即可。

## 硬规矩

1. **不伪造**：没跑过的写"未验证"，不写"通过"；合成数据标"合成"。
2. **证据不动**：`evidence/`、`runs/`、`trees/` 是运行记录，不手工编辑。
3. **单向**：只从 `01-代码/` 下的源包流向仓库快照，不要在快照里直接改。
4. **每改一处 C++，说明为什么改**——Mac 侧要合并，需要知道意图。
5. 拿不准就先复现、把原始错误贴出来，不要猜着改。

## 每次回复我什么

- 当前在第几步
- 如果卡住：原始错误（不超过 30 行）+ 你的判断
- 如果通过：四条线结果表 + 改动清单

不要问"要不要继续"，直接做到能交回结果为止。
```
