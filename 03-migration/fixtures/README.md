# fixtures —— 内置合成工程（不是真实项目）

这里的文件只服务于 `scripts/verify_install.py` 的**内置合成工程模式**：
在没有可用 Unity 工程（比如刚装好 Unity、还没建过项目）的机器上，也能把
88 条安装/回滚/依赖拒绝断言完整跑一遍。

> **数据性质：合成。** 这里没有用户的真实模型、动画、场景或控制器。
> 用内置 fixture 跑出来的 88/88，只能证明安装器行为正确，
> **不能**当成"真实项目已完成迁移并验收"。

## 两个目录

| 目录 | 作用 | 会不会被 Unity 打开 |
|---|---|---|
| `minimal-project/` | 最小 Unity 工程：`ProjectVersion.txt`、`Packages/manifest.json`、Assets 目录、`Main.unity`、示例 `Actor.cs`。总大小约 7KB。 | 会（验收时单独跑 `-batchmode -quit`） |
| `verify-harness/` | 验收骨架：3 个 GameObject 的合成场景、空 AnimatorController、3 个占位 FBX、`E2EProbe.cs`、批量构建入口、`EditorBuildSettings.asset`。 | 不会单独打开；只叠加到临时目标工程里 |

## 最小工程

```
minimal-project/
├─ ProjectSettings/ProjectVersion.txt   m_EditorVersion: 2022.3.27f1c1
├─ Packages/manifest.json               只依赖 Unity 内置模块（不装 ugui）
└─ Assets/
   ├─ Scenes/Main.unity                 1 个 Actor 的合规场景（Unity 生成）
   └─ Scripts/Actor.cs                  示例 MonoBehaviour（合成工程样本）
```

## 验收骨架为什么存在

`verify_install.py` 的 88 条断言需要：

- 一个场景，里面恰好有 1 个 `BtUnityAgent` / `BtRunnerBehaviour` / `BtTestDummy` / `E2EProbe`；
- 场景登记进 Build Settings；
- 一个可批量构建播放器的 `BuildMultiSkill.Build` 入口；
- 4 个"资源存在性"依赖（控制器 + 3 个 FBX），预检只检查存在性，不解析内容。

所以骨架里的 FBX 是 **1KB 的合法 ASCII FBX 占位**，`Monster.controller` 是空
AnimatorController，场景没有美术。它们只保证：

1. Unity 能正常导入（实测无导入错误）；
2. 迁移包的 10 项依赖检查、30 个受管文件的安装/回滚/拒绝逻辑能完整跑；
3. 构建出的播放器里，真的会执行 `skill_a` 并打出 `dummy took 10`。

**不要**把这里的东西当成可用的游戏资源。

## 用法

不用手动复制，`verify_install.py` 会自己做：

```bash
python scripts/verify_install.py      # 不设 MIGRATE_* 就用内置合成工程
```

显式设置 `MIGRATE_SOURCE` / `MIGRATE_TARGET` 时走真实工程模式，不会用到这里。

## 实测记录

`minimal-project/` 被复制到临时目录后用 Unity 2022.3.62f3c1 打开（2026-12-09）：

```
$ Unity -batchmode -quit -nographics \
    -projectPath /tmp/fixture-open-test -logFile /tmp/fixture-open-test.log
UNITY_EXIT=0
$ grep -c "error CS" /tmp/fixture-open-test.log
0
```

`verify_install.py` 的合成模式（同一天）跑出 `PASS=88 FAIL=0`，报告开头为
`数据源：内置最小工程（合成，非真实项目）`。

> 以上只能证明"fixture 可被 Unity 打开、安装器断言全过"。
> 真实模型/场景/动画是否迁对，必须用真实工程模式另跑。
