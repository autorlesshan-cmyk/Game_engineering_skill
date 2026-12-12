# ue-whitebox-skill · UE 关卡白盒

把建筑平面图纸变成**可走的 UE 关卡白模**，并**用同一份冻结接口清单双向实测、引擎无关对账**证明它和图一致。
与 Unity 孪生包 [`plan-to-playable-whitebox`](../plan-to-playable-whitebox-v2/)（skills.tsv #04）共用同一张图纸的坐标数据、
同一份 `plan.json`、同一个 `check_interfaces.py`；本包在 UE 5.8 上完整走通（幸福里 5-2002 五层：15 房间、70+ 墙块、22 接口）。

方法见 [SKILL.md](SKILL.md)，对照案例见 [references/case-same-plan.md](references/case-same-plan.md)。

## 结果速览（本轮实测）

| 验收项 | 要求 | 实测 |
|---|---|---|
| 编译 | 0 error | **0 error（UETasksEditor Mac Development）** |
| 墙体数 | ≥ 60 | **72**（31 段墙展开：6 玻璃 + 15 过梁 + 6 窗下墙；关卡另有 5 楼板，共 77 个 StaticMeshActor） |
| 22 接口双向实测 + 对账 | exit 0 | **exit 0**；16 pass / 6 block，与 Unity measured.json **22/22 一致** |
| 走访 | ≥ 10 房间、无卡死 | **15/15 房间、0 卡死**（误差 0.097–0.119m；153.42s / 175.58m，Unity 为 152.02s / 175.43m） |
| verify 脚本 | 全 PASS | **全 PASS**，`evidence/verify_ue_whitebox.log` |
| 两引擎对照表 | 不一致项如实列出 | 判定层无不一致；毫米级差异 5 项已解释（见案例 §5） |

**Geometry Script 探测结论**：UE 5.8（5.8.4-58902052）启用 `GeometryScripting` 插件后模块能加载，
但 Python `unreal` 模块**不暴露** `GeometryScriptLibrary`（探测原始结果在 `evidence/geometry_script_probe_*.json`），
故按预案用"编辑器放置 StaticMeshActor 立方体"建墙（`build_method=cubes`），与 Unity 用 Primitive 同构。

## 复现

前置：UE 5.8（`/Users/Shared/Epic Games/UE_5.8`）、工程 `~/Documents/ue-cpp`（模块 `UETasks` 含
`WbProbeRunner`/`WbWalkerPawn`，PythonScriptPlugin 已启用）、Unity 孪生包在默认路径。

```bash
cd ~/Desktop/ue-whitebox-skill
UE="/Users/Shared/Epic Games/UE_5.8/Engine/Binaries/Mac/UnrealEditor-Cmd"
PJ=~/Documents/ue-cpp/UETasks.uproject

# 0) 编译（C++ probe：双向 capsule 扫掠 + 落脚面 + 固定步长走访）
"/Users/Shared/Epic Games/UE_5.8/Engine/Build/BatchFiles/Mac/Build.sh" \
    UETasksEditor Mac Development -project="$PJ" -NoUBA

# 1) 建墙（编辑器 Python：读 Unity spec.py 的毫米坐标 → /Game/Maps/Wb5F，72 墙块 + 5 楼板）
WB_UE_OUT="$PWD" "$UE" "$PJ" /Game/Maps/TestMap -unattended -nosplash -nullrhi -stdout \
    -ExecCmds="py $PWD/scripts/build_floor.py,quit"      # 注意：ExecCmds 用逗号分隔

# 2) 实测 + 走访（-game 模式，C++ probe 写 measured.json + evidence/）
WB_UE_OUT="$PWD" WB_UE_PLAN="$PWD/plan.json" "$UE" "$PJ" /Game/Maps/Wb5F \
    -game -nullrhi -unattended -nosplash -stdout -wbprobe
#    引擎日志：~/Library/Logs/UETasks/UETasks.log

# 3) 对账（同一份脚本、同一份清单）
python3 scripts/check_interfaces.py plan.json measured.json     # 期望 exit 0

# 4) 一键验收
python3 scripts/verify_ue_whitebox.py                           # 全 PASS，写 evidence/verify_ue_whitebox.log
```

## 目录

```
SKILL.md                     UE 版白盒方法：标定→接口冻结→建墙→双向实测→对账
plan.json                    冻结的 22 接口清单（与 Unity 包逐字节一致，sha256 19a44c48…）
measured.json                UE 实测结果（与 Unity 同 schema）
scripts/
  check_interfaces.py        引擎无关对账脚本（从 Unity 包复用，逐字节一致）
  build_floor.py             UE Python：spec.py 墙坐标 → /Game/Maps/Wb5F（立方体放置；GeometryScript 可用时自动切换）
  measure_interfaces.py      驱动：启动 UE 实测 → 等待退出 → 对账透传退出码
  verify_ue_whitebox.py      一键验收（结构/清单一致性/实测/对账/走访/编译/git/skills.tsv）
references/
  case-same-plan.md          同一张图纸、两个引擎的对照案例（22 接口对照表 + 不一致项解释）
evidence/                    全部实测证据（见案例 §7）
README.md / CHANGELOG.md / LICENSE(MIT) / LICENSE-docs(CC BY 4.0)
```

## 单位与坐标约定

- 图纸毫米 → UE 厘米：`X_UE = X_mm / 10`，`Y_UE = Z_mm / 10`，`Z_UE = 标高_mm / 10`；UE 默认 1uu=1cm。
- 探测参数与 Unity 完全一致：胶囊 r=0.30m、半高 0.30m、中心高 0.90m、起止=墙中心线 ±0.65m；
  落脚面 = 接口中心自 2m 高向下打 4m 有命中。
- 角色走访：胶囊 r=0.30 h=1.80（UE 无 skin 概念），固定步长 0.02s、速度 1.2m/s、
  到达容差 0.12m、房间容差 1.0m，全程无传送。

## 未验证项（如实）

- **目视**：全部在 `-nullrhi` 无渲染下完成，未做编辑器内的目视走查与截图。
- **GeometryScript 建墙路径**：Python 不暴露库类，未能在 5.8 上验证；C++/蓝图侧的 Geometry Script 未涉及。
- **多层/楼梯**：本案例单层无楼梯；SKILL.md 的楼梯规则沿用 Unity 包口径，未在 UE 实测。
- **打包（cook）运行**：只验证了 `UnrealEditor-Cmd -game` 路径，未做 Shipping 打包验证。
- **Windows**：脚本与命令按 macOS 给出（Windows 把可执行文件换成对应 .exe 即可），未实测。

## 许可

代码/脚本：MIT（见 LICENSE）。文档：CC BY 4.0（见 LICENSE-docs）。
