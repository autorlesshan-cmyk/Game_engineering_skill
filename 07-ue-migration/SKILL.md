---
name: ue-migration
description: 把一套 UE 交付单元（行为树资产 + C++ 模块 + 配置）从一个工程搬到另一个工程，并证明它在目标上真的跑起来。Use when the user wants to migrate/pack a UE behavior tree, monster, or gameplay module to another project, check why a migrated asset does not run, or verify that a UE delivery is actually complete. Treats .uasset/.umap binary assets, C++ modules, config, and packaged/cooked output as one delivery unit; separates "files copied" from "capability runs in the target". Do NOT use for: designing the behavior itself, authoring art, or generic engine build tasks.
compatibility: 引擎无关的方法；示例以 Unreal Engine 5.8 为准。不依赖任何商业插件；无目标工程时可交付"源端候选包 + 适配契约"，但不得声称"目标可运行"。资产侧检查用 Asset Registry（AssetRegistryHelpers + get_dependencies，经 Python），不用 grep——.uasset/.umap 是二进制。
metadata:
  version: "1.1.0"
  status: "method complete; two real migration reproductions end-to-end incl. Cook success/failure evidence (2026-12-12/13, UE 5.8 macOS)"
---

# UE 交付迁移

**迁移单位是一个交付单元在目标工程里的完整运行能力**：资产被加载、引用全部解析、
模块被编译并注册、行为树在目标进程里跑出行为、打包产物里不再缺东西。

下面这些都**不是**迁移完成：

- Content 目录被拷过去了；
- 包内文件哈希一致；
- `Build.sh` 编译通过；
- 编辑器里资产能打开、能截图。

这些只说明"文件到了"，不说明"能力到了"。UE 侧多一层硬事实：**引用断裂要等
cook / 加载时才现形**——磁盘上一切正常、编译零警告，一 cook 就暴露，是最常见的假迁移。
但"现形"的强度分三种，v1.1.0 已实测：内容坏/包无法加载 → cook **硬失败**并点名文件；
缺失依赖 → cook 只打 `LogCook: Display`、退出码仍 0；缺 cook 配置 → cook 成功但资产不进包。
所以"跑过 cook/BUILD SUCCESSFUL"不是证据，**看清这三类输出**才是。

---

## 0. 模式门禁

| 模式 | 触发 | 允许 | 禁止 |
|---|---|---|---|
| **核查模式**（默认） | "看看能不能搬"、"查一下为什么不动"、"评估一下工作量" | 只读检查、Asset Registry 查询、输出差异清单与阻断列表 | 改目标工程、写文件、声称已修复 |
| **交付模式** | 用户明确说"打包/交过来/修好/装进去" | 按阻断顺序修复、产出补丁与安装契约 | 越权改其他交付单元、无备份覆盖、跨工程同步 |

规则：**没有显式交付指令，一律按核查模式**；核查结论只能写成"差异 + 建议"，不能写成"已修复"。

---

## 1. 基线与范围

迁移前先分清**四个基线**，在 UE 里它们之间的差异比 Unity 更大：

| 基线 | 是什么 | UE 典型陷阱 |
|---|---|---|
| 源工程 | 当前能打开、能 PIE 的工程（Content + Source + Config 的磁盘状态） | 改过没保存的关卡；PIE 里放进去的 actor 只存在于 Saved 里 |
| 源归档包 | 实际 Cook + Stage 出去的产物 | **Cooked 资产在 `.pak` 里，与源 Content 不是一回事**：pak 是 cook 时刻的快照，之后改的 Content 不反映到 pak；pak 里也没有 .uasset，只有 .uasset→.uexp/.ubulk 的导出形态 |
| 目标磁盘 | 目标工程 Content/ 里躺着的文件 | 导入成功但引用了旧副本；**Redirector 还悬在半路**；目标 Library/ 里是上一次打开时的缓存 |
| **运行进程** | 进程实际加载的那份 | 磁盘已更新，editor/game 进程仍用旧的 package 缓存；cook 进程用的是启动时刻的 ini |

记录每个基线的版本、时间、哈希与来源。**旧报告不能替代当前核查。** 特别注意：
源工程"能跑"不代表源归档包"能跑"——cook 列表、pak 内容、ini 的 cook 段都要单独核。

范围三件事，先问清楚：

1. 交付的是**完整运行包**（资产 + 模块 + 配置 + 打包路径），还是只要**资产子包**？
2. 目标环境是什么（引擎版本 / `EngineAssociation`、平台、已启插件、模块编译方式）？
3. 有没有写入权限？没有就只能输出修复清单。

用户说"任何工程都能跑"，要落实为**逐目标适配并验证**，不能承诺无条件即插即用。

