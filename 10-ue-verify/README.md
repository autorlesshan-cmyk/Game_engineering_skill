# UE 四条 Skill 一键验收

## Windows 上怎么跑（只需两步）

1. 双击 `run.bat`
2. 等它跑完，把窗口里的文字复制发给对方

**不需要安装 Python**（包里自带 `runtime-win\python.exe`）。
**不需要联网。** 只要求：解压到纯英文路径 + Windows 上有 VS2022 的 C++ 工具链。

## 第 0 步：5 秒环境自检（新增）

`run.bat` 会先跑一次自检，**能提前发现的问题绝不留到 20 分钟后**：

| 检查 | 不通过时 |
|---|---|
| 便携 Python 可用 | 提示重新解压 |
| 解压路径是纯英文 | **直接停止**：UE 构建对中文路径不稳定 |
| 不在 OneDrive 目录 | 警告：同步锁会让编译失败 |
| 磁盘剩余 ≥ 15 GB | 直接停止 |
| **VS2022 + MSVC 工具链** | 直接停止，给出安装指引（"使用 C++ 的游戏开发"工作负载） |
| UnrealEditor-Cmd 可找到 | 直接停止，给出 `UE_PROJECT` / `UE_ENGINE_ROOT` 两种指定方式 |

自检失败会在 5 秒内停下，不会先编译 20 分钟再报错。自检结果同时写进 `verify-run.log`。

# ue-verify-kit — UE 四条 Skill 一键验收包（Windows / macOS 双平台）

把四套 UE skill（`ue-toolkit`、`ue-migration-skill`、`ue-art-skill`、`ue-whitebox-skill`）
在**一台新机器上端到端跑通**的验收套件：自动探测引擎 → 用随包 UE 工程准备现场 →
编译 C++ 模块 → 逐条跑四个包的验证入口 → 汇总报告。

无需用户自带 UE 工程：随包 `ue-project/` 就是验证夹具（Source/UETasks + Content/AI + Config）。

## 目录结构

```
ue-verify-kit/
├── verify_all_ue.py     总控：探测 → 准备 → 编译 → 四条线 → 报告
├── bootstrap.py         工程准备 + 编译（也可独立运行）
├── run.command          macOS 双击启动器
├── run.bat              Windows 双击启动器
├── ue-project/          随包 UE 工程（Source + Content + Config + .uproject；
│                        不含 Binaries/Intermediate/Saved/Library）
├── vendor/ue_env.py     引擎探测（镜像 ue-toolkit v1.8.0 的 scripts/ue_env.py）
├── references/          白盒线对账所需外部参照（Unity 孪生 plan.json、skills.tsv）
├── README.md            本文件
├── runs/<时间>/         逐线日志（build.log / 01-ue-toolkit / …）
└── 验证报告-*.md/.json   运行产物
```

解压后四个 skill 包与本目录平级：

```
ue-verify-bundle/
├── ue-verify-kit/
├── ue-toolkit/
├── ue-migration-skill/
├── ue-art-skill/
└── ue-whitebox-skill/
```

## Windows 使用步骤（UE 5.5）

1. **前置**：Windows 10/11；已装 Epic Games Launcher 版 UE 5.5（5.4/5.6/5.8 也可，任意位置）；
   已装 Python 3.9+（安装时勾选 *Add python.exe to PATH*）。**不需要** UE 工程。
2. **解压** `ue-verify-bundle.zip` 到任意目录（建议不含中文/空格的短路径，如 `D:\ue-verify-bundle`）。
3. **双击** `ue-verify-kit\run.bat`（或命令行 `python ue-verify-kit\verify_all_ue.py`）。
4. 等待跑完（首次冷启动约 **20–40 分钟**：编译 + 多次 headless 编辑器启动；后续重跑会快很多）。
5. 窗口提示后，把生成的 **`ue-verify-kit\验证报告-Windows-*.md`**（和同名 `.json`）发回。

如果引擎不在默认位置，脚本会打印「已扫过的路径」与两种手动指定方法；也可以先手动探测：

```bat
set UE_ENGINE_ROOT=C:\Program Files\Epic Games\UE_5.5
python ue-verify-kit\bootstrap.py --skip-build
```

## macOS 使用步骤

1. 装好 Python 3.9+ 与 UE（`/Users/Shared/Epic Games/UE_5.x` 或任意位置）。
2. 解压后双击 `run.command`（或 `python3 ue-verify-kit/verify_all_ue.py`）。
3. 发回生成的 `验证报告-macOS-*.md` / `.json`。

## 四条线各验证什么

| # | 包 | 验证入口 | 验证内容 |
|---|---|---|---|
| 01 | ue-toolkit | `scripts/ue_env.py` + `run_ue.py` | 引擎探测；JSON → 行为树生成 → 结构校验 → 依赖报告（对随包工程实跑） |
| 02 | ue-migration-skill | `scripts/verify_ue.py` | 端到端：工程复制 → 三类依赖拒绝（asset/module/redirector）→ 漂移安装/幂等/回滚 → headless `-game` 实跑行为树 → Asset Registry 依赖报告 |
| 03 | ue-art-skill | `scripts/verify_ue_art.py` | 证据断言：编译 0 error、Socket 挂点跟随、可见性时序、Data Validation、制作单、FBX 审计、五段采样 |
| 04 | ue-whitebox-skill | `scripts/verify_ue_whitebox.py` | 证据断言：包结构、plan.json 与 Unity 孪生逐字节一致、measured.json 22 接口双向实测、建墙/编译/走访证据、skills.tsv 登记 |

第 03/04 线断言的是各包 `evidence/` 下已冻结的实测产物（在 macOS UE 5.8.4 上生成），
因此**不依赖本机编译结果**；第 01/02 线对本机真实跑（生成 + `-game` 实跑）。

