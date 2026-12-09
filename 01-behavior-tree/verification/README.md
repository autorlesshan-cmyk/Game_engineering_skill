# Unity 验证脚手架（可选，不属于运行时）

这里放的是 2026-12-07 这次"多怪同屏 30s + animEnd 动画覆盖 + 打包后 Resources 加载"用到的真实播放器验证脚本。
它们依赖本机 `/tmp/archer-unity` 工程与 Unity 2022.3，**不参与 `runtime/` 的零依赖自测**，
也不应整体复制进玩家运行时代码。

## 文件

| 文件 | 用途 | 复制到 archer-unity 的位置 |
|---|---|---|
| `Editor/BuildSwarm.cs` | 生成 `Swarm.unity`（8 怪）与 `AnimEnd.unity`（单怪），并构建 macOS 播放器 | `Assets/Editor/` |
| `Editor/BuildPackaged.cs` | 生成 `PackagedResources.unity`（8 怪 + 1 目标，树/技能只配 Resources 路径），并构建播放器 | `Assets/Editor/` |
| `Runtime/SwarmProbe.cs` | 每秒帧统计、施放/命中汇总、NaN/堆叠/异常检查 | `Assets/Scripts/Verification/` |
| `Runtime/AnimEndProbe.cs` | 每秒动画状态 + animEnd 切回探针 | `Assets/Scripts/Verification/` |

## 复现（macOS 播放器路径示例；Windows 把 `.app/Contents/MacOS/...` 换成对应的 `.exe`）

```bash
# Unity 路径不写死：探测本机安装（Windows / macOS 通用）
UNITY="$(python3 scripts/unity_env.py --editor)"   # Windows: $Unity = python scripts\unity_env.py --editor

# 1) 同步本包运行时 + 验证脚本到 archer-unity
cp runtime/*.cs /tmp/archer-unity/Assets/Scripts/Runtime/
cp unity/*.cs   /tmp/archer-unity/Assets/Scripts/Runtime/
mkdir -p /tmp/archer-unity/Assets/Scripts/Verification
cp verification/Runtime/*.cs /tmp/archer-unity/Assets/Scripts/Verification/
cp verification/Editor/*.cs  /tmp/archer-unity/Assets/Editor/
mkdir -p /tmp/archer-unity/Assets/Resources/Trees /tmp/archer-unity/Assets/Resources/Skills
cp trees/swarm_ring.json /tmp/archer-unity/Assets/Resources/Trees/
cp skills/skill_a.json skills/skill_b.json /tmp/archer-unity/Assets/Resources/Skills/

# 2) 单怪 animEnd E2E（skill_a.animEnd=0.4）
"$UNITY" -batchmode -nographics -projectPath /tmp/archer-unity -executeMethod BuildAnimEnd.Build -logFile /tmp/build-animend.log
/tmp/archer-animend.app/Contents/MacOS/archer-unity -batchmode -nographics -logFile /tmp/animend.log

# 3) 8 怪同屏 30s
"$UNITY" -batchmode -nographics -projectPath /tmp/archer-unity -executeMethod BuildSwarm.Build -logFile /tmp/build-swarm.log
/tmp/archer-swarm.app/Contents/MacOS/archer-unity -batchmode -nographics -logFile /tmp/swarm.log

# 4) 打包后只从 Resources 路径加载（8 怪 + 1 目标，30s）
"$UNITY" -batchmode -nographics -projectPath /tmp/archer-unity -executeMethod BuildPackaged.Build -logFile /tmp/build-packaged.log
mkdir -p /tmp/archer-packaged-run
cp -R /tmp/archer-packaged-build/archer-packaged.app /tmp/archer-packaged-run/
cd /tmp/archer-packaged-run   # 工程外，避免任何 Assets/ 读取
./archer-packaged.app/Contents/MacOS/archer-unity -batchmode -nographics -logFile /tmp/archer-packaged-run/player.log
```

## 判据

- `animEnd`：`[BT] animEnd defer ... animNorm=0.282` 后，`[BT] animEnd switch ... animNorm` 必须在
  `animEnd`（0.400）±0.05 内；单怪实测 0.395，8 怪实测 0.400。
- 多怪：`[SWARM] SUMMARY` 中 `exceptions=0 errors=0 nanFrames=0 stackFrames=0`；
  `casts` / `hits` 按累计值读，最后一秒内刚开始的施放可能还没到 1.05s 判定帧。
- 打包后 Resources 加载：每只怪各出现一次 `[BT] tree loaded from Resources: Trees/swarm_ring`
  与 `[BT] skills loaded from Resources: 2`；`[SWARM] SUMMARY` 中 `casts>0 hits>0`、
  `exceptions=0 errors=0 nanFrames=0`，日志中无 `tree/skill resource not found`。
- 场景未烘焙 NavMesh 时，8 条 `Failed to create agent...` 是引擎提示；`BtUnityAgent`
  会回退到 transform 直线移动，不影响本次验证。

## 证据

包内 `evidence/unity_animend.log`、`evidence/unity_swarm.log` 与 `evidence/unity_packaged.log`
是对应播放器日志的原始摘录（只过滤引擎启动、Shader、内存行）。