---

## 2. 依赖清单

UE 的依赖有四类，用四套完全不同的工具查，**互相不能替代**：

| 层 | 核对内容 | 怎么查 |
|---|---|---|
| **资产** | 树/黑板/关卡引用的 .uasset/.umap；硬引用、软引用（SoftObjectPath）、子对象引用；Redirector 是否指向存在目标 | **Asset Registry**：`AssetRegistryHelpers.get_asset_registry()` + `get_dependencies(...)`（Python 可用，见 `scripts/deps_report.py`）。`.uasset` 是二进制，**不能 grep**，文本扫描会漏掉几乎全部引用 |
| **代码模块** | 不是"程序集名"，是**模块**：`.uproject` 的 Modules 段、`Source/<Module>/<Module>.Build.cs` 的依赖模块、模块注册入口（`IMPLEMENT_PRIMARY_GAME_MODULE`、GameFeatureAction、GameInstance 子系统、BT 任务 `UCLASS` 注册）、LoadingPhase | 读 .uproject / Build.cs / 模块源码；Build.cs 里 `PublicDependencyModuleNames` 列出的每个模块（如 `AIModule`、`GameplayTasks`、`NavigationSystem`）都要在目标能解析 |
| **配置** | `Config/DefaultGame.ini`、`DefaultEngine.ini` 等分段设置 | 逐段核对。典型踩坑：`DefaultGame.ini` 的 `+DirectoriesToAlwaysCook=(Path="/Game/AI")`——运行时用字符串路径加载的资产不是关卡硬引用，不写这行 cook 会漏掉，**打包产物里缺树**（本仓库真实踩过，见 `references/case-real-migration.md`）。这行已进 install 预检：缺了报 `REFUSE[cook-config]`，不让用户跑到 cook 后才发现 |
| **打包** | 目标工程能否 Cook + Build 通过 | `RunUAT.sh BuildCookRun -cook -stage -pak -map=<map>`；Cook 会逐包加载并序列化，能抓**内容坏 / 无法加载**——硬失败（退出码非 0）且错误点名文件；但**缺失依赖**在 UE 5.8 只打 `LogCook: Display: Package X has a dependency on package Y which does not exist.`，cook **不失败**。所以 cook 判定必须同时看三样：退出码、日志关键字、pak/utoc 清单。实测命令、耗时与日志原文见 `references/case-real-migration.md`「Cook 实测」 |

每个依赖标一个状态：

`随包提供` / `目标已有且已验证兼容` / `需适配` / `缺失` / `未确认`

**必须依赖**与**可选依赖**分开记；可选的要写清"为什么不影响本次约定的行为"，不能一句"可选"带过。

安装前的预检把依赖分成四类，拒绝信号各不相同（实测原文见 `references/case-real-migration.md`）：

| 类别 | 检查什么 | 拒绝信号 |
|---|---|---|
| **asset** | 目标里行为树引用的 .uasset/.umap（如黑板资产）是否还在 | `REFUSE[asset] <资产路径>` |
| **module** | 目标 .uproject 是否声明模块、Build.cs 是否存在且依赖模块齐全、注册入口是否在 | `REFUSE[module] <模块名/文件>` |
| **redirector** | 目标 Content 里是否有指向缺失目标的悬空 Redirector（移动/改名后留下的重定向器，目标被删后引用悬空） | `REFUSE[redirector] <重定向器路径> -> <目标路径>` |
| **cook-config** | 目标 `Config/DefaultGame.ini` 的 cook 前置（`+DirectoriesToAlwaysCook` 等，manifest 的 `cook_requires`） | `REFUSE[cook-config] <配置文件>` |

四类的共同点是**写入前拒绝**：预检失败不创建备份、不改目标文件。asset 检查的是
目标**磁盘上的二进制资产存在性**（Authority 判定在 Asset Registry 侧，见第 5 节闸门 4）；
module 检查的是**目标源码结构**而不是目标 `Binaries/` 里的 dylib——后者是上一次编译的
缓存，源码删了 dylib 里往往还留着符号，用它当依据正好会放过"装完再编译/加载才炸"。
redirector 检查扫目标 Content 的 uasset 字节（识别 `ObjectRedirector` 导出类 + 提取目标
路径），因为 redirector 也是一个 uasset，肉眼和 grep 都看不出它是不是悬空。
cook-config 检查的是"cook 未必报错、但打不进包"的前置配置——这类问题用退出码看不出来，
只能靠预检兜住。

---

## 3. 逐层差异检查

### 资产（二进制，Asset Registry 优先）

