# Windows 上如何指定引擎/工程

`scripts/ue_env.py` 在 Windows 上不再要求手抄引擎安装路径：只要给一个 `.uproject`，
它会读工程里的 `EngineAssociation`，再去注册表反查 Epic Games Launcher 记录的真实安装目录。

macOS / Linux 的行为保持原样：仍然优先环境变量，然后扫常见安装位置；macOS 没有注册表，
`UE_PROJECT` 会退回“常见目录 + 版本号匹配”。

## 1. 最省事的用法：只给工程

```bat
rem cmd.exe
set UE_PROJECT=D:\unreal engine\project\我的项目\我的项目.uproject
python scripts\ue_env.py
```

```powershell
# PowerShell
$env:UE_PROJECT = "D:\unreal engine\project\我的项目\我的项目.uproject"
python scripts\ue_env.py
```

`UE_PROJECT` 只认 `.uproject` 文件路径，可以含空格、中文；`D:/a/b` 和 `D:\a\b` 可以混用
（内部统一用 `pathlib` 的 Windows 路径语义处理，不做字符串拼接）。

成功时会多打印一行工程关联：

```
平台:            Windows (win32)
UE 根目录:       C:\Program Files\Epic Games\UE_5.5
版本:            5.5
UnrealEditor-Cmd: C:\Program Files\Epic Games\UE_5.5\Engine\Binaries\Win64\UnrealEditor-Cmd.exe
来源:            project:registry:HKLM
工程:            D:\unreal engine\project\我的项目\我的项目.uproject (EngineAssociation=5.5)
```

## 2. 直接指定引擎根

知道装在哪，或工程没有 `EngineAssociation` 时：

```bat
set UE_ENGINE_ROOT=C:\Program Files\Epic Games\UE_5.5
python scripts\ue_env.py
```

`UE_ROOT` 是等价旧变量，`UE_BIN` 仍可直接指向 `UnrealEditor-Cmd.exe`。
`UE_ENGINE_ROOT` 可指向 UE 安装根，也可指向其下的 `Engine` 目录。

## 3. 探测顺序

`find_ue()` 严格按下面顺序，先命中先返回：

1. `UE_ENGINE_ROOT` / `UE_ROOT`（兼容旧 `UE_BIN`）
2. `UE_PROJECT`：读 `EngineAssociation`，查注册表
3. 常见安装目录：`C:\Program Files\Epic Games\UE_*`（也看 `ProgramFiles` 等环境变量）
4. `where UnrealEditor-Cmd`

常见目录里有多个 `UE_*` 时：工程给了版本号就优先同版本，否则选版本号最高的。
环境变量给了但路径无效不会直接放弃，而是记一条提示继续往下找；最终失败时会把提示
和扫过的路径一起列出来。

## 4. 注册表映射

| `EngineAssociation` | 注册表位置 | 读取的值 |
|---|---|---|
| `5.5`、`4.27` 等版本号 | `HKLM\SOFTWARE\EpicGames\Unreal Engine\<关联值>` | `InstalledDirectory` |
| `{GUID}`（源码构建） | `HKCU\SOFTWARE\Epic Games\Unreal Engine\Builds` | 值名 `{GUID}`，数据为构建根目录 |

拿到根目录后统一拼：

```
<InstalledDirectory>\Engine\Binaries\Win64\UnrealEditor-Cmd.exe
```

HKCU 的 `Epic Games` 带空格（Launcher 的实际写法）；无空格的 `EpicGames` 也兼容。
GUID 匹配忽略大小写与最外层花括号。

源码构建的根目录就是 `UnrealEngine` 仓库根（例如 `D:\Source\UnrealEngine`），
同样拼 `Engine\Binaries\Win64\UnrealEditor-Cmd.exe`。

读取 HKLM 时使用 64 位注册表视图（`KEY_WOW64_64KEY`），同时兼容 `EpicGames` /
`Epic Games` 与 `WOW6432Node` 写法。

## 5. 一键流程不用单独设 UE_PROJECT

`run_ue.py` 的第一个参数就是 `.uproject`，它会把该工程传给 `find_ue(project_path=...)`：

```bat
python run_ue.py "D:\unreal engine\project\我的项目\我的项目.uproject" trees\monster_melee.json /Game/AI
```

等价于先 `set UE_PROJECT=...` 再跑 `ue_env.py`。如果同时设置了 `UE_ENGINE_ROOT`，
显式引擎根优先于工程反查。

## 6. 找不到时怎么排错

工具会输出类似：

```
没有找到可用的 UnrealEditor-Cmd。

说明：
  - UE_PROJECT 指向的 .uproject 不存在：...
已扫过的路径（3 个）：
  - D:\unreal engine\project\我的项目\我的项目.uproject
  - C:\Program Files\Epic Games
  - ...

如何手动指定（Windows，任选一种）：
  1) 指定引擎根：
     set UE_ENGINE_ROOT=C:\Program Files\Epic Games\UE_5.5
  2) 指定工程（自动从注册表反查，推荐）：
     set UE_PROJECT=D:\unreal engine\project\我的项目\我的项目.uproject
```

按提示二选一即可。其他常见原因：

| 现象 | 原因 / 处理 |
|---|---|
| `注册表里没有 EngineAssociation=5.5 的记录` | Launcher 没装该版本，或工程来自别的机器；改设 `UE_ENGINE_ROOT` |
| `注册表指向的引擎不存在` | 引擎被移动/卸载，但注册表残留；重装或用 `UE_ENGINE_ROOT` 指到新位置 |
| `缺少 EngineAssociation` | 工程是复制来的、没关联引擎；设 `UE_ENGINE_ROOT` 或先用 Launcher 关联 |
| 源码构建找不到 | 确认 `HKCU\...\Builds` 里有 GUID；或直接 `set UE_ENGINE_ROOT=D:\Source\UnrealEngine` |
| `where` 找不到 | `UnrealEditor-Cmd.exe` 不在 PATH 是正常的，注册表/常见目录才是主路径 |

查看机器可读结果（含 `scanned` / `notes` / `project`）：

```bat
python scripts\ue_env.py --json
```

退出码：`0` 找到；`1` 没找到或参数错误。

## 7. 验证

```bat
rem 单元测试：假 .uproject + 注入假注册表，不依赖真实 UE
python -m unittest discover -s tests -v

rem 实际探测
python scripts\ue_env.py
python scripts\ue_env.py --json
```

单元测试覆盖：中文 + 空格路径、正反斜杠混用、`{GUID}` 源码构建、
`InstalledDirectory` 到 `UnrealEditor-Cmd.exe` 的推导、`UE_PROJECT` 完整链路、
macOS 常见目录回退与版本匹配。
