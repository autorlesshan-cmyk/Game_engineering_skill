# 真实迁移案例：UE 行为树 + 模块 A→B

> 2026-12-12 首次实测（安装/运行/三类拒绝），2026-12-13 补 Cook 实测（v1.1.0）。
> UE 5.8 macOS，`UnrealEditor-Cmd`（`/Users/Shared/Epic Games/UE_5.8`）。
> 把 UETasks 交付单元（Content/AI 行为树 + Source/UETasks 模块 + Config 配置）从
> 源工程 `~/Documents/ue-cpp` 迁到目标 `/tmp/ue-mig-b`，并证明目标真的能跑。
> Cook 实测用常规路径下的干净目标 `~/Documents/ue-mig-cook/{success,broken,bad-bb}`
> （macOS 上 /tmp 编译 PCH 失败，Cook 放常规路径）。
> 这是"文件全了但引用断了"在 UE 侧的**可复现**验证：UE 的资产是二进制 `.uasset/.umap`，
> 引用断裂平时看不见，cook / 加载时才炸。

## 四个基线在 UE 里的对应物

| 基线 | 本案例里是什么 | 怎么核 |
|---|---|---|
| 源工程 | `~/Documents/ue-cpp` 的 Content + Source + Config 磁盘状态 | 采集快照时记录文件哈希（`install/manifest.json`） |
| 源归档包 | 源工程的 Cooked/pak 产物 | **本次没把它当迁移物**：Cooked 资产在 pak 里、是 cook 时刻的快照，与源 Content 不是一回事；迁移交付的是源 Content + 源码 |
| 目标磁盘 | `/tmp/ue-mig-b` 的 Content/Source/Config | rsync 复制后逐文件核对；删除 Library/Intermediate/Saved 再验证 |
| 运行进程 | headless `-game` 进程实际加载的树/模块 | `[TEST] RunBehaviorTree=1 tree=BT_MonsterFull` + `[BT]` 行为日志 |

## 实验设置

1. `rsync -a ~/Documents/ue-cpp/ /tmp/ue-mig-b/`，删 `Library/ Intermediate/ Saved`（清洁目标；
   `Binaries/Mac/libUnrealEditor-UETasks.dylib` 保留——**目标在 /tmp 不能编译**，见下面"踩的坑"）。
2. 迁移包 `install/manifest.json`：81 个受管文件（17 个行为树资产 + 62 个模块源码文件 +
   2 个 ini），14 个 `asset_requires`（黑板 `*_BB.uasset`，目标侧契约），
   1 个 `module_requires`（UETasks：Build.cs + 6 个依赖模块 + 注册入口 + 3 个必需 BT 任务类），
   1 个 `cook_requires`（v1.1.0：`DefaultGame.ini` 的 `+DirectoriesToAlwaysCook` 前置）。
3. 预检是**文件级**的（不启动引擎）：asset 查目标磁盘二进制资产存在性；module 查目标源码结构
   （.uproject 声明 / Build.cs 依赖 / `IMPLEMENT_PRIMARY_GAME_MODULE` / BT 任务 UCLASS）；
   redirector 扫目标 Content 的 uasset 字节（`ObjectRedirector` 导出类 + 目标包路径）。
   权威引用解析在引擎内由 `deps_report.py`（Asset Registry）完成。

## 三类依赖拒绝（v1.0.0 实测原文；v1.1.0 新增 `REFUSE[cook-config]`，见「Cook 实测」）

三个场景都在**写入前**拒绝：退出码 3、不创建备份目录、81 个受管文件哈希与操作前一致。

### REFUSE[asset]：目标里删掉黑板资产

```
$ rm /tmp/ue-mig-b/Content/AI/BT_MonsterFull_BB.uasset
$ python3 scripts/install_ue.py preflight --target /tmp/ue-mig-b
REFUSE[asset] Content/AI/BT_MonsterFull_BB.uasset: 目标缺少资源 Content/AI/BT_MonsterFull_BB.uasset
  （行为树/任务引用的 .uasset/.umap，装完会在加载或 cook 时报引用丢失）
PREFLIGHT FAILED problems=1；拒绝安装，目标未被修改
```

