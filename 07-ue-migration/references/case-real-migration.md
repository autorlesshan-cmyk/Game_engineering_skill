# 真实迁移案例：UE 行为树 + 模块 A→B

> 2026-12-12，UE 5.8 macOS，`UnrealEditor-Cmd`（`/Users/Shared/Epic Games/UE_5.8`）。
> 把 UETasks 交付单元（Content/AI 行为树 + Source/UETasks 模块 + Config 配置）从
> 源工程 `~/Documents/ue-cpp` 迁到目标 `/tmp/ue-mig-b`，并证明目标真的能跑。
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
   1 个 `module_requires`（UETasks：Build.cs + 6 个依赖模块 + 注册入口 + 3 个必需 BT 任务类）。
3. 预检是**文件级**的（不启动引擎）：asset 查目标磁盘二进制资产存在性；module 查目标源码结构
   （.uproject 声明 / Build.cs 依赖 / `IMPLEMENT_PRIMARY_GAME_MODULE` / BT 任务 UCLASS）；
   redirector 扫目标 Content 的 uasset 字节（`ObjectRedirector` 导出类 + 目标包路径）。
   权威引用解析在引擎内由 `deps_report.py`（Asset Registry）完成。

## 三类依赖拒绝（实测原文）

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

`verify_ue.py` 九个阶段、断言全部写死（见 `evidence/verify_ue.log`）：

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
总断言：PASS=80 FAIL=0 → OVERALL PASS（evidence/verify_ue.log）
```

## 本次实测没有覆盖到的（剩余风险）

1. **未在目标上重新编译**：/tmp 编译 PCH 失败，`-game` 用的是复制来的编译产物；模块
   "目标可编译"只在源工程上成立，目标工程 Build.sh 编译未实测。
2. **Cook 未实测**：SKILL.md 把 Cook 列为最强依赖检查（软引用断裂、redirector 悬空、
   目录没进 `+DirectoriesToAlwaysCook` 都会在 cook 现形）。本次用 Asset Registry 全解析 +
   `-game` 实跑替代；`DefaultGame.ini` 里 `+DirectoriesToAlwaysCook=(Path="/Game/AI")`
   的存在性已进配置检查（这行就是此前打包踩坑后加的，注释原文在源工程 ini 里）。
3. **asset 预检是存在性判定**：挡得住"文件没了"，挡不住"文件在但内容/引用错"——后者靠
   deps_report（Registry）与 cook/加载补位。
4. **redirector 预检是字节级启发**：识别导出类 `ObjectRedirector` + 提取 `/Game/` 目标
   路径；同一包内重定向、插件路径重定向未覆盖，权威判定仍以 Registry 侧为准。
5. **目标工程是副本**：B 从 A rsync 而来，不是另一个异构工程；"目标已有且已验证兼容"
   的真实外部目标（不同 uproject 名、不同插件集）未测。
6. **只验证了 Mac 平台**：UE 5.8 macOS + nullrhi；Windows/Linux 未测。

## 证据

- `evidence/verify_ue.log`：全量断言日志（PASS/FAIL 逐条）
- `evidence/setup_rsync.log`：A→B 复制
- `evidence/refuse_asset.log` / `refuse_module_buildcs.log` / `refuse_module_dep.log` /
  `refuse_redirector.log`：三类拒绝原文
- `evidence/make_redirector_engine.log` + `make_redirector_report.json`：真实 redirector 构造
- `evidence/install_main.log` / `install_repeat.log` / `rollback.log`：安装/幂等/回滚
- `evidence/game_run_bt.log`：目标工程 `-game` 行为树日志
- `evidence/deps_report_ok.json` / `deps_report_broken.json`：依赖报告双向判定

## 判读方法

| 现象 | 说明 |
|---|---|
| `-game` 日志出现 `BT asset not found` / `RunBehaviorTree=0` | 资产缺失或引用断裂（asset 层） |
| 日志出现 `节点缺失` / BT 节点类不存在、模块加载失败 | module 层：目标源码/编译产物没有任务类 |
| 资产"查得到"但加载出旧数据/解析为空 | redirector 层：旧路径被重定向器接管，目标悬空 |
| cook 报 "Failed to find object" / 打包产物缺树 | 配置层：`+DirectoriesToAlwaysCook` 没落位 |
| 安装成功但运行时才炸 | 预检只做存在性/结构判定，权威结论靠 deps_report + 运行日志 |