- 依赖收集用 Asset Registry（硬引用 + 软引用 + 搜索名），不要用字符串扫描 uasset；
  `get_dependencies` 返回的是 package 路径，`/Engine/` 开头是引擎资产，`/Script/` 开头
  是原生模块依赖（归入 module 层），`/Game/` 开头才按项目资产核对存在性。
- **包内文件完整**与**包内引用完整**分开统计：payload 哈希全对 ≠ 引用解析全对。
- 引用解析后还要查 Redirector：目标里有重定向器时，旧路径"查得到"不代表"解析到"。
- 告警不等于错误：资产里有未使用字段、未用节点是常态；**不要为了把告警清零而批量删除**。
- Cooked 资产（pak / uexp）不能当源资产检查对象：它没有 .uasset 结构，也不是最新状态。

### 代码与模块

- 查模块声明、Build.cs 依赖、注册入口、LoadingPhase、基类与符号可见性。
- **同名空文件、字符串命中都不算实现。**
- 隐藏接入点最容易漏：GameFeatureAction 注册、GameInstance 子系统、
  `IMPLEMENT_PRIMARY_GAME_MODULE`、BT 任务/服务/装饰器的 `UCLASS` 注册。
- 优先用目标源码最小移植；不要因为"模块名字一样"就整体覆盖 dylib——编译指纹、
  引擎版本不一致时加载即崩。
- 需要查二进制符号时可用 `nm`/`otool`，但**符号表不等于可维护的源码**，只能作为制定移植清单的依据。

### 配置与打包

- `DefaultGame.ini` / `DefaultEngine.ini` 的分段**逐段核对**；cook 相关段
  （`+DirectoriesToAlwaysCook`、`+MapsToCook`、插件白名单）最容易漏。
- 磁盘更新成功不能证明进程已重载：editor 缓存、cook 进程启动时刻的 ini 都要单独确认。
- **Cook 实测判读（UE 5.8）**：`BuildCookRun -cook -stage -pak` 一次干净目标实测 46 秒
  （526 packages cooked）。它抓两类问题，但强度不同：
  - **内容坏 / 包无法加载** → cook **硬失败**（退出码非 0，日志 `LogFileManager: Error:
    Requested read ...` / `Cook failed.`，错误里带资产绝对路径）；文件级预检只查存在性
    和大小，**这一层只有 cook 能抓**。
  - **缺失依赖包** → cook 只打 `LogCook: Display: Package X has a dependency on package Y
    which does not exist.`，**退出码仍为 0**，产物里带着断引用继续打包。所以"BUILD
    SUCCESSFUL"不能单独当依赖闭合证据，必须扫日志关键字。
  - 目录没进 cook 列表（如漏了 `+DirectoriesToAlwaysCook`）→ cook 成功但产物里**没有该资产**；
    用 UAT 交给 UnrealPak 的 pack 列表（IoStore 是 `-ResponseFile`）核对关键资产是否在包内。
- 打包验证 = Cook + 在产物里**实际加载**资产（`-game` 或 packaged 运行），缺一不可；
  Cook 通过只说明"能进包"，不代表"运行时能加载成功"。

### 联网项目（可选，不默认）

若有服务端权威逻辑：额外查消息布局与注册、连接后同步、重连与晚加入状态。
单机项目直接标"不适用"并说明依据。

---

## 4. 修复顺序

**顺序错了会反复返工。** 按阻断优先级：

```
模块编译与注册（Build.cs / .uproject / 注册入口）
  → 配置与实体创建（ini 分段、黑板/GameMode、cook 列表）
    → 行为执行（BT 任务、树结构在目标上跑）
      → 实际使用的资源引用（Asset Registry 全解析、redirector 修复）
        → 观感与性能
```

规则：

- UE 的资产修复（复制 Content、修 redirector）可以和代码适配并行，但**不能因为资产先
  修完就宣布迁移完成**——模块没编译通过，一切免谈；
- 缺源码时，把能做的检查做完，然后明确列出需要对方提供什么（源码、Build.cs、编译入口），
  不要用"删掉那行引用"悄悄替代；
- 所有修改前备份；导出文件名用英文，按目标工程真实目录组织（`Content/`、`Source/`、
  `Config/`），不写死来源路径；
- 目标工程在 `/tmp` 之类路径时注意：**macOS 上 UBT 在 /tmp 编译会 PCH 失败**，
  文件级预检可以在 /tmp 副本上做，编译/打包必须回到常规路径做。

---

## 5. 七层验收闸门

每层只能标：`通过` / `失败` / `未执行` / `不适用（附依据）`。**测试阻断必须保持"未通过"，不能写成豁免。**