行为树 `BT_MonsterFull` 硬引用这个黑板；黑板不在包内 payload 里（它是目标侧 AI 框架的资产，
契约要求目标已有）。文件在包、引用断——这正是"复制完整 ≠ 依赖完整"。

### REFUSE[module]：删掉 Build.cs / 移除依赖模块

```
REFUSE[module] UETasks: 目标缺少 Source/UETasks/UETasks.Build.cs
  （模块 UETasks 的编译入口缺失，装完会在 Build 时报模块不存在）
REFUSE[module] UETasks: Source/UETasks/UETasks.Build.cs 缺少依赖模块 AIModule
  （模块 UETasks 编译或链接会失败）
```

为什么查目标**源码**而不是 `Binaries/` 里的 dylib：dylib 是上一次编译的缓存，源码删了
符号往往还在——用它当通过依据，正好会放过"装完再编译/加载才炸"的场景（Unity 版同一原则：
不查 `Library/ScriptAssemblies`）。

### REFUSE[redirector]：真实悬空重定向器

在目标里用编辑器复刻内容浏览器的真实机制：把静态网格放进关卡（地图→资产硬引用）→
`rename_asset` 改名（地图引用无法就地更新，AssetRenameManager 在旧路径留下
**ObjectRedirector**）→ 删掉改名后的资产 → 重定向器悬空 → 把地图里的引用清掉并保存。
Asset Registry 确认：`get_assets_by_class(ObjectRedirector)` 命中 `/Game/AI/ZZ_ProbeTarget`。

```
REFUSE[redirector] Content/AI/ZZ_ProbeTarget.uasset: 目标存在悬空重定向器
  Content/AI/ZZ_ProbeTarget.uasset -> /Game/AI/ZZ_ProbeTarget_Moved
  （目标资产缺失，旧路径的引用会在加载/cook 时解析失败）
```

悬空 redirector 的磁盘文件只有 1300 字节：导出类是 `ObjectRedirector`、导入表里有目标包
路径 `/Game/AI/ZZ_ProbeTarget_Moved`——文件级预检扫的就是这两个字节标记；权威判定在
`deps_report.py` 的 Registry 侧（`load_object` 解析为空 = 悬空）。

## 安装 / 幂等 / 回滚

```
# 漂移：删一个 payload 树 + 改配置 → 安装必须真覆盖
$ python3 scripts/install_ue.py install --target /tmp/ue-mig-b --backup-dir /tmp/ue-verify-stash/backup-1
BACKUP .../backup-1 entries=81 existing=80
INSTALL written=2 unchanged=79 total=81
INVARIANTS OK hashes=81/81 redirectors=0

# 同一份包再装一次 → 幂等
INSTALL written=0 unchanged=81 total=81
INVARIANTS OK hashes=81/81 redirectors=0

# 安装后改一个受管文件 → 回滚 → 哈希恢复
$ ... rollback --backup-dir /tmp/ue-verify-stash/backup-2
ROLLBACK RESTORED restored=81 removed=0
ROLLBACK VERIFY OK hashes=81/81
```

## 目标工程真的跑起来（闸门 5）

安装完成后，在目标里放一个 `RuntimeTestRunnerFull`（树=`/Game/AI/BT_MonsterFull`，8 秒），
headless `-game` 实跑（`evidence/game_run_bt.log` 关键行）：

```
[TEST] runner begin tree=/Game/AI/BT_MonsterFull.BT_MonsterFull runSeconds=8.0 destroyTargetAt=-1.0
[TEST] spawn agent=TestAgentPawn_0 pos=(0,400,0) dummy=TargetDummy_0 pos=(400,400,0)
[TEST] RunBehaviorTree=1 tree=BT_MonsterFull runSeconds=8.0
[BT] SelectTarget=TargetDummy_0 dist=400
[BT] MoveToTarget begin target=TargetDummy_0 dist=400 stop=120 speed=300
[BT] skill start id=melee_01 cast=1 duration=1.20s cooldown=3.00s hitRadius=200 dmg=25 ...
[TEST] RESULT t=8.00 hits=2 hp=50 final=(215,400,0) spawn=(0,400,0) distToSpawn=215
```

（`-game` 模式下 `LogTemp` 行只进 `~/Library/Logs/UETasks/UETasks.log`，不进 `-stdout`；
判定以引擎日志为准——与 ue-toolkit 历史证据同一取法。）

