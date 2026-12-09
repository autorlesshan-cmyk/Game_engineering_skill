# 一键验收工具（Windows 免安装 Python）

> **Windows 上不需要装 Python。** 工具包自带 `runtime-win\python.exe`（3.11.9 embeddable），
> 双击 `run.bat` 会自动使用它；只有随包 Python 缺失时才回退到系统 Python。

# skill-verify-kit —— 六个 skill 包的一键验收

把六个已做双平台改造的 skill 包和本目录放在**同一层**，双击启动器跑完，把生成的
`验证报告-<平台>-<时间>.md` 发回即可。纯 Python 标准库，Windows / macOS 通用，
不需要联网、不需要安装第三方包。

```text
Desktop/（或任意目录）
├─ skill-verify-kit/                 ← 本工具
│  ├─ verify_all.py
│  ├─ run.bat                        ← Windows 双击
│  ├─ run.command                    ← macOS 双击
│  └─ README.md
├─ behavior-skill-v2/
├─ monster-complete-migration-v2/
├─ plan-to-playable-whitebox-v2/
├─ natural-language-game-art-v2/
├─ ue-toolkit/
├─ experiment-env-isolation-skill/
├─ 实验工具分发包/                    ← 可选，分发校验用
└─ 实验工具分发包-macOS/              ← 可选，分发校验用
```

---

## 一、Windows：三步跑完

### 1. 拷贝

把 `skill-verify-kit` 和六个包目录一起拷到 Windows，**放在同一层**。目录名保持原样
（脚本按名字找包）：

- `behavior-skill-v2`
- `monster-complete-migration-v2`
- `plan-to-playable-whitebox-v2`
- `natural-language-game-art-v2`
- `ue-toolkit`
- `experiment-env-isolation-skill`

如果还想验「两个分发包的哈希清单」，把 `实验工具分发包` 和 `实验工具分发包-macOS`
也拷到同一层；不拷的话，这一项会显示「跳过」，不算失败。

