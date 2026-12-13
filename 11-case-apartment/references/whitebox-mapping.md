# 与白盒包（plan-to-playable-whitebox-v2）的对应关系

本案例不复制白盒包，只**链接/读取**它的数据与代码。对应关系如下（路径按两个包在 `01-代码/` 下同级摆放）。

## 1. 复用清单

| 白盒包里的东西 | 案例怎么用 | 是否复制 |
|---|---|---|
| `examples/real-rooms-5f/WbRoomsData.cs`（72 个墙/窗/过梁盒体、15 个房间矩形、22 条接口探测参数、10 条实墙自检） | 单文件**符号链接**进 Unity 工程 `Assets/Vendor/Whitebox/WbRoomsData.cs`；案例脚本直接读 `WbRoomsData.Boxes / Rooms / RoomNames` | 否（链接 + 只读） |
| `examples/real-rooms-5f/plan.json`（22 条冻结接口：11 door / 6 win / 5 open，含 axis/line/at/width/spaces） | `scripts/run_case.py` 读它生成 `CaseDoorData.cs`（Axis/Line/At/Width/Kind/Spaces），并落进 `preflight.json` | 否（生成代码，数据源仍是 plan.json） |
| 坐标换算 `Wx(x)=x/1000-7.43`、`Wz(z)=z/1000-11.6435` | 案例 `ApartmentSpatial` 逐字沿用同一公式，世界坐标与白盒场景完全对齐 | 公式同源（3 行） |
| 楼板 5 块矩形（`WbRooms.cs` 的 `Floor(...)` 调用） | 案例 `ApartmentSpatial.FloorRects` 用同一组矩形铺楼板（顶面压到 y=-0.02，避免与胶囊底误判） | 常量同源（5 组数） |
| 胶囊口径 `r=0.3, y=0.9, clearance=0.65`（`WbRooms.cs` 的 Probe/SolidCheck） | 案例导航半径 0.30m + 余量 0.02m + 网格额外 5mm；校验半径用 0.30m；见 `ApartmentSpatial.CircleBlocked/MaxPenetration` | 口径同源 |
| `WbRooms.cs` 的建墙循环（盒体毫米 → 世界米、命名、碰撞体） | 案例 `ApartmentSpatial.BuildGeometry` 是同一循环的 25 行移植（原方法是 private 且 `Start()` 自跑并 `Quit`，无法直接调用组件） | 移植 + 交叉验证 |
| `scripts/unity_env.py`（Unity 编辑器探测） | `run_case.py` 用 `sys.path` 引入**原文件**，不复制 | 否 |

### 为什么不是直接实例化 `WbRooms` 组件

白盒的 `WbRooms` 是"一场景一用途"的 MonoBehaviour：`Start()` 里建几何 → 扫 22 条接口 → 写 `measured.json` → `Application.Quit()`。
案例需要在同一场景里继续跑 60 秒的怪物仿真，所以只复用它的**数据源**（`WbRoomsData.cs`）与**建墙循环**（25 行，逐行对齐），并用下面两条交叉验证证明没有走样：

1. `scripts/case_model.py` 用同一份 `WbRoomsData.cs` 在 Python 侧建同口径网格，预检 22 条接口/16 条可通行接口的连通性（`evidence/preflight.json`）；
2. Unity 编辑器探针 `ApartmentNavProbe` 在真实 Unity 物理/几何里抽查房间中心、门洞中心、玩家曾经的卡点与 4 条跨房间路径（`evidence/nav-probe.log`）。

## 2. 口径对照（白盒 → 案例）

| 白盒口径 | 案例口径 | 用在哪 |
|---|---|---|
| `CapsuleCast r=0.3, y=0.9, ±0.65m` 双向探测门洞 | `CircleBlocked(x,z,r)` 圆-矩形 + `Physics.OverlapCapsule` 独立复查 | 导航网格；每帧穿墙校验 |
| 22 条接口 `expect=pass/block` | 16 条 passable 接口参与"门洞穿越计数"；6 条窗参与"窗洞穿越=违规" | 门洞通过次数、窗违规 |
| `SolidCheck` 10 条实墙必须 block | 每帧解析穿透深度 + 物理胶囊重叠（两条独立路径） | 穿墙帧数、最大穿透 |
| 15 房间矩形 | `RoomAt()` 判定房间归属（小面积优先：生活阳台在客厅矩形内）；未命名空间=过道/开放区 | 房间访问次数、热力图 |
| `walkthrough.json` 0 stuck / 15 房间全到 | 60s 内 8 怪 + 玩家全部 0 stuck、15 房间均有访问 | 硬指标 2、图 3 |

## 3. 白盒数据没覆盖的，案例自己补的

- **导航**：白盒只证明"房间之间能走通"，不提供寻路。案例用白盒盒体生成半径感知可行走网格（50mm）+ A*，这是**案例新增**，不进白盒包。
- **行为**：白盒没有怪物。行为由行为树运行时（另一个上游包）驱动，见 `behavior-tree-mapping.md`。
- **家具**：白盒 `rooms.md` 明确"本包白盒不含家具"。案例同样不含；所以厨房/餐厅的"开放边界"按 plan.json 判 pass，和上游口径一致。

## 4. 复现

```bash
cd ~/Desktop/游戏技能集/01-代码/case-monster-apartment
python3 scripts/run_case.py            # 全链路；预检会重读上面两个上游文件
```

上游路径可用环境变量覆盖：`CASE_WHITEBOX_DIR`、`CASE_BT_DIR`；也可以用 `python3 scripts/run_case.py --work /tmp/xxx` 指定临时 Unity 工程目录。