树是从**目标工程的 Content** 里加载的、模块是**目标工程的 dylib** 里跑的——不是源工程的日志。

## 依赖报告：Asset Registry 双向判定（闸门 4/7）

对 `/Game/AI/BT_MonsterFull` 跑 `deps_report.py`（引擎内）：

```
依赖列表： /Game/AI/BT_MonsterFull_BB（exists=true）、/Script/AIModule（模块依赖）、
          /Script/UETasks（模块依赖）
independent=true   missing=[]
```

再删掉黑板跑一次：

```
missing=["/Game/AI/BT_MonsterFull_BB"]   independent=false
```

即：`get_dependencies` 的引用图闭合与否，机器可判；`/Script/` 依赖归模块层
（由 REFUSE[module] 负责），`/Game/` 依赖逐个核对存在性。

## Cook 实测（v1.1.0 补做，2026-12-13）

> 目的：验证闸门 7 的两个断言——成功路径能产出完整包；"引用断裂会在 Cook 阶段现形"。
> 实测结果修正了一处过度概括：**UE 5.8 的 cook 对"缺失依赖"只打 `LogCook: Display`、
> 退出码仍为 0；对"内容坏/包无法加载"才硬失败（exit 25）**。所以 cook 判定必须同时看
> 退出码、日志关键字与 pack 列表三样，不能只看 `BUILD SUCCESSFUL`。

### 实验设置

- 干净目标：`~/Documents/ue-mig-cook/success`，rsync 自 `~/Documents/ue-cpp`，
  删 `Library/ Intermediate/ Saved/ Build/`，保留 `Binaries/`（含目标模块编译产物，
  故无需 `-build`）；`install_ue.py install` 完整安装：
  ```
  BACKUP .../backup-success entries=81 existing=81
  INSTALL written=8 unchanged=73 total=81
  INVARIANTS OK hashes=81/81 redirectors=0
  ```
  （written=8 = 源工程有 8 个文件比交付清单新，被安装覆盖回交付快照。）
- 命令（**无 `-build`、无 `-archive`**，省时间）：
  ```
  "$UE/Engine/Build/BatchFiles/RunUAT.sh" BuildCookRun \
    -project=<target>/UETasks.uproject -noP4 -platform=Mac -clientconfig=Development \
    -cook -stage -pak -map=/Game/Maps/TestMap -utf8output
  ```
- 每次 cook 设硬超时 1200s；实际耗时与退出码写入 `evidence/ue_cook_timing.json`
  （success 49.7s / missing-asset 50.2s / corrupt-asset 86.9s；cook 专项单跑时 44.0s / 50.3s / 86.7s，同数量级）。

### 成功路径：clean target，约 50 秒

关键日志（`evidence/ue_cook_success.log`）：

```
LogCook: Display: Packages Cooked: 526, Packages Incrementally Skipped: 0, Packages Skipped by Platform: 7, Total Packages: 533
********** STAGE COMMAND COMPLETED **********
BUILD SUCCESSFUL
AutomationTool executed for 0h 0m 49s
```

- 耗时 49.7s（cook 专项单跑 44.0s，首次手动跑 46s，同数量级）；
- staged 产物 1.3G：`UETasks-Mac.pak` 10,863,767 B、`UETasks-Mac.ucas` 278,480,944 B、
  `UETasks-Mac.utoc` 205,482 B，外加 `UETasks.app` 壳；
- **pack 列表**：UE5 默认 IoStore，资产在 `.ucas/.utoc`，`.pak` 里只有配置文件，
  所以"pak 里有没有行为树"要看 UAT 交给 UnrealPak 的 `-ResponseFile`
  （`.../Saved/ResponseFiles/PakListIoStore_UETasks-Mac.txt`，已存
  `evidence/ue_cook_pak_list.txt`）：
  ```
  ".../Saved/Cooked/Mac/UETasks/Content/AI/BT_MonsterFull_BB.uasset" "../../../UETasks/Content/AI/BT_MonsterFull_BB.uasset" -compress
  ".../Saved/Cooked/Mac/UETasks/Content/AI/BT_MonsterFull.uasset" "../../../UETasks/Content/AI/BT_MonsterFull.uasset" -compress
  ```
  共 31 个 `BT_*` 资产全部在列表里 → `+DirectoriesToAlwaysCook=(Path="/Game/AI")` 生效。

