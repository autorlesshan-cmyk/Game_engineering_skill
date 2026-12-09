# UE 工具链验证记录

> **冻结说明**：本记录是"只有合成资源经验"时的结论。
> 真实动画跑通后需要复核：`HitBox` 是否该改成带持续时间的窗口、是否需要独立前摇任务、
> 受击打断如何实现。API 事实与编译配置不受影响。


环境：UE 5.8.4，无 Xcode，headless `-run=pythonscript`。

## 已验证

| 项 | 结果 |
|---|---|
| headless 跑 Python | ✅ 0 error |
| JSON → BT 资产 | ✅ 创建/复用成功 |
| 树结构回读 | ✅ `Selector → [Sequence → [Wait, Wait], Wait]` |
| 黑板键自动创建 | ✅ `TargetActor`(Object)、`ThreatValue`(Float) 写入并持久化 |
| 结构校验 | ✅ **7/7**（资产存在 / BT_ 前缀 / 黑板已引用 / 黑板键完整 / 结构一致 / 黑板资产存在 / 无重定向器） |
| 依赖报告 | ✅ 2 项依赖（BB + AIModule），`independent: true` |

## 运行期（新增，已通过）

用 `ARuntimeTestRunner` 放进关卡，运行时自动搭建：目标 Dummy + AIController + Pawn + `RunBehaviorTree`。

```
[TEST] runner begin
[TEST] RunBehaviorTree=1
[BT] HitBox hits=3 dmg=25.0
[TEST] dummy hit dmg=25.0 hp=-150.0 hits=10
...
[TEST] RESULT hits=13 hp=-225.0
```

**树真的 tick 了，C++ 任务真的打出了判定并造成伤害。**

修复两个实战 bug 后（Actor 去重、目标类过滤），`hits=1`、伤害账目一致：13×25=325，100-325=-225。
证据：`evidence/ue_runtime.log`。
注意：日志写在 `~/Library/Logs/UETasks/UETasks.log`，不在项目目录。

## 引擎探测回归（2026-12-09）

新增 `UE_PROJECT` 反查后，在 macOS 上做的回归与单元测试：

| 项 | 命令 | 结果 |
|---|---|---|
| macOS 原行为 | `python3 scripts/ue_env.py` | ✅ 仍找到 `/Users/Shared/Epic Games/UE_5.8`（来源 `common`） |
| 假工程反查 | `UE_PROJECT="/tmp/ue 反查/我的 项目/我的项目.uproject" python3 scripts/ue_env.py` | ✅ 读到 `EngineAssociation=5.8`，回退常见目录命中 UE 5.8 |
| 单元测试 | `python3 tests/test_ue_project.py` | ✅ **21/21** |
| Windows 反查 | 注入假注册表 + `platform_id="win32"` | ✅ `5.5` / `{GUID}` 两种关联都推出 `Engine\Binaries\Win64\UnrealEditor-Cmd.exe` |

单元测试覆盖：中文 + 空格路径、正反斜杠混用、`{GUID}` 源码构建、
`InstalledDirectory` → 编辑器路径、`UE_PROJECT` 完整链路、macOS 常见目录回退、
环境变量优先级、失败时列出扫过路径。

> macOS 没有注册表，所以“反查注册表”分支在 macOS 上只能由单元测试用注入的 dict 覆盖；
> CLI 在 macOS 上会记录“当前平台没有注册表”，再走常见目录分支。

## 未验证 / 限制

| 项 | 原因 |
|---|---|
| 战斗节点 | 需 Blueprint 任务，未实测 |
| 打包后运行 | 只在 `-game` 未打包环境跑过 |
| `Parallel` | 已映射未单独实测 |

## 证据文件

`evidence/bt_build_report.json`、`evidence/bt_validate_report.json`、`evidence/deps_report.json`
