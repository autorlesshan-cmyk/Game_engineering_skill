# plan-to-playable-whitebox

Turn a building floor plan into a **walkable Unity whitebox**, then prove it matches the drawing.

把建筑平面图变成**可走访的 Unity 白模**，并证明它和图纸一致。

---

## 核心思路

大部分"按图搭白模"的问题不在建模，而在两件事：

1. **真值和成品混在一起**——一边建一边"看着补"，最后没人能说清哪扇门是图上有的；
2. **只测一个方向**——门能从客厅走到走廊，不代表能从走廊走回来（门槛、封墙、碰撞层）。

这个 skill 用两条硬规则解决：

```
生成前冻结接口清单（独立于场景）
        ↓
按图推导构件（共墙唯一覆盖者 → 统一扣洞 → 拆件）
        ↓
在场景里双向实测 + 证据文件
        ↓
脚本对账：漏测 / 额外 / 双向不符 / 缺落脚面 / 待核
```

## 能做什么

| 输入 | 输出 |
|---|---|
| 户型图 / 楼层图（带或不带尺寸） | 标定依据、接口清单、空间蓝图 |
| 同一张图的多层版本 | 楼层配准、共用轴网、层间接口、楼梯推算、双层白模 |
| 已有白模场景 | 对账报告：哪些接口没测、哪些不符 |

## 用法

```bash
# 对账：原图清单 vs 实测清单（单层平铺 / 多层嵌套都支持）
python scripts/check_interfaces.py examples/plan/interfaces.json examples/measured/interfaces.json
# 多层（两层 + 楼梯）：plan.json 直接是 {"floors":[{level, rooms, walls, interfaces}]}
python3 scripts/check_interfaces.py examples/schmidt-2f/plan.json examples/schmidt-2f/measured.json
# → 对账通过（exit 0）或列出待处理项（exit 1）

# 脚本自测（11 个场景，含多层嵌套；Windows 用 python）
python3 scripts/selftest.py

# Unity 路径不写死：探测本机安装（macOS / Windows / Linux）
python3 scripts/unity_env.py            # 人类可读
python3 scripts/unity_env.py --editor   # 只输出编辑器路径
```

## 验证状态（如实标注）

| 项 | 状态 |
|---|---|
| 对账脚本 | ✅ 8/8 自测（通过/漏测/额外/双向不符/缺落脚面/待核/无证据/非法输入） |
| 示例对账 | ✅ `examples/` 跑通 |
| 空间规则 | ✅ 已通用化（默认值可替换） |
| 真实图纸标定 | ✅ 幸福里 5-2002：横向链 14860、纵向链 12995，**两条链都闭合** |
| **整层装配 + 对账** | ✅ **10/10 接口双向通过**（14860×12995，外墙 4 + 主隔墙 6，门洞 0.9~1.2m、过梁 2.1~2.8m），`check_interfaces.py` 对账通过（`examples/floor-5f-map/`；原 8 接口参考实现 `examples/floor-5f/` 复跑仍 8/8） |
| **真实 15 房间装配 + 对账** | ✅ **22/22 接口双向通过**（门 11 / 窗 6 / 开放边 5；pass 16、block 6、unknown 0），15 个房间全部按图建成，实墙反向自检 10/10，`check_interfaces.py` 退出码 **0**（`examples/real-rooms-5f/`） |
| **三项待核（U01/U02/U03）** | ✅ 已按 PDF 矢量取证：K02 厨房西侧无土建墙（pass，FF2 柜体线不建墙）、K03 洗手区/公卫漏读 FF2 隔断+750 门（改判 door pass）、D09 主卫隔断实际在 x=5608~5727（推拉门 pass，原推断墙偏西 506mm）；证据 `examples/real-rooms-5f/evidence/unknowns_resolution.md` + 3 张矢量叠图 |
| **多层（两层 + 楼梯）** | ✅ **34 条接口全部通过（33 条胶囊双向 + 楼梯上行/下行实走）+ 15/15 空间连续走访**：Wikimedia Commons CC BY-SA 4.0 的 1958 两层住宅矢量图（Schmidt-Lademann House，`references/multi-floor-source.md`），1F/2F 共 34 条接口（门 7+7、开放边 3+1、窗 8+7、楼梯 1），`check_interfaces.py` 退出码 **0**；楼梯 12 级 ×225mm：上行 2.31s（脚底 0.14→2.75m）、下行 2.33s（2.75→0.24m），全程不传送；134 路点 168.8m 走访 15 空间 0 卡点（证据 `examples/schmidt-2f/evidence/`） |
| **Play 连续走访** | ✅ **15/15 房间步行到达**（CharacterController r=0.30 / h=1.80 / 脚底 y=0.10；RUN A 59 站点 175.4m / 152.0s，RUN B 入户→主卧→入户 38.0s，卡住 **0** 次；16 条可通行接口全部走过，最紧 5F-D06 与 5F-K03 均 750mm、体表净距 36mm，靠 skin 0.08 贴框通过）；证据 `examples/real-rooms-5f/evidence/walkthrough.log` + `walkthrough_path.png` |
| 尺寸链 vs 图面核对 | ⚠️ 右段纵向链有 3 条线（8160/8270/9855）与图面墙体差 105~310mm，模型以图面实测线为准并在 `examples/real-rooms-5f/rooms.md` §5 记录 |
| 行为评测 | ⏳ 6 条用例已定义，见 `evals/` |

> **Play 连续走访是怎么做的**：`WbWalkthrough` 场景 = 5 楼板 + 72 墙块 + 1 个 CharacterController（不是胶囊扫掠）。
> 路线由“15 个房间中心 + 22 条已冻结接口中 16 条可通行接口（11 门 + 5 开放边）的门洞中心”组成，段内直线、卡住才左右微调、全程不传送；
> 先逐间走完 15 间，再单独做 入户→主卧→入户。同一角色还做了撞实墙自检（直线 1.55m 只走 0.89m），
> 证明“走通”不是“没碰撞”。逐腿/逐房间/卡点见 `walkthrough.log`，2D 轨迹见 `walkthrough_path.png`，
> 汇总见 `rooms.md` §9。

## 目录

```
SKILL.md                    入口：模式门禁、标定、接口冻结、构件推导、装配、验收
references/space-rules.md   单位/默认值/标定/接口/共墙/楼梯
references/unity-assembly.md ProBuilder 装配与测量
references/multi-floor-source.md 多层图纸来源/许可 + 无尺寸标注的标准件标定
assets/acceptance-template.md 交付单模板
scripts/check_interfaces.py 对账脚本
scripts/selftest.py         脚本自测
scripts/unity_env.py        跨平台探测 Unity / Mono（Windows / macOS / Linux）
examples/                   可跑通的样例（原图/实测/证据）
  real-rooms-5f/            ★ 单层真实图纸 15 房间：spec.py 单一数据源 → 白盒 → 22 接口实测 → 对账 0 → 连续走访 15/15
  schmidt-2f/               ★ 多层真实图纸（1958 两层住宅，CC BY-SA 4.0）：parse_svg.py 解析 → spec.py →
                              plan.json（34 接口）→ Unity 双层白模 → 逐层双向实测 + 楼梯上下行 + 连续走访
evals/                      6 条行为评测
```

## 许可

- 文档：CC BY 4.0（`LICENSE-docs`）
- 脚本：MIT（`LICENSE`）