### 失败路径 A：删掉被引用的黑板资产（"缺失依赖"只现形、不失败）

```
$ rm <target>/Content/AI/BT_MonsterFull_BB.uasset
$ python3 scripts/install_ue.py preflight --target <target>
REFUSE[asset] Content/AI/BT_MonsterFull_BB.uasset: 目标缺少资源 ...（退出码 3，写入前拒绝）

# 绕过预检直接 cook（模拟"只拷文件、没跑预检"的人）
$ ".../RunUAT.sh" BuildCookRun ... -cook -stage -pak ...
LogCook: Display: Package /Game/AI/BT_MonsterFull has a dependency on package /Game/AI/BT_MonsterFull_BB which does not exist.
LogCook: Display: Packages Cooked: 525, ... Total Packages: 532
********** STAGE COMMAND COMPLETED **********
BUILD SUCCESSFUL
```

- **退出码 0，cook 不失败**——UE 5.8 的新 cooker（`CookRequestCluster.cpp`）把缺失 package
  依赖记为 `LogCook, Display` 后继续；这是引擎行为，不是环境问题；
- 但日志**点名了缺失包与引用方**（"现形"），产物里树在、黑板不在
  （`evidence/ue_cook_missing_asset_pack_list.txt`）；
- 结论：`BUILD SUCCESSFUL` ≠ 依赖闭合。闸门 7 的 cook 检查必须把
  `has a dependency on package ... which does not exist` 当失败信号扫日志。

### 失败路径 B：被引用资产内容损坏（文件级预检的盲区，cook 硬失败）

```
# 黑板资产保留但截断为 300 字节：存在、非空 → 文件级预检放行
$ python3 scripts/install_ue.py preflight --target <target>
PREFLIGHT OK files=81 assets=14 modules=1 ...（rc=0）

$ ".../RunUAT.sh" BuildCookRun ... -cook -stage -pak ...
LogFileManager: Error: Requested read of 18 bytes when 6 bytes remain (file=.../Content/AI/BT_MonsterFull_BB.uasset, size=300)
LogAssetRegistry: Error: Package is unloadable: .../Content/AI/BT_MonsterFull_BB.uasset. Reason: Invalid value for PACKAGE_FILE_TAG at start of file.
LogCook: Warning: Unable to find package for cooking /Game/AI/BT_MonsterFull_BB. ...
Attempted to seek past the end of file (312/300), file: .../Content/AI/BT_MonsterFull_BB.uasset. The file is most likely corrupt.
Took 84.08s to run UnrealEditor-Cmd, ExitCode=1
Cook failed.
AutomationTool exiting with ExitCode=25 (Error_UnknownCookFailure)
```

- 86.9s 后 cook **硬失败**（退出码 25），错误里带资产绝对路径；
- 这正是"文件在但内容/引用坏"——文件级预检（存在性 + 非空）放行，Asset Registry 也只在
  扫描时报警，只有 cook 加载/序列化这关能判死；
- 结论：**cook 是比文件级预检更强的内容/可加载性检查**；和路径 A 互补——
  预检挡"文件没了"，cook 挡"内容坏了"，cook 日志关键字挡"依赖没了但退出码 0"。

### cook 前置配置：不让用户跑到 cook 才发现

- 历史原因：行为树按字符串路径加载，不是关卡硬引用；`+DirectoriesToAlwaysCook=(Path="/Game/AI")`
  缺失时 cook 成功但 AI 资产不进 pak，运行期 BT asset not found（ue-toolkit v1.6.0 尝试 1
  真实踩坑，见该包 `evidence/ue_package_v160.log`）。
- 本版把该前置写进 `install/manifest.json` 的 `cook_requires`；`install_ue.py preflight`
  缺配置即拒绝（`evidence/cook_precheck_missing_config.log`）：
  ```
  REFUSE[cook-config] Config/DefaultGame.ini: 目标 Config/DefaultGame.ini 缺少 cook 前置配置
    '+DirectoriesToAlwaysCook=(Path="/Game/AI")'（...该配置缺失时 cook 可能仍成功，
    但对应资产不会进 pak，问题会拖到打包产物运行期才暴露）
  PREFLIGHT FAILED problems=1；拒绝安装，目标未被修改
  ```
