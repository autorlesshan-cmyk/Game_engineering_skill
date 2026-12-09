# 变更记录

## 1.2.0 — 从 .uproject 反查引擎（Windows）

- `scripts/ue_env.py` 新增 `UE_PROJECT`：读 `.uproject` 的 `EngineAssociation`，按
  `HKLM\SOFTWARE\EpicGames\Unreal Engine\<关联值>\InstalledDirectory` 或
  `HKCU\SOFTWARE\Epic Games\Unreal Engine\Builds\{GUID}` 反查引擎，再拼
  `Engine\Binaries\Win64\UnrealEditor-Cmd.exe`。
- 探测顺序改为：`UE_ENGINE_ROOT` / `UE_ROOT`（兼容 `UE_BIN`）→ `UE_PROJECT` 反查 →
  常见安装目录 → Windows `where UnrealEditor-Cmd`。找不到时列出扫过的路径，
  并给出“设 `UE_ENGINE_ROOT`”和“设 `UE_PROJECT`”两种修法。
- 路径统一走 `pathlib`：支持含空格/中文、`D:/a/b` 与 `D:\a\b` 混用；工程版本号
  可用于在多个常见安装目录中挑同版本。
- `run_ue.py` 会把本次 `.uproject` 传给探测逻辑，一键流程无需额外设 `UE_PROJECT`。
- 新增 `tests/test_ue_project.py`（21 条，假 `.uproject` + 注入假注册表）。
- 新增 `docs/windows-engine.md`；README 增加“Windows 上如何指定引擎/工程”。
- macOS 行为保持不变（`/Users/Shared/Epic Games/UE_5.8` 回归通过）。

## 1.1.0 — Windows / macOS 双平台

- 新增 `scripts/ue_env.py`：纯标准库探测 UE 根目录与 `UnrealEditor-Cmd`
  （`UE_ROOT` → macOS `/Users/Shared/Epic Games/UE_5.8` → Windows
  `C:\Program Files\Epic Games\UE_5.8`；兼容 `UE_BIN`），支持 `--json` / `--editor` /
  `--root` / `--version`，找不到时退出码 1 并打印手动指定方法。
- `run_ue.sh` 改写为跨平台的 `run_ue.py`；`.sh` 保留为 macOS/Linux 包装，
  新增 `run_ue.bat` 给 Windows。
- `README.md` 与 `docs/ue-cpp.md` 的引擎路径改为探测命令，不再写死
  `/Users/Shared/Epic Games/UE_5.8`。

## 1.0.0 — 阶段性冻结

- 用 UE 5.8 Python 编辑器脚本把 JSON 行为树变成 UE 资产：生成、结构校验、依赖报告；
- C++ 自定义任务工程骨架与 headless 运行期验证；
- 已知边界：战斗节点需 Blueprint、未打包运行、Parallel 未单独实测。