> 路径可以有中文和空格（`桌面\技能验收\` 这种也能跑）。不要放在只读目录或压缩包里，
> 也不要在跑的时候用 Excel/编辑器打开报告文件。

### 2. 双击 `run.bat`

启动器会自动找 Python（依次尝试 `python`、`python3`、`py -3`，并要求 3.9+），
然后在当前窗口里逐包执行。也可以在 `cmd` 里手动跑：

```bat
cd /d D:\path\to\skill-verify-kit
python verify_all.py
```

跑完窗口会停住并提示「请把验证报告发回」，不会一闪而过。

### 3. 把报告发回

报告就在 `skill-verify-kit\` 目录里：

- `验证报告-Windows-20261208-231500.md` —— 人读，发这个
- `验证报告-Windows-20261208-231500.json` —— 机读，可选一起发

耗时参考：除 `monster-complete-migration-v2` 要调 Unity（约 1 分钟，机器慢时更久），
其余包都是秒级；全套通常 1～3 分钟。

### 可选参数

```bat
python verify_all.py --root D:\somewhere\packages   :: 包不在同级时指定目录
python verify_all.py --only ue-toolkit              :: 只跑一个包（逗号分隔可跑多个）
python verify_all.py --timeout 120                  :: 单步超时秒数（覆盖默认值）
python verify_all.py --out-dir D:\reports           :: 报告写到别处
```

---

## 二、macOS：双击 `run.command`

- 双击 `run.command`；若提示「无法打开，因为无法验证开发者」，右键 → 打开，
  或在终端执行 `chmod +x run.command` 后再双击。
- 也可以 `python3 verify_all.py`。
- 窗口会保留到最后，按任意键关闭。

macOS 上已实跑通过（6/6），报告样例见本目录。

---

## 三、报告里有什么

1. **头部**：平台、Python 版本与解释器路径、扫描根目录、总耗时。
2. **环境探测**：Unity / Blender / Unreal Engine 是否找到、版本、路径、来源。
   - Unity 复用 `behavior-skill-v2/scripts/unity_env.py`（找不到该脚本就跳过）
   - Blender 复用 `natural-language-game-art-v2/scripts/blender_env.py`
   - UE 复用 `ue-toolkit/scripts/ue_env.py`
3. **逐包表格**：包 / 命令 / 结果 / 耗时。
4. **逐包详情**：退出码、耗时、结论，以及最后 20 行输出。
5. **失败附录**：失败包的**完整输出**（超长时保留最后 200 万字符并在文中注明）。
6. 同名 `.json`：同样的内容，机器可读；含每步退出码、耗时、输出尾部、失败完整输出。

结果只有以下几种：`✅ 通过`、`❌ 失败`、`⏱ 超时`、`⚠️ 无法执行`、`❌ 缺失`、`⏭ 跳过`。

### 六个包分别验什么

| 包 | 命令 | 验什么 | 通过标准 | 前置条件 |
|---|---|---|---|---|
| behavior-skill-v2 | `python scripts/run_tests.py` | 行为树运行时六套自测 | 113 条断言全过 | 找到 Unity 的 Mono（`mcs`/`mono`） |
| monster-complete-migration-v2 | `python scripts/verify_install.py` | 重复安装 / 回滚 / 三类依赖拒绝 | 88 条断言全过（默认用包内**合成工程**，报告会标注） | Unity Editor、已激活许可证；不需要现成工程 |
| plan-to-playable-whitebox-v2 | `python scripts/selftest.py` | 白盒接口对账脚本 | 8/8 用例 | 无 |
| natural-language-game-art-v2 | `python scripts/selftest.py` | 制作单校验器 | 6/6 用例 | 无（Blender 只用于环境探测） |
| ue-toolkit | `python scripts/ue_env.py` | UE / UnrealEditor-Cmd 探测 | 找到 UE；没装则记「跳过」 | 无 |
| experiment-env-isolation-skill | `python scripts/check_dist.py <分发包>` | 两个分发包的清单哈希 | 清单内文件全部一致（当前 34/34、38/38） | 两个分发包目录 |

---

## 四、常见问题

### 1. 没装 Python，或者提示「不是内部或外部命令」

装 **Python 3.9 或更高版本（64 位）**：<https://www.python.org/downloads/windows/>

安装第一页**务必勾选 `Add python.exe to PATH`**。装完关掉所有命令行窗口，重新双击
`run.bat`。验证：打开 `cmd` 执行 `python --version`，应显示 3.9 以上。

如果已经装了但没勾 PATH，可以先试 `py -3 verify_all.py`（`run.bat` 也会自动尝试）。
不要用 Microsoft Store 的「python」占位程序（会跳商店）；用 python.org 的安装包。

### 2. 路径有中文或空格会不会出问题

不会。脚本内部用绝对路径、`sys.executable` 和带引号的参数；启动器也先 `cd /d "%~dp0"`。
唯一要注意的是：**不要把工具或包放在压缩包里直接双击**，要先解压。

### 3. 双击 `run.bat` 一闪而过 / 双击 `run.command` 没反应

- Windows：在 `cmd` 里 `cd` 到工具目录后执行 `python verify_all.py`，这样能看到报错。
- macOS：在终端执行 `bash run.command`，或先 `chmod +x run.command`。

### 4. 提示「没有找到任何一个包目录」

六个包必须和 `skill-verify-kit` 在同一层，且目录名不能改。也可以显式指定：

```bat
python verify_all.py --root D:\path\to\packages
```

### 5. 某个包失败

报告第 4 节有该包的**完整输出**，先看最后几行。常见原因：

- **找不到 Unity**：`behavior-skill-v2`、`monster-complete-migration-v2` 依赖 Unity 自带的
  Mono 或 Editor。找不到时报告会记「⏭ 跳过（环境项：找不到 Unity 编辑器）」而不是失败；
  装好 Unity 或设置 `UNITY_EDITOR_PATH` 后重跑即可，见下一节。
- **Unity 许可证未激活**：`monster` 会用 Batchmode 构建播放器，首次需要登录激活。
- **monster 没有现成的 Unity 工程**：不用管。不设 `MIGRATE_SOURCE` / `MIGRATE_TARGET` 时，
  它会自动把包内 `fixtures/minimal-project/` + `fixtures/verify-harness/` 复制到临时目录，
  跑完同样的 88 条断言，报告里标注「使用内置合成工程（非真实项目）」。
  想跑真实工程时再设置两个环境变量（见下一节）；**没有任何工程也不会再记「跳过」**。
  如果显式指向的工程不存在或不在迁移后基线，会按真实失败处理。
- **目标目录只读 / 被占用**：关掉 Unity、杀毒软件后重跑。
- **分发包目录没拷**：这一项会显示「跳过」，拷上 `实验工具分发包*` 再跑即可。

**不要跳过失败项**：报告的价值就在于如实记录哪一步、哪一行出了问题。

### 6. 机器上没有 Unity / Blender / UE 怎么办

照跑。环境探测会写「未找到」，依赖该环境的包会记
「⏭ 跳过（环境项：…，不算失败）」，不计入失败数；报告里会写明缺的是哪一项。
这类项不是包坏了，装好对应工具或设置环境变量后重跑即可。

注意：跳过只针对**环境缺失**。真正的断言失败（输出里有 `FAIL` / `未通过` / `ERROR`）
仍会如实记为失败，不会被当成环境项掩盖。

### 7. 报告里中文乱码

启动器已 `chcp 65001`，报告文件本身是 UTF-8。若用记事本打开仍乱码，请用 VS Code、
Notepad++ 或浏览器打开；发回原文件即可，不要另存为 ANSI。

### 8. 会不会改坏包

本工具**只读**：不修改任何包的源码、清单或配置，只执行各包自己的入口脚本并在
`skill-verify-kit` 目录（或 `--out-dir`）写报告。需要注意：各包自己的自测脚本会按设计
写入它自己的 `evidence/` 日志或系统临时目录（例如 monster 会更新
`evidence/install_rollback.log`、白盒/美术自测用临时目录），这是包本身的行为。

### 9. 想单独重跑某个包 / 改超时

```bat
python verify_all.py --only monster-complete-migration-v2
python verify_all.py --only behavior-skill-v2,ue-toolkit
python verify_all.py --timeout 3600
```

---

## 五、Windows 上找不到 Unity 怎么办

`behavior-skill-v2` 和 `monster-complete-migration-v2` 需要 Unity 编辑器。新版探测会先读
Unity Hub 配置，再扫描所有盘符（C: 到 Z:）下这些位置，**不要求装在 `Program Files`**：

- `X:\Unity\Hub\Editor\<版本>\Editor\Unity.exe`
- `X:\<任意目录>\Unity\Hub\Editor\<版本>\Editor\Unity.exe`
- `X:\unity*\<版本>\Editor\Unity.exe`（例如 `D:\unity-\2022.3.27f1c1\Editor\Unity.exe`）
- `X:\<任意目录>\unity*\<版本>\Editor\Unity.exe`
- `%APPDATA%\UnityHub\editors-v2.json`、`secondaryInstallPath.json` 里记录的路径
- `%LOCALAPPDATA%\Programs\Unity\Hub\Editor`
- 注册表 `HKCU\Software\Unity Technologies\Installer`、
  `HKLM\SOFTWARE\Unity Technologies\Unity Editor *`（只读，失败不报错）

版本号不写死：探测到哪个版本就用哪个，多个版本时选版本号最高的。

### 先看探测结果

在 `behavior-skill-v2` 目录里执行：

```bat
python scripts\unity_env.py
```

找不到时它会列出**扫过哪些路径**，并提示下一步。如果 Unity 装在非标准位置
（比如 `D:\unity-\2022.3.27f1c1\Editor`），手动指一下即可。

### 手动指定（推荐，cmd 当前窗口）

```bat
set UNITY_EDITOR_PATH=D:\unity-\2022.3.27f1c1\Editor\Unity.exe
python scripts\unity_env.py
```

然后**在同一个窗口**回到 `skill-verify-kit` 目录重跑：

```bat
cd /d D:\path\to\skill-verify-kit
python verify_all.py
```

PowerShell 写法：

```powershell
$env:UNITY_EDITOR_PATH = "D:\unity-\2022.3.27f1c1\Editor\Unity.exe"
python scripts\unity_env.py
```

如果只想指定 Hub 的 Editor 根目录（其下是 `\<版本>\Editor\Unity.exe`）：

```bat
set UNITY_HUB_EDITORS=D:\Unity\Hub\Editor
```

### 永久生效

`set` / `$env:` 只对当前窗口有效。要让双击 `run.bat` 也能用，执行一次（然后**新开**窗口）：

```bat
setx UNITY_EDITOR_PATH "D:\unity-\2022.3.27f1c1\Editor\Unity.exe"
```

也可以在「系统属性 → 环境变量」里新增同名用户变量。设置后重新打开
`skill-verify-kit` 跑一遍，报告里的 `behavior-skill-v2` / `monster-complete-migration-v2`
就不再是「跳过（环境项）」。

> 路径里有空格时，`set` 写成 `set "UNITY_EDITOR_PATH=C:\Program Files\Unity\Hub\Editor\...\Unity.exe"`
> （引号包住整个 `变量=值`）。
>
> 如果 Unity 是 Hub 安装但仍探测不到，检查 `%APPDATA%\UnityHub\editors-v2.json`
> 是否存在、里面是否有该版本的 `location`。也可以直接把 `UNITY_EDITOR_PATH`
> 指到 `<版本>\Editor\Unity.exe`，这是最可靠的方式。

---

## 六、Windows 上还需要确认的点

跑之前/发回时，请顺带确认这几项（报告里也会体现）：

1. **Python**：3.9+ 64 位，`python --version` 可用（`run.bat` 会自检）。
2. **Unity**：是否装了 Unity（Hub 或自定义目录均可），许可证是否已激活。
   没装或没探测到时，`behavior` / `monster` 会记「跳过（环境项）」，不算失败。
3. **monster 不需要前置工程**：不设环境变量时，迁移包自带一个约 7KB 的
   **合成最小工程**（`fixtures/minimal-project/`，版本 2022.3.27f1c1）+ 验收骨架，
   自动复制到临时目录跑 88 条断言，报告里标注「使用内置合成工程（非真实项目）」。
   这验证的是安装器逻辑，不等于真实项目验收。
   只有想跑**真实工程**时才需要源/目标两个目录（都要含 `Assets/` 与 `ProjectSettings/`）：

   ```bat
   set MIGRATE_SOURCE=D:\path\to\source-unity-project
   set MIGRATE_TARGET=D:\path\to\target-unity-project
   python verify_all.py
   ```

   如果目标工程还没准备好，可以先重建一份（同样要先设好两个变量）：

   ```bat
   cd /d D:\path\to\monster-complete-migration-v2
   python scripts\bootstrap_target.py
   ```
4. **两个分发包**：若想验哈希清单，`实验工具分发包` 和 `实验工具分发包-macOS`
   要和工具在同一层。
5. **磁盘与权限**：monster 会构建播放器，至少留 2 GB 空间；不要放在 OneDrive
   按需同步的目录里。
6. **杀毒软件**：若 Unity/Mono 被拦截，把整个目录加白名单后重跑。

---

## 七、实现说明（给维护者）

- 单个包 → 一步；`experiment-env-isolation-skill` 会按发现的 `实验工具分发包*`
  目录拆成多步（每个分发包一步）。
- 子进程一律用 `sys.executable` 启动，不依赖 `python3` 命令是否存在。
- 输出逐行实时打印；每步保留最后 20 行进报告，失败时保留完整输出。
- 所有 Python 子进程统一 `PYTHONIOENCODING=utf-8` / `PYTHONUTF8=1`，`run_tests.py`
  读 C# 输出也固定 `encoding="utf-8"`，避免 Windows cp936 把 UTF-8 中文解成乱码。
- `run_tests.py` 的 `[PASS]` / `[FAIL]` 统计按行 `splitlines()` + `strip()` 匹配，
  兼容 Windows 的 `\r\n` 和子进程首行 BOM，不会每套少算一条。
- 超时会连同子进程树一起结束（POSIX 用进程组，Windows 用 `taskkill /T /F`）。
- 对 `behavior` 的 113、`monster` 的 88、白盒的 8、美术的 6 会做**数量下限校验**：
  脚本退出码为 0 但实际少跑用例时，也判失败，避免「少跑几条也算过」。
- 环境缺失的跳过判定：退出码非 0 且输出命中「找不到 Unity / 未找到 Unity /
  先运行 unity_env.py / 找不到 Blender / 未找到 UE」等关键词。只要输出里出现
  `FAIL`、`未通过` 或 `ERROR`，仍然按真实失败处理，不会被环境项掩盖。
- 迁移包的「没有目标工程」不再算环境跳过：不设 `MIGRATE_*` 时用内置合成工程实跑；
  显式设置后按真实工程跑，目标不存在就是失败。报告会把合成步骤标注为
  「使用内置合成工程（非真实项目）」。
- `tests/test_unity_env_windows.py` 是探测逻辑的单元测试：在 macOS/Linux 上构造
  `D:\unity-\2022.3.27f1c1\Editor\Unity.exe` 的等价假目录，验证任意盘符、任意
  目录名（含 `unity-`、大小写变体）、任意版本、Hub 配置都能被找到；不需要真 Unity。
  运行：`python3 tests/test_unity_env_windows.py`。
- 退出码：`0` = 全部通过（跳过项不算失败）；`1` = 有失败 / 超时 / 找不到包。

目录里的 `验证报告-macOS-*.md/.json` 是 macOS 实跑样例，可直接对照报告格式。