- 成功路径的 pack 列表包含全部 31 个 `BT_*` 资产，反向证明这行配置生效。

### Cook 实测的边界（如实记录）

1. 只跑 `-cook -stage -pak`，**没跑 `-build` / `-archive`**：目标用的是 rsync 复制来的
   编译产物（`Binaries/`），不是从目标源码重新编译；
2. stage 产物存在（1.3G，app 壳 + pak/IoStore），但**没有运行 packaged app**；
   "打包后能跑"需另做运行期验收（本次 Cook 只证明打包成功与资产在包内）；
3. 目标仍是 rsync 同源副本，不是异构工程；Mac 单平台；
4. "缺失依赖不失败"是 UE 5.8 的实测行为；换引擎版本需重测，`verify_ue.py` 里对应断言
   按 5.8 记录（失败路径 B 的退出码断言不依赖引擎版本细节）。

## 踩的坑（都是真实环境问题，不是依赖问题）

1. **/tmp 不能编译**：macOS 上 UBT 在 /tmp 下 PCH 失败。文件级预检/安装/回滚可以在
   /tmp 副本上做；`-game` 运行用的是 rsync 复制来的编译产物
   （`Binaries/Mac/libUnrealEditor-UETasks.dylib`）。**Build 编译与 Cook 必须在常规路径**
   ——本次未在 /tmp 上重新编译，这是刻意保留的未验证项。
2. **UnrealTraceServer 挂死 PIPE**：`subprocess` 用 PIPE 收 UnrealEditor-Cmd 输出时，
   编辑器退出后守护进程仍占着写端，`subprocess.run` 一直等 EOF。所有引擎调用一律把输出
   写进临时文件（`verify_ue.py` 的 `run_cmd`），不碰 PIPE。
3. **UE 5.8 的 Python API 细节**：`AssetRegistry.get_asset_by_object_path` 字符串版本已
   弃用（改用 `SoftObjectPath`）；`get_assets_by_class` 只收 `TopLevelAssetPath`
   （`("/Script/CoreUObject","ObjectRedirector")`）；`EditorAssetLibrary.rename_asset`
   对无引用资产**不**留 redirector——只有地图/集合等无法就地更新的引用才会触发
   AssetRenameManager 留 redirector（案例里据此构造了真实悬空 redirector）。
4. **`ObjectRedirector.DestinationObject` 没有 UPROPERTY**：Python 无法直接构造带目标的
   重定向器；所以验收走的是真实改名流程，而不是手工拼资产。

## 断言总览

`verify_ue.py` 十三个阶段、断言全部写死（见 `evidence/verify_ue.log`；cook 专项单独输出
`evidence/verify_ue_cook.log`）：

```
阶段                    覆盖闸门
setup                   基线核对（目标磁盘 vs 源磁盘）
refuse-asset            闸门 7（asset 拒绝）
refuse-module           闸门 7（module 拒绝，两个构造）
refuse-redirector       闸门 7（redirector 拒绝，真实编辑器构造）
install-rollback        闸门 7（幂等安装 + 回滚）
place-runner / game-run 闸门 5（headless -game 行为树日志）
deps-report             闸门 4（Asset Registry 依赖闭合 / 断裂）
final                   收尾预检 + 受管哈希
cook-precheck           闸门 7（RunUAT/UnrealPak 工具 + cook 前置配置预检拒绝）
cook-success            闸门 7（-cook -stage -pak 成功、pak 生成、pack 列表含 BT）
cook-missing-asset      闸门 7（缺失依赖在 cook 日志现形；UE 5.8 退出码 0）
cook-corrupt-asset      闸门 7（内容损坏 → cook 硬失败并点名文件）
总断言：PASS=126 FAIL=0 → OVERALL PASS（evidence/verify_ue.log）
```

## 本次实测没有覆盖到的（剩余风险）

1. **未在目标上重新编译**：/tmp 编译 PCH 失败，`-game` 用的是复制来的编译产物；模块
   "目标可编译"只在源工程上成立，目标工程 Build.sh 编译未实测（Cook 同样用复制来的
   `Binaries/`，未跑 `-build`）。
