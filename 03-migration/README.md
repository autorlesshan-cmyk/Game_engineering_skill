# monster-complete-migration

A method for delivering a monster from one project to another **so it still runs**.

把一个实体从 A 工程交到 B 工程、并保证它**还能跑**的方法。

---

## 它解决的问题

大家以为迁移 = 打包 + 导入。真正会踩的是：

```
资源全在，怪不动      —— 引用断了，或目标缺运行代码
类型都在，同步不通    —— 布局变了，或处理器没注册
配置改了，数值没变    —— 磁盘更新了，进程没重载
包内文件全，音效不响  —— 同名副本能播，掩盖了引用错误
```

这个 skill 把"靠试错"变成"按顺序查 + 分层验收"。

## 核心内容

| 内容 | 说明 |
|---|---|
| **四个基线** | 源工程 / 源归档包 / 目标磁盘 / **运行进程**，经常不是一回事 |
| **五种依赖状态** | 随包 / 已有兼容 / 需适配 / 缺失 / 未确认 |
| **阻断顺序** | 类型与注册 → 配置与实体 → 行为与同步 → 资源引用 → 观感 |
| **七层验收闸门** | 源端闭合 / 包端复核 / 目标兼容 / 导入加载 / 完整行为 / 生命周期 / 独立交付 |
| **六段输出** | 结论 / 版本证据 / 阻断列表 / 修改回滚 / 七层结果 / 交付清单 |

## 用法

1. 读 `SKILL.md` 的第 0 节：**默认是核查模式**（只读），只有明确要求才进入交付模式；
2. 用 `assets/migration-manifest.example.json` 建清单；
3. 用 `scripts/lint_manifest.py` 校验清单（字段完整性、状态合法性、七层是否填）；
4. 交付时用 `assets/delivery-report.md` 模板。

```bash
python3 scripts/lint_manifest.py assets/migration-manifest.example.json   # Windows 用 python
python3 scripts/run_evals.py --report

# 重复安装 / 回滚 / 依赖分类拒绝的 88 条断言实测（默认用内置合成工程）
python3 scripts/verify_install.py             # macOS / Linux
python  scripts\verify_install.py            # Windows
```

`scripts/verify_install.py` 用 `scripts/unity_env.py` 探测 Unity（`UNITY_EDITOR_PATH` /
`UNITY_HUB_EDITORS` → 平台常见安装位置），不再写死 macOS 路径；`verify_install.sh` /
`verify_install.bat` 只是分别给 macOS/Linux 与 Windows 的包装。

### 两种数据源（报告开头会标注）

**默认：内置合成工程。** 不设 `MIGRATE_SOURCE` / `MIGRATE_TARGET` 时，脚本把
`fixtures/minimal-project/`（最小 Unity 工程，Unity 2022.3 可直接打开）复制到临时目录
当源和目标，再叠加 `fixtures/verify-harness/` 的合成验收场景/构建入口，安装迁移包后
跑完 88 条断言。报告开头会写：

```
数据源：内置最小工程（合成，非真实项目）
```

这 88 条验证的是**安装器 / 回滚 / 依赖拒绝逻辑**在合成工程上可复现，**不是**真实项目的
迁移验收；合成模式不会覆盖 `evidence/` 下真实工程跑出来的证据日志。

**真实工程。** 显式设置环境变量（都要含 `Assets/` 与 `ProjectSettings/`），断言就落在
真实工程上，报告标注「真实工程」：

```bat
set MIGRATE_SOURCE=D:\path\to\source-unity-project
set MIGRATE_TARGET=D:\path\to\target-unity-project
python scripts\verify_install.py
```

真实工程模式保持原行为：目标不存在、或目标不在迁移后基线（`skill_a` 伤害 10）时
FATAL 退出 1，需要先跑 `python3 scripts/bootstrap_target.py` 重建目标。

## 验证状态（如实标注）

| 项 | 状态 |
|---|---|
| 方法完整性（四基线/五状态/七层/六段） | ✅ 已保留 |
| 案例库 | ✅ 6 条脱敏案例（`references/lessons.md`） |
| manifest 模板可解析 | ✅ `lint_manifest.py` 通过 |
| 行为评测 | ✅ 7/7（`evals/results.json`） |
| 真实目标工程实跑 | ✅ **A→B 迁移**：缺技能 JSON 时复现"不攻击"，补齐后完整技能循环跑通（`references/case-real-migration.md`） |
| 重复安装与回滚 | ✅ 真实工程（`/tmp/migrate-b`）上前三次实验全过：装两次 written=0、无重复资产/组件；回滚后哈希与播放器伤害（99→10）都回到安装前；缺技能 JSON / 场景 / 同名副本均被预检拒绝（`references/case-real-migration.md`） |
| 依赖分类检测 | ✅ **新增 25 条，合计 88 条断言全过**（真实工程）：payload / assembly / asset 三类缺依赖都在写入前拒绝（退出码 3、不建备份、目标零改动）；实战造了缺脚本类型（`BtUnityAgent`、`BtRunnerBehaviour`）与缺资源（控制器、模型/材质载体）各一次（`evidence/install_depclasses.log`） |
| 内置合成工程 88 条 | ✅ **88/88，合成，非真实项目**：`fixtures/minimal-project/` + `fixtures/verify-harness/` 在临时目录跑完同一套断言，报告标注「内置最小工程（合成，非真实项目）」；不写入真实工程证据日志 |

**没有任何一条声称"已在真实项目完成迁移"。** 这份 skill 交付的是方法与检查顺序，证据等级见 `evals/results.json`。

## 目录

```
SKILL.md                 入口：模式门禁、四基线、依赖清单、阻断顺序、七层闸门、输出
references/lessons.md    6 条脱敏案例（现象/两种原因/区分实验/结论）
assets/                  manifest 模板、交付报告模板
scripts/                 lint_manifest、评测台账、安装器、跨平台探测、重复安装/回滚/依赖分类实测
install/                 manifest（30 文件 + 10 依赖 + 8 类型 + 4 资源）与 payload
fixtures/                内置合成工程（minimal-project + verify-harness）+ 说明；非真实项目
evidence/                实测日志（迁移、重复安装/回滚、依赖分类）
evals/                   7 条行为评测
```

## 许可

- 文档：CC BY 4.0（`LICENSE-docs`）
- 脚本：MIT（`LICENSE`）