## 运行机制（重要实现细节）

- **引擎探测**：复用 ue-toolkit 的 `scripts/ue_env.py`，顺序为 `UE_ENGINE_ROOT`/`UE_ROOT`/`UE_BIN`
  环境变量 → `UE_PROJECT` 读 `.uproject` 的 EngineAssociation 反查 **Windows 注册表**
  （HKLM `EpicGames\Unreal Engine\<版本>` 与 HKCU `Builds`，源码构建也支持）→ 常见安装目录
  （多个版本时优先工程版本、否则最高版本）→ `where UnrealEditor-Cmd`。
- **工程准备**：`ue-project/` 复制到本机临时目录（macOS `/tmp`，Windows `%TEMP%`），
  `.uproject` 的 `EngineAssociation` 改写为探测到的引擎版本（如 `5.8` → `5.5`），
  改写后用工程反查一次验证注册表命中。Target 文件（`Source/*.Target.cs`）已随包。
- **编译**：引擎自带 `Build.sh`（Windows `Build.bat`）编译 `UETasksEditor`，
  固定带 **`-NoUBA`**（Unreal Build Accelerator 在 5.8/Windows 上的已知问题）与 `-WaitMutex`。
  编译失败会**原样报告完整错误日志，不跳过**，并在报告里如实反映后续各线受影响的失败。
- **防挂死**：所有引擎调用都把输出写进临时日志文件而不是 PIPE——UE 的
  UnrealTraceServer 会 fork 守护进程并继承 stdout，用 PIPE 时编辑器退出后守护进程
  仍占着写端，`subprocess` 会一直等 EOF（macOS 实测踩过的坑）。
- **逐线独立**：每条线独立工作目录、独立日志、独立退出码，一线失败不影响其它线。
- **失败定位**：报告为每条失败线给出「**哪个包 / 哪个脚本 / 哪个 API**」
  （从 `-script=` 参数、`LogPython: Error`、`AttributeError` 等解析），并对照下方
  5.5/5.8 差异清单提示风险 API。

## UE 5.5 与 5.8 的预期差异（风险清单）

这些是四条线在 macOS UE 5.8.4 全部 PASS 的前提下，在 **UE 5.5** 上可能踩到的差异。
脚本已尽量宽容处理；遇到时按报告里的「失败 API 定位」回包修复。

| 差异点 | 5.8（已验证） | 5.5 预期 | 影响线 | 风险 |
|---|---|---|---|---|
| `GeometryScriptLibrary`（GeometryScripting 插件） | 默认不暴露（白盒 skill 已改用**立方体放置**建墙） | 同样大概率不可用 | 04 | 低：验证不依赖它 |
| `ValueOrBBKey_*`（BT 任务参数结构体） | ✅ 有 | 5.4+ 引入，**5.5 应有** | 01/02 | 低 |
| `EditorValidatorSubsystem` / `UEditorValidatorBase` | ✅ 有 | 5.x 全系有 | 03 | 低 |
| `BuildSettingsVersion.Latest`（Target.cs） | V5 | 5.5 解析为 V4，标准写法 | 全部 | 低 |
| Unreal Build Accelerator（UBA） | 默认开启，需 `-NoUBA` | 5.5 的 UBA 稳定性同样存疑，已统一加 `-NoUBA` | 全部 | 低 |
| 行为树资产版本（`.uasset` 序列化） | 5.8 生成 | 5.4+ 资产向前兼容，5.5 编辑器可直接加载 | 01/02 | 低 |
| PythonScriptPlugin 的 `unreal` API 面 | 5.8 | 个别 API 命名/暴露可能有差异 | 01/02/03 | 中：靠报告定位 |
| `-nullrhi` headless + `-game` 日志落点 | `~/Library/Logs/...` | `%LOCALAPPDATA%\UETasks\Saved\Logs\`，脚本已按平台取日志 | 02 | 低（已适配） |
| `rsync` | macOS 自带 | Windows 默认没有，verify_ue.py 已退回 `shutil.copytree` | 02 | 低（已适配） |
| C++ 编译环境 | macOS clang | Windows 需 **Visual Studio 2022**（UE 5.5 要求 VS2022 的 MSVC 工具链，Launcher 版引擎编译项目模块必备） | 编译 | 中：缺 VS 时编译会失败，报告给出真实错误 |

**若某条线在 5.5 失败**：先看报告「环境探测」确认引擎版本；再看该线「失败 API 定位」
的包/脚本/API 三要素，对照上表判断是已知差异还是需要回包修复；把报告发回即可。

## 常见问题

- **探测不到引擎**：按提示设 `UE_ENGINE_ROOT`（指向 `UE_5.5` 目录）或 `UE_PROJECT`；
  源码构建的引擎设 `UE_BIN` 指向 `UnrealEditor-Cmd.exe`。
- **Windows 编译报找不到 MSVC / SDK**：安装 Visual Studio 2022（勾选
  “使用 C++ 的游戏开发”），或先装好 VS 再跑。
- **跑一半想重来**：直接再跑一遍即可；临时工程在 `%TEMP%\ue-verify-kit-*`，可整目录删除。
- **只重跑一条线**：`python verify_all_ue.py --only 02-ue-migration`（`--list` 查看 id）。

## 验收口径

- 四条线全部退出码 0 → 报告「全部通过」；任一线失败 → 报告含该线完整输出与 API 定位。
- 第 03/04 线为**证据断言**（对冻结实测产物做机器可判检查）；第 01/02 线为本机**实跑**。
- 随包工程是**合成验证夹具**，报告不冒充真实项目验收。
