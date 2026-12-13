# ue-whitebox-skill · UE 关卡白盒

把建筑平面图纸变成**可走的 UE 关卡白模**，并**用同一份冻结接口清单双向实测、引擎无关对账**证明它和图一致。
与 Unity 孪生包 [`plan-to-playable-whitebox`](../plan-to-playable-whitebox-v2/)（skills.tsv #04）共用同一张图纸的坐标数据、
同一份 `plan.json`、同一个 `check_interfaces.py`；本包在 UE 5.8 上完整走通两个案例：

- **单层**幸福里 5-2002（`/Game/Maps/Wb5F`）：15 房间、72 墙块、22 接口；
- **两层** Schmidt-Lademann 住宅 1958（`/Game/Maps/WbMulti2F`，v1.1.0）：2 层 15 空间、161 盒体、34 接口、
  楼梯 CharacterMovement 上下行、134 站连续走访。

方法见 [SKILL.md](SKILL.md)，对照案例见 [references/case-same-plan.md](references/case-same-plan.md)。

## 结果速览（本轮实测）

### 单层案例（幸福里 5-2002，v1.0.0）

| 验收项 | 要求 | 实测 |
|---|---|---|
| 编译 | 0 error | **0 error（UETasksEditor Mac Development）** |
| 墙体数 | ≥ 60 | **72**（31 段墙展开：6 玻璃 + 15 过梁 + 6 窗下墙；关卡另有 5 楼板，共 77 个 StaticMeshActor） |
| 22 接口双向实测 + 对账 | exit 0 | **exit 0**；16 pass / 6 block，与 Unity measured.json **22/22 一致** |
| 走访 | ≥ 10 房间、无卡死 | **15/15 房间、0 卡死**（误差 0.097–0.119m；153.42s / 175.58m，Unity 为 152.02s / 175.43m） |
| verify 脚本 | 全 PASS | **全 PASS**，`evidence/verify_ue_whitebox.log` |
| 两引擎对照表 | 不一致项如实列出 | 判定层无不一致；毫米级差异 5 项已解释（见案例 §5） |

### 两层案例（Schmidt-Lademann 住宅 1958，v1.1.0）

| 验收项 | 要求 | 实测 |
|---|---|---|
| 建关 | 2 层、楼板留梯井、楼梯可见踏步 + 斜坡代理 | **2 层 / 161 盒体 / 150 碰撞**；2F 主楼板按梯井差集拆 4 块；**12 级可见踏步（无碰撞）+ 1 条 0.96m 宽 46.97° 斜坡碰撞代理**；`build_method=cubes` |
| 逐层实测 | 18 pass / 15 block / 楼梯单独计 | **1F 19 + 2F 15 = 34 接口**：扫掠 18 pass / 15 block，楼梯 1 条由实走计入；与 Unity **逐条一致** |
| 实墙自检 | ≥12/12 block | **12/12 block**（两层各 6 道） |
| 楼梯上下行 | 真走、脚底轨迹、参数坑如实记录 | 默认 44° **FAIL**（坡角 46.97° 判不可走）→ 调 `WalkableFloorAngle=50°` + `bUseFlatBaseForFloorChecks=true` 后**上行 PASS 2.56s / 2.98m、下行 PASS 2.54s / 2.99m**（Unity 2.31s/2.76m、2.33s/2.75m）；脚底轨迹全程采样 |
| 两层走访 | 15/15 空间、0 卡死、不传送 | **15/15 空间、28/28 房间站、0 卡死、0 微调**；CharacterMovement 实走 134 站，124.12s / 144.36m / 1437 轨迹点；楼梯上行 2.30s/2.76m、下行 2.29s/2.76m+落平 |
| 对账 | 同一份 check_interfaces.py 支持多层、exit 0 | **exit 0**（`examples/schmidt-2f/plan.json` 与 Unity 逐字节一致） |
| verify 脚本 | 全 PASS | **全 PASS**，`evidence/verify_ue_whitebox.log` |

**Geometry Script 探测结论**：UE 5.8（5.8.4-58902052）启用 `GeometryScripting` 插件后模块能加载，
但 Python `unreal` 模块**不暴露** `GeometryScriptLibrary`（探测原始结果在 `evidence/geometry_script_probe_*.json`），
故按预案用"编辑器放置 StaticMeshActor 立方体"建墙（`build_method=cubes`），与 Unity 用 Primitive 同构。

## 复现

前置：UE 5.8（`/Users/Shared/Epic Games/UE_5.8`）、工程 `~/Documents/ue-cpp`（模块 `UETasks` 含
`WbProbeRunner`/`WbWalkerPawn`，PythonScriptPlugin 已启用）、Unity 孪生包在默认路径。