| # | 闸门 | UE 版通过标准 |
|---|---|---|
| 1 | 源端闭合 | Asset Registry 依赖图完整（硬/软引用 + 搜索名）、`/Script/` 原生依赖有对应模块、Build.cs 依赖齐全、config 依赖列出、外部依赖全部列出 |
| 2 | 包端复核 | payload 与 manifest 哈希一致；uasset 数量/缺失/多余已核；资产包与完整包命名清晰（不能把 Cooked/pak 产物冒充源资产包） |
| 3 | 目标兼容 | 引擎版本/EngineAssociation 一致；目标 .uproject 声明模块、Build.cs 依赖可解析、注册入口在；配置分段落位；目标 Build.sh 编译可重复 |
| 4 | 导入并加载 | 在清洁目标（删 Library/Intermediate/Saved 后的副本）安装；目标上跑 `deps_report.py` 依赖全解析、无悬空 redirector；查目标日志的加载错误与双方加载版本 |
| 5 | 完整行为 | headless `-game` 跑行为树，日志逐阶段核对：`[BT] SelectTarget`、`[BT] MoveToTarget`、`[BT] skill start`、hit 数值；用日志区分"正常等待"与"中断" |
| 6 | 生命周期（适用时） | 死亡、销毁、对象池复用、重复生成、切场景、中断清理；联网再查权威状态与重连 |
| 7 | 独立交付 | 目标不依赖来源工程的绝对路径、偶然缓存、`Saved/` 或 DDC 里的脏数据；重复安装、回滚可复现；缺 asset / module / redirector / cook-config 时预检拒绝而非静默安装；**目标 Cook 已实测**（`BuildCookRun -cook -stage -pak` 成功、pak/IoStore 产物生成、pack 列表含关键资产；被引用资产内容损坏时 cook 硬失败并点名文件；缺失依赖时 cook 日志点名——退出码可能仍为 0，见 `references/case-real-migration.md`） |

---

## 6. 输出格式

1. **结论**：资产子包 / 完整迁移候选 / 指定目标迁移通过（必须带支持范围）。
2. **版本证据**：源工程、归档包（pak）、目标磁盘、运行进程四方版本。
3. **阻断列表**：所属层 → 已确认事实 → 仍待证实的运行影响 → 修复动作。
4. **修改与回滚**：改了什么、备份在哪、安装与回滚顺序。
5. **七层结果**：逐层状态与证据（`verify_ue.py` 的断言日志）。
6. **交付清单**：最终交付物；过程日志和临时探针不算交付物。

---

## 7. 边界

- 无目标工程时，最多交"源端候选包 + 适配契约"，**不能写"目标可运行"**。
- 只读核查只输出差异报告，**不能宣称修复验收**。
- 用户认可"看着没问题"，不能反推技术层通过。
- 历史复盘只用于识别问题类别，不复用历史资产路径、重定向器或旧结论当当前事实。
- Cooked 产物（pak/uexp）不代替源 Content 作为交付物；目标侧能跑的证明必须是
  **在目标上**跑出来的日志，不是源工程的日志。
- **`BUILD SUCCESSFUL` 不等于依赖闭合**：UE 5.8 的 cook 对缺失依赖只打 Display 日志、
  退出码仍为 0；判定 cook 必须同时看退出码、日志关键字与 pak/IoStore 清单（见第 3 节
  「Cook 实测判读」）。

---

## 参考

- `references/case-real-migration.md`：真实 A→B 迁移实测（删除黑板资产 → REFUSE[asset]、
  删 Build.cs → REFUSE[module]、悬空 redirector → REFUSE[redirector]、安装/回滚/`-game`
  行为树日志、deps_report 的 independent 判定；**Cook 成功/失败路径实测**：命令、46 秒耗时、
  pack 列表、缺失依赖与内容损坏的日志原文）。
- `install/manifest.example.json`：受管文件（sha256）+ asset_requires + module_requires +
  cook_requires 清单模板。
- `scripts/install_ue.py`：安装器——预检（payload / asset / module / redirector / cook-config /
  dependency）→ 备份 → 幂等安装 → 回滚。
- `scripts/deps_report.py`：资产依赖报告——Asset Registry `get_dependencies` + 缺失引用 +
  悬空 redirector + `independent` 判定（在引擎内用 Python 跑）。
- `scripts/verify_ue.py`：端到端验收（断言全部写死，机器可判；输出 `evidence/verify_ue.log`，
  cook 专项输出 `evidence/verify_ue_cook.log`）。
- `scripts/ue_env.py`：UnrealEditor-Cmd 探测（不写死引擎路径）。
- `scripts/ue_place_runner.py`：把运行期验收 runner 放进目标关卡（闸门 5 的准备步骤）。
- `scripts/make_manifest.py`：从源工程采集 payload + 清单快照（四个基线里"源工程磁盘"的取证方式）。