2. **Cook 只验证了打包，不验证打包后运行**：`-cook -stage -pak` 成功、pak/IoStore 与
   pack 列表已核（v1.1.0 实测），但 staged 的 `UETasks.app` 未启动跑行为树；
   "打包产物里能跑"仍是单独一层验收。
3. **cook 对缺失依赖不失败**（UE 5.8）：`LogCook: Display: Package ... has a dependency on
   package ... which does not exist` 后继续成功打包。依赖缺失的判定必须扫日志，不能只看
   退出码；这条引擎行为换版本要重测。
4. **asset 预检是存在性判定**：挡得住"文件没了"，挡不住"文件在但内容/引用错"——后者靠
   cook（内容损坏硬失败，见失败路径 B）与 deps_report（Registry）补位，三者互补。
5. **redirector 预检是字节级启发**：识别导出类 `ObjectRedirector` + 提取 `/Game/` 目标
   路径；同一包内重定向、插件路径重定向未覆盖，权威判定仍以 Registry 侧为准。
6. **目标工程是副本**：B 从 A rsync 而来，不是另一个异构工程；"目标已有且已验证兼容"
   的真实外部目标（不同 uproject 名、不同插件集）未测。
7. **只验证了 Mac 平台**：UE 5.8 macOS + nullrhi；Windows/Linux 未测。

## 证据

- `evidence/verify_ue.log`：全量断言日志（PASS/FAIL 逐条，126 项）
- `evidence/verify_ue_cook.log`：cook 专项断言日志（46 项）
- `evidence/setup_rsync.log`：A→B 复制
- `evidence/refuse_asset.log` / `refuse_module_buildcs.log` / `refuse_module_dep.log` /
  `refuse_redirector.log`：三类拒绝原文
- `evidence/make_redirector_engine.log` + `make_redirector_report.json`：真实 redirector 构造
- `evidence/install_main.log` / `install_repeat.log` / `rollback.log`：安装/幂等/回滚
- `evidence/game_run_bt.log`：目标工程 `-game` 行为树日志
- `evidence/deps_report_ok.json` / `deps_report_broken.json`：依赖报告双向判定
- `evidence/ue_cook_success.log`：Cook 成功路径 UAT 全量日志（44s / 526 packages）
- `evidence/ue_cook_pak_list.txt`：UnrealPak IoStore ResponseFile（pack 列表，含 BT_MonsterFull）
- `evidence/ue_cook_missing_asset.log` + `..._preflight.log` + `..._pack_list.txt`：
  删黑板后 cook（点名缺失依赖 / 退出码 0 / 产物缺黑板）
- `evidence/ue_cook_corrupt_asset.log` + `..._preflight.log`：内容损坏 → cook 失败 exit 25
- `evidence/cook_precheck_missing_config.log`：缺 `+DirectoriesToAlwaysCook` → REFUSE[cook-config]
- `evidence/ue_cook_timing.json`：三次 cook 的命令/耗时/退出码
- `evidence/cook_install_*.log` / `cook_setup_*.log`：cook 目标的复制与完整安装

## 判读方法

| 现象 | 说明 |
|---|---|
| `-game` 日志出现 `BT asset not found` / `RunBehaviorTree=0` | 资产缺失或引用断裂（asset 层） |
| 日志出现 `节点缺失` / BT 节点类不存在、模块加载失败 | module 层：目标源码/编译产物没有任务类 |
| 资产"查得到"但加载出旧数据/解析为空 | redirector 层：旧路径被重定向器接管，目标悬空 |
| cook 报 `Failed to find object` / 打包产物缺树 | 配置层：`+DirectoriesToAlwaysCook` 没落位；cook 可能仍成功，用 pack 列表核对资产是否在包内 |
| cook 日志 `has a dependency on package ... does not exist`（退出码可能 0） | 缺失依赖：UE 5.8 的 cook 只现形不失败，必须扫日志 |
| cook 退出码非 0 + `Requested read` / `Package is unloadable` / `Cook failed.` | 内容损坏或资产无法加载：文件级预检的盲区，错误里点名资产路径 |
| 安装成功但运行时才炸 | 预检只做存在性/结构判定，权威结论靠 deps_report + 运行日志 |