```bash
cd ~/Desktop/游戏技能集/01-代码/ue-whitebox-skill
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

两层案例（v1.1.0，独立关卡 `/Game/Maps/WbMulti2F`，素材只读复用 Unity 包 `examples/schmidt-2f/`）：

```bash
# 建两层关卡（可重复执行：已存在则删资产重建；含踏步关碰撞自检）
WB_UE_OUT="$PWD/examples/schmidt-2f" "$UE" "$PJ" /Game/Maps/TestMap -unattended -nosplash -nullrhi -stdout \
    -ExecCmds="py $PWD/scripts/build_multifloor.py,quit"

# 34 接口逐层实测 + 楼梯 CharacterMovement 上下行 + 两层 CharacterMovement 走访 + 对账
python3 scripts/measure_multifloor.py        # 启动 UE -wbmprobe；末尾自动跑 check_interfaces.py
```

两层输出全部在 `examples/schmidt-2f/`（plan.json / measured.json / evidence/ / ue_multifloor_meta.json），
与 Unity 孪生包的 `examples/schmidt-2f/` 目录一一对应；根 `evidence/` 下有 `ue_multifloor_*.log` 副本。

## 目录

```
SKILL.md                     UE 版白盒方法：标定→接口冻结→建墙→双向实测→对账
plan.json                    冻结的 22 接口清单（与 Unity 包逐字节一致，sha256 19a44c48…）
measured.json                UE 实测结果（与 Unity 同 schema）
examples/schmidt-2f/         两层案例（plan.json 逐字节复用 Unity 包 + UE 的 measured.json / evidence/ /
                             ue_multifloor_meta.json（实墙取样 / 134 站路线 / 楼梯参数 / 房间表））
scripts/
  check_interfaces.py        引擎无关对账脚本（从 Unity 包复用，逐字节一致；v1.1.0 起支持单层/多层两种格式）
  build_floor.py             UE Python：spec.py 墙坐标 → /Game/Maps/Wb5F（立方体放置；GeometryScript 可用时自动切换）
  build_multifloor.py         UE Python：只读 spec.py 建两层 /Game/Maps/WbMulti2F（梯井/踏步/斜坡代理/meta）
  measure_interfaces.py      驱动：启动 UE 实测 → 等待退出 → 对账透传退出码（单层）
  measure_multifloor.py      驱动：两层逐层实测 + 楼梯上下行 + 两层走访 → 对账（多层）
  verify_ue_whitebox.py      一键验收（结构/清单一致性/单层实测/多层建关+接口+楼梯+走访/对账/编译/git/skills.tsv）
references/
  case-same-plan.md          同一张图纸、两个引擎的对照案例（单层 22 接口 + 多层 34 接口/楼梯/走访对照表）
evidence/                    全部实测证据（见案例 §7/§8；另含 ue_multifloor_*.log 副本）
README.md / CHANGELOG.md / LICENSE(MIT) / LICENSE-docs(CC BY 4.0)
```

## 单位与坐标约定

- 图纸毫米 → UE 厘米：`X_UE = X_mm / 10`，`Y_UE = Z_mm / 10`，`Z_UE = 标高_mm / 10`；UE 默认 1uu=1cm。
- 探测参数与 Unity 完全一致：胶囊 r=0.30m、半高 0.30m、中心高 0.90m、起止=墙中心线 ±0.65m；
  落脚面 = 接口中心自 2m 高向下打 4m 有命中。
- 角色走访：胶囊 r=0.30 h=1.80（UE 无 skin 概念），速度 1.2m/s、到达容差 0.12m、房间容差 1.0m，
  全程无传送。单层用固定步长 0.02s 手推胶囊；多层（v1.1.0）改用真实 `ACharacter + CharacterMovementComponent`
  逐帧 `AddMovementInput` 驱动，楼梯即由它真实上下。
- 多层：探针高度 = 该层地面 + 0.90m；楼梯可见 12 级踏步不参与碰撞，碰撞由 1 条 0.96m 宽斜坡代理承担
  （坡角 46.97°）；UE 默认 `MaxWalkableFloorAngle=44°` 会被判不可走，需调 50° + `bUseFlatBaseForFloorChecks`。

## 未验证项（如实）

- **目视**：全部在 `-nullrhi` 无渲染下完成，未做编辑器内的目视走查与截图（几何正确性由射线/轨迹数值证明）。
- **GeometryScript 建墙路径**：Python 不暴露库类，未能在 5.8 上验证；C++/蓝图侧的 Geometry Script 未涉及。
- **打包（cook）运行**：只验证了 `UnrealEditor-Cmd -game` 路径，未做 Shipping 打包验证。
- **Windows**：脚本与命令按 macOS 给出（Windows 把可执行文件换成对应 .exe 即可），未实测。
- **楼梯可见几何的视觉**：12 级踏步按图建并关碰撞，但未做目视核对是否与图面栏杆/踏步完全重合。
- **Unity 路径长度口径**：同一 134 站路线，Unity 累计 168.82m、UE 累计 144.36m；累计口径/转弯圆弧不同，
  未做逐点轨迹对齐（到达点位与顺序一致）。

## 许可

代码/脚本：MIT（见 LICENSE）。文档：CC BY 4.0（见 LICENSE-docs）。
